"""Download + extract Blender 4.2 LTS portable (Windows x64) in the background.

Usage (detached):
    python prompt2render/blender_kit/fetch_blender.py

Writes progress to build/blender/fetch.log, extracts to build/blender/blender-4.2.0-windows-x64/.
Idempotent: skips download if the zip/exe already exists.
"""
from __future__ import annotations

import sys
import urllib.request
import zipfile
from pathlib import Path

URL = "https://download.blender.org/release/Blender4.2/blender-4.2.0-windows-x64.zip"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

ROOT = Path(__file__).resolve().parent.parent.parent
DEST_DIR = ROOT / "build" / "blender"
ZIP_PATH = DEST_DIR / "blender-4.2.0-windows-x64.zip"
EXE_PATH = DEST_DIR / "blender-4.2.0-windows-x64" / "blender.exe"
LOG_PATH = DEST_DIR / "fetch.log"


def log(msg: str) -> None:
    DEST_DIR.mkdir(parents=True, exist_ok=True)
    line = f"[fetch_blender] {msg}"
    print(line, flush=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main() -> int:
    if EXE_PATH.exists():
        log(f"already present: {EXE_PATH}")
        return 0
    DEST_DIR.mkdir(parents=True, exist_ok=True)
    if not ZIP_PATH.exists() or ZIP_PATH.stat().st_size < 100_000_000:
        log(f"downloading {URL} ...")
        req = urllib.request.Request(URL, headers=UA)
        with urllib.request.urlopen(req, timeout=60) as resp, open(ZIP_PATH, "wb") as f:
            total = int(resp.headers.get("Content-Length", 0))
            done = 0
            while True:
                chunk = resp.read(4 * 1024 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if total:
                    log(f"progress {done / 1e6:.0f}/{total / 1e6:.0f} MB")
        log("download complete")
    else:
        log(f"reusing existing zip ({ZIP_PATH.stat().st_size / 1e6:.0f} MB)")
    log("extracting ...")
    with zipfile.ZipFile(ZIP_PATH, "r") as z:
        z.extractall(DEST_DIR)
    if EXE_PATH.exists():
        log(f"OK: {EXE_PATH}")
        return 0
    log("ERROR: blender.exe not found after extract")
    return 1


if __name__ == "__main__":
    sys.exit(main())
