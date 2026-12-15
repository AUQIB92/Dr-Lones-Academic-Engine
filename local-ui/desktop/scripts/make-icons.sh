#!/usr/bin/env bash
# Regenerate build/icon.png (1024) + build/icon.icns from the Acadexa brand kit.
# macOS only (sips/iconutil); generated files are committed so Windows/Linux CI
# can build without macOS tools.
set -euo pipefail
cd "$(dirname "$0")/.."
BRAND_SRC="../brand/assets/app-icon-1024.png"
if [ ! -f "$BRAND_SRC" ]; then echo "missing brand icon: $BRAND_SRC" >&2; exit 1; fi

cp "$BRAND_SRC" build/icon.png
echo "wrote build/icon.png"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
ICONSET="$TMP/Acadexa.iconset"
mkdir -p "$ICONSET"
for spec in "16 16" "32 32" "64 64" "128 128" "256 256" "512 512" "1024 1024"; do
  set -- $spec; size=$1
  sips -z "$size" "$size" "$BRAND_SRC" --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
done
cp "$ICONSET/icon_32x32.png" "$ICONSET/icon_16x16@2x.png"
cp "$ICONSET/icon_64x64.png" "$ICONSET/icon_32x32@2x.png"
cp "$ICONSET/icon_256x256.png" "$ICONSET/icon_128x128@2x.png"
cp "$ICONSET/icon_512x512.png" "$ICONSET/icon_256x256@2x.png"
cp "$ICONSET/icon_1024x1024.png" "$ICONSET/icon_512x512@2x.png"
iconutil -c icns "$ICONSET" -o build/icon.icns
echo "wrote build/icon.icns"
