"""Lip-sync parent: orchestration in the main venv.

Wav2Lip (torch-based) lives in ``.lipsync-venv`` with its vendored source
under ``.lipsync-src/Wav2Lip``. This module never imports torch: per
section it drives the vendored ``inference.py`` with the venv interpreter
-- the model loads once per invocation and the result is cached on
(photo + audio) content hashes, so repairs never pay twice.

Vendored patches vs upstream (documented here, applied in .lipsync-src):
- ``audio.py``: ``librosa.filters.mel`` keyword-only args (librosa>=0.10).
- ``inference.py``: checkpoints load via ``torch.jit.load`` (TorchScript,
  used directly) else ``torch.load(..., weights_only=True)`` -- a pickled
  checkpoint can never execute code.
- ``inference.py``: mp4v ``temp/result.mp4`` (DIVX unavailable in modern
  opencv builds and fails silently); hard error if the writer won't open.
- ``inference.py``: ``os.makedirs('temp')`` (cwd is the repo root, where
  the relative temp dir does not exist).
- ``inference.py``: final mux is an argv ``ffmpeg`` call (``check=True``),
  so audio paths with spaces (``projects/Latest Trends/...``) work.
- Weights (not bundled): ``checkpoints/wav2lip_gan.pth`` and
  ``face_detection/detection/sfd/s3fd.pth``
  (adrianbulat.com ``s3fd-619a316812.pth``).
- Small VRAM defaults: ``--wav2lip_batch_size 8
  --face_det_batch_size 4`` (GTX 1650 4 GB; upstream default 128 OOMs).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import cfg

SRC = cfg.ROOT / ".lipsync-src" / "Wav2Lip"
INFERENCE = SRC / "inference.py"
CHECKPOINT = SRC / "checkpoints" / "wav2lip_gan.pth"

FPS = 25


def venv_python() -> Path:
    """Interpreter of the lip-sync venv (env override first)."""
    override = os.environ.get("P2R_LIPSYNC_PYTHON", "").strip()
    if override:
        return Path(override)
    root = cfg.ROOT / ".lipsync-venv"
    if cfg.IS_WINDOWS:
        return root / "Scripts" / "python.exe"
    return root / "bin" / "python"


def available() -> tuple[bool, str]:
    """(ok, reason): is the lip-sync backend usable right now?"""
    exe = venv_python()
    if not exe.exists():
        return False, (
            f"lip-sync interpreter not found at {exe} — "
            "create .lipsync-venv with torch + Wav2Lip deps, or set "
            "P2R_LIPSYNC_PYTHON")
    if not INFERENCE.exists():
        return False, f"Wav2Lip source missing at {INFERENCE}"
    if not CHECKPOINT.exists():
        return False, f"Wav2Lip weights missing at {CHECKPOINT}"
    proc = subprocess.run(
        [str(exe), "-c", "import torch"],
        capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        return False, f"torch not importable in {exe}"
    return True, ""


def require_available() -> None:
    ok, reason = available()
    if not ok:
        sys.exit(f"[prompt2render] {reason}")


def fingerprint(photo: Path, audio: Path) -> str:
    """Cache key over the two content inputs."""
    h = hashlib.sha256()
    h.update(photo.read_bytes())
    h.update(audio.read_bytes())
    return h.hexdigest()[:16]


def _wav_duration(audio: Path) -> float:
    import wave
    with wave.open(str(audio), "rb") as w:
        return w.getnframes() / w.getframerate()


def render_section(photo: Path, audio_wav: Path, out: Path,
                   fps: int = FPS, force: bool = False) -> Path:
    """Lip-sync one section; skips when the cached output is current."""
    require_available()
    out = Path(out)
    meta = out.with_suffix(".json")
    fp = fingerprint(photo, audio_wav)
    if not force and meta.exists() and out.exists():
        try:
            if json.loads(meta.read_text(encoding="utf-8")).get("fp") == fp:
                cfg.say(f"lipsync: cached {out.name}")
                return out
        except (OSError, ValueError):
            pass
    dur = _wav_duration(audio_wav)
    with tempfile.TemporaryDirectory(prefix="prompt2render-ls-") as td:
        workdir = Path(td)
        face_vid = workdir / "face.mp4"
        cfg.run(["ffmpeg", "-y", "-v", "error", "-loop", "1",
                 "-i", str(photo), "-t", f"{dur:.3f}", "-r", str(fps),
                 "-pix_fmt", "yuv420p", str(face_vid)])
        raw_out = workdir / "raw.mp4"
        proc = subprocess.run(
            [str(venv_python()), str(INFERENCE),
             "--checkpoint_path", str(CHECKPOINT),
             "--face", str(face_vid), "--audio", str(audio_wav),
             "--outfile", str(raw_out),
             "--wav2lip_batch_size", "8", "--face_det_batch_size", "4",
             "--resize_factor", "2"],
            capture_output=True, text=True, timeout=3600, cwd=str(cfg.ROOT))
        if proc.returncode != 0 or not raw_out.exists():
            sys.stderr.write((proc.stderr or "")[-4000:] + "\n")
            raise SystemExit("[prompt2render] lip-sync worker failed "
                             f"(rc={proc.returncode})")
        out.parent.mkdir(parents=True, exist_ok=True)
        # Liveness: gentle centred push-in over the take (Wav2Lip heads are
        # static). Square crop biased to the top keeps portrait photos
        # undistorted; d=1 + `in` keeps every lip-synced input frame.
        n = max(1, round(dur * fps))
        cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw_out),
                 "-vf", "crop=w='min(iw,ih)':h='min(iw,ih)':"
                        "x='(iw-ow)/2':y='(ih-oh)*0.2',"
                        f"zoompan=z='1.0+0.06*in/{n}':d=1:"
                        "x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':"
                        f"s=640x640:fps={fps}",
                 "-frames:v", str(n),
                 "-pix_fmt", "yuv420p", str(out)])
    meta.write_text(json.dumps({"fp": fp, "fps": fps,
                                "duration": round(dur, 3)}), encoding="utf-8")
    cfg.say(f"lipsync: wrote {out} ({dur:.1f}s)")
    return out
