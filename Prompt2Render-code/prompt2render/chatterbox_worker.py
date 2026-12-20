"""Chatterbox synthesis worker: runs INSIDE .chatterbox-venv, not the main venv.

The main pipeline (prompt2render/chatterbox_tts.py) invokes this file with
the chatterbox venv's interpreter, one process per section: the model
(~2 GB weights, ~25 s CPU load) is loaded exactly once, then every
sentence of the section is synthesised in order.

Protocol (all JSON, UTF-8):
    argv: --in manifest.json --out <dir>
    manifest: {"sentences": [{"i": int, "text": str}], "audio_prompt": str|None,
               "exaggeration": float, "cfg_weight": float, "temperature": float,
               "device": "cpu"|"cuda"}
    outputs: out/sent_{i:04d}.wav (16-bit mono, native sample rate) plus
             out/done.json {"items": [{"i": int, "file": str,
             "samples": int, "sr": int}]}

Only stdlib + torch/chatterbox are imported here, so a torch upgrade can
never break the main pipeline's imports. Every print is progress (the
parent forwards stderr on failure); the parent, not this worker, owns
pacing, fades, pauses, and cue bookkeeping.
"""

from __future__ import annotations

import argparse
import json
import sys
import wave
from pathlib import Path


def _write_wav16(mono_float, sr: int, dst: Path) -> int:
    """Clamp float [-1, 1] samples to 16-bit mono PCM. Returns sample count."""
    import numpy as np

    data = (np.clip(np.asarray(mono_float, dtype=np.float64), -1.0, 1.0)
            * 32767.0).astype("<i2")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(data.tobytes())
    return int(data.shape[0])


def main() -> int:
    parser = argparse.ArgumentParser(prog="chatterbox_worker")
    parser.add_argument("--in", dest="manifest", required=True)
    parser.add_argument("--out", dest="outdir", required=True)
    args = parser.parse_args()

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    sentences = manifest.get("sentences", [])
    if not sentences:
        print("chatterbox_worker: no sentences", file=sys.stderr)
        return 2

    import torch

    from chatterbox.tts import ChatterboxTTS

    device = str(manifest.get("device") or "cpu")
    if device == "cuda" and not torch.cuda.is_available():
        print("chatterbox_worker: cuda requested but unavailable, using cpu",
              flush=True)
        device = "cpu"

    model = ChatterboxTTS.from_pretrained(device=device)
    print(f"chatterbox_worker: model ready (sr={model.sr})", flush=True)

    kwargs = {
        "exaggeration": float(manifest.get("exaggeration", 0.5)),
        "cfg_weight": float(manifest.get("cfg_weight", 0.5)),
        "temperature": float(manifest.get("temperature", 0.5)),
    }
    audio_prompt = manifest.get("audio_prompt")
    if audio_prompt:
        kwargs["audio_prompt_path"] = str(audio_prompt)
        print(f"chatterbox_worker: cloning {audio_prompt}", flush=True)

    items = []
    with torch.inference_mode():
        for entry in sentences:
            idx = int(entry["i"])
            text = str(entry.get("text", ""))
            if not text.strip():
                continue
            wav = model.generate(text, **kwargs)
            wav = wav.squeeze(0).detach().cpu()
            path = outdir / f"sent_{idx:04d}.wav"
            samples = _write_wav16(wav, model.sr, path)
            items.append({"i": idx, "file": path.name,
                          "samples": samples, "sr": int(model.sr)})
            print(f"chatterbox_worker: [{idx}] {samples} samples", flush=True)

    (outdir / "done.json").write_text(
        json.dumps({"items": items}, indent=2), encoding="utf-8")
    print(f"chatterbox_worker: done ({len(items)} sentences)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
