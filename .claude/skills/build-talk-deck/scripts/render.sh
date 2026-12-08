#!/usr/bin/env bash
# render.sh — rasterise a deck for the look-at-every-page pass.
#
#   ./render.sh deck.pdf   [outdir] [dpi]     # Beamer path
#   ./render.sh deck.pptx  [outdir] [dpi]     # PowerPoint fallback (via LibreOffice)
#
# Writes outdir/slide-01.png ... and, for a .pptx, outdir/<name>.pdf as well.
# Exits non-zero if the PDF page count does not match the slide count.
set -euo pipefail

SRC="${1:?usage: render.sh deck.pdf|deck.pptx [outdir] [dpi]}"
OUTDIR="${2:-renders}"
DPI="${3:-110}"
mkdir -p "$OUTDIR"
BASE="$(basename "${SRC%.*}")"
PDF="$OUTDIR/$BASE.pdf"

case "${SRC##*.}" in
  pdf)  cp "$SRC" "$PDF" ;;
  pptx)
    SOFFICE=""
    for c in soffice libreoffice /Applications/LibreOffice.app/Contents/MacOS/soffice; do
      if command -v "$c" >/dev/null 2>&1 || [ -x "$c" ]; then SOFFICE="$c"; break; fi
    done
    [ -n "$SOFFICE" ] || { echo "no LibreOffice found (soffice/libreoffice)"; exit 1; }
    "$SOFFICE" --headless --norestore --convert-to pdf --outdir "$OUTDIR" "$SRC" \
      >/dev/null 2>&1
    [ -s "$PDF" ] || { echo "PDF export failed: $PDF"; exit 1; }
    ;;
  *) echo "expected a .pdf or .pptx"; exit 1 ;;
esac

PAGES="$(pdfinfo "$PDF" | awk '/^Pages:/ {print $2}')"
rm -f "$OUTDIR"/slide-*.png
pdftoppm -r "$DPI" -png "$PDF" "$OUTDIR/slide"

echo "pdf    $PDF  ($PAGES pages)"
echo "png    $(ls "$OUTDIR"/slide-*.png | wc -l | tr -d ' ') frames at ${DPI}dpi"

case "${SRC##*.}" in
  pptx)
    SLIDES="$(python3 - "$SRC" <<'PY'
from pptx import Presentation
import sys
print(len(Presentation(sys.argv[1]).slides._sldIdLst))
PY
)"
    [ "$PAGES" = "$SLIDES" ] || { echo "PAGE COUNT MISMATCH ($PAGES vs $SLIDES)"; exit 1; }
    ;;
esac
