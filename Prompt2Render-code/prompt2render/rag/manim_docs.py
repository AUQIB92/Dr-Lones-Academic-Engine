"""Manim API-docs corpus: fetch, parse, store, load.

Builds a local, version-stamped knowledge base from the Manim Community
reference (default ``https://docs.manim.community/en/stable/reference.html``)
so the generator and the static verifier can quote version-correct API
signatures instead of relying on the model's memory of whichever Manim
release it was trained on.

Version discipline: the corpus records both the docs tree it was crawled
from and the locally installed Manim version (via ``manimver``). The exact
tree (``/en/v0.22.0/``) is tried first; ``stable`` is the fallback, stamped
as such. Consumers warn -- never fail a build -- on mismatch.

Dependency-free by design (stdlib ``urllib`` + ``html.parser`` only),
mirroring ``retriever_manim_rag``'s no-embeddings rule: matching is
identifier-based (see :func:`find_api`), which is exactly precise for the
"which signature does this class take" question generation keeps asking.

Layout: ``prompt2render/rag/manim_docs/<docs_version>/index.json`` maps
lowered short name -> list of entries
``{name, qualified, signature, summary, url, module}``,
plus ``meta.json`` with the version stamp. Re-runs resume from the
manifest instead of recrawling.
"""
from __future__ import annotations

import html as _html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
STORE_DIR = HERE / "manim_docs"

REFERENCE_URL = os.environ.get(
    "P2R_MANIM_DOCS_URL",
    "https://docs.manim.community/en/stable/reference.html",
).strip() or "https://docs.manim.community/en/stable/reference.html"

_FETCH_TIMEOUT = 30.0
_USER_AGENT = "prompt2render-manidoc/1.0"
_SIG_TEXT_CHARS = 300
_SUMMARY_CHARS = 300


def installed_version() -> str:
    """Locally installed Manim version (``manimver`` is source of truth)."""
    try:
        from prompt2render import manimver

        target, installed, _ = manimver.status()
        return installed or target or "unknown"
    except Exception:
        return "unknown"


def versioned_reference_url(version: str) -> str | None:
    """Exact-tree reference URL for an installed version, or None.

    ``0.22.0`` -> ``.../en/v0.22.0/reference.html``. Dev/unknown versions
    get None (caller falls back to ``REFERENCE_URL``).
    """
    match = re.fullmatch(r"(\d+)\.(\d+)(?:\.(\d+))?", (version or "").strip())
    if not match:
        return None
    major, minor = match.group(1), match.group(2)
    base = REFERENCE_URL.rsplit("/reference.html", 1)[0].rsplit("/en/", 1)[0]
    return f"{base}/en/v{major}.{minor}.0/reference.html"


def _fetch(url: str) -> str | None:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=_FETCH_TIMEOUT) as resp:
            if resp.status != 200:
                return None
            raw = resp.read()
            charset = resp.headers.get_content_charset() or "utf-8"
            return raw.decode(charset, errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None


class _LinkExtractor(HTMLParser):
    """Manim API page hrefs from the reference index (relative or same-host)."""

    def __init__(self, base: str):
        super().__init__()
        self._base = base
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag != "a":
            return
        href = dict(attrs).get("href", "")
        if not href or href.startswith(("#", "mailto:")):
            return
        if "manim" not in href or not href.endswith(".html"):
            return
        full = urllib.parse.urljoin(self._base, href).split("#")[0]
        host = urllib.parse.urlparse(full).netloc
        base_host = urllib.parse.urlparse(self._base).netloc
        if host and host != base_host:
            return
        if full not in self.links:
            self.links.append(full)


class _ApiExtractor(HTMLParser):
    """Sphinx ``<dt class=sig>`` entries: id + signature text + first summary.

    Only ``<dt>`` tags whose ``id`` starts with ``manim.`` are kept, so
    navigation chrome never enters the corpus.
    """

    def __init__(self):
        super().__init__()
        self.entries: list[dict[str, str]] = []
        self._in_dt = False
        self._in_dd = False
        self._dt_text: list[str] = []
        self._dd_text: list[str] = []
        self._dd_done = False
        self._current: dict[str, str] | None = None

    def handle_starttag(self, tag: str, attrs: list) -> None:
        cls = dict(attrs).get("class", "")
        if tag == "dt" and "sig" in cls:
            ident = dict(attrs).get("id", "")
            if ident.startswith("manim."):
                self._in_dt = True
                self._dt_text = []
                self._dd_text = []
                self._dd_done = False
                self._current = {"qualified": ident}
        elif tag == "dd" and self._current is not None:
            self._in_dd = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "dt" and self._in_dt:
            self._in_dt = False
        elif tag == "dd" and self._in_dd:
            self._in_dd = False
            if self._current is not None and not self._dd_done:
                self._dd_done = True
                sig = _html.unescape("".join(self._dt_text))
                sig = re.sub(r"\s+", " ", sig).strip()[:_SIG_TEXT_CHARS]
                summary = _html.unescape("".join(self._dd_text))
                summary = re.sub(r"\s+", " ", summary).strip()[:_SUMMARY_CHARS]
                self._current["signature"] = sig
                self._current["summary"] = summary
                self.entries.append(self._current)
                self._current = None

    def handle_data(self, data: str) -> None:
        if self._in_dt:
            self._dt_text.append(data)
        elif self._in_dd and not self._dd_done and len("".join(self._dd_text)) < 2000:
            self._dd_text.append(data)


def parse_reference_links(index_html: str, base_url: str) -> list[str]:
    """Toctree page URLs from the reference index (pure, tested)."""
    parser = _LinkExtractor(base_url)
    parser.feed(index_html)
    return parser.links


def parse_api_page(page_html: str, page_url: str) -> list[dict[str, str]]:
    """API entries from one reference page (pure, tested)."""
    parser = _ApiExtractor()
    parser.feed(page_html)
    module = page_url.rsplit("/", 1)[-1].replace(".html", "")
    out = []
    for entry in parser.entries:
        qualified = entry.get("qualified", "")
        short = qualified.split(".")[-1] if qualified else ""
        out.append({
            "name": short,
            "qualified": qualified,
            "signature": entry.get("signature", ""),
            "summary": entry.get("summary", ""),
            "url": page_url + "#" + qualified,
            "module": module,
        })
    return out


def corpus_dir(docs_version: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", docs_version or "unknown")
    return STORE_DIR / safe


def load_corpus(docs_version: str | None = None) -> dict[str, Any] | None:
    """Load a built corpus: ``{"meta", "index"}`` or None when absent.

    ``docs_version=None`` loads the newest stamped corpus. Never raises.
    """
    try:
        if docs_version:
            candidates = [corpus_dir(docs_version)]
        else:
            candidates = sorted(
                (p for p in STORE_DIR.iterdir() if p.is_dir()),
                key=lambda p: p.stat().st_mtime_ns,
                reverse=True,
            ) if STORE_DIR.exists() else []
        for cand in candidates:
            index_p, meta_p = cand / "index.json", cand / "meta.json"
            if not (index_p.exists() and meta_p.exists()):
                continue
            return {
                "meta": json.loads(meta_p.read_text(encoding="utf-8")),
                "index": json.loads(index_p.read_text(encoding="utf-8")),
            }
    except Exception:
        pass
    return None


def _check_match(installed: str, docs_version: str) -> str | None:
    """Version-mismatch warning text, or None when consistent."""
    inst = (installed or "").strip()
    docs = (docs_version or "").strip()
    if not inst or inst == "unknown" or not docs or docs == "unknown":
        return None
    if docs == inst or docs == f"v{inst}" or docs.lstrip("v") == inst.lstrip("v"):
        return None
    if docs == "stable":
        # The sanctioned default source: usable without nagging. A pinned
        # older tree that no longer matches the install still warns below.
        return None
    return (f"manim docs corpus is {docs} but installed manim is {inst}; "
            "signatures may be wrong -- rebuild the corpus")


def check_corpus_version() -> tuple[bool, str]:
    """(ok, message): is a usable, version-consistent corpus present?"""
    corpus = load_corpus()
    if corpus is None:
        return False, "no manim docs corpus -- run: python prompt2render.py docs --manim"
    meta = corpus.get("meta", {}) if isinstance(corpus, dict) else {}
    warn = _check_match(installed_version(), str(meta.get("docs_version", "")))
    entries = sum(len(v) for v in (corpus.get("index") or {}).values())
    if warn:
        return True, f"corpus present ({entries} entries) but STALE: {warn}"
    return True, f"corpus OK ({entries} entries, docs {meta.get('docs_version')})"


def build_corpus(refresh: bool = False,
                 progress: Any = None) -> dict[str, Any]:
    """Fetch + parse + store the reference. Resumes; never raises.

    Returns a summary ``{"ok", "docs_version", "entries", "pages",
    "resumed"|"fresh", "warning"|"error"}``.
    """
    installed = installed_version()
    exact_url = versioned_reference_url(installed)
    candidates = [u for u in (exact_url, REFERENCE_URL) if u]
    index_html: str | None = None
    docs_version = "stable"
    used_url = ""
    for url in candidates:
        index_html = _fetch(url)
        if index_html:
            used_url = url
            match = re.search(r"/en/([^/]+)/reference\.html", url)
            docs_version = match.group(1) if match else "stable"
            break
    if not index_html:
        return {"ok": False, "docs_version": docs_version, "entries": 0,
                "pages": 0, "error": "reference index unreachable"}
    links = parse_reference_links(index_html, used_url)
    if not links:
        return {"ok": False, "docs_version": docs_version, "entries": 0,
                "pages": 0, "error": "no module links on reference index"}

    target = corpus_dir(docs_version)
    target.mkdir(parents=True, exist_ok=True)
    manifest_p = target / "manifest.json"
    try:
        done = set(json.loads(manifest_p.read_text(encoding="utf-8"))
                   if manifest_p.exists() else [])
    except (json.JSONDecodeError, ValueError, OSError):
        done = set()
    resumed = bool(done) and not refresh

    index: dict[str, list[dict[str, str]]] = {}
    try:
        if manifest_p.exists() and not refresh:
            old = target / "index.json"
            if old.exists():
                index = json.loads(old.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, ValueError, OSError):
        index = {}

    fetched = 0
    for link in links:
        if link in done and not refresh:
            continue
        page = _fetch(link)
        if page is None:
            continue
        for entry in parse_api_page(page, link):
            if not entry["name"]:
                continue
            index.setdefault(entry["name"].lower(), []).append(entry)
        done.add(link)
        fetched += 1
        if progress:
            try:
                progress(link, fetched, len(links))
            except Exception:
                pass
        time.sleep(0.2)  # polite crawl

    try:
        (target / "index.json").write_text(json.dumps(index), encoding="utf-8")
        manifest_p.write_text(json.dumps(sorted(done)), encoding="utf-8")
        (target / "meta.json").write_text(json.dumps({
            "docs_version": docs_version,
            "docs_url": used_url,
            "manim_version": installed,
            "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "pages": len(done),
        }, indent=2), encoding="utf-8")
    except OSError as exc:
        return {"ok": False, "docs_version": docs_version, "entries": 0,
                "pages": len(done), "error": f"store failed: {exc}"}

    entries = sum(len(v) for v in index.values())
    summary: dict[str, Any] = {"ok": True, "docs_version": docs_version,
                               "entries": entries, "pages": len(done),
                               "resumed": resumed}
    warn = _check_match(installed, docs_version)
    if warn:
        summary["warning"] = warn
    return summary


_IDENT_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]{2,})\b")


def extract_identifiers(text: str) -> list[str]:
    """CamelCase API-ish tokens from a brief/draft (pure, tested)."""
    seen: list[str] = []
    for match in _IDENT_RE.findall(text or ""):
        if match not in seen:
            seen.append(match)
    return seen


def find_api(identifiers: list[str], corpus: dict[str, Any] | None,
             max_hits: int = 4) -> list[dict[str, Any]]:
    """Identifier-exact API hits, deterministic order (pure, tested).

    Exact short-name matches win; deeper qualified paths (``Class.method``)
    rank below their class. Output shape mirrors the conceptual retriever
    (``snippet_id``/``text``/``score``) so ``_pattern_hints`` needs no
    changes.
    """
    if not corpus or not isinstance(corpus, dict):
        return []
    index = corpus.get("index") or {}
    meta = corpus.get("meta") or {}
    docs_version = str(meta.get("docs_version", "unknown"))
    names = {str(i) for i in (identifiers or []) if str(i).strip()}
    if not names:
        return []
    lowered = {n.lower() for n in names}
    hits: list[tuple[int, str, dict[str, Any]]] = []
    for key, entries in index.items():
        if not isinstance(entries, list) or str(key).lower() not in lowered:
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name", ""))
            qualified = str(entry.get("qualified", ""))
            if not name:
                continue
            # Dotted members rank below the class itself.
            score = 30 - min(qualified.count("."), 5)
            text = (
                f"Manim API ({docs_version}): {qualified}"
                + (f" -- {entry.get('signature', '')}"
                   if entry.get("signature") else "")
                + (f" -- {entry.get('summary', '')}"
                   if entry.get("summary") else "")
                + f" [{entry.get('url', '')}]"
            )
            hits.append((score, qualified, {
                "snippet_id": f"api:{qualified}",
                "text": re.sub(r"\s+", " ", text).strip(),
                "matched_keywords": [name],
                "score": score,
            }))
    hits.sort(key=lambda h: (-h[0], h[1]))
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for _, qualified, item in hits:
        if qualified in seen:
            continue
        seen.add(qualified)
        out.append(item)
        if len(out) >= max(0, max_hits):
            break
    return out
