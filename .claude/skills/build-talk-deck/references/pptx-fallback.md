# Fallback: the same deck as a `.pptx`

Only when the client or venue demands PowerPoint. Build it **from the finished Beamer
copy**, after the deck is settled, and say in the README that there are now two sources —
the PDF and the PPTX will drift the moment anyone edits one.

## Toolchain

`python-pptx` first (`python3 -c "import pptx"`), `pptxgenjs` only if it is absent. Do not
install a second stack for safety. LibreOffice is what turns the result into a PDF; if it
is missing, install it rather than hand-rolling a PDF that did not come from the file.

## Geometry

```python
prs = Presentation()
prs.slide_width  = Emu(12192000)   # 13.333 in — set BEFORE adding shapes,
prs.slide_height = Emu(6858000)    # off-canvas shapes are silently dropped
```

Then port the Beamer coordinates back: 1 page cm = 0.8333 in, and a Beamer font size in
points × 2.1166 gives the poster point size (the inverse of the 1.2 / 0.4724 mapping).

## Non-negotiables

- `shape.shadow.inherit = False` on every autoshape, or the theme's shadow appears.
- Every text box: `word_wrap=True`, `auto_size=MSO_AUTO_SIZE.NONE`, all four margins 0.
- Letter-spacing is not exposed; write it on the run: `run.font._rPr.set("spc", "200")`
  (units of 1/100 pt).
- Notes: `slide.notes_slide.notes_text_frame.text = ...`.

## Fitting without autofit

Measure with the real TTF (Pillow) and choose one display size for the whole deck: the
largest that fits every title inside the content width. Print a table of measured width
vs box width for every text box, and fix the build rather than the output.

## QA

`scripts/audit_pptx.py` checks canvas, edge exclusion zone, notes and title-y
consistency. Render with `scripts/render.sh` (accepts `.pptx` or `.pdf`) and look at every
page. Confirm the PDF page count matches the slide count before shipping.
