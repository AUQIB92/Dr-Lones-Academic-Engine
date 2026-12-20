# Anatomy rendering benchmark

This prototype compares four paths for a 60-second silent explainer. Each renders the same four diagrams at 1280 × 720 and 30 fps. It measures plate generation, moving markers, encoding and MP4 output, including Chrome startup and transport for the browser path. It excludes narration, alignment, final assembly and the verification probe. The desktop workflow does not select this prototype yet.

Run from Prompt2Render-code using Python with Pillow and PyAV, FFmpeg and FFprobe on PATH, and Node.js with Chrome installed for the browser test. The VideoToolbox path requires macOS. Omit individual backend names to skip them.

```sh
work=$(mktemp -d)
npm install --prefix "$work" mediabunny@1.66.8 playwright-core@1.66.1
NODE_PATH="$work/node_modules" PYTHONPATH=. python benchmarks/anatomy/bench.py "$work/out" av pipe videotoolbox browser
```

## First local run on Apple Silicon

| Path | Seconds | MP4 bytes |
|---|---:|---:|
| FFmpeg raw RGB pipe with libx264 | 1.582 | 598339 |
| PyAV with libx264 | 2.247 | 903678 |
| FFmpeg with VideoToolbox | 2.629 | 6324974 |
| Chrome WebCodecs with Mediabunny | 6.314 | 1874903 |

Each output passed the H.264, resolution and 1,800-frame checks. These single-run timings compare the specific pipelines here. The hardware and browser paths target 6 Mbps while libx264 uses CRF 17. Quality and bitrate are not matched, and no hardware acceleration is assumed for Chrome.
