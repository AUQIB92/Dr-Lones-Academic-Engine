#!/usr/bin/env python3
"""
extract_notes.py — pull every \\note{...} out of a Beamer talk deck into markdown.

Beamer's \\note{} is only typeset in article mode, so a normal PDF has no speaker
notes at all. This keeps the notes where they belong (next to the frame) and gives
the speaker a file they can read on a phone when the projector dies.

    python3 extract_notes.py deck.tex [-o speaker-notes.md]

Exits 1 if any frame has no notes.
"""

import argparse
import re
import sys


def read_balanced(s, i):
    """s[i] == '{' ; return (content, index_after_closing_brace)."""
    depth, start = 0, i
    while i < len(s):
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return s[start + 1:i], i + 1
        i += 1
    raise ValueError("unbalanced braces in \\note{}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tex")
    ap.add_argument("-o", "--out", default="speaker-notes.md")
    args = ap.parse_args()

    raw = open(args.tex, encoding="utf-8").read()
    title_marks = [(m.start(), m.group(1).strip())
                   for m in re.finditer(r"^\s*%\s*title:\s*(.+)$", raw, re.M)]
    # strip comments so commented-out frames/notes do not count
    src = re.sub(r"(?<!\\)%.*", "", raw)
    begins = [m.start() for m in re.finditer(r"\\begin\{frame\}", raw)]
    titles_by_index = []
    for bi, pos in enumerate(begins):
        lo = begins[bi - 1] if bi else 0
        marks = [ttl for p, ttl in title_marks if lo <= p < pos]
        titles_by_index.append(marks[-1] if marks else None)

    frames = []
    for m in re.finditer(r"\\begin\{frame\}", src):
        frames.append({"start": m.start(), "title": None, "notes": []})
    if not frames:
        sys.exit("no frames found")

    for i, fr in enumerate(frames):
        end = frames[i + 1]["start"] if i + 1 < len(frames) else len(src)
        body = src[fr["start"]:end]
        t = re.search(r"\\frametitle\{([^{}]*)\}", body)
        if not t:
            t = re.search(r"\\talkstart\{[^{}]*\}\{[^{}]*\}\{([^{}]*)\}", body)
        if t and t.group(1).strip():
            fr["title"] = t.group(1).strip()
        else:
            fr["title"] = titles_by_index[i] or "(untitled)"

        pos = 0
        while True:
            n = body.find("\\note", pos)
            if n < 0:
                break
            j = n + len("\\note")
            while j < len(body) and body[j] in "[ ]":
                if body[j] == "[":
                    j = body.index("]", j) + 1
                else:
                    j += 1
            if j < len(body) and body[j] == "{":
                text, pos = read_balanced(body, j)
                text = re.sub(r"[ \t]*\n[ \t]*", " ", text)
                text = re.sub(r"\s*\\par\s*", "\n\n", text)
                text = re.sub(r"\n{3,}", "\n\n", text).strip()
                fr["notes"].append(text)
            else:
                pos = j + 1

    missing = [i + 1 for i, f in enumerate(frames) if not f["notes"]]
    out = ["# Speaker notes", ""]
    for i, fr in enumerate(frames, start=1):
        out.append(f"## {i:02d} — {fr['title']}")
        out.append("")
        out.append("\n\n".join(fr["notes"]) if fr["notes"] else "_no notes_")
        out.append("")
    open(args.out, "w", encoding="utf-8").write("\n".join(out))

    total = sum(len(f["notes"]) for f in frames)
    print(f"frames  {len(frames)}")
    print(f"notes   {total} block(s), "
          f"{sum(len(n.split()) for f in frames for n in f['notes'])} words")
    print(f"wrote   {args.out}")
    if missing:
        print(f"FLAGGED  frames without notes: {missing}")
        return 1
    print("clean: every frame has notes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
