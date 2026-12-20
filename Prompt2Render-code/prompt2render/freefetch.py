"""Fetch real-world imagery from free APIs into a project.

Five providers:

* **Iconify** (https://api.iconify.design) -- 200k+ open-source vector
  icons, addressable as ``prefix:name`` (e.g. ``mdi:server``). Downloaded
  as SVG, rendered by Manim natively via ``SVGMobject``.
* **Wikimedia Commons** (https://commons.wikimedia.org/w/api.php) --
  real photos/diagrams (e.g. data-center halls, power lines). Downloaded
  as raster thumbnails, rendered by Manim natively via ``ImageMobject``,
  or animated with the Ken Burns renderer (``renderers/kenburns.py``).
* **Wikimedia Commons video** (same API, ``filetype:video`` search) --
  real stock footage (mp4/webm, e.g. factory lines, ocean waves).
  Downloaded as ``kind="video"`` records, played through the timeline
  ``kind=clip`` passthrough (like Three.js section clips), never held as
  a frozen still.
* **Pexels** (https://api.pexels.com, free API key) -- HD stock
  photos + short videos (``pexels-photo:<id>`` / ``pexels-video:<id>``).
  Photos render via ``WorldPhoto``/``KenBurnsPhoto``; videos play via
  ``stock: <key>`` passthrough or compose in-scene via
  ``StockVideoMotion`` (poster frame + motion intent). Needs
  ``P2R_PEXELS_KEY`` (or ``PEXELS_API_KEY``).
* **Pixabay** (https://pixabay.com/api, free API key) -- same shapes as
  Pexels (``pixabay-photo:<id>`` / ``pixabay-video:<id>``). Needs
  ``P2R_PIXABAY_KEY`` (or ``PIXABAY_API_KEY``).

Design rules (matching the rest of the pipeline):

* Network happens ONLY here, in an explicit fetch step -- never inside a
  render. ``build_object("Icon"/"WorldPhoto"/"StockVideo")`` reads local
  cache files, so renders are offline-safe and deterministic.
* Everything lands under ``<project>/build/assets/free/`` with a
  ``manifest.json`` (file, kind, source URL, license/attribution). The
  manifest is what generated scenes reference, by key.
* Stdlib only (``urllib``) -- no new dependency.
* Failures raise ``RuntimeError`` with provider context; nothing returns
  half-written files (download to ``.part`` + atomic rename).
* Safety caps: SVG <= 1 MB with a ``<svg`` sniff, raster <= 8 MB with
  magic-byte sniff (JPEG/PNG/WebP), video <= 50 MB with container sniff
  (MP4/WebM). Anything else is rejected, not rendered.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT = "Prompt2Render/0.1 (educational video pipeline; contact: local build)"
ICONIFY_BASE = "https://api.iconify.design"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
PEXELS_API = "https://api.pexels.com/v1"
PIXABAY_API = "https://pixabay.com/api"

DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_SVG_BYTES = 1_000_000
MAX_RASTER_BYTES = 8_000_000
MAX_VIDEO_BYTES = 50_000_000

MANIFEST_NAME = "manifest.json"
REQUIRED_NAME = "required.json"

#: Script ANIM-brief cues that mark a real-world shot as required for a
#: section: ``PHOTO: <subject>`` (still) and ``FOOTAGE: <subject>`` (motion).
#: These are deliberately distinct from the lowercase ``stock: <key>``
#: passthrough token the generator already understands, so a cue is a
#: plan-time intent (a subject) and ``stock:`` stays a resolved key.
CUE_RE = re.compile(
    r"(?:^|[\s;.,\-])(PHOTO|FOOTAGE)\s*:\s*([^\n;]+?)(?=[.;]\s|$)",
    re.IGNORECASE,
)
CUE_PHOTO = "photo"
CUE_VIDEO = "video"


def utcnow() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def _get(url: str, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.read()
    except Exception as exc:
        raise RuntimeError(f"GET {url} failed: {exc}") from exc


def _get_json(url: str, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> Any:
    try:
        return json.loads(_get(url, timeout).decode("utf-8"))
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"GET {url}: invalid JSON: {exc}") from exc


def safe_key(text: str) -> str:
    """Filesystem-safe cache key fragment (deterministic, readable)."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(text or "").strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("._")
    digest = hashlib.sha1(str(text or "").encode("utf-8")).hexdigest()[:8]
    return f"{cleaned or 'asset'}_{digest}"


def assets_dir(project_dir: Path | str) -> Path:
    """Per-project free-asset cache root (created on demand)."""
    root = Path(project_dir) / "build" / "assets" / "free"
    root.mkdir(parents=True, exist_ok=True)
    return root


def manifest_path(project_dir: Path | str) -> Path:
    return assets_dir(project_dir) / MANIFEST_NAME


def load_manifest(project_dir: Path | str) -> dict[str, Any]:
    path = manifest_path(project_dir)
    if not path.exists():
        return {"version": 1, "assets": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"version": 1, "assets": {}}
    if not isinstance(data, dict) or not isinstance(data.get("assets"), dict):
        return {"version": 1, "assets": {}}
    return data


def _save_manifest(project_dir: Path | str, manifest: dict[str, Any]) -> Path:
    path = manifest_path(project_dir)
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Required real-world shots (plan-time cues -> fetched keys -> enforcement)
# ---------------------------------------------------------------------------

def parse_cues(text: str) -> list[tuple[str, str]]:
    """Extract ``PHOTO:``/``FOOTAGE:`` cues from one ANIM brief.

    Returns ``[("photo"|"video", subject), ...]`` in order, de-duplicated.
    Never raises; unknown-shaped text simply yields no cues.
    """
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for match in CUE_RE.finditer(str(text or "")):
        kind = (CUE_VIDEO if match.group(1).strip().upper() == "FOOTAGE"
                else CUE_PHOTO)
        subject = match.group(2).strip().strip("*_`\"'").strip()
        subject = subject.rstrip(" .,;:").strip()
        key = (kind, subject.lower())
        if subject and key not in seen:
            seen.add(key)
            out.append((kind, subject))
    return out


def section_cues(sections: list) -> dict[str, list[tuple[str, str]]]:
    """``{stem: [(kind, subject), ...]}`` for sections with real-shot cues."""
    out: dict[str, list[tuple[str, str]]] = {}
    for sec in sections or []:
        stem = str(getattr(sec, "stem", "") or "")
        if not stem:
            continue
        cues = parse_cues(getattr(sec, "anim", "") or "")
        if cues:
            out[stem] = cues
    return out


def required_path(project_dir: Path | str) -> Path:
    return assets_dir(project_dir) / REQUIRED_NAME


def load_required(project_dir: Path | str) -> dict[str, Any]:
    """Per-section required fetched assets.

    Shape: ``{"version": 1, "sections": {stem: [{"kind", "key", "query"}]}}``.
    Never raises: a missing/corrupt file is simply no requirements.
    """
    path = required_path(project_dir)
    if not path.exists():
        return {"version": 1, "sections": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"version": 1, "sections": {}}
    sections = data.get("sections") if isinstance(data, dict) else None
    if not isinstance(sections, dict):
        return {"version": 1, "sections": {}}
    cleaned: dict[str, list[dict[str, Any]]] = {}
    for stem, entries in sections.items():
        if not isinstance(entries, list):
            continue
        rows = [e for e in entries if isinstance(e, dict) and e.get("key")]
        if rows:
            cleaned[str(stem)] = rows
    return {"version": 1, "sections": cleaned}


def save_required(project_dir: Path | str,
                  sections: dict[str, list[dict[str, Any]]]) -> bool:
    """Persist per-section required assets. Best effort; never raises."""
    try:
        path = required_path(project_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "sections": {
                str(stem): list(entries)
                for stem, entries in (sections or {}).items()
                if entries
            },
        }
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return True
    except OSError:
        return False


def required_for_stem(project_dir: Path | str,
                      stem: str) -> list[dict[str, Any]]:
    """Required fetched assets for one section ([] when none)."""
    return list(
        (load_required(project_dir).get("sections") or {}).get(str(stem), [])
    )


def _store_bytes(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)  # atomic on same filesystem; no half-written assets
    return path


# ---------------------------------------------------------------------------
# Iconify (vector icons)
# ---------------------------------------------------------------------------

def search_icons(query: str, limit: int = 10,
                 timeout: float = DEFAULT_TIMEOUT_SECONDS) -> list[str]:
    """Iconify IDs (``prefix:name``) matching a free-text query."""
    query = str(query or "").strip()
    if not query:
        raise ValueError("search_icons: query must not be empty")
    params = urllib.parse.urlencode(
        {"query": query, "limit": max(1, min(int(limit or 10), 50))})
    try:
        data = _get_json(f"{ICONIFY_BASE}/search?{params}", timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"Iconify search {query!r} failed: {exc}") from exc
    icons = data.get("icons") if isinstance(data, dict) else None
    if not isinstance(icons, list):
        raise RuntimeError(
            f"Iconify search {query!r}: unexpected response shape")
    return [str(name) for name in icons if isinstance(name, str)]


def fetch_icon(name: str, project_dir: Path | str, *,
               height: int = 256,
               timeout: float = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    """Download one Iconify icon into the project cache; return its record.

    ``name`` is ``prefix:name`` (see :func:`search_icons`). Cached by exact
    name+height -- a second call is a no-op returning the same record.
    """
    name = str(name or "").strip()
    if ":" not in name:
        raise ValueError(
            f"fetch_icon: expected 'prefix:name', got {name!r} "
            f"(search first: search_icons({name.split(':')[0]!r}))")
    height = max(16, min(int(height or 256), 1024))
    key = f"icon:{name}@{height}"
    manifest = load_manifest(project_dir)
    cached = manifest["assets"].get(key)
    if cached and Path(cached["file"]).exists():
        return cached

    url = f"{ICONIFY_BASE}/{urllib.parse.quote(name, safe=':')}.svg?height={height}"
    try:
        data = _get(url, timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"Iconify fetch {name!r} failed: {exc}") from exc
    if len(data) > MAX_SVG_BYTES:
        raise RuntimeError(
            f"Iconify fetch {name!r}: {len(data)} bytes exceeds the "
            f"{MAX_SVG_BYTES} SVG safety cap")
    head = data.lstrip()[:200].lower()
    if b"<svg" not in head:
        raise RuntimeError(
            f"Iconify fetch {name!r}: response is not SVG "
            f"(head: {data[:60]!r})")

    rel = f"iconify/{safe_key(name)}_{height}.svg"
    stored = _store_bytes(assets_dir(project_dir) / rel, data)
    record = {
        "key": key,
        "kind": "svg",
        "name": name,
        "file": str(stored),
        "source_url": url,
        "license": "open-source icon (Iconify collection; see source URL)",
        "bytes": len(data),
        "fetched_at": utcnow(),
    }
    manifest["assets"][key] = record
    _save_manifest(project_dir, manifest)
    return record


# ---------------------------------------------------------------------------
# Iconify fallback (never-fail icon for a subject gap)
# ---------------------------------------------------------------------------

_ICON_STOPWORDS = frozenset({
    "a", "an", "the", "of", "for", "and", "or", "with", "to", "in", "on",
    "is", "as", "at", "by", "from", "that", "this", "icon", "icons",
    "graphic", "graphics", "image", "images", "illustration", "picture",
    "photo", "photos", "shot", "view", "style", "detailed", "realistic",
    "abstraction", "abstract", "symbol", "generic", "close", "up",
})

# subject keyword -> curated Iconify id (verified to exist); first hit wins
_ICON_KEYWORDS: list[tuple[str, str]] = [
    ("code", "mdi:code-braces-box"), ("coding", "mdi:code-braces-box"),
    ("programming", "mdi:source-code"), ("software", "mdi:application"),
    ("chip", "mdi:chip"), ("processor", "mdi:cpu-64-bit"),
    ("cpu", "mdi:cpu-64-bit"), ("computer", "mdi:computer"),
    ("circuit", "mdi:chip"), ("quantum", "mdi:atom"),
    ("atom", "mdi:atom-variant"), ("physics", "mdi:atom"),
    ("temperature", "mdi:thermometer"), ("thermo", "mdi:thermometer"),
    ("heat", "mdi:fire"), ("cold", "mdi:snowflake"),
    ("cooling", "mdi:snowflake"), ("refrigerator", "mdi:fridge-industrial"),
    ("laboratory", "mdi:test-tube"), ("lab", "mdi:test-tube"),
    ("experiment", "mdi:flask"), ("science", "mdi:periodic-table"),
    ("space", "mdi:rocket-launch"), ("galaxy", "mdi:galaxy"),
    ("server", "mdi:server"), ("database", "mdi:database"),
    ("network", "mdi:network"), ("graph", "mdi:chart-line"),
    ("chart", "mdi:chart-bar"), ("math", "mdi:function-variant"),
    ("equation", "mdi:plus-minus-variant"), ("book", "mdi:book-open"),
]

_PLACEHOLDER_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
    '<rect x="2" y="2" width="20" height="20" rx="4" fill="#9aa4b2"/>'
    '<circle cx="12" cy="12" r="5" fill="#ffffff"/></svg>'
)


def _icon_query_ladder(phrase: str) -> list[str]:
    """Search queries from most specific to most generic (max 4 tries)."""
    words = [w for w in re.findall(r"[a-zA-Z][a-zA-Z0-9-]*",
                                   str(phrase or "").lower())
             if w not in _ICON_STOPWORDS]
    if not words:
        return []
    ladder: list[str] = []
    if len(words) <= 3:
        ladder.append(" ".join(words))
    else:
        ladder.append(" ".join(words[:3]))
        ladder.append(" ".join(words[-2:]))
        ladder.append(" ".join(words[:2]))
    ladder.append(max(words, key=len))
    seen: set[str] = set()
    return [q for q in ladder if not (q in seen or seen.add(q))][:4]


def fallback_icon(phrase: str, project_dir: Path | str, *,
                  height: int = 256) -> dict[str, Any]:
    """Best-effort icon for a subject phrase; ALWAYS returns a record.

    Ladder: search the phrase, then progressively simplified queries,
    then a curated keyword-mapped icon, then a generated local placeholder
    SVG. A gap never hard-fails a build because of asset fetches.
    """
    last_error = ""
    queries = [str(phrase or "").strip(), *_icon_query_ladder(phrase)]
    for query in (q for q in queries if q):
        try:
            hits = search_icons(query, limit=3)
        except RuntimeError as exc:
            last_error = str(exc)
            continue
        for name in hits:
            try:
                return fetch_icon(name, project_dir, height=height)
            except Exception as exc:  # noqa: BLE001 -- try next hit
                last_error = str(exc)
    words = {w for w in re.findall(r"[a-zA-Z][a-zA-Z0-9-]*",
                                   str(phrase or "").lower())}
    for keyword, name in _ICON_KEYWORDS:
        if keyword in words:
            try:
                return fetch_icon(name, project_dir, height=height)
            except Exception as exc:  # noqa: BLE001 -- placeholder below
                last_error = str(exc)
    digest = hashlib.sha1(str(phrase or "").encode("utf-8")).hexdigest()[:8]
    pname = f"local:placeholder-{digest}"
    key = f"icon:{pname}@{height}"
    manifest = load_manifest(project_dir)
    cached = manifest["assets"].get(key)
    if cached and Path(cached["file"]).exists():
        return cached
    rel = f"local/{safe_key(pname)}_{height}.svg"
    stored = _store_bytes(assets_dir(project_dir) / rel,
                          _PLACEHOLDER_SVG.encode("utf-8"))
    record = {
        "key": key,
        "kind": "svg",
        "name": pname,
        "file": str(stored),
        "source_url": "",
        "license": "generated local placeholder (no Iconify hit for "
                   f"{phrase!r}; last error: {last_error[:120]})",
        "bytes": stored.stat().st_size,
        "fetched_at": utcnow(),
    }
    manifest["assets"][key] = record
    _save_manifest(project_dir, manifest)
    return record


# ---------------------------------------------------------------------------
# Wikimedia Commons (real photos/diagrams)
# ---------------------------------------------------------------------------

def search_photos(query: str, limit: int = 10,
                  timeout: float = DEFAULT_TIMEOUT_SECONDS) -> list[str]:
    """Commons ``File:...`` titles matching a free-text query.

    Restricted to real raster images (``filetype:bitmap``): without it a
    keyword search also returns PDFs/DjVu scans whose first page would
    otherwise be thumbnailed and stored as a "photo" (observed live:
    book scans and EU regulations fetched as explainer imagery).
    """
    query = str(query or "").strip()
    if not query:
        raise ValueError("search_photos: query must not be empty")
    params = urllib.parse.urlencode({
        "action": "query", "format": "json", "list": "search",
        "srsearch": f"{query} filetype:bitmap", "srnamespace": 6,
        "srlimit": max(1, min(int(limit or 10), 50)),
    })
    try:
        data = _get_json(f"{COMMONS_API}?{params}", timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"Commons search {query!r} failed: {exc}") from exc
    try:
        items = data["query"]["search"]
    except (KeyError, TypeError):
        raise RuntimeError(
            f"Commons search {query!r}: unexpected response shape")
    return [str(item["title"]) for item in items
            if isinstance(item, dict) and item.get("title")
            and not str(item["title"]).lower().endswith(
                (".pdf", ".djvu", ".djv"))]


_RASTER_MAGIC = (
    (b"\xff\xd8\xff", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"RIFF", ".webp"),  # + "WEBP" at offset 8; checked below
)


def _sniff_raster(data: bytes) -> str | None:
    for magic, ext in _RASTER_MAGIC:
        if data.startswith(magic):
            if ext == ".webp" and data[8:12] != b"WEBP":
                continue
            return ext
    return None


def fetch_photo(title: str, project_dir: Path | str, *,
                width: int = 1280,
                timeout: float = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    """Download one Commons file (thumbnail) into the cache; return record.

    ``title`` is a ``File:...`` title (see :func:`search_photos`).
    Attribution (author/license) is read from the file's metadata when the
    API provides it and stored in the manifest + ``ATTRIBUTION.md``.
    """
    title = str(title or "").strip()
    if not title:
        raise ValueError("fetch_photo: title must not be empty")
    width = max(64, min(int(width or 1280), 2560))
    key = f"photo:{title}@{width}"
    manifest = load_manifest(project_dir)
    cached = manifest["assets"].get(key)
    if cached and Path(cached["file"]).exists():
        return cached

    params = urllib.parse.urlencode({
        "action": "query", "format": "json", "titles": title,
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": width,
    })
    try:
        data = _get_json(f"{COMMONS_API}?{params}", timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"Commons info {title!r} failed: {exc}") from exc
    try:
        pages = data["query"]["pages"]
        info = next(iter(pages.values()))["imageinfo"][0]
        thumb_url = info["thumburl"]
    except (KeyError, TypeError, StopIteration):
        raise RuntimeError(
            f"Commons info {title!r}: no downloadable thumbnail found "
            f"(missing/deleted file?)")

    try:
        blob = _get(thumb_url, timeout)
    except RuntimeError as exc:
        raise RuntimeError(
            f"Commons download {title!r} failed: {exc}") from exc
    if len(blob) > MAX_RASTER_BYTES:
        raise RuntimeError(
            f"Commons download {title!r}: {len(blob)} bytes exceeds the "
            f"{MAX_RASTER_BYTES} raster safety cap")
    ext = _sniff_raster(blob)
    if ext is None:
        raise RuntimeError(
            f"Commons download {title!r}: not a JPEG/PNG/WebP raster "
            f"(head: {blob[:16]!r})")

    rel = f"commons/{safe_key(title)}_{width}{ext}"
    stored = _store_bytes(assets_dir(project_dir) / rel, blob)

    meta = info.get("extmetadata") or {}
    def _text(field: str) -> str:
        value = (meta.get(field) or {}).get("value", "")
        return re.sub(r"<[^>]+>", "", str(value)).strip()

    record = {
        "key": key,
        "kind": "raster",
        "title": title,
        "file": str(stored),
        "source_url": info.get("descriptionurl") or thumb_url,
        "artist": _text("Artist"),
        "license": _text("LicenseShortName") or _text("UsageTerms"),
        "bytes": len(blob),
        "fetched_at": utcnow(),
    }
    manifest["assets"][key] = record
    _save_manifest(project_dir, manifest)
    _write_attribution(project_dir, manifest)
    return record


# ---------------------------------------------------------------------------
# Wikimedia Commons video (real stock footage, keyless)
# ---------------------------------------------------------------------------

def search_videos(query: str, limit: int = 10,
                  timeout: float = DEFAULT_TIMEOUT_SECONDS) -> list[str]:
    """Commons ``File:...`` video titles matching a free-text query."""
    query = str(query or "").strip()
    if not query:
        raise ValueError("search_videos: query must not be empty")
    params = urllib.parse.urlencode({
        "action": "query", "format": "json", "list": "search",
        "srsearch": f"{query} filetype:video", "srnamespace": 6,
        "srlimit": max(1, min(int(limit or 10), 50)),
    })
    try:
        data = _get_json(f"{COMMONS_API}?{params}", timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"Commons video search {query!r} failed: {exc}") from exc
    try:
        items = data["query"]["search"]
    except (KeyError, TypeError):
        raise RuntimeError(
            f"Commons video search {query!r}: unexpected response shape")
    return [str(item["title"]) for item in items
            if isinstance(item, dict) and item.get("title")]


def _sniff_video(data: bytes) -> str | None:
    """Container sniff for fetchable stock footage (mp4 / webm)."""
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return ".mp4"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return ".webm"
    return None


def fetch_video(title: str, project_dir: Path | str, *,
                timeout: float = 120.0) -> dict[str, Any]:
    """Download one Commons video file into the cache; return its record.

    ``title`` is a ``File:...`` title (see :func:`search_videos`). Unlike
    photos, videos download the original file (``url``, not a thumbnail --
    Commons serves no video thumbnails as files), capped at
    ``MAX_VIDEO_BYTES``. Attribution is stored exactly like photos.
    """
    title = str(title or "").strip()
    if not title:
        raise ValueError("fetch_video: title must not be empty")
    key = f"video:{title}"
    manifest = load_manifest(project_dir)
    cached = manifest["assets"].get(key)
    if cached and Path(cached["file"]).exists():
        return cached

    params = urllib.parse.urlencode({
        "action": "query", "format": "json", "titles": title,
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
    })
    try:
        data = _get_json(f"{COMMONS_API}?{params}", timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"Commons video info {title!r} failed: {exc}") from exc
    try:
        pages = data["query"]["pages"]
        info = next(iter(pages.values()))["imageinfo"][0]
        file_url = info["url"]
    except (KeyError, TypeError, StopIteration):
        raise RuntimeError(
            f"Commons video info {title!r}: no downloadable file found "
            f"(missing/deleted file?)")
    mime = str(info.get("mime") or "")
    if mime and not (mime.startswith("video/")):
        raise RuntimeError(
            f"Commons video info {title!r}: not a video file (mime={mime!r})")

    try:
        blob = _get(file_url, timeout)
    except RuntimeError as exc:
        raise RuntimeError(
            f"Commons video download {title!r} failed: {exc}") from exc
    if len(blob) > MAX_VIDEO_BYTES:
        raise RuntimeError(
            f"Commons video download {title!r}: {len(blob)} bytes exceeds the "
            f"{MAX_VIDEO_BYTES} video safety cap")
    ext = _sniff_video(blob)
    if ext is None:
        raise RuntimeError(
            f"Commons video download {title!r}: not an MP4/WebM container "
            f"(head: {blob[:16]!r})")

    rel = f"commons-video/{safe_key(title)}{ext}"
    stored = _store_bytes(assets_dir(project_dir) / rel, blob)

    meta = info.get("extmetadata") or {}
    def _text(field: str) -> str:
        value = (meta.get(field) or {}).get("value", "")
        return re.sub(r"<[^>]+>", "", str(value)).strip()

    record = {
        "key": key,
        "kind": "video",
        "title": title,
        "file": str(stored),
        "source_url": info.get("descriptionurl") or file_url,
        "artist": _text("Artist"),
        "license": _text("LicenseShortName") or _text("UsageTerms"),
        "bytes": len(blob),
        "mime": mime or f"video/{ext.lstrip('.')}",
        "fetched_at": utcnow(),
    }
    manifest["assets"][key] = record
    _save_manifest(project_dir, manifest)
    _write_attribution(project_dir, manifest)
    # Keyless poster for in-scene motion (StockVideoMotion renders the
    # poster as a Manim photo). Best-effort: None when ffmpeg is missing.
    poster = ensure_poster(project_dir, key)
    if poster:
        record["poster_file"] = poster
    return record


def pexels_key() -> str:
    """Pexels API key from env (``P2R_PEXELS_KEY`` or ``PEXELS_API_KEY``)."""
    return (os.environ.get("P2R_PEXELS_KEY", "").strip()
            or os.environ.get("PEXELS_API_KEY", "").strip())


def pixabay_key() -> str:
    """Pixabay API key from env (``P2R_PIXABAY_KEY`` or ``PIXABAY_API_KEY``)."""
    return (os.environ.get("P2R_PIXABAY_KEY", "").strip()
            or os.environ.get("PIXABAY_API_KEY", "").strip())


def _get_with_headers(url: str, headers: dict[str, str] | None = None,
                      timeout: float = DEFAULT_TIMEOUT_SECONDS) -> bytes:
    merged = {"User-Agent": USER_AGENT}
    merged.update(headers or {})
    req = urllib.request.Request(url, headers=merged)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.read()
    except Exception as exc:
        raise RuntimeError(f"GET {url} failed: {exc}") from exc


def _get_json_with_headers(url: str, headers: dict[str, str] | None = None,
                           timeout: float = DEFAULT_TIMEOUT_SECONDS) -> Any:
    try:
        return json.loads(
            _get_with_headers(url, headers, timeout).decode("utf-8"))
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"GET {url}: invalid JSON: {exc}") from exc


# ---------------------------------------------------------------------------
# Pexels (free API key): HD photos + short videos
# ---------------------------------------------------------------------------

def search_pexels_photos(query: str, limit: int = 3,
                         timeout: float = DEFAULT_TIMEOUT_SECONDS
                         ) -> list[str]:
    """Pexels photo IDs (``pexels-photo:<id>``) for a free-text query."""
    key = pexels_key()
    if not key:
        raise RuntimeError("Pexels search: set P2R_PEXELS_KEY first")
    query = str(query or "").strip()
    if not query:
        raise ValueError("search_pexels_photos: query must not be empty")
    params = urllib.parse.urlencode({
        "query": query,
        "per_page": max(1, min(int(limit or 3), 20)),
    })
    try:
        data = _get_json_with_headers(
            f"{PEXELS_API}/search?{params}", {"Authorization": key}, timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"Pexels photo search {query!r} failed: {exc}") from exc
    try:
        items = data["photos"]
    except (KeyError, TypeError):
        raise RuntimeError(
            f"Pexels photo search {query!r}: unexpected response shape")
    return [f"pexels-photo:{item['id']}" for item in items
            if isinstance(item, dict) and item.get("id")]


def fetch_pexels_photo(photo_id: str, project_dir: Path | str, *,
                       width: int = 1280,
                       timeout: float = DEFAULT_TIMEOUT_SECONDS
                       ) -> dict[str, Any]:
    """Download one Pexels photo into the cache; return its record."""
    key = pexels_key()
    if not key:
        raise RuntimeError("Pexels fetch: set P2R_PEXELS_KEY first")
    pid = str(photo_id or "").strip().removeprefix("pexels-photo:").strip()
    if not pid:
        raise ValueError("fetch_pexels_photo: photo id must not be empty")
    width = max(64, min(int(width or 1280), 2560))
    cache_key = f"pexels-photo:{pid}@{width}"
    manifest = load_manifest(project_dir)
    cached = manifest["assets"].get(cache_key)
    if cached and Path(cached["file"]).exists():
        return cached
    try:
        data = _get_json_with_headers(
            f"{PEXELS_API}/photos/{urllib.parse.quote(pid)}",
            {"Authorization": key}, timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"Pexels photo info {pid!r} failed: {exc}") from exc
    try:
        src = data["src"] or {}
        img_url = (src.get("large2x") or src.get("large")
                   or src.get("original"))
    except (KeyError, TypeError, AttributeError):
        raise RuntimeError(
            f"Pexels photo info {pid!r}: no downloadable file found")
    if not img_url:
        raise RuntimeError(
            f"Pexels photo info {pid!r}: no downloadable file found")
    # Ask for a bounded width variant when the URL supports Pexels params.
    if "pexels.com" in str(img_url) and "?" not in str(img_url):
        img_url = f"{img_url}?auto=compress&w={width}"
    try:
        blob = _get_with_headers(img_url, {"Authorization": key}, timeout)
    except RuntimeError as exc:
        raise RuntimeError(
            f"Pexels photo download {pid!r} failed: {exc}") from exc
    if len(blob) > MAX_RASTER_BYTES:
        raise RuntimeError(
            f"Pexels photo download {pid!r}: {len(blob)} bytes exceeds the "
            f"{MAX_RASTER_BYTES} raster safety cap")
    ext = _sniff_raster(blob) or ".jpg"
    rel = f"pexels/{safe_key('pexels-photo-' + pid)}_{width}{ext}"
    stored = _store_bytes(assets_dir(project_dir) / rel, blob)
    record = {
        "key": cache_key,
        "kind": "raster",
        "title": f"pexels-photo:{pid}",
        "file": str(stored),
        "source_url": str(data.get("url") or img_url),
        "artist": str((data.get("photographer") or "")),
        "license": "Pexels License (free to use)",
        "provider": "pexels",
        "bytes": len(blob),
        "fetched_at": utcnow(),
    }
    manifest["assets"][cache_key] = record
    _save_manifest(project_dir, manifest)
    _write_attribution(project_dir, manifest)
    return record


def search_pexels_videos(query: str, limit: int = 3,
                         timeout: float = DEFAULT_TIMEOUT_SECONDS
                         ) -> list[str]:
    """Pexels video IDs (``pexels-video:<id>``) for a free-text query."""
    key = pexels_key()
    if not key:
        raise RuntimeError("Pexels search: set P2R_PEXELS_KEY first")
    query = str(query or "").strip()
    if not query:
        raise ValueError("search_pexels_videos: query must not be empty")
    params = urllib.parse.urlencode({
        "query": query,
        "per_page": max(1, min(int(limit or 3), 20)),
    })
    try:
        data = _get_json_with_headers(
            f"{PEXELS_API}/videos/search?{params}",
            {"Authorization": key}, timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"Pexels video search {query!r} failed: {exc}") from exc
    try:
        items = data["videos"]
    except (KeyError, TypeError):
        raise RuntimeError(
            f"Pexels video search {query!r}: unexpected response shape")
    return [f"pexels-video:{item['id']}" for item in items
            if isinstance(item, dict) and item.get("id")]


def _pick_pexels_file(video: dict[str, Any]) -> tuple[str, str | None]:
    """Smallest HD mp4 file URL + preview poster URL from a Pexels video."""
    files = video.get("video_files") or []
    mp4s = [f for f in files
            if isinstance(f, dict) and f.get("link")
            and "mp4" in str(f.get("file_type") or "").lower()]
    if not mp4s:
        mp4s = [f for f in files if isinstance(f, dict) and f.get("link")]
    if not mp4s:
        raise RuntimeError("no downloadable video file found")
    mp4s.sort(key=lambda f: (int(f.get("width") or 0)
                             >= 1920, int(f.get("width") or 0)))
    # Prefer ~1280w HD (short download); fall back to the smallest offered.
    hd = [f for f in mp4s if (int(f.get("width") or 0) or 0) <= 1280]
    chosen = (hd or mp4s)[-1]
    previews = video.get("video_pictures") or []
    poster = next((str(p.get("picture") or "") for p in previews
                   if isinstance(p, dict) and p.get("picture")), None)
    return str(chosen["link"]), poster


def fetch_pexels_video(video_id: str, project_dir: Path | str, *,
                       timeout: float = 120.0) -> dict[str, Any]:
    """Download one Pexels short video + poster into the cache."""
    key = pexels_key()
    if not key:
        raise RuntimeError("Pexels fetch: set P2R_PEXELS_KEY first")
    vid = str(video_id or "").strip().removeprefix("pexels-video:").strip()
    if not vid:
        raise ValueError("fetch_pexels_video: video id must not be empty")
    cache_key = f"pexels-video:{vid}"
    manifest = load_manifest(project_dir)
    cached = manifest["assets"].get(cache_key)
    if cached and Path(cached["file"]).exists():
        return cached
    try:
        data = _get_json_with_headers(
            f"{PEXELS_API}/videos/videos/{urllib.parse.quote(vid)}",
            {"Authorization": key}, timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"Pexels video info {vid!r} failed: {exc}") from exc
    file_url, poster_url = _pick_pexels_file(data)
    try:
        blob = _get_with_headers(file_url, {"Authorization": key}, timeout)
    except RuntimeError as exc:
        raise RuntimeError(
            f"Pexels video download {vid!r} failed: {exc}") from exc
    if len(blob) > MAX_VIDEO_BYTES:
        raise RuntimeError(
            f"Pexels video download {vid!r}: {len(blob)} bytes exceeds the "
            f"{MAX_VIDEO_BYTES} video safety cap")
    ext = _sniff_video(blob)
    if ext is None:
        raise RuntimeError(
            f"Pexels video download {vid!r}: not an MP4/WebM container "
            f"(head: {blob[:16]!r})")
    rel = f"pexels-video/{safe_key('pexels-video-' + vid)}{ext}"
    stored = _store_bytes(assets_dir(project_dir) / rel, blob)
    record: dict[str, Any] = {
        "key": cache_key,
        "kind": "video",
        "title": f"pexels-video:{vid}",
        "file": str(stored),
        "source_url": str(data.get("url") or file_url),
        "artist": str((data.get("user") or {}).get("name") or ""),
        "license": "Pexels License (free to use)",
        "provider": "pexels",
        "bytes": len(blob),
        "mime": "video/mp4",
        "duration": data.get("duration"),
        "fetched_at": utcnow(),
    }
    if poster_url:
        try:
            poster_blob = _get(poster_url, min(timeout, 30.0))
            if poster_blob and len(poster_blob) <= MAX_RASTER_BYTES:
                pext = _sniff_raster(poster_blob) or ".jpg"
                prel = (f"pexels-video/"
                        f"{safe_key('pexels-video-' + vid)}_poster{pext}")
                poster_path = _store_bytes(
                    assets_dir(project_dir) / prel, poster_blob)
                record["poster_file"] = str(poster_path)
        except Exception:
            pass
    manifest["assets"][cache_key] = record
    _save_manifest(project_dir, manifest)
    _write_attribution(project_dir, manifest)
    return record


# ---------------------------------------------------------------------------
# Pixabay (free API key): photos + short videos
# ---------------------------------------------------------------------------

def search_pixabay_photos(query: str, limit: int = 3,
                          timeout: float = DEFAULT_TIMEOUT_SECONDS
                          ) -> list[str]:
    """Pixabay photo IDs (``pixabay-photo:<id>``) for a free-text query."""
    key = pixabay_key()
    if not key:
        raise RuntimeError("Pixabay search: set P2R_PIXABAY_KEY first")
    query = str(query or "").strip()
    if not query:
        raise ValueError("search_pixabay_photos: query must not be empty")
    params = urllib.parse.urlencode({
        "key": key, "q": query, "image_type": "photo",
        "per_page": max(3, min(int(limit or 3), 20)),
    })
    try:
        data = _get_json(f"{PIXABAY_API}/?{params}", timeout)
    except RuntimeError as exc:
        raise RuntimeError(
            f"Pixabay photo search {query!r} failed: {exc}") from exc
    items = data.get("hits") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise RuntimeError(
            f"Pixabay photo search {query!r}: unexpected response shape")
    return [f"pixabay-photo:{item['id']}" for item in items
            if isinstance(item, dict) and item.get("id")]


def fetch_pixabay_photo(photo_id: str, project_dir: Path | str, *,
                        width: int = 1280,
                        timeout: float = DEFAULT_TIMEOUT_SECONDS
                        ) -> dict[str, Any]:
    """Download one Pixabay photo into the cache; return its record."""
    key = pixabay_key()
    if not key:
        raise RuntimeError("Pixabay fetch: set P2R_PIXABAY_KEY first")
    pid = str(photo_id or "").strip().removeprefix("pixabay-photo:").strip()
    if not pid:
        raise ValueError("fetch_pixabay_photo: photo id must not be empty")
    width = max(64, min(int(width or 1280), 2560))
    cache_key = f"pixabay-photo:{pid}@{width}"
    manifest = load_manifest(project_dir)
    cached = manifest["assets"].get(cache_key)
    if cached and Path(cached["file"]).exists():
        return cached
    params = urllib.parse.urlencode({"key": key, "id": pid})
    try:
        data = _get_json(f"{PIXABAY_API}/?{params}", timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"Pixabay photo info {pid!r} failed: {exc}") from exc
    try:
        hits = data["hits"]
        hit = next(h for h in hits if str(h.get("id")) == pid)
        img_url = (hit.get("largeImageURL") or hit.get("webformatURL")
                   or hit.get("previewURL"))
    except (KeyError, TypeError, StopIteration, AttributeError):
        raise RuntimeError(
            f"Pixabay photo info {pid!r}: no downloadable file found")
    if not img_url:
        raise RuntimeError(
            f"Pixabay photo info {pid!r}: no downloadable file found")
    try:
        blob = _get(str(img_url), timeout)
    except RuntimeError as exc:
        raise RuntimeError(
            f"Pixabay photo download {pid!r} failed: {exc}") from exc
    if len(blob) > MAX_RASTER_BYTES:
        raise RuntimeError(
            f"Pixabay photo download {pid!r}: {len(blob)} bytes exceeds the "
            f"{MAX_RASTER_BYTES} raster safety cap")
    ext = _sniff_raster(blob) or ".jpg"
    rel = f"pixabay/{safe_key('pixabay-photo-' + pid)}_{width}{ext}"
    stored = _store_bytes(assets_dir(project_dir) / rel, blob)
    record = {
        "key": cache_key,
        "kind": "raster",
        "title": f"pixabay-photo:{pid}",
        "file": str(stored),
        "source_url": str(hit.get("pageURL") or img_url),
        "artist": str(hit.get("user") or ""),
        "license": "Pixabay Content License (free to use)",
        "provider": "pixabay",
        "bytes": len(blob),
        "fetched_at": utcnow(),
    }
    manifest["assets"][cache_key] = record
    _save_manifest(project_dir, manifest)
    _write_attribution(project_dir, manifest)
    return record


def search_pixabay_videos(query: str, limit: int = 3,
                          timeout: float = DEFAULT_TIMEOUT_SECONDS
                          ) -> list[str]:
    """Pixabay video IDs (``pixabay-video:<id>``) for a free-text query."""
    key = pixabay_key()
    if not key:
        raise RuntimeError("Pixabay search: set P2R_PIXABAY_KEY first")
    query = str(query or "").strip()
    if not query:
        raise ValueError("search_pixabay_videos: query must not be empty")
    params = urllib.parse.urlencode({
        "key": key, "q": query,
        "per_page": max(3, min(int(limit or 3), 20)),
    })
    try:
        data = _get_json(f"{PIXABAY_API}/videos/?{params}", timeout)
    except RuntimeError as exc:
        raise RuntimeError(
            f"Pixabay video search {query!r} failed: {exc}") from exc
    items = data.get("hits") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise RuntimeError(
            f"Pixabay video search {query!r}: unexpected response shape")
    return [f"pixabay-video:{item['id']}" for item in items
            if isinstance(item, dict) and item.get("id")]


def fetch_pixabay_video(video_id: str, project_dir: Path | str, *,
                        timeout: float = 120.0) -> dict[str, Any]:
    """Download one Pixabay short video + poster into the cache."""
    key = pixabay_key()
    if not key:
        raise RuntimeError("Pixabay fetch: set P2R_PIXABAY_KEY first")
    vid = str(video_id or "").strip().removeprefix("pixabay-video:").strip()
    if not vid:
        raise ValueError("fetch_pixabay_video: video id must not be empty")
    cache_key = f"pixabay-video:{vid}"
    manifest = load_manifest(project_dir)
    cached = manifest["assets"].get(cache_key)
    if cached and Path(cached["file"]).exists():
        return cached
    params = urllib.parse.urlencode({"key": key, "id": vid})
    try:
        data = _get_json(f"{PIXABAY_API}/videos/?{params}", timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"Pixabay video info {vid!r} failed: {exc}") from exc
    try:
        hits = data["hits"]
        hit = next(h for h in hits if str(h.get("id")) == vid)
        files = (hit.get("videos") or {})
        # Pixabay sizes: large/medium/small/tiny each with a ``url``.
        ordered = [files.get(k) for k in ("medium", "small", "large", "tiny")]
        chosen = next((f for f in ordered
                       if isinstance(f, dict) and f.get("url")), None)
        if chosen is None:
            raise ValueError("no file")
        file_url = str(chosen["url"])
    except (KeyError, TypeError, StopIteration, ValueError, AttributeError):
        raise RuntimeError(
            f"Pixabay video info {vid!r}: no downloadable file found")
    try:
        blob = _get(file_url, timeout)
    except RuntimeError as exc:
        raise RuntimeError(
            f"Pixabay video download {vid!r} failed: {exc}") from exc
    if len(blob) > MAX_VIDEO_BYTES:
        raise RuntimeError(
            f"Pixabay video download {vid!r}: {len(blob)} bytes exceeds the "
            f"{MAX_VIDEO_BYTES} video safety cap")
    ext = _sniff_video(blob)
    if ext is None:
        raise RuntimeError(
            f"Pixabay video download {vid!r}: not an MP4/WebM container "
            f"(head: {blob[:16]!r})")
    rel = f"pixabay-video/{safe_key('pixabay-video-' + vid)}{ext}"
    stored = _store_bytes(assets_dir(project_dir) / rel, blob)
    record: dict[str, Any] = {
        "key": cache_key,
        "kind": "video",
        "title": f"pixabay-video:{vid}",
        "file": str(stored),
        "source_url": str(hit.get("pageURL") or file_url),
        "artist": str(hit.get("user") or ""),
        "license": "Pixabay Content License (free to use)",
        "provider": "pixabay",
        "bytes": len(blob),
        "mime": "video/mp4",
        "duration": hit.get("duration"),
        "fetched_at": utcnow(),
    }
    poster_url = str(hit.get("previewURL") or hit.get("userImageURL") or "")
    if poster_url:
        try:
            poster_blob = _get(poster_url, min(timeout, 30.0))
            if poster_blob and len(poster_blob) <= MAX_RASTER_BYTES:
                pext = _sniff_raster(poster_blob) or ".jpg"
                prel = (f"pixabay-video/"
                        f"{safe_key('pixabay-video-' + vid)}_poster{pext}")
                poster_path = _store_bytes(
                    assets_dir(project_dir) / prel, poster_blob)
                record["poster_file"] = str(poster_path)
        except Exception:
            pass
    manifest["assets"][cache_key] = record
    _save_manifest(project_dir, manifest)
    _write_attribution(project_dir, manifest)
    return record


def ensure_poster(project_dir: Path | str, key: str) -> str | None:
    """Extract a poster frame for a cached ``kind="video"`` record.

    Keyless path to in-scene video motion: Pexels/Pixabay ship preview
    images, but Commons videos (free, no key) do not -- so pull frame ~0.5s
    with the local ffmpeg (already a hard pipeline dependency) and store it
    as ``poster_file`` in the manifest. ``StockVideoMotion`` renders this
    poster as a Manim photo with motion intent.

    Best-effort and advisory: returns the poster path, or ``None`` when
    ffmpeg is missing or extraction fails. Never raises.
    """
    import shutil
    import subprocess

    try:
        manifest = load_manifest(project_dir)
        entry = manifest.get("assets", {}).get(key)
        if not isinstance(entry, dict) or entry.get("kind") != "video":
            return None
        existing = entry.get("poster_file", "")
        if existing and Path(existing).is_file():
            return str(existing)
        src = entry.get("file", "")
        if not src or not Path(src).is_file():
            return None
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            return None
        poster_path = Path(src).parent / (Path(src).stem + "_poster.jpg")
        if poster_path.is_file():
            entry["poster_file"] = str(poster_path)
            _save_manifest(project_dir, manifest)
            return str(poster_path)
        proc = subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-ss", "0.5", "-i", str(src),
             "-vframes", "1", "-q:v", "4", str(poster_path)],
            capture_output=True, timeout=60)
        if proc.returncode != 0 or not poster_path.is_file():
            return None
        blob = poster_path.read_bytes()
        if len(blob) > MAX_RASTER_BYTES or _sniff_raster(blob) is None:
            try:
                poster_path.unlink()
            except OSError:
                pass
            return None
        entry["poster_file"] = str(poster_path)
        _save_manifest(project_dir, manifest)
        return str(poster_path)
    except Exception:
        return None


def fetch_direct(url: str, project_dir: Path | str, *,
                 timeout: float = 120.0) -> dict[str, Any]:
    """Download a direct file URL (free image/video link) into the cache.

    Keyless: covers Coverr-style direct mp4 links or any free ``https://``
    image/video file. The bytes decide the kind (raster sniff vs MP4/WebM
    sniff); videos get a local ffmpeg poster via :func:`ensure_poster`.
    Cached by URL -- a second call is a no-op.
    """
    url = str(url or "").strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError(
            f"fetch_direct: expected an http(s) URL, got {url!r}")
    cache_key = f"direct:{safe_key(url)}"
    manifest = load_manifest(project_dir)
    cached = manifest["assets"].get(cache_key)
    if cached and Path(cached.get("file", "")).exists():
        return cached
    try:
        blob = _get(url, timeout)
    except RuntimeError as exc:
        raise RuntimeError(f"direct download {url!r} failed: {exc}") from exc
    if len(blob) > MAX_VIDEO_BYTES:
        raise RuntimeError(
            f"direct download {url!r}: {len(blob)} bytes exceeds the "
            f"{MAX_VIDEO_BYTES} safety cap")
    record: dict[str, Any] = {
        "key": cache_key,
        "source_url": url,
        "bytes": len(blob),
        "license": "see source URL for license terms",
        "provider": "direct",
        "fetched_at": utcnow(),
    }
    ext = _sniff_raster(blob)
    if ext is not None:
        if len(blob) > MAX_RASTER_BYTES:
            raise RuntimeError(
                f"direct download {url!r}: {len(blob)} bytes exceeds the "
                f"{MAX_RASTER_BYTES} raster safety cap")
        rel = f"direct/{safe_key(url)}{ext}"
        stored = _store_bytes(assets_dir(project_dir) / rel, blob)
        record.update({"kind": "raster", "title": url, "file": str(stored)})
    elif _sniff_video(blob) is not None:
        ext = _sniff_video(blob) or ".mp4"
        rel = f"direct-video/{safe_key(url)}{ext}"
        stored = _store_bytes(assets_dir(project_dir) / rel, blob)
        record.update({"kind": "video", "title": url, "file": str(stored),
                       "mime": "video/mp4"})
    else:
        raise RuntimeError(
            f"direct download {url!r}: not a JPEG/PNG/WebP image or "
            f"MP4/WebM video (head: {blob[:16]!r})")
    manifest["assets"][cache_key] = record
    _save_manifest(project_dir, manifest)
    _write_attribution(project_dir, manifest)
    if record["kind"] == "video":
        poster = ensure_poster(project_dir, cache_key)
        if poster:
            record["poster_file"] = poster
    return record


def _write_attribution(project_dir: Path | str,
                       manifest: dict[str, Any]) -> Path:
    lines = ["# Free-asset attribution",
             "",
             "Downloaded from free, keyless APIs into this project's cache. "
             "Manim renders these files; everything else is generated.",
             ""]
    for key in sorted(manifest.get("assets", {})):
        entry = manifest["assets"][key]
        parts = [entry.get("kind", "?"), entry.get("source_url", "?")]
        if entry.get("artist"):
            parts.append(f"by {entry['artist']}")
        if entry.get("license"):
            parts.append(entry["license"])
        lines.append(f"- `{key}` -- {' / '.join(p for p in parts if p)}")
    lines.append("")
    path = assets_dir(project_dir) / "ATTRIBUTION.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Orchestrator (what the CLI calls)
# ---------------------------------------------------------------------------

def fetch_assets(project_dir: Path | str, *,
                 icons: list[str] | None = None,
                 photos: list[str] | None = None,
                 videos: list[str] | None = None,
                 limit: int = 1,
                 height: int = 256,
                 width: int = 1280,
                 timeout: float = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    """Fetch icon/photo/video *queries* (or exact IDs) into the project cache.

    Each entry of ``icons``/``photos``/``videos`` is first tried verbatim
    (exact ``prefix:name`` / ``File:...``); otherwise it is treated as a
    search query and the top ``limit`` hit(s) are fetched. Returns a
    summary ``{"fetched": [...records...], "failed": [{query, error}]}``
    -- one bad query never aborts the rest.
    """
    fetched: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []

    for query in icons or []:
        query = str(query or "").strip()
        if not query:
            continue
        try:
            if ":" in query:
                fetched.append(fetch_icon(query, project_dir,
                                          height=height, timeout=timeout))
            else:
                hits = search_icons(query, limit=limit, timeout=timeout)
                if not hits:
                    raise RuntimeError("no Iconify hits")
                for name in hits:
                    fetched.append(fetch_icon(name, project_dir,
                                              height=height, timeout=timeout))
        except Exception as exc:  # noqa: BLE001 -- per-query isolation
            failed.append({"query": query, "error": str(exc)})

    for query in photos or []:
        query = str(query or "").strip()
        if not query:
            continue
        try:
            if query.startswith("File:"):
                fetched.append(fetch_photo(query, project_dir,
                                           width=width, timeout=timeout))
            elif (query.startswith("http://")
                    or query.startswith("https://")):
                # Keyless direct image link (free file URL): kind decides
                # handling downstream (WorldPhoto/KenBurnsPhoto for rasters).
                rec = fetch_direct(query, project_dir,
                                   timeout=max(timeout, 60.0))
                if rec.get("kind") != "raster":
                    raise RuntimeError(
                        f"direct link {query!r} is not an image "
                        f"(kind={rec.get('kind')!r})")
                fetched.append(rec)
            elif query.startswith("pexels-photo:"):
                fetched.append(fetch_pexels_photo(query, project_dir,
                                                  width=width,
                                                  timeout=timeout))
            elif query.startswith("pixabay-photo:"):
                fetched.append(fetch_pixabay_photo(query, project_dir,
                                                   width=width,
                                                   timeout=timeout))
            elif query.lower().startswith("pexels:"):
                subject = query.split(":", 1)[1].strip()
                hits = search_pexels_photos(subject, limit=limit,
                                            timeout=timeout)
                if not hits:
                    raise RuntimeError("no Pexels photo hits")
                for pid in hits:
                    fetched.append(fetch_pexels_photo(pid, project_dir,
                                                      width=width,
                                                      timeout=timeout))
            elif query.lower().startswith("pixabay:"):
                subject = query.split(":", 1)[1].strip()
                hits = search_pixabay_photos(subject, limit=limit,
                                             timeout=timeout)
                if not hits:
                    raise RuntimeError("no Pixabay photo hits")
                for pid in hits:
                    fetched.append(fetch_pixabay_photo(pid, project_dir,
                                                       width=width,
                                                       timeout=timeout))
            else:
                # Auto fallback: Pexels -> Pixabay -> Commons. Keyless
                # Commons always works; keyed providers are tried first
                # when configured since their HD stock is more realistic.
                errors: list[str] = []
                done = False
                if pexels_key():
                    try:
                        hits = search_pexels_photos(query, limit=limit,
                                                    timeout=timeout)
                        for pid in hits:
                            fetched.append(fetch_pexels_photo(
                                pid, project_dir, width=width,
                                timeout=timeout))
                        done = bool(hits)
                        if not hits:
                            errors.append("no Pexels photo hits")
                    except Exception as exc:  # noqa: BLE001 -- try next
                        errors.append(f"Pexels: {exc}")
                if not done and pixabay_key():
                    try:
                        hits = search_pixabay_photos(query, limit=limit,
                                                     timeout=timeout)
                        for pid in hits:
                            fetched.append(fetch_pixabay_photo(
                                pid, project_dir, width=width,
                                timeout=timeout))
                        done = bool(hits)
                        if not hits:
                            errors.append("no Pixabay photo hits")
                    except Exception as exc:  # noqa: BLE001 -- try next
                        errors.append(f"Pixabay: {exc}")
                if not done:
                    try:
                        hits = search_photos(query, limit=limit,
                                             timeout=timeout)
                    except Exception as exc:  # noqa: BLE001 -- report all
                        raise RuntimeError(
                            "; ".join(errors + [str(exc)]) or
                            "no photo hits") from exc
                    if not hits:
                        raise RuntimeError(
                            "; ".join(errors + ["no Commons hits"]))
                    for title in hits:
                        fetched.append(fetch_photo(title, project_dir,
                                                   width=width,
                                                   timeout=timeout))
        except Exception as exc:  # noqa: BLE001 -- per-query isolation
            failed.append({"query": query, "error": str(exc)})

    for query in videos or []:
        query = str(query or "").strip()
        if not query:
            continue
        try:
            if query.startswith("File:"):
                fetched.append(fetch_video(query, project_dir,
                                           timeout=max(timeout, 120.0)))
            elif (query.startswith("http://")
                    or query.startswith("https://")):
                # Keyless direct video link (e.g. Coverr-style free mp4):
                # cached as kind=video with a local poster, so both
                # `stock: <key>` passthrough and in-scene StockVideoMotion
                # work with zero API keys.
                rec = fetch_direct(query, project_dir,
                                   timeout=max(timeout, 120.0))
                if rec.get("kind") != "video":
                    raise RuntimeError(
                        f"direct link {query!r} is not a video "
                        f"(kind={rec.get('kind')!r})")
                fetched.append(rec)
            elif query.startswith("pexels-video:"):
                fetched.append(fetch_pexels_video(query, project_dir,
                                                  timeout=max(timeout, 120.0)))
            elif query.startswith("pixabay-video:"):
                fetched.append(fetch_pixabay_video(query, project_dir,
                                                   timeout=max(timeout, 120.0)))
            elif query.lower().startswith("pexels:"):
                subject = query.split(":", 1)[1].strip()
                hits = search_pexels_videos(subject, limit=limit,
                                            timeout=timeout)
                if not hits:
                    raise RuntimeError("no Pexels video hits")
                for vid in hits:
                    fetched.append(fetch_pexels_video(
                        vid, project_dir, timeout=max(timeout, 120.0)))
            elif query.lower().startswith("pixabay:"):
                subject = query.split(":", 1)[1].strip()
                hits = search_pixabay_videos(subject, limit=limit,
                                             timeout=timeout)
                if not hits:
                    raise RuntimeError("no Pixabay video hits")
                for vid in hits:
                    fetched.append(fetch_pixabay_video(
                        vid, project_dir, timeout=max(timeout, 120.0)))
            else:
                errors = []
                done = False
                if pexels_key():
                    try:
                        hits = search_pexels_videos(query, limit=limit,
                                                    timeout=timeout)
                        for vid in hits:
                            fetched.append(fetch_pexels_video(
                                vid, project_dir,
                                timeout=max(timeout, 120.0)))
                        done = bool(hits)
                        if not hits:
                            errors.append("no Pexels video hits")
                    except Exception as exc:  # noqa: BLE001 -- try next
                        errors.append(f"Pexels: {exc}")
                if not done and pixabay_key():
                    try:
                        hits = search_pixabay_videos(query, limit=limit,
                                                     timeout=timeout)
                        for vid in hits:
                            fetched.append(fetch_pixabay_video(
                                vid, project_dir,
                                timeout=max(timeout, 120.0)))
                        done = bool(hits)
                        if not hits:
                            errors.append("no Pixabay video hits")
                    except Exception as exc:  # noqa: BLE001 -- try next
                        errors.append(f"Pixabay: {exc}")
                if not done:
                    try:
                        hits = search_videos(query, limit=limit,
                                             timeout=timeout)
                    except Exception as exc:  # noqa: BLE001 -- report all
                        raise RuntimeError(
                            "; ".join(errors + [str(exc)]) or
                            "no video hits") from exc
                    if not hits:
                        raise RuntimeError(
                            "; ".join(errors + ["no Commons video hits"]))
                    for title in hits:
                        fetched.append(fetch_video(title, project_dir,
                                                   timeout=max(timeout, 120.0)))
        except Exception as exc:  # noqa: BLE001 -- per-query isolation
            failed.append({"query": query, "error": str(exc)})

    return {"fetched": fetched, "failed": failed}


def prompt_block(project_dir: Path | str, stem: str | None = None) -> str:
    """LLM-facing block listing fetched assets (empty when none fetched).

    Generated scenes reference photos with ``build_object("Icon", ...)`` /
    ``build_object("WorldPhoto", ...)`` / ``build_object("KenBurnsPhoto",
    ...)`` using the exact keys below -- never invent other names.
    ``StockVideo`` keys are timeline-passthrough only (a full-motion
    section clip, not a Manim mobject): mention the key in the ANIM brief
    as ``stock: <key>`` and the timeline plays the footage under narration.
    ``StockVideoMotion`` composes a short video IN-scene with motion: it
    renders the cached poster frame as a Manim ImageMobject (offline-safe)
    carrying the clip intent (motion/zoom/start/dur), which the model
    animates with FadeIn + .animate like any Mobject.

    When ``stem`` is given and that section's brief carried a real-shot cue
    (see :func:`parse_cues`), the exact fetched key(s) resolved for it are
    listed FIRST as REQUIRED, so the generator must place them rather than
    treating the whole fetched catalog as optional.
    """
    required = _required_block(project_dir, stem) if stem else ""
    manifest = load_manifest(project_dir)
    assets = manifest.get("assets", {})
    if not assets:
        return required
    photos = sorted(
        k for k, e in assets.items()
        if e.get("kind") not in ("svg", "video"))
    videos = sorted(
        k for k, e in assets.items() if e.get("kind") == "video")
    icons: dict[str, list[str]] = {}
    for key in sorted(assets):
        entry = assets[key]
        if entry.get("kind") == "svg":
            icons.setdefault(str(entry.get("name")), []).append(key)
    lines = [
        "FETCHED REAL-WORLD ASSETS -- use these exact keys, never invent others:",
        "Prefer a real PHOTO below whenever the brief shows that subject -- "
        "real imagery beats a hand-drawn shape for physical things/places.",
    ]
    for key in photos:
        entry = assets[key]
        lines.append(
            f'  - build_object("WorldPhoto", key={key!r}) -- '
            f'photo {entry.get("title")} '
            f'({entry.get("license") or "see ATTRIBUTION.md"}). For slow '
            f'screens use build_object("KenBurnsPhoto", key=...) instead '
            f'-- the timeline animates a slow zoom/pan over it.')
    for key in videos:
        entry = assets[key]
        lines.append(
            f'  - STOCK FOOTAGE {key!r} -- video {entry.get("title")} '
            f'({entry.get("license") or "see ATTRIBUTION.md"}). Full-frame: '
            f'write `stock: {key}` in the ANIM brief and the timeline plays '
            f'this footage under narration. In-scene with motion: '
            f'build_object("StockVideoMotion", key={key!r}, motion="zoom_in") '
            f'-- renders the poster frame as a Manim photo you animate with '
            f'FadeIn/.animate (zoom_in, zoom_out, pan_left, pan_right).')
    for name in sorted(icons):
        keys = icons[name]
        first, rest = keys[0], keys[1:]
        extra = f"; also {', '.join(repr(k) for k in rest)}" if rest else ""
        lines.append(
            f'  - build_object("Icon", key={first!r}) -- '
            f'icon {name} (vector, recolorable){extra}')
    lines.append(
        "  Manim animates these like any Mobject (FadeIn/Create/.animate); "
        "everything else in the scene stays hand-authored Manim.")
    block = "\n".join(lines)
    return f"{required}\n\n{block}" if required else block


def _asset_object_call(entry: dict[str, Any]) -> str:
    """Exact ``build_object(...)`` / ``stock:`` instruction for one entry."""
    key = str(entry.get("key") or "")
    if entry.get("kind") == CUE_VIDEO:
        return (
            f'build_object("StockVideoMotion", key={key!r}, motion="zoom_in") '
            f"in the scene, or write `stock: {key}` in the ANIM brief for "
            "full-frame timeline playback"
        )
    return f'build_object("WorldPhoto", key={key!r})'


def _required_block(project_dir: Path | str, stem: str) -> str:
    """REQUIRED-asset block for one section ("" when it has no cues)."""
    entries = required_for_stem(project_dir, stem)
    if not entries:
        return ""
    lines = [
        "REQUIRED REAL-WORLD SHOTS FOR THIS SECTION -- the narration/ANIM brief "
        "explicitly calls for these; you MUST include every one in the scene "
        "using the exact call below. Do not substitute a hand-drawn shape:",
    ]
    for entry in entries:
        call = _asset_object_call(entry)
        query = entry.get("query") or entry.get("key")
        lines.append(f'  - {call} -- for "{query}".')
    lines.append(
        "Animate it like any Mobject (FadeIn then a continuous slow move); a "
        "required shot that never appears fails the section's harness check."
    )
    return "\n".join(lines)
