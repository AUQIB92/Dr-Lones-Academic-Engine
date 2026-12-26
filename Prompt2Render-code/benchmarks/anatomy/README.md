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

## AcadEng 1.0.5 with moving components

Three runs on Apple Silicon, varying engine order after the desktop builds finished. The same 1,800 frames now include the layer expansion, channel interpolation, switch movement and processor stage lifts. The browser runner serializes every distinct transition plate and reuses settled plates.

| Path | Median seconds | Range in seconds | MP4 bytes |
|---|---:|---:|---:|
| FFmpeg RGB pipe with libx264 | 3.697 | 3.656–3.699 | 664198 |
| FFmpeg with VideoToolbox | 4.091 | 4.079–4.092 | 6626616 |
| PyAV with libx264 | 4.601 | 4.587–4.605 | 968808 |
| Chrome WebCodecs with Mediabunny | 7.907 | 7.832–7.994 | 1967088 |

All twelve files passed the stream checks. Keep the RGB pipe as the default on this workload. The extra animation increases render time compared with the static plates above. The timings exclude speech generation and do not establish a speed ranking on other hardware.
