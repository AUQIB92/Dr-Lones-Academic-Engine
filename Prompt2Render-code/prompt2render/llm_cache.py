"""Content-addressed cache for LLM completions.

Why this exists
---------------
``llm.complete`` re-bills every call, every run. On the default harness
path a clean 20-scene build is ~65 model calls and a realistic one with
repairs is ~82; a crash, a re-run after editing one scene, a repair cycle
that converges on an answer the model already gave, an ablation matrix
across the same project, or two renders of the same script all pay again
for byte-identical prompts. Measured on this repository's own history:
166 repair cycles yielded 10 accepted candidates, so on the order of 90%
of repair *model calls* produced nothing that survived -- and every one of
them was a fresh round trip.

The cache makes a repeated request free. It is keyed on everything that
can change the answer, and it is deliberately dumb: no eviction policy, no
TTL, no similarity matching. A file whose key matches is the answer that
exact request produced last time.

Safety properties (these are the contract)
------------------------------------------
* **Opt-out, and opt-out is honoured everywhere.** ``P2R_LLM_CACHE=0``
  disables both read and write. Nothing else in the pipeline consults the
  cache directly.
* **Only successful, complete text is stored.** Errors, quota failures and
  partial completions never reach :func:`put`.
* **The key covers the model chain, not just the prompt.** Changing
  ``P2R_SCENE_MODEL``, ``P2R_GEMINI_MODELS``, ``P2R_LLM_PROVIDER``, the
  token cap, the JSON mode, temperature, seed, reasoning effort or the
  attached image produces a different key, so a cache hit can never
  silently serve an answer from a model or setting the operator has since
  changed.
* **Corruption is not fatal.** An unreadable or malformed entry is treated
  as a miss; a failed write is ignored. Caching must never be the reason a
  build breaks.
* **The cache is not an artifact.** It lives under ``temp/`` (gitignored)
  and never under ``projects/<slug>/``, so it can never be mistaken for,
  or promoted into, a deliverable.

The directory layout is ``<root>/<first two hex chars>/<key>.json``, which
keeps any single directory small enough to list quickly on Windows.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

#: Bump when the key recipe or the stored shape changes. Old entries then
#: simply miss, which is the desired behaviour -- there is no migration.
SCHEMA = 1

#: Process-local hit/miss counters, surfaced by :func:`stats`. Cheap enough
#: to keep unconditionally, and the only way to prove the cache is doing
#: anything on a real run.
_COUNTERS = {"hit": 0, "miss": 0, "write": 0, "error": 0}


def enabled() -> bool:
    """Whether the cache may be read and written.

    On by default: the failure mode it protects against (paying twice for
    the same prompt) is the common case, and the failure mode it risks
    (stale answer) is prevented by the key, not by a human remembering to
    clear anything. ``P2R_LLM_CACHE=0`` restores the uncached behaviour.
    """
    return os.environ.get("P2R_LLM_CACHE", "1").strip().lower() not in {
        "0", "false", "off", "no",
    }


def cache_dir() -> Path:
    """Resolve the cache root, creating nothing."""
    override = os.environ.get("P2R_LLM_CACHE_DIR", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent / "temp" / "llm-cache"


def make_key(
    *,
    provider: str,
    model_chain: list[str],
    model_env: str = "",
    prompt: str,
    max_tokens: int,
    json_object: bool = False,
    temperature: float | None = None,
    seed: int | None = None,
    reasoning_effort: str | None = None,
    image_base64: str | None = None,
) -> str:
    """Return the cache key for one logical request.

    ``model_chain`` is the *resolved* fallback chain (see
    ``llm.model_chain``), not just its head: a hit must mean "this exact
    request, against this exact ordered model list and provider". The image
    is hashed rather than embedded -- it can be hundreds of kilobytes.
    """
    image_digest = ""
    if image_base64:
        image_digest = hashlib.sha256(
            image_base64.encode("utf-8", "replace")
        ).hexdigest()

    payload = json.dumps(
        {
            "schema": SCHEMA,
            "provider": provider,
            "model_env": model_env,
            "model_chain": list(model_chain),
            "prompt": prompt,
            "max_tokens": int(max_tokens),
            "json_object": bool(json_object),
            "temperature": temperature,
            "seed": seed,
            "reasoning_effort": reasoning_effort,
            "image_sha256": image_digest,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _path_for(key: str) -> Path:
    return cache_dir() / key[:2] / f"{key}.json"


def get(key: str) -> str | None:
    """Return the cached completion for ``key``, or ``None`` on any miss."""
    if not enabled():
        return None

    try:
        raw = _path_for(key).read_text(encoding="utf-8")
        entry = json.loads(raw)
        if not isinstance(entry, dict) or entry.get("schema") != SCHEMA:
            _COUNTERS["miss"] += 1
            return None
        text = entry.get("text")
        if not isinstance(text, str) or not text:
            _COUNTERS["miss"] += 1
            return None
    except FileNotFoundError:
        _COUNTERS["miss"] += 1
        return None
    except (OSError, ValueError, UnicodeDecodeError):
        # Unreadable or corrupt: a miss, never an error. Caching is an
        # optimisation and must not be able to fail a build.
        _COUNTERS["error"] += 1
        return None

    _COUNTERS["hit"] += 1
    return text


def put(key: str, text: str, **meta) -> None:
    """Store a successful completion. Never raises."""
    if not enabled():
        return
    if not isinstance(text, str) or not text:
        return

    entry = {
        "schema": SCHEMA,
        "text": text,
        "stored_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    entry.update({k: v for k, v in meta.items() if v is not None})

    try:
        path = _path_for(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write-then-replace so a concurrent reader never sees a half file.
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(entry, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(temporary, path)
        _COUNTERS["write"] += 1
    except OSError:
        _COUNTERS["error"] += 1


def stats() -> dict[str, int]:
    """Process-local counters. Used by tests and the cost ledger."""
    return dict(_COUNTERS)


def reset_stats() -> None:
    for name in _COUNTERS:
        _COUNTERS[name] = 0


def clear() -> int:
    """Delete every cached entry. Returns the number of files removed."""
    root = cache_dir()
    if not root.exists():
        return 0

    removed = 0
    for path in root.rglob("*.json"):
        try:
            path.unlink()
            removed += 1
        except OSError:
            continue
    return removed


def describe() -> str:
    """One-line human summary for logs and `doctor`."""
    if not enabled():
        return "llm cache: disabled (P2R_LLM_CACHE=0)"
    counters = stats()
    total = counters["hit"] + counters["miss"]
    rate = (counters["hit"] / total * 100.0) if total else 0.0
    return (
        f"llm cache: {cache_dir()} "
        f"({counters['hit']} hit / {counters['miss']} miss / "
        f"{counters['write']} write, {rate:.0f}% hit)"
    )


__all__ = [
    "SCHEMA",
    "cache_dir",
    "clear",
    "describe",
    "enabled",
    "get",
    "make_key",
    "put",
    "reset_stats",
    "stats",
]
