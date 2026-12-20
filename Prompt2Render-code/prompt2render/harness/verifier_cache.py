"""Exact-input cache for verifier results that cost a full scene build or an
LLM round trip.

Why this exists
---------------
``layout_probe.measure_layout`` builds a Manim scene and steps it to every
``play()`` boundary. ``verifier_layout``'s VLM half sends a code excerpt plus
a sampled frame strip to a rate-limited model. Both are *deterministic
functions of their inputs*: the same scene source, the same project assets
and the same prompt/model produce the same verdict.

The harness runs those verifiers once per stage, and a build visits the same
stage several times (initial pass, repair re-check, finish). A scene that was
not touched in between was still measured and re-reviewed from scratch -- the
same wasted recomputation the FastFrames paper removes when it replaces a
redundant KV-cache refresh with a 2 ms network. On a real build this dominated
wall time: ``verifier_layout`` was 69% of plugin time, almost all of it
waiting on quota for verdicts it had already computed.

This module is deliberately *only* a cache:

* its key is the hash of every input that can change the verdict, so a hit
  is the same answer and a miss is the normal path;
* it never caches infrastructure failures (timeouts, unusable previews,
  unparseable responses) -- those must be retried;
* any read or write error is a miss, never a build failure.

Cache location: ``<project>/build/harness/verifier_cache/<namespace>/<key>.json``
so a project's cache is deleted with its build directory, and two projects
never share a verdict.

Escape hatch: ``P2R_VERIFIER_CACHE=0`` disables reads and writes.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

__all__ = [
    "CACHE_DIRNAME",
    "cache_enabled",
    "make_key",
    "load",
    "store",
]

#: ``build/`` subdirectory that holds every verifier cache.
CACHE_DIRNAME = Path("build") / "harness" / "verifier_cache"

#: Schema tag mixed into the path. Bump only if the on-disk payload shape
#: changes (not for a rubric change -- that belongs in the caller's key, so
#: each verifier decides what invalidates it).
SCHEMA_VERSION = 1


def cache_enabled() -> bool:
    """Whether the cache may be read or written in this process."""

    raw = os.environ.get("P2R_VERIFIER_CACHE", "1").strip().lower()

    return raw not in {"0", "false", "no", "off"}


def make_key(*parts: Any) -> str:
    """A stable hex digest over arbitrary JSON-serialisable inputs.

    Order matters. Callers pass every value that can change the verdict;
    ``None`` is a legitimate part (e.g. an unknown project directory) and
    is hashed, not skipped.
    """

    payload = json.dumps(
        list(parts),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )

    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _namespace_dir(project_dir: Path | str, namespace: str) -> Path:
    return (
        Path(project_dir)
        / CACHE_DIRNAME
        / f"v{SCHEMA_VERSION}"
        / str(namespace)
    )


def _path_for(project_dir: Path | str, namespace: str, key: str) -> Path:
    # 64 hex chars; two levels keep directories small on long projects.
    return _namespace_dir(project_dir, namespace) / key[:2] / f"{key}.json"


def load(project_dir: Path | str | None, namespace: str, key: str) -> Any:
    """The cached payload for ``key``, or ``None`` on any miss.

    Unreadable, truncated or non-JSON entries are treated as misses: a cache
    must never be the reason a verifier fails.
    """

    if project_dir is None or not key or not cache_enabled():
        return None

    try:
        path = _path_for(project_dir, namespace, key)

        if not path.is_file():
            return None

        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def store(
    project_dir: Path | str | None,
    namespace: str,
    key: str,
    payload: Any,
) -> bool:
    """Write ``payload`` atomically. Returns whether it was written.

    Callers run inside a thread pool (verifier scenes are reviewed
    concurrently), so the write goes to a unique temporary file in the same
    directory and is moved into place with ``os.replace`` -- a reader never
    sees a half-written JSON document.
    """

    if project_dir is None or not key or not cache_enabled():
        return False

    try:
        path = _path_for(project_dir, namespace, key)
        path.parent.mkdir(parents=True, exist_ok=True)

        fd, tmp_name = tempfile.mkstemp(
            prefix=".tmp-", suffix=".json", dir=str(path.parent)
        )

        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, sort_keys=True)
            os.replace(tmp_name, path)
        finally:
            try:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
            except OSError:
                pass

        return True
    except Exception:
        return False
