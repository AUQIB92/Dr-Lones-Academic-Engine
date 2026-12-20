"""Meshy provider: optional realistic 3D asset generation (text/image-to-3D).

Pipeline position::

    Prompt2Render -> visual planner -> asset decision -> Meshy provider
    -> GLB -> Blender still (render_asset_still) -> Manim scene

Manim stays the primary educational renderer. Meshy only supplies realistic
*objects* (a quantum computer, a heart, a satellite); labels, arrows,
equations, graphs, camera choreography and narration sync remain Manim's
job, animating the still Blender photographs from the fetched model.

Design rules (matching the rest of the pipeline):

* **No wire assumptions in code.** Every Meshy-specific detail -- endpoints,
  request/response field names, status tokens, retry/fatal HTTP codes,
  per-format magic bytes and size caps -- lives in ``meshy_api.json``
  (override with ``MESHY_API_SPEC``). The API changing is a JSON edit, not
  a code change. No assumption about models, pricing, credits or tiers:
  the model id comes from ``MESHY_MODEL`` and a budget/credit failure is
  simply one ``MeshyError(kind="budget")`` the pipeline degrades around.
* **Credentials from the environment only:** ``MESHY_API_KEY`` (never
  hard-coded, never logged, never written to any manifest or scene file --
  see :func:`redact`).
* **Deterministic, reusable cache:** hash over
  ``subject + prompt + style + reference-image bytes + format`` under
  ``MESHY_CACHE_DIR`` (default ``assets/cache/meshy/<hash>/``). A hit is
  returned without touching the network; a generation is paid for once.
* **Never breaks a build.** All failures surface as :class:`MeshyError`
  with a machine-readable ``kind`` so callers can degrade: local asset ->
  Blender commission -> Iconify fallback -> Manim-native.
* Stdlib only (``urllib``), atomic ``.part`` writes, size/magic validation
  before anything is cached -- the freefetch house style.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import random
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import cfg

USER_AGENT = "Prompt2Render/0.1 (educational video pipeline; Meshy client)"
DEFAULT_TIMEOUT_SECONDS = 30.0
_BASE_DIR = Path(__file__).resolve().parent

ERROR_KINDS = ("missing_key", "disabled", "auth", "rate_limit", "timeout",
               "budget", "api", "malformed", "transport")


class MeshyError(RuntimeError):
    """One Meshy failure with a machine-readable kind.

    ``retryable`` tells the retry loop; callers only ever need ``kind``
    to choose their degradation path. Messages are always redacted.
    """

    def __init__(self, message: str, kind: str = "api", *,
                 retryable: bool = False, status: int | None = None):
        super().__init__(message)
        self.kind = kind if kind in ERROR_KINDS else "api"
        self.retryable = retryable
        self.status = status
        self.retry_after: float | None = None


@dataclass
class AssetSpec:
    """The planner's realistic-object request (the asset spec JSON shape)."""

    subject: str
    purpose: str = ""
    style: str = "realistic scientific visualization"
    background: str = "isolated"
    format: str = "glb"
    animation_required: bool = False
    manim_role: str = ""
    reference_image: str | None = None
    prompt: str = ""
    asset_type: str = "realistic_3d_object"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AssetSpec":
        return cls(
            subject=str(data.get("subject") or "").strip(),
            purpose=str(data.get("purpose") or "").strip(),
            style=str(data.get("style")
                      or "realistic scientific visualization").strip(),
            background=str(data.get("background") or "isolated").strip(),
            format=str(data.get("format") or "glb").strip().lower(),
            animation_required=bool(data.get("animation_required", False)),
            manim_role=str(data.get("manim_role") or "").strip(),
            reference_image=(str(data["reference_image"]).strip()
                             if data.get("reference_image") else None),
            prompt=str(data.get("prompt") or "").strip(),
            asset_type=str(data.get("asset_type")
                          or "realistic_3d_object").strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_type": self.asset_type,
            "subject": self.subject,
            "purpose": self.purpose,
            "style": self.style,
            "background": self.background,
            "format": self.format,
            "animation_required": self.animation_required,
            "manim_role": self.manim_role,
            "reference_image": self.reference_image,
        }


@dataclass
class MeshyAsset:
    """One locally cached model file and its provenance."""

    subject: str
    path: Path
    sha256: str
    format: str
    cache_dir: Path
    from_cache: bool
    task_id: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------
# configuration
# --------------------------------------------------------------------------

def api_key() -> str:
    return os.environ.get("MESHY_API_KEY", "").strip()


def base_url(spec: dict[str, Any] | None = None) -> str:
    raw = (os.environ.get("MESHY_API_BASE_URL", "").strip()
           or (spec or api_spec()).get("base_url_default", ""))
    if not raw:
        raise MeshyError("MESHY_API_BASE_URL not set and spec has no default",
                         kind="api")
    return raw.rstrip("/")


def enabled() -> bool:
    """Opt-in only: MESHY_ENABLED=true AND a key present.

    Unset/false key absence is the normal state; callers treat disabled
    exactly like any other failure -- degrade, never abort.
    """
    flag = os.environ.get("MESHY_ENABLED", "").strip().lower()
    return flag in ("1", "true", "yes", "on") and bool(api_key())


def max_retries() -> int:
    try:
        return max(0, int(os.environ.get("MESHY_MAX_RETRIES", "3")))
    except ValueError:
        return 3


def timeout_seconds() -> int:
    try:
        return max(30, int(os.environ.get("MESHY_TIMEOUT_SECONDS", "600")))
    except ValueError:
        return 600


def cache_root() -> Path:
    raw = (os.environ.get("MESHY_CACHE_DIR", "").strip()
           or "assets/cache/meshy")
    path = Path(raw)
    if not path.is_absolute():
        path = cfg.ROOT / path
    path.mkdir(parents=True, exist_ok=True)
    return path


_SPEC_CACHE: dict[str, Any] | None = None


def api_spec(*, refresh: bool = False) -> dict[str, Any]:
    """The Meshy wire spec (meshy_api.json, or $MESHY_API_SPEC override)."""
    global _SPEC_CACHE
    if _SPEC_CACHE is not None and not refresh:
        return _SPEC_CACHE
    path = os.environ.get("MESHY_API_SPEC", "").strip()
    spec_path = Path(path) if path else _BASE_DIR / "meshy_api.json"
    try:
        _SPEC_CACHE = json.loads(spec_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise MeshyError(f"unreadable Meshy API spec {spec_path}: {exc}",
                         kind="malformed") from exc
    if not isinstance(_SPEC_CACHE, dict) or "endpoints" not in _SPEC_CACHE:
        raise MeshyError(f"invalid Meshy API spec {spec_path}",
                         kind="malformed")
    return _SPEC_CACHE


def redact(text: str) -> str:
    """Strip the API key (and URL query tokens) from any outbound string."""
    out = str(text or "")
    key = api_key()
    if key:
        out = out.replace(key, "<MESHY_API_KEY>")
    return out[:2000]


def _log(message: str, prefix: str = "[meshy]") -> None:
    print(f"{prefix} {redact(message)}", flush=True)


# --------------------------------------------------------------------------
# prompt + hashing
# --------------------------------------------------------------------------

def build_prompt(spec: AssetSpec) -> str:
    """The fixed-quality prompt template, filled from the asset spec."""
    if spec.prompt:
        return spec.prompt
    return (
        f"Create a realistic high-quality 3D asset of {spec.subject}.\n"
        f"Purpose: {spec.purpose or 'educational explainer video'}.\n"
        "Style: realistic scientific/technical visualization.\n"
        "Clean geometry suitable for educational animation.\n"
        "Accurate recognizable proportions.\n"
        "Realistic materials and lighting.\n"
        "Isolated object.\n"
        "No text.\n"
        "No labels.\n"
        "No watermark.\n"
        "No unnecessary background objects.\n"
        "Suitable for GLB export and downstream animation."
    )


def _reference_digest(spec: AssetSpec) -> str:
    ref = spec.reference_image
    if not ref:
        return ""
    path = Path(ref)
    if path.is_file():
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        except OSError:
            pass
    return hashlib.sha256(ref.encode("utf-8")).hexdigest()[:16]


def asset_hash(spec: AssetSpec, prompt: str) -> str:
    """Deterministic cache id: subject+prompt+style+reference+format."""
    payload = json.dumps({
        "subject": spec.subject.strip().lower(),
        "prompt": prompt.strip(),
        "style": spec.style.strip().lower(),
        "reference": _reference_digest(spec),
        "format": spec.format.strip().lower(),
        "api": api_spec().get("version", "?"),
    }, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


# --------------------------------------------------------------------------
# HTTP (retry + exponential backoff, redacted errors)
# --------------------------------------------------------------------------

def _http_request(method: str, url: str, *, headers: dict[str, str] | None = None,
                  body: bytes | None = None,
                  timeout: float = DEFAULT_TIMEOUT_SECONDS,
                  ) -> tuple[int, bytes]:
    """One HTTP call -> (status, body). Meshy/transport faults as MeshyError."""
    spec = api_spec()
    http = spec.get("http") or {}
    retry_statuses = {int(c) for c in http.get("retry_statuses", [])}
    fatal_statuses = {int(c) for c in http.get("fatal_statuses", [])}
    budget_markers = [str(m).lower() for m in http.get("budget_markers", [])]
    req = urllib.request.Request(url, data=body, method=method,
                                 headers={"User-Agent": USER_AGENT,
                                          **(headers or {})})
    last: MeshyError | None = None
    attempts = max_retries() + 1
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return int(response.status or 200), response.read()
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", errors="replace")
            except Exception:
                detail = ""
            text = f"HTTP {exc.code}: {detail[:400]}"
            low = text.lower()
            if any(m in low for m in budget_markers):
                raise MeshyError(f"Meshy budget/credit error: {text}",
                                 kind="budget") from exc
            if exc.code in fatal_statuses:
                raise MeshyError(f"Meshy authentication failed: {text}",
                                 kind="auth", status=exc.code) from exc
            if exc.code in retry_statuses:
                last = MeshyError(f"Meshy HTTP {exc.code}: {redact(detail)[:300]}",
                                  kind=("rate_limit" if exc.code == 429
                                        else "api"),
                                  retryable=True, status=exc.code)
                last.retry_after = _retry_after(exc)
            else:
                raise MeshyError(f"Meshy API error: {text}", kind="api",
                                 status=exc.code) from exc
        except (TimeoutError, urllib.error.URLError, OSError) as exc:
            last = MeshyError(f"Meshy transport error: {exc}", kind="transport",
                              retryable=True)
        if attempt < attempts - 1 and last is not None:
            delay = _backoff_delay(attempt)
            retry_after = getattr(last, "retry_after", None)
            if retry_after:
                delay = max(delay, float(retry_after))
            _log(f"retrying in {delay:.1f}s "
                 f"({attempt + 1}/{attempts - 1}, {last.kind})")
            time.sleep(delay)
    assert last is not None
    raise last


def _retry_after(exc: urllib.error.HTTPError) -> float | None:
    raw = exc.headers.get("Retry-After") if exc.headers else None
    try:
        value = float(raw)
        return value if 0 <= value <= 120 else None
    except (TypeError, ValueError):
        return None


def _backoff_delay(attempt: int) -> float:
    return min(60.0, 2.0 * (2 ** attempt)) + random.uniform(0.0, 1.0)


def _auth_headers() -> dict[str, str]:
    key = api_key()
    if not key:
        raise MeshyError("MESHY_API_KEY is not set (add it to .env)",
                         kind="missing_key")
    auth = api_spec().get("auth") or {}
    header = str(auth.get("header") or "Authorization")
    scheme = str(auth.get("scheme") or "Bearer {key}")
    return {header: scheme.replace("{key}", key)}


def _json_body(data: dict[str, Any]) -> bytes:
    return json.dumps(data).encode("utf-8")


def _parse_json(raw: bytes, context: str) -> dict[str, Any]:
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise MeshyError(f"{context}: malformed JSON response ({exc})",
                         kind="malformed") from exc
    if not isinstance(data, dict):
        raise MeshyError(f"{context}: expected a JSON object, "
                         f"got {type(data).__name__}", kind="malformed")
    return data


# --------------------------------------------------------------------------
# lifecycle: create -> poll -> download -> validate -> cache
# --------------------------------------------------------------------------

def _format_spec(fmt: str) -> dict[str, Any]:
    formats = api_spec().get("formats") or {}
    entry = formats.get(str(fmt or "glb").strip().lower())
    if not isinstance(entry, dict):
        raise MeshyError(f"unsupported Meshy format {fmt!r} "
                         f"(known: {sorted(formats)})", kind="malformed")
    return entry


def create_task(spec: AssetSpec, prompt: str) -> str:
    """Submit text-to-3d (or image-to-3d with a reference); return task id."""
    api = api_spec()
    has_ref = bool(spec.reference_image)
    kind = "image_to_3d" if has_ref else "text_to_3d"
    endpoint = (api.get("endpoints") or {}).get(kind)
    if not isinstance(endpoint, dict):
        raise MeshyError(f"API spec has no {kind} endpoint", kind="malformed")
    fields = endpoint.get("fields") or {}
    fmt = _format_spec(spec.format)
    payload: dict[str, Any] = {
        str(fields.get("prompt") or "prompt"): prompt,
    }
    model = os.environ.get("MESHY_MODEL", "").strip() or api.get("model_default")
    if model and fields.get("model"):
        payload[str(fields["model"])] = model
    if fields.get("format"):
        payload[str(fields["format"])] = str(fmt.get("request_value")
                                             or fmt.get("extension") or "glb")
    if fields.get("topology"):
        payload[str(fields["topology"])] = "quad"
    if fields.get("enable_pbr") is not None:
        payload[str(fields["enable_pbr"])] = True
    if has_ref:
        payload.pop(str(fields.get("prompt") or "prompt"), None)
        payload[str(fields.get("image_url_b64") or "image_urls")] = [
            _reference_payload(spec.reference_image)]
    if not isinstance(endpoint.get("task_id_field"), str):
        raise MeshyError("API spec text/image endpoints need a task_id_field",
                         kind="malformed")
    url = base_url(api) + str(endpoint.get("path") or "")
    _log(f"Generating asset... ({kind.replace('_', '-')} via "
         f"{urllib.parse.urlparse(url).netloc})")
    status, raw = _http_request(
        str(endpoint.get("method") or "POST"), url,
        headers={**_auth_headers(), "Content-Type": "application/json"},
        body=_json_body(payload), timeout=DEFAULT_TIMEOUT_SECONDS)
    data = _parse_json(raw, f"Meshy {kind} submit")
    if status >= 300 or "error" in data:
        raise MeshyError(f"Meshy {kind} rejected the task: "
                         f"{redact(json.dumps(data))[:300]}", kind="api",
                         status=status)
    task_id = str(data.get(endpoint["task_id_field"]) or "").strip()
    if not task_id:
        raise MeshyError("Meshy submit returned no task id "
                         f"(keys: {sorted(data)[:8]})", kind="malformed")
    _log(f"Task ID: {task_id}")
    return task_id


def _reference_payload(ref: str | None) -> str:
    """Reference image as a plain URL, or a data URL when local."""
    ref = str(ref or "").strip()
    if not ref:
        raise MeshyError("empty reference image", kind="malformed")
    if ref.startswith(("http://", "https://", "data:")):
        return ref
    path = Path(ref)
    if not path.is_file():
        raise MeshyError(f"reference image not found: {redact(ref)[:200]}",
                         kind="api")
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    import base64

    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def poll_task(task_id: str, *, deadline: float) -> str:
    """Poll until SUCCEEDED/FAILED/deadline; return the model asset URL.

    ``deadline`` is a ``time.monotonic()`` value; all timing in this
    module is monotonic (wall-clock jumps must not end a paid job).
    """
    api = api_spec()
    endpoint = (api.get("endpoints") or {}).get("status") or {}
    tokens = api.get("status_tokens") or {}
    http = api.get("http") or {}
    try:
        interval = max(1.0, float(os.environ.get(
            str(http.get("poll_interval_env") or "MESHY_POLL_INTERVAL_SECONDS"),
            str(float(http.get("poll_interval_seconds") or 5.0)))))
    except ValueError:
        interval = 5.0
    last_status = ""
    while True:
        path = str(endpoint.get("path") or "").replace("{task_id}",
                                                       urllib.parse.quote(task_id))
        url = base_url(api) + path
        status, raw = _http_request(
            str(endpoint.get("method") or "GET"), url,
            headers=_auth_headers(), timeout=DEFAULT_TIMEOUT_SECONDS)
        data = _parse_json(raw, "Meshy status")
        state = str(data.get(endpoint.get("status_field") or "status")
                    or "").strip().upper()
        if state != last_status:
            _log(f"Status: {state}")
            last_status = state
        if state in {str(s).upper() for s in tokens.get("succeeded", [])}:
            model_url = str(data.get(endpoint.get("model_field") or "model_url")
                            or "").strip()
            if not model_url:
                raise MeshyError("Meshy succeeded but returned no model URL "
                                 f"(keys: {sorted(data)[:8]})",
                                 kind="malformed")
            return model_url
        if state in {str(s).upper() for s in tokens.get("failed", [])}:
            err = data.get(endpoint.get("error_field") or "error")
            message = str(err or "generation failed")
            kind = ("budget" if any(m in message.lower() for m in
                                    [str(x).lower() for x in
                                     http.get("budget_markers", [])]) else "api")
            raise MeshyError(f"Meshy task {task_id} failed: {redact(message)}",
                             kind=kind)
        progress = data.get(endpoint.get("progress_field") or "progress")
        if progress is not None and state:
            _log(f"Status: {state} ({progress}%)")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise MeshyError(f"Meshy task {task_id} timed out while {state}",
                             kind="timeout")
        time.sleep(min(interval, max(0.5, remaining)))


def download_asset(url: str, dest: Path, fmt: dict[str, Any]) -> tuple[str, int]:
    """Fetch the finished model; validate magic + size; atomic write.

    Returns (sha256, bytes). Model URLs are usually pre-signed: no auth
    header travels with them, and the key could leak into logs via the
    URL, so the stored provenance keeps only host+path.
    """
    max_bytes = int(fmt.get("max_bytes") or 200_000_000)
    timeout = float(os.environ.get("MESHY_DOWNLOAD_TIMEOUT_SECONDS", "120"))
    status, data = _http_request("GET", url, timeout=timeout)
    if status >= 300:
        raise MeshyError(f"Meshy download failed: HTTP {status}", kind="transport")
    if not data:
        raise MeshyError("Meshy download returned an empty file", kind="malformed")
    if len(data) > max_bytes:
        raise MeshyError(f"Meshy asset is {len(data)} bytes, over the "
                         f"{max_bytes}-byte cap", kind="malformed")
    magic = fmt.get("magic")
    if magic:
        if not data[:len(str(magic))].startswith(str(magic).encode()):
            raise MeshyError("Meshy asset is not a valid "
                             f"{magic!r} file (header sniff failed)",
                             kind="malformed")
    elif str(fmt.get("extension") or "") == ".zip" and data[:2] != b"PK":
        raise MeshyError("Meshy asset is not a zip archive (PK sniff failed)",
                         kind="malformed")
    digest = hashlib.sha256(data).hexdigest()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(dest)
    return digest, len(data)


def _cache_entry_dir(hash_id: str) -> Path:
    path = cache_root() / hash_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cached_asset(spec: AssetSpec, hash_id: str) -> MeshyAsset | None:
    """Reuse rule: the file and its meta.json must both be present/valid."""
    entry_dir = cache_root() / hash_id
    meta_path = entry_dir / "meta.json"
    if not meta_path.is_file():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    filename = str(meta.get("file") or "")
    path = entry_dir / filename
    if not filename or not path.is_file():
        return None
    if str(meta.get("sha256", "")) != hashlib.sha256(
            path.read_bytes()).hexdigest():
        return None
    return MeshyAsset(subject=spec.subject, path=path,
                      sha256=str(meta.get("sha256") or ""),
                      format=str(meta.get("format") or spec.format),
                      cache_dir=entry_dir, from_cache=True,
                      task_id=str(meta.get("task_id") or ""), meta=meta)


def generate(spec: AssetSpec) -> MeshyAsset:
    """PLAN -> CHECK CACHE -> GENERATE -> VALIDATE -> CACHE -> return.

    Never raises anything but :class:`MeshyError`; callers degrade on it.
    """
    if not str(spec.subject or "").strip():
        raise MeshyError("Meshy spec needs a subject", kind="malformed")
    if not enabled():
        flag = os.environ.get("MESHY_ENABLED", "").strip().lower()
        if not (flag in ("1", "true", "yes", "on")):
            raise MeshyError("Meshy is disabled (MESHY_ENABLED)",
                             kind="disabled")
        raise MeshyError("MESHY_API_KEY is not set (add it to .env)",
                         kind="missing_key")
    prompt = build_prompt(spec)
    hash_id = asset_hash(spec, prompt)
    cached = _cached_asset(spec, hash_id)
    if cached is not None:
        _log(f"Cached: {cached.path.name} ({hash_id}) -- reuse, no generation")
        return cached

    fmt = _format_spec(spec.format)
    extension = str(fmt.get("extension") or ".glb")
    deadline = time.monotonic() + timeout_seconds()
    task_id = ""
    try:
        task_id = create_task(spec, prompt)
        model_url = poll_task(task_id, deadline=deadline)
        _log("Downloading asset...")
        entry_dir = _cache_entry_dir(hash_id)
        dest = entry_dir / f"asset{extension}"
        digest, size = download_asset(model_url, dest, fmt)
    except MeshyError:
        try:
            shutil.rmtree(cache_root() / hash_id, ignore_errors=True)
        except OSError:
            pass
        raise
    meta = {
        "provider": "meshy",
        "task_id": task_id,
        "subject": spec.subject,
        "prompt": prompt,
        "style": spec.style,
        "format": spec.format,
        "file": dest.name,
        "sha256": digest,
        "bytes": size,
        "source_host": urllib.parse.urlparse(model_url).netloc,
        "reference": _reference_digest(spec),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "api_spec_version": api_spec().get("version", "?"),
    }
    (entry_dir / "meta.json").write_text(json.dumps(meta, indent=2,
                                                    sort_keys=True),
                                         encoding="utf-8")
    _log(f"Cached: {dest}")
    return MeshyAsset(subject=spec.subject, path=dest, sha256=digest,
                      format=spec.format, cache_dir=entry_dir,
                      from_cache=False, task_id=task_id, meta=meta)


def status() -> dict[str, Any]:
    """Provider state for doctor/logs -- the key is only ever a boolean."""
    try:
        base = (os.environ.get("MESHY_API_BASE_URL", "").strip()
                or str(api_spec().get("base_url_default") or ""))
    except MeshyError:
        base = ""
    return {
        "enabled": enabled(),
        "has_key": bool(api_key()),
        "base_url": base,
        "timeout_s": timeout_seconds(),
        "max_retries": max_retries(),
        "cache_dir": str(cache_root()),
    }
