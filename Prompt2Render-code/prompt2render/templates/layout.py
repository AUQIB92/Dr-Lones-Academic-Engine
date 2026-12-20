"""Constraint layout for the memory_layout template (kiwisolver / Cassowary).

Columns are address spaces, rows are region kinds (stack on top ... text at
the bottom). A region shared by several spaces spans their columns in its
row. Text is measured first (real Manim mobject sizes) and fed in as
required minimums, so a solved layout cannot clip or overlap by construction;
audit() re-checks the result geometrically anyway (belt and braces -- the
gate never trusts the solver blindly).

Strengths: REQUIRED in-frame / no-overlap / min-size; STRONG equal column
widths; WEAK fill and centring. If the required set is unsatisfiable the
text scale steps down to FONT_FLOOR, then LayoutError -- never a broken render.
"""
from __future__ import annotations

from dataclasses import dataclass

import math

import kiwisolver as kiwi

from .spec import REGION_ORDER, MemoryLayoutSpec

# Manim frame is 14.22 x 8 units; keep a safe margin and a title band.
LEFT, RIGHT, BOTTOM, TOP = -6.7, 6.7, -3.75, 2.95
COL_GAP, ROW_GAP, PAD, ITEM_GAP = 0.45, 0.16, 0.14, 0.22
LABEL_SIZE, ITEM_SIZE, HEADER_SIZE = 26, 22, 28
FONT_STEPS = (1.0, 0.88, 0.76, 0.66)
FONT_FLOOR = FONT_STEPS[-1]


class LayoutError(ValueError):
    pass


@dataclass
class Box:
    cx: float
    cy: float
    w: float
    h: float

    @property
    def l(self): return self.cx - self.w / 2
    @property
    def r(self): return self.cx + self.w / 2
    @property
    def b(self): return self.cy - self.h / 2
    @property
    def t(self): return self.cy + self.h / 2


CODE_FONT = "Menlo"


def default_measure(text: str, size: float, font: str | None = None) -> tuple[float, float]:
    from manim import Text
    m = Text(text or " ", font_size=size, **({"font": font} if font else {}))
    return float(m.width), float(m.height)


def code_text(line: str) -> str:
    """Manim's Text drops leading whitespace, so the layout positions each
    line by its indent and the scene draws the stripped text."""
    return line.strip() or " "


def _mcode(measure, text, size):
    """Measure in the code font when the measure function supports fonts."""
    try:
        return measure(text, size, CODE_FONT)
    except TypeError:
        return measure(text, size)


def solve(spec, measure=default_measure) -> dict:
    fn = {"state_machine": _solve_sm, "code_trace": _solve_trace}.get(spec.template, _solve)
    last = None
    for scale in FONT_STEPS:
        try:
            return fn(spec, measure, scale)
        except LayoutError as exc:
            last = exc
    raise LayoutError(f"no layout at font floor {FONT_FLOOR}: {last}")


def _solve(spec, measure, scale) -> dict:
    cols = [s.id for s in spec.spaces]
    kinds = sorted({r.kind for r in spec.regions}, key=REGION_ORDER.__getitem__)
    rows = {k: n for n, k in enumerate(kinds)}
    items_of: dict[str, list] = {}
    for it in spec.items:
        items_of.setdefault(it.region, []).append(it)

    m = {}
    def meas(key, text, size):
        m[key] = measure(text, size * scale)
        return m[key]

    hw, hh = 0.0, 0.0
    for s in spec.spaces:
        w, h = meas(("hdr", s.id), s.label, HEADER_SIZE)
        hw, hh = max(hw, w), max(hh, h)

    need = {}
    for r in spec.regions:
        lw, lh = meas(("lbl", r.id), r.label, LABEL_SIZE)
        its = items_of.get(r.id, [])
        iw = [meas(("item", i.id), i.label, ITEM_SIZE) for i in its]
        row_w = sum(w + 2 * PAD for w, _ in iw) + ITEM_GAP * max(0, len(iw) - 1)
        row_h = max((h for _, h in iw), default=0.0) + (2 * PAD if iw else 0.0)
        need[r.id] = (max(lw, row_w) + 2 * PAD, lh + row_h + 3 * PAD)

    s = kiwi.Solver()
    cx = [kiwi.Variable(f"cx{c}") for c in cols]
    cw = [kiwi.Variable(f"cw{c}") for c in cols]
    ry = [kiwi.Variable(f"ry{k}") for k in kinds]   # row top
    rh = [kiwi.Variable(f"rh{k}") for k in kinds]
    top = TOP - hh - 0.2
    req = []
    req += [cx[0] >= LEFT, cx[-1] + cw[-1] <= RIGHT]
    req += [cx[c + 1] >= cx[c] + cw[c] + COL_GAP for c in range(len(cols) - 1)]
    req += [cw[c] >= hw for c in range(len(cols))]
    req += [ry[0] <= top, ry[-1] - rh[-1] >= BOTTOM]
    req += [ry[n + 1] <= ry[n] - rh[n] - ROW_GAP for n in range(len(kinds) - 1)]
    for r in spec.regions:
        c0, c1 = min(cols.index(x) for x in r.spaces), max(cols.index(x) for x in r.spaces)
        w, h = need[r.id]
        req += [cx[c1] + cw[c1] - cx[c0] >= w, rh[rows[r.kind]] >= h]
    try:
        for c in req:
            s.addConstraint(c | "required")
        for c in range(len(cols) - 1):
            s.addConstraint((cw[c] == cw[c + 1]) | "strong")
        for n in range(len(kinds) - 1):
            s.addConstraint((ry[n + 1] == ry[n] - rh[n] - ROW_GAP) | "strong")
        for c in range(len(cols)):
            s.addConstraint((cw[c] == 4.2) | "weak")
        for n, k in enumerate(kinds):
            s.addConstraint((rh[n] == 0.0) | "weak")
        # centre the block horizontally and hang it from the top band
        s.addConstraint(((cx[0] - LEFT) == (RIGHT - cx[-1] - cw[-1])) | "medium")
        s.addConstraint((ry[0] == top) | "medium")
    except kiwi.UnsatisfiableConstraint as exc:
        raise LayoutError(f"unsatisfiable at scale {scale}: {exc}") from None
    s.updateVariables()

    boxes: dict[str, Box] = {}
    for n, sp in enumerate(spec.spaces):
        boxes[f"hdr:{sp.id}"] = Box(cx[n].value() + cw[n].value() / 2, top + 0.2 + hh / 2,
                                    m[("hdr", sp.id)][0], hh)
    for r in spec.regions:
        c0, c1 = min(cols.index(x) for x in r.spaces), max(cols.index(x) for x in r.spaces)
        n = rows[r.kind]
        left, right = cx[c0].value(), cx[c1].value() + cw[c1].value()
        t, h = ry[n].value(), rh[n].value()
        rb = Box((left + right) / 2, t - h / 2, right - left, h)
        boxes[r.id] = rb
        lw, lh = m[("lbl", r.id)]
        boxes[f"lbl:{r.id}"] = Box(rb.l + 1.5 * PAD + lw / 2, rb.t - PAD - lh / 2, lw, lh)  # left: keeps the centre lane clear for arrows
        its = items_of.get(r.id, [])
        if its:
            sizes = [(m[("item", i.id)][0] + 2 * PAD, m[("item", i.id)][1] + 2 * PAD) for i in its]
            total = sum(w for w, _ in sizes) + ITEM_GAP * (len(sizes) - 1)
            x = rb.cx - total / 2
            ih = max(h for _, h in sizes)
            y = (rb.t - PAD - lh - PAD + rb.b + PAD) / 2
            for it, (w, _) in zip(its, sizes):
                boxes[it.id] = Box(x + w / 2, y, w, ih)
                x += w + ITEM_GAP
    problems = audit(spec, boxes)
    if problems:
        raise LayoutError("; ".join(problems[:4]))
    return {"scale": scale, "boxes": {k: [round(v.cx, 4), round(v.cy, 4), round(v.w, 4), round(v.h, 4)]
                                      for k, v in boxes.items()}}


def _overlap(a: Box, b: Box, eps=1e-3) -> bool:
    return a.l < b.r - eps and b.l < a.r - eps and a.b < b.t - eps and b.b < a.t - eps


def _inside(a: Box, outer: Box, eps=1e-3) -> bool:
    return a.l >= outer.l - eps and a.r <= outer.r + eps and a.b >= outer.b - eps and a.t <= outer.t + eps


def audit(spec: MemoryLayoutSpec, boxes) -> list[str]:
    """Geometric gate: frame bounds, sibling overlap, containment."""
    B = {k: (v if isinstance(v, Box) else Box(*v)) for k, v in boxes.items()}
    frame = Box((LEFT + RIGHT) / 2, (BOTTOM + 3.9) / 2, RIGHT - LEFT, 3.9 - BOTTOM)
    out = [f"{k} outside frame" for k, b in B.items() if not _inside(b, frame)]
    tops = [r.id for r in spec.regions] + [f"hdr:{s.id}" for s in spec.spaces]
    for i, a in enumerate(tops):
        for b in tops[i + 1:]:
            if a in B and b in B and _overlap(B[a], B[b]):
                out.append(f"overlap {a} / {b}")
    for r in spec.regions:
        kids = [f"lbl:{r.id}"] + [i.id for i in spec.items if i.region == r.id]
        for k in kids:
            if k in B and not _inside(B[k], B[r.id]):
                out.append(f"{k} leaves {r.id}")
        for i, a in enumerate(kids):
            for b in kids[i + 1:]:
                if _overlap(B[a], B[b]):
                    out.append(f"overlap {a} / {b}")
    for rel in spec.relations:
        a, b = B.get(rel.src), B.get(rel.dst)
        if a is None or b is None:
            continue
        p, q = _arrow_ends(a, b)
        for k, box in B.items():
            if k.startswith("lbl:") and _seg_hits(p, q, box):
                out.append(f"arrow {rel.src}->{rel.dst} crosses {k}")
    return out


def _arrow_ends(a: Box, b: Box):
    """Same rule as the scene: bottom->top when the source is above."""
    if a.cy > b.cy:
        return (a.cx, a.b), (b.cx, b.t)
    return (a.cx, a.t), (b.cx, b.b)


def _seg_hits(p, q, box: Box, n=40) -> bool:
    for k in range(1, n):
        x = p[0] + (q[0] - p[0]) * k / n
        y = p[1] + (q[1] - p[1]) * k / n
        if box.l < x < box.r and box.b < y < box.t:
            return True
    return False


# ------------------------------------------------------------ state machine --

def _pack(boxes: dict[str, Box]) -> dict:
    return {k: [round(v.cx, 4), round(v.cy, 4), round(v.w, 4), round(v.h, 4)] for k, v in boxes.items()}


def edge_geometry(a: Box, b: Box, bend: float):
    """Endpoints on the two state boxes and the label anchor for one edge.
    bend != 0 bows the edge sideways (used for a<->b pairs)."""
    import math
    dx, dy = b.cx - a.cx, b.cy - a.cy
    d = math.hypot(dx, dy) or 1.0
    ux, uy = dx / d, dy / d
    nx, ny = -uy, ux

    def exit_(box, sx, sy):
        tx = (box.w / 2) / abs(sx) if sx else 1e9
        ty = (box.h / 2) / abs(sy) if sy else 1e9
        t = min(tx, ty) + 0.08
        return box.cx + sx * t + nx * bend * 0.6, box.cy + sy * t + ny * bend * 0.6

    p = exit_(a, ux, uy)
    q = exit_(b, -ux, -uy)
    mx, my = (p[0] + q[0]) / 2 + nx * bend, (p[1] + q[1]) / 2 + ny * bend
    return p, q, (mx, my), (nx, ny)


def _bezier(p, m, q, n=24):
    """Points on the quadratic curve through p, m (at t=0.5), q -- what the scene draws."""
    cx, cy = 2 * m[0] - (p[0] + q[0]) / 2, 2 * m[1] - (p[1] + q[1]) / 2
    return [((1 - t) ** 2 * p[0] + 2 * (1 - t) * t * cx + t * t * q[0],
             (1 - t) ** 2 * p[1] + 2 * (1 - t) * t * cy + t * t * q[1]) for t in (k / n for k in range(1, n))]


def _hits(pts, box: Box, pad=0.06) -> bool:
    return any(box.l - pad < x < box.r + pad and box.b - pad < y < box.t + pad for x, y in pts)


def _cross(p1, p2, p3, p4) -> bool:
    def o(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return (o(p1, p2, p3) * o(p1, p2, p4) < 0) and (o(p3, p4, p1) * o(p3, p4, p2) < 0)


SM_XS, SM_YS = (-4.7, 0.0, 4.7), (1.75, -0.35, -2.45)
SM_SLOTS = [(x, y) for y in SM_YS for x in SM_XS]


def _sm_place(spec, sizes, lsizes, slots):
    """Geometry + cost for one assignment of states to grid slots."""
    boxes = {st.id: Box(*slots[k], *sizes[st.id]) for k, st in enumerate(spec.states)}
    pairs = {(t.src, t.dst) for t in spec.transitions}
    states = [boxes[st.id] for st in spec.states]
    edges, cost = {}, 0.0
    for t in spec.transitions:
        a, b = boxes[t.src], boxes[t.dst]
        if t.src == t.dst:
            lw, lh = lsizes[t.id]
            edges[t.id] = {"bend": None, "pts": [(a.cx, a.t + 0.3)], "lbl": Box(a.cx, a.t + 0.55 + lh / 2, lw, lh)}
            continue
        base = 0.35 if (t.dst, t.src) in pairs else 0.0
        best = None
        for bend in ([base] if base else [0.0, 0.9, -0.9, 1.6, -1.6]):
            p, q, mid, (nx, ny) = edge_geometry(a, b, bend)
            pts = _bezier(p, mid, q)
            through = sum(_hits(pts, s) for s in states if s is not a and s is not b)
            c = through * 50 + abs(bend) * 0.5
            if best is None or c < best[0]:
                best = (c, bend, p, q, mid, (nx, ny), pts)
        c, bend, p, q, mid, (nx, ny), pts = best
        cost += c + math.dist(p, q) * 0.05
        edges[t.id] = {"bend": bend, "p": p, "q": q, "mid": mid, "n": (nx, ny), "pts": pts}
    # label side: whichever side of its edge collides with less
    for t in spec.transitions:
        e = edges[t.id]
        if e["bend"] is None or not t.label:
            continue
        lw, lh = lsizes[t.id]
        nx, ny = e["n"]
        best = None
        for side in ((1,) if e["bend"] > 0 else (-1,) if e["bend"] < 0 else (1, -1)):
            off = side * (0.14 + abs(nx) * lw / 2 + abs(ny) * lh / 2)
            lb = Box(e["mid"][0] + nx * off, e["mid"][1] + ny * off, lw, lh)
            c = sum(_overlap(lb, s) for s in states) * 30
            c += sum(_hits(o["pts"], lb, 0.03) for k, o in edges.items() if k != t.id) * 20
            c += _hits(e["pts"], lb, 0.0) * 20
            if best is None or c < best[0]:
                best = (c, lb)
        e["lbl"] = best[1]
        cost += best[0]
    lbls = [e["lbl"] for e in edges.values() if "lbl" in e]
    cost += sum(_overlap(x, y) for i, x in enumerate(lbls) for y in lbls[i + 1:]) * 30
    segs = [(e["p"], e["q"]) for e in edges.values() if e["bend"] is not None]
    cost += sum(_cross(*s1, *s2) for i, s1 in enumerate(segs) for s2 in segs[i + 1:]) * 8
    # gentle preference for narrative order: left-to-right, top-to-bottom
    cost += sum(0.02 * k * (slots[k][0] - SM_XS[0]) for k in range(len(states)))
    return cost, boxes, edges


def _solve_sm(spec, measure, scale) -> dict:
    import random
    sizes = {}
    for st in spec.states:
        w, h = measure(st.label, LABEL_SIZE * scale)
        sizes[st.id] = (w + 4 * PAD, h + 3 * PAD)
    lsizes = {t.id: measure(t.label or " ", ITEM_SIZE * scale) for t in spec.transitions}
    n = len(spec.states)
    rng = random.Random(7)           # deterministic: same spec -> same picture
    best = None
    for restart in range(24):
        order = list(range(9))
        if restart:
            rng.shuffle(order)
        cur = [SM_SLOTS[i] for i in order]
        c, *_ = _sm_place(spec, sizes, lsizes, cur[:n])
        improved = True
        while improved:
            improved = False
            for i in range(n):
                for j in range(9):
                    if i == j:
                        continue
                    nxt = cur[:]
                    nxt[i], nxt[j] = nxt[j], nxt[i]
                    c2, *_ = _sm_place(spec, sizes, lsizes, nxt[:n])
                    if c2 < c - 1e-9:
                        cur, c, improved = nxt, c2, True
        if best is None or c < best[0]:
            best = (c, cur[:n])
    _, boxes, edges = _sm_place(spec, sizes, lsizes, best[1])
    out = dict(boxes)
    for tid, e in edges.items():
        if "lbl" in e:
            out[f"elbl:{tid}"] = e["lbl"]
    probs = _sm_audit(spec, out, edges)
    if probs:
        raise LayoutError("; ".join(probs[:4]))
    return {"scale": scale, "boxes": _pack(out),
            "bends": {tid: e["bend"] for tid, e in edges.items()}}


def _sm_audit(spec, B, edges=None) -> list[str]:
    frame = Box((LEFT + RIGHT) / 2, (BOTTOM + TOP) / 2, RIGHT - LEFT, TOP - BOTTOM)
    out = [f"{k} outside frame" for k, b in B.items() if not _inside(b, frame)]
    keys = list(B)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if _overlap(B[a], B[b]):
                out.append(f"overlap {a} / {b}")
    for tid, e in (edges or {}).items():
        if e["bend"] is None:
            continue
        t = next(t for t in spec.transitions if t.id == tid)
        for st in spec.states:
            if st.id not in (t.src, t.dst) and _hits(e["pts"], B[st.id], 0.0):
                out.append(f"edge {tid} passes through state {st.id}")
        for k, b in B.items():
            if k.startswith("elbl:") and _hits(e["pts"], b, 0.0):
                out.append(f"edge {tid} crosses label {k}")
    return out


# --------------------------------------------------------------- code trace --

CODE_SIZE = 24


def _solve_trace(spec, measure, scale) -> dict:
    boxes: dict[str, Box] = {}
    lh = max(_mcode(measure, ln or " ", CODE_SIZE * scale)[1] for ln in spec.lines)
    lh = max(lh, 0.32 * scale)
    step = lh + 0.16 * scale
    cw0 = _mcode(measure, "MMMMMMMMMM", CODE_SIZE * scale)[0] / 10
    code_w = max(_mcode(measure, ln.strip() or " ", CODE_SIZE * scale)[0] + cw0 * (len(ln) - len(ln.lstrip(" ")))
                 for ln in spec.lines) + 6 * PAD
    tw = max([measure(v.label, ITEM_SIZE * scale)[0] for v in spec.vars] + [0.8]) + 4 * PAD
    vals = [str(x) for st in spec.steps for x in st.values.values()] + ["?"]
    vw = max(measure(v, ITEM_SIZE * scale)[0] for v in vals) + 4 * PAD
    table_w = tw + vw
    gap = 0.6
    total = code_w + gap + (table_w if spec.vars else 0)
    if total > RIGHT - LEFT:
        raise LayoutError(f"code+table width {total:.2f} > frame")
    code_h = step * len(spec.lines) + 2 * PAD
    if code_h > TOP - BOTTOM:
        raise LayoutError(f"code height {code_h:.2f} > frame")
    x0 = (LEFT + RIGHT) / 2 - total / 2
    top = min(TOP, (TOP + BOTTOM) / 2 + code_h / 2)
    boxes["code"] = Box(x0 + code_w / 2, top - code_h / 2, code_w, code_h)
    cw = _mcode(measure, "MMMMMMMMMM", CODE_SIZE * scale)[0] / 10   # monospace advance
    for k, ln in enumerate(spec.lines):
        indent = len(ln) - len(ln.lstrip(" "))
        w, h = _mcode(measure, ln.strip() or " ", CODE_SIZE * scale)
        boxes[f"line:{k}"] = Box(x0 + 3 * PAD + indent * cw + w / 2, top - PAD - step * k - step / 2, w, h)
    if spec.vars:
        tx = x0 + code_w + gap
        rh = max(step, 0.5 * scale)
        for k, v in enumerate(spec.vars):
            cy = top - rh * k - rh / 2
            boxes[f"var:{v.id}"] = Box(tx + tw / 2, cy, tw - 0.04, rh - 0.06)
            boxes[f"val:{v.id}"] = Box(tx + tw + vw / 2, cy, vw - 0.04, rh - 0.06)
    out = _sm_audit_trace(boxes)
    if out:
        raise LayoutError("; ".join(out[:4]))
    return {"scale": scale, "boxes": _pack(boxes), "line_h": step}


def _sm_audit_trace(B) -> list[str]:
    frame = Box((LEFT + RIGHT) / 2, (BOTTOM + TOP) / 2, RIGHT - LEFT, TOP - BOTTOM)
    out = [f"{k} outside frame" for k, b in B.items() if not _inside(b, frame)]
    cells = [k for k in B if k.startswith(("var:", "val:"))]
    for k in [k for k in B if k.startswith("line:")]:
        if not _inside(B[k], B["code"]):
            out.append(f"{k} leaves code panel")
    for i, a in enumerate(cells):
        for b in cells[i + 1:] + ["code"]:
            if _overlap(B[a], B[b]):
                out.append(f"overlap {a} / {b}")
    return out
