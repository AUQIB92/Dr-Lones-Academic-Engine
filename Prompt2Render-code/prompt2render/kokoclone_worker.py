"""KokoClone voice-conversion worker: runs INSIDE .kokoclone-venv, not the main venv.

The main pipeline (prompt2render/kokoclone_tts.py) synthesises each sentence
with the already-tuned Kokoro session in the main venv, writes the base
wavs, then invokes this file with the kokoclone venv's interpreter, one
process per section: the Kanade model + vocoder load exactly once, the
reference voice is embedded exactly once, then every sentence of the
section is converted in order.

Protocol (all JSON, UTF-8):
    argv: --in manifest.json --out <dir>
    manifest: {"src_dir": str, "sentences": [{"i": int, "file": str}],
               "ref_audio": str, "model": str, "device": "cpu"|"cuda",
               "ref_seconds": float}
    outputs: out/sent_{i:04d}.wav (16-bit mono, 24 kHz) plus
             out/done.json {"items": [{"i": int, "file": str,
             "samples": int, "sr": int}]}

Only stdlib + torch/kanade_tokenizer are imported here, so a torch upgrade
can never break the main pipeline's imports. The chunked-conversion math
below is adapted from KokoClone's core/chunked_convert.py (Apache-2.0,
Ashish-Patnaik/kokoclone): the Kanade mel_decoder RoPE embeddings cover
1024 frames, so a source window past ~10.9 s must be split with overlap and
reassembled before the single vocoder pass. Unlike upstream, the reference
embedding is computed once and reused for every sentence.
"""

from __future__ import annotations

import argparse
import json
import sys
import wave
from pathlib import Path

REF_SR = 24000
_OVERLAP_SECONDS = 0.5
_ROPE_MAX_FRAMES = 1024
_MEL_HOP_LENGTH = 256
_ROPE_SAFETY_MARGIN = 0.75
_SECONDS_PER_GB = 10.0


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


def _trim_and_crop(ref: "torch.Tensor", sr: int, keep_seconds: float) -> "torch.Tensor":
    """Drop leading/trailing near-silence, then centre-crop to keep_seconds."""
    import torch

    speech = (ref.abs() > 0.02).nonzero()
    if speech.numel():
        pad = int(0.1 * sr)
        start = max(0, int(speech[0]) - pad)
        end = min(ref.numel(), int(speech[-1]) + 1 + pad)
        ref = ref[start:end]
    limit = int(keep_seconds * sr)
    if ref.numel() > limit:
        off = (ref.numel() - limit) // 2
        ref = ref[off:off + limit]
    return ref


def _chunk_samples(n_src: int, sr: int, hop: int, device: "torch.device") -> int:
    """Largest convert-in-one-go window; RoPE ceiling always applies."""
    import torch

    overlap = int(_OVERLAP_SECONDS * sr)
    rope_max_window = (_ROPE_MAX_FRAMES - 1) * hop
    rope_safe = int((rope_max_window - 2 * overlap) * _ROPE_SAFETY_MARGIN)
    if device.type == "cuda":
        total = torch.cuda.get_device_properties(device).total_memory
        vram_chunk = int(max(5.0, total / (1024 ** 3) * _SECONDS_PER_GB) * sr)
        return min(vram_chunk, rope_safe)
    return rope_safe


def _convert_one(kanade, vocoder, src, ref_global, sr: int, device) -> "torch.Tensor":
    """Source waveform -> cloned waveform, chunked past the RoPE ceiling."""
    import torch

    from kanade_tokenizer import vocode

    hop = int(getattr(kanade.config, "hop_length", _MEL_HOP_LENGTH))
    chunk = _chunk_samples(src.shape[-1], sr, hop, device)
    overlap = int(_OVERLAP_SECONDS * sr)

    def _mel_for(window: "torch.Tensor", target_len: int) -> "torch.Tensor":
        content = kanade.encode(window, return_content=True,
                                return_global=False).content_embedding
        return kanade.decode(content_embedding=content,
                             global_embedding=ref_global,
                             target_audio_length=target_len)

    with torch.inference_mode():
        if src.shape[-1] <= chunk:
            mel = _mel_for(src, src.shape[-1])
        else:
            overlap_frames = overlap // hop
            parts, pos, n = [], 0, src.shape[-1]
            while pos < n:
                win_start = max(0, pos - overlap)
                win_end = min(n, pos + chunk + overlap)
                piece = src[..., win_start:win_end]
                mel_chunk = _mel_for(piece, piece.shape[-1]).cpu()
                left = 0 if pos == 0 else overlap_frames
                right = (mel_chunk.shape[-1] if win_end >= n
                         else mel_chunk.shape[-1] - overlap_frames)
                parts.append(mel_chunk[..., left:right])
                pos += chunk
                if device.type == "cuda":
                    torch.cuda.empty_cache()
            mel = torch.cat(parts, dim=-1).to(device)
        wav = vocode(vocoder, mel.unsqueeze(0))
    return wav.squeeze().cpu()


def main() -> int:
    parser = argparse.ArgumentParser(prog="kokoclone_worker")
    parser.add_argument("--in", dest="manifest", required=True)
    parser.add_argument("--out", dest="outdir", required=True)
    args = parser.parse_args()

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    sentences = manifest.get("sentences", [])
    src_dir = Path(manifest.get("src_dir", ""))
    if not sentences:
        print("kokoclone_worker: no sentences", file=sys.stderr)
        return 2

    import torch

    from kanade_tokenizer import KanadeModel, load_audio, load_vocoder, vocode

    device = torch.device(manifest.get("device") or "cpu")
    if device.type == "cuda" and not torch.cuda.is_available():
        print("kokoclone_worker: cuda requested but unavailable, using cpu",
              flush=True)
        device = torch.device("cpu")

    model_id = manifest.get("model") or "frothywater/kanade-12.5hz"
    print(f"kokoclone_worker: loading {model_id} on {device.type} ...",
          flush=True)
    kanade = KanadeModel.from_pretrained(model_id).to(device).eval()
    vocoder = load_vocoder(kanade.config.vocoder_name).to(device).eval()
    sr = int(kanade.config.sample_rate)
    print(f"kokoclone_worker: model ready (sr={sr})", flush=True)

    ref_wav = load_audio(str(manifest["ref_audio"]),
                         sample_rate=sr).to(device)
    ref_wav = _trim_and_crop(ref_wav, sr,
                             float(manifest.get("ref_seconds") or 12.0))
    print(f"kokoclone_worker: reference {ref_wav.numel() / sr:.1f}s "
          f"from {manifest['ref_audio']}", flush=True)
    with torch.inference_mode():
        ref_global = kanade.encode(ref_wav, return_content=False,
                                   return_global=True).global_embedding
    print("kokoclone_worker: reference embedded once", flush=True)

    items = []
    for entry in sentences:
        idx = int(entry["i"])
        src_path = src_dir / str(entry["file"])
        if not src_path.exists():
            print(f"kokoclone_worker: missing source {src_path}",
                  file=sys.stderr)
            return 3
        src = load_audio(str(src_path), sample_rate=sr).to(device)
        out = _convert_one(kanade, vocoder, src, ref_global, sr, device)
        path = outdir / f"sent_{idx:04d}.wav"
        samples = _write_wav16(out, sr, path)
        items.append({"i": idx, "file": path.name,
                      "samples": samples, "sr": int(sr)})
        print(f"kokoclone_worker: [{idx}] {samples} samples", flush=True)

    (outdir / "done.json").write_text(
        json.dumps({"items": items}, indent=2), encoding="utf-8")
    print(f"kokoclone_worker: done ({len(items)} sentences)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
