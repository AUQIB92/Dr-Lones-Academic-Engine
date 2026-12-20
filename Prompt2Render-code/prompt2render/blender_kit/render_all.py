"""Headless render driver: runs every build_*.py under Blender, else fallback.

Usage:
    python prompt2render/blender_kit/render_all.py [--force] [--fallback-only]

* Blender exe: ``$P2R_BLENDER_EXE`` or ``build/blender/blender-4.2.0-windows-x64/blender.exe``.
* Outputs: ``prompt2render/visual_registry/assets/blender/*.png``.
* If Blender is missing/unusable and --force is not set, runs the PIL
  fallback so registry + Manim keep working (placeholders clearly logged).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

KIT_DIR = Path(__file__).resolve().parent
ROOT = KIT_DIR.parent.parent
OUT_DIR = ROOT / "prompt2render" / "visual_registry" / "assets" / "blender"
DEFAULT_EXE = ROOT / "build" / "blender" / "blender-4.2.0-windows-x64" / "blender.exe"

SCRIPTS = ["build_column.py", "build_supports.py", "build_imperfect.py", "build_plate_shell.py"]
EXPECTED = [
    "column_steel_straight.png", "column_steel_buckled.png",
    "support_pin.png", "support_fixed.png", "platen.png",
    "column_imperfect.png", "plate_buckled.png", "shell_buckled.png",
]


def blender_exe() -> Path | None:
    """Locate Blender: $P2R_BLENDER_EXE pin, PATH, portable copy, installs.

    Delegates to prompt2render.cfg.blender_cmd() so every stage agrees on
    one discovery order; falls back to the standalone (pre-cfg) logic when
    the package is not importable.
    """
    try:
        from prompt2render import cfg as _cfg
    except ImportError:  # pragma: no cover -- standalone script use
        override = os.environ.get("P2R_BLENDER_EXE", "").strip()
        if override and Path(override).exists():
            return Path(override)
        return DEFAULT_EXE if DEFAULT_EXE.exists() else None
    cmd = _cfg.blender_cmd()
    if cmd:
        return Path(cmd[0])
    return None


def run_blender(exe: Path) -> bool:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for script in SCRIPTS:
        cmd = [str(exe), "--background", "--python", str(KIT_DIR / script),
               "--", str(OUT_DIR)]
        print(f"[render_all] {' '.join(cmd)}", flush=True)
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=900)
        tail = (proc.stdout or "")[-1500:] + (proc.stderr or "")[-1500:]
        print(tail[-1500:], flush=True)
        if proc.returncode != 0:
            print(f"[render_all] FAILED {script} (rc={proc.returncode})", flush=True)
            return False
    return True


def main() -> int:
    force = "--force" in sys.argv
    fallback_only = "--fallback-only" in sys.argv
    if not fallback_only:
        exe = blender_exe()
        if exe is None:
            print("[render_all] no Blender found -> fallback", flush=True)
        elif run_blender(exe):
            missing = [f for f in EXPECTED if not (OUT_DIR / f).exists()]
            if not missing:
                print("[render_all] all Blender renders OK", flush=True)
                return 0
            print(f"[render_all] missing after render: {missing}", flush=True)
        if not force and all((OUT_DIR / f).exists() for f in EXPECTED):
            print("[render_all] keeping existing outputs", flush=True)
            return 0
    from fallback_render import render_all_fallback
    render_all_fallback(str(OUT_DIR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
