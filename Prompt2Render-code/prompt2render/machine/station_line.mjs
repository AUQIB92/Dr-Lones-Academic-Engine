// Parametric "station line": a bench with a conveyor belt and 2..7 stations,
// drawn with the /anatomy iso kit. One lit token rides the belt; each station
// is a real machine part whose kind matches what the step does.
//
//   node station_line.mjs <spec.json> <out.html>
//
// spec: { "plate": "LINUX", "stations": [ { "kind": "cabinet", "name": "...",
//         "engrave": "KASAN" }, ... ], "colors": ["#38bdf8", ...] }
// kinds: cabinet (source/store) · lens (inspect/read) · chamber (test/run,
//        dial gauge) · sieve (filter/split, side bin) · vault (secure/harden,
//        bolts) · press (transform/stamp) · tray (output/collect)
//
// The page is a black, coloured "video mode" page: window.__draw(x, s, p, moving)
// poses it; <circle data-anchor> marks [part tops..., belt points..., belt ends].
import { readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { join } from "node:path";

const KIT = process.env.P2R_MACHINE_KIT || join(process.env.HOME, ".claude/skills/anatomy");
const k = await import(pathToFileURL(join(KIT, "kit/iso-kit.mjs")).href);
const { kitScript } = await import(pathToFileURL(join(KIT, "scripts/inline-kit.mjs")).href);

const [specPath, outPath] = process.argv.slice(2);
const spec = JSON.parse(readFileSync(specPath, "utf8"));
const ST = (spec.stations || []).slice(0, 7);
if (ST.length < 1) throw new Error("spec needs at least one station");
const KINDS = ["cabinet", "lens", "chamber", "sieve", "vault", "press", "tray"];
ST.forEach((s) => { if (!KINDS.includes(s.kind)) s.kind = "chamber"; });
const COLS = spec.colors || ["#38bdf8", "#818cf8", "#a78bfa", "#f472b6", "#fb7185", "#fbbf24", "#34d399"];

const LAYOUTS = ["line", "loop", "stack", "hub"];
const LAYOUT = LAYOUTS.includes(spec.layout) ? spec.layout : "line";
const WIDTH = (spec.size || [])[0] || 900, HEIGHT = (spec.size || [])[1] || (LAYOUT === "line" ? 430 : 340);
const BENCH = { x: -300, y: -58, w: 600, d: 112, r: 8 };
const BENCH_H = 12, FOOT_H = 6;
const BELT = { x: -282, y: -9, w: 560, d: 18, r: 2 };
const BELT_Z = 7, TOK = 7;
const N = ST.length;
const SX = N === 1 ? [0] : ST.map((_, i) => -236 + (472 * i) / (N - 1));
const LEVEL = 96, LIFT_X = 56;
// plan position [x, y, z] of each station's origin (its spot on the track)
const POS = ST.map((_, i) => {
  if (LAYOUT === "line") return [0, 0, 0];
  if (LAYOUT === "stack") return [0, 0, i * LEVEL];
  if (LAYOUT === "hub") {
    if (i === 0) return [0, 0, 0];
    const m = N - 1;
    const t = m === 1 ? -Math.PI / 2 : Math.PI + (Math.PI * 2 * (i - 1)) / m;
    return [Math.round(205 * Math.cos(t)), Math.round(118 * Math.sin(t)), 0];
  }
  const t = (Math.PI * 2 * i) / N; // loop: start front-centre, go round
  return [Math.round(195 * Math.sin(t)), Math.round(115 * Math.cos(t)), 0];
});
const BOUND = POS.length ? {
  x0: Math.min(...POS.map((p) => p[0])) - 45, x1: Math.max(...POS.map((p) => p[0])) + 45,
  y0: Math.min(...POS.map((p) => p[1])) - 62, y1: Math.max(...POS.map((p) => p[1])) + 50,
  z1: Math.max(...POS.map((p) => p[2])) + 90 } : null;
const FIT = LAYOUT === "line"
  ? [...k.boxCorners(BENCH, -BENCH_H - FOOT_H, 0), [-236, -46, 78], [80, -40, 60], [158, -30, 86]]
  : k.boxCorners({ x: BOUND.x0, y: BOUND.y0, w: BOUND.x1 - BOUND.x0, d: BOUND.y1 - BOUND.y0, r: 0 }, -BENCH_H, BOUND.z1);
const P = k.fitProjection(FIT, WIDTH, HEIGHT, { pad: 26, azimuth: 64 });
const at = (p) => k.iso(p, P);
const S = (paths, style) => k.solidSvg(paths, style);
const L = (d, style) => k.lineSvg(d, style);
const D = (pts, style) => k.dotsSvg(pts, style);
const slab = (plan, z, h, steps = 3, bevel = 0.5) => k.slabOf(plan, z, h, P, steps, bevel);
const screws = (list, z, tone = "lo") => D(list.map(([x, y]) => at([x, y, z])), { size: 0.45, tone });
const engrave = (s) => String(s || "").toUpperCase().slice(0, 14);

function bench() {
  const out = [`<path class="iso-halo" d="${k.haloOf(BENCH, -BENCH_H - FOOT_H, BENCH_H, P)}"/>`];
  const feet = k.corners(BENCH, 18).sort((a, b) => k.depthOf([...a, 0], P) - k.depthOf([...b, 0], P));
  for (const [x, y] of feet) {
    out.push(S(k.cylinder(x, y, 8, -BENCH_H - FOOT_H, 2, P, 28), { tone: "lo" }));
    out.push(S(k.cylinder(x, y, 6, -BENCH_H - FOOT_H + 2, FOOT_H - 2, P, 28), { tone: "mid" }));
  }
  out.push(S(slab(BENCH, -BENCH_H, BENCH_H, 8, 1.4), { tone: "mid" }));
  out.push(L(k.planOutline(k.insetPlan(BENCH, 5), 0, P, 8), { tone: "lo" }));
  const cs = k.corners(BENCH, 10);
  out.push(L(cs.map(([x, y]) => k.ring(x, y, 2.2, 0, P, 16)).join(""), { tone: "lo" }));
  out.push(screws(cs, 0, "mid"));
  const strip = { x: -280, y: BENCH.y + BENCH.d - 14, w: 560, d: 7, r: 1 };
  out.push(S(slab(strip, 0, 0.6, 3, 0), { tone: "lo", crease: "none" }));
  const t = k.topTicks(strip.x + 4, strip.x + strip.w - 4, 4, 5, strip.y + 0.8, 0.6, [2, 3.6], P);
  out.push(L(t.minor, { tone: "lo" }), L(t.major, { tone: "mid" }));
  SX.forEach((x, i) => out.push(k.faceTextSvg(k.topMatrix([x, strip.y + 5.6], 0.6, P, "x"), String(i + 1), { size: 3.2, tone: "hi", anchor: "middle" })));
  if (spec.plate) {
    const plate = { x: -282, y: 24, w: 34, d: 16, r: 1.5 };
    out.push(S(slab(plate, 0, 0.8, 3, 0.3), { tone: "mid" }));
    out.push(screws([[plate.x + 3, plate.y + 3], [plate.x + 31, plate.y + 3], [plate.x + 3, plate.y + 13], [plate.x + 31, plate.y + 13]], 0.8));
    out.push(k.faceTextSvg(k.topMatrix([plate.x + 17, plate.y + 9.4], 0.8, P, "x"), engrave(spec.plate).slice(0, 8), { size: 3.4, tone: "hi", anchor: "middle" }));
  }
  return out.join("");
}

function belt() {
  const out = [];
  for (const y of [BELT.y - 4, BELT.y + BELT.d]) {
    out.push(S(slab({ x: BELT.x - 6, y, w: BELT.w + 12, d: 4, r: 1 }, 0, BELT_Z + 2), { tone: "mid" }));
    out.push(screws([-200, -120, -40, 40, 120, 200].map((x) => [x, y + 2]), BELT_Z + 2));
  }
  out.push(S(slab(BELT, BELT_Z - 1.2, 1.2, 2, 0), { tone: "lo", crease: "none" }));
  const cleats = [];
  for (let x = BELT.x + 6; x < BELT.x + BELT.w - 3; x += 8) cleats.push(k.lineOnTop([x, BELT.y], [x, BELT.y + BELT.d], BELT_Z, P));
  out.push(L(cleats.join(""), { tone: "faint" }));
  return out.join("");
}

// ---- station kinds: { back, under, over, front, anchor } -------------------
const KIND = {
  cabinet: (x, i) => {
    const cab = { x: x - 22, y: -50, w: 44, d: 30, r: 1.5 };
    const drawers = [];
    for (let j = 5; j >= 0; j--) {
      const z = 4 + j * 11;
      const g = [S(slab({ x: x - 19, y: -21, w: 38, d: 2.4, r: 0.6 }, z, 9.4, 2, 0.3), { tone: j === 3 ? "hi" : "mid" })];
      g.push(S(slab({ x: x - 6, y: -18.6, w: 12, d: 2, r: 0.6 }, z + 3.6, 2.2, 2, 0), { tone: "lo" }));
      g.push(D([at([x - 15, -18.6, z + 4.7]), at([x + 15, -18.6, z + 4.7])], { size: 0.4, tone: "lo" }));
      drawers.push(j === 3 ? `<g data-move="slide-${i}">${g.join("")}</g>` : g.join(""));
    }
    return {
      back: S(slab(cab, 0, 72, 3, 0.8), { tone: "mid" }) + L(k.planOutline(k.insetPlan(cab, 3), 72, P, 3), { tone: "faint" }) + screws(k.corners(cab, 3), 72),
      under: drawers.join(""), anchor: [x, -35, 72],
    };
  },
  lens: (x) => {
    const back = [S(slab({ x: x - 9, y: -40, w: 18, d: 14, r: 1.5 }, 0, 6, 3, 0.5), { tone: "mid" }),
      screws([[x - 6, -37], [x + 6, -37], [x - 6, -29], [x + 6, -29]], 6),
      S(k.cylinder(x, -33, 2.8, 6, 50, P, 20), { tone: "mid", crease: "none" }),
      L([20, 34].map((z) => k.sideArc(x, -33, 2.8, z, P, 12)).join(""), { tone: "lo" }),
      S(k.cylinder(x, -33, 4.2, 50, 7, P, 20), { tone: "mid" }), L(k.knurl(x, -33, 4.2, 50, 57, 16, P), { tone: "lo" }),
      S(slab({ x: x - 2.4, y: -30, w: 4.8, d: 22, r: 1.2 }, 52, 3.4, 2, 0.3), { tone: "mid" })];
    const over = [S(k.cylinder(x, 0, 12, 50, 3.4, P, 56, 0.6), { tone: "hi", crease: "lo" }),
      L(k.ring(x, 0, 9.4, 53.4, P, 56), { tone: "lo" }), L(k.ring(x, 0, 3, 53.4, P, 24), { tone: "faint" }), screws([[x, -10.7]], 53.4, "mid")];
    return { back: back.join(""), over: over.join(""), anchor: [x, 0, 54] };
  },
  chamber: (x, i, s) => {
    const T = { x: x - 24, y: -30, w: 48, d: 20, r: 1.5 };
    const back = [S(slab(T, 0, 44, 3, 0.8), { tone: "mid" }), L(k.sideSeam(T, 14, P, 3) + k.sideSeam(T, 36, P, 3), { tone: "lo" }),
      S(slab({ x: T.x, y: T.y, w: T.w, d: 47, r: 1.5 }, 44, 4, 3, 0.6), { tone: "mid" }),
      screws([[T.x + 4, -26], [T.x + 44, -26], [T.x + 4, 13], [T.x + 44, 13]], 48),
      S(k.cylinder(x, -12, 9, 48, 5, P, 48, 0.5), { tone: "hi", crease: "lo" })];
    const ticks = k.radialTicks(x, -12, 7.6, 20, 5, 53, [1, 2], P, -2.2, 4.4);
    back.push(L(ticks.minor, { tone: "lo" }), L(ticks.major, { tone: "mid" }), L(k.ring(x, -12, 1.1, 53, P, 12), { tone: "mid" }));
    if (s.engrave) back.push(k.faceTextSvg(k.topMatrix([x, -7.2], 53, P, "x"), engrave(s.engrave).slice(0, 8), { size: 1.9, tone: "lo", anchor: "middle" }));
    const front = [T.x + 1, T.x + T.w - 5].map((px) => S(slab({ x: px, y: 12, w: 4, d: 4, r: 0.8 }, 0, 44, 2, 0.3), { tone: "mid" })).join("");
    return { back: back.join(""), over: `<path data-move="needle-${i}" data-cx="${x}" class="iso-line" data-tone="lit" data-free="end" d="${needleOf(x, 0.1)}" style="stroke-width:0.9"/>`, front, anchor: [x, -12, 53] };
  },
  sieve: (x, i, s) => {
    const bin = { x: x - 14, y: 22, w: 28, d: 20, r: 1.5 };
    const back = [S(slab({ x: x - 16, y: -36, w: 32, d: 10, r: 1.2 }, 0, 26, 3, 0.6), { tone: "mid" }),
      S(slab({ x: x - 14, y: -26, w: 28, d: 22, r: 1.5 }, 22, 3, 3, 0.4), { tone: "mid" }),
      D(k.dotGrid(x - 10, -22, 6, 4, 4, 25, P), { size: 0.55, tone: "lo" })];
    const front = [S(slab(bin, 0, 12, 3, 0.6), { tone: "mid" }), S(slab(k.insetPlan(bin, 2.4), 9, 3, 3, 0), { tone: "lo", crease: "none" })];
    for (const [dx, dy] of [[-6, -3], [3, 2]]) front.push(S(slab({ x: x + dx - 3, y: 32 + dy - 3, w: 6, d: 6, r: 0.6 }, 12, 4, 2, 0.3), { tone: "hi" }));
    if (s.engrave) front.push(k.faceTextSvg(k.sideMatrix([x, 42, 4], 4, P, "right"), engrave(s.engrave).slice(0, 8), { size: 3, tone: "lo", anchor: "middle" }));
    return { back: back.join(""), front: front.join(""), anchor: [x, -15, 25] };
  },
  vault: (x, i, s) => {
    const V = { x: x - 26, y: -48, w: 52, d: 30, r: 2 };
    const back = [S(slab(V, 0, 50, 4, 1), { tone: "mid" }), L(k.sideSeam(V, 6, P, 4) + k.sideSeam(V, 44, P, 4), { tone: "lo" }),
      S(slab({ x: V.x, y: V.y, w: V.w, d: 66, r: 2 }, 50, 5, 4, 0.8), { tone: "mid" })];
    const n = Math.max(1, Math.min(4, Number(s.bolts) || 4));
    for (let j = 0; j < n; j++) {
      const bx = x - 6 * (n - 1) + 12 * j;
      back.push(S(k.cylinder(bx, -40, 3.6, 55, 4, P, 20), { tone: "hi", crease: "lo" }), L(k.knurl(bx, -40, 3.6, 55, 59, 14, P), { tone: "lo" }));
    }
    back.push(screws([[V.x + 4, 14], [V.x + V.w - 4, 14]], 55));
    const front = [V.x + 1, V.x + V.w - 6].map((px) => S(slab({ x: px, y: 12, w: 5, d: 5, r: 1 }, 0, 50, 2, 0.3), { tone: "mid" })).join("")
      + S(k.cylinder(V.x + V.w - 3.5, 17, 2.2, 40, 2.4, P, 16), { tone: "lo" });
    return { back: back.join(""), front, anchor: [x, -40, 59] };
  },
  press: (x, i) => {
    const back = [S(slab({ x: x - 12, y: -44, w: 24, d: 18, r: 1.5 }, 0, 8, 3, 0.6), { tone: "mid" }),
      screws([[x - 9, -41], [x + 9, -41], [x - 9, -29], [x + 9, -29]], 8),
      S(slab({ x: x - 5, y: -40, w: 10, d: 10, r: 1 }, 8, 72, 2, 0.5), { tone: "mid" }),
      S(slab({ x: x - 8, y: -42, w: 16, d: 48, r: 1.5 }, 72, 10, 3, 0.6), { tone: "mid" })];
    const head = [S(k.cylinder(x, 0, 2.4, 36, 36, P, 16), { tone: "mid", crease: "none" }),
      S(slab({ x: x - 9, y: -9, w: 18, d: 18, r: 1.5 }, 26, 10, 3, 0.6), { tone: "hi", crease: "lo" }),
      L(k.sideSeam({ x: x - 9, y: -9, w: 18, d: 18, r: 1.5 }, 30, P, 3), { tone: "lo" }),
      S(slab({ x: x - 7, y: -7, w: 14, d: 14, r: 1 }, 23, 3, 2, 0), { tone: "mid" })];
    return { back: back.join(""), over: `<g data-move="press-${i}">${head.join("")}</g>`, anchor: [x, -18, 82] };
  },
  tray: (x, i, s) => {
    const tray = { x: x - 18, y: 18, w: 36, d: 24, r: 1.5 };
    const front = [S(slab(tray, 0, 6, 3, 0.6), { tone: "mid" }), S(slab(k.insetPlan(tray, 2.2), 4, 2, 3, 0), { tone: "lo", crease: "none" })];
    for (const [dx, dy, dz] of [[-9, -5, 6], [0, -5, 6], [9, -5, 6], [-4.5, 5, 6], [4.5, 5, 6], [-4.5, -5, 12]]) {
      front.push(S(slab({ x: x + dx - 3.5, y: 30 + dy - 3.5, w: 7, d: 7, r: 0.6 }, dz, 6, 2, 0.3), { tone: "hi" }));
    }
    if (s.engrave) front.push(k.faceTextSvg(k.sideMatrix([x, 42, 2.6], 2.6, P, "right"), engrave(s.engrave), { size: 2.4, tone: "lo", anchor: "middle" }));
    const back = [S(slab({ x: x - 16, y: -46, w: 32, d: 22, r: 1.5 }, 0, 18, 3, 0.6), { tone: "mid" }),
      S(slab({ x: x - 14, y: -44, w: 28, d: 18, r: 1.2 }, 18, 1.2, 3, 0), { tone: "lo", crease: "none" })];
    for (let j = 0; j < 4; j++) back.push(L(k.lineOnTop([x - 10, -40 + j * 3.6], [x + (j === 3 ? 2 : 10), -40 + j * 3.6], 19.2, P), { tone: "lo", free: true }));
    back.push(S(k.cylinder(x + 12, -16, 2, 0, 30, P, 16), { tone: "mid", crease: "none" }),
      S(k.cylinder(x + 4, -16, 7, 30, 3, P, 40, 0.4), { tone: "hi", crease: "lo" }), L(k.ring(x + 4, -16, 5.2, 33, P, 40), { tone: "lo" }));
    return { back: back.join(""), front: front.join(""), anchor: [x, -35, 19] };
  },
};
function needleOf(x, v) {
  const a = -2.2 + 4.4 * v;
  return k.lineOnTop([x, -12], [x + Math.sin(a) * 6.6, -12 - Math.cos(a) * 6.6], 53.2, P);
}

const tr = (v) => k.translateAlong(P, v);
const lineMode = LAYOUT === "line";
const parts = ST.map((s, i) => KIND[s.kind](lineMode ? SX[i] : 0, i, s));
const NX = ST.map((_, i) => (lineMode ? SX[i] : 0));
// token stop for each station, and the path (leg) the token takes to reach it
const STOP = ST.map((_, i) => (lineMode ? [SX[i], 0, 0] : POS[i]));
const START = lineMode ? [BELT.x + 10, 0, 0]
  : LAYOUT === "stack" ? [-LIFT_X - 30, 0, 0]
  : LAYOUT === "hub" ? [-60, 60, 0]
  : STOP.length > 1 ? STOP[N - 1].map((v, j) => Math.round(v + (STOP[0][j] - v) * 0.55)) : [-60, 0, 0];
const LEGS = STOP.map((cur, i) => {
  const prev = i ? STOP[i - 1] : START;
  if (LAYOUT === "stack" && i) return [prev, [LIFT_X, 0, prev[2]], [LIFT_X, 0, cur[2]], cur];
  if (LAYOUT === "hub" && i > 1) return [prev, STOP[0], cur];
  return [prev, cur];
});

function floor() {
  if (lineMode) return bench();
  const out = [];
  const B = { x: BOUND.x0, y: BOUND.y0, w: BOUND.x1 - BOUND.x0, d: BOUND.y1 - BOUND.y0, r: 10 };
  const base = LAYOUT === "stack" ? { x: -LIFT_X - 50, y: -62, w: 2 * LIFT_X + 100, d: 116, r: 8 } : B;
  out.push(`<path class="iso-halo" d="${k.haloOf(base, -BENCH_H, BENCH_H, P)}"/>`);
  out.push(S(slab(base, -BENCH_H, BENCH_H, 8, 1.4), { tone: "mid" }));
  out.push(L(k.planOutline(k.insetPlan(base, 5), 0, P, 8), { tone: "lo" }));
  out.push(screws(k.corners(base, 10), 0, "mid"));
  if (spec.plate) {
    const plate = { x: base.x + 10, y: base.y + base.d - 24, w: 34, d: 16, r: 1.5 };
    out.push(S(slab(plate, 0, 0.8, 3, 0.3), { tone: "mid" }));
    out.push(k.faceTextSvg(k.topMatrix([plate.x + 17, plate.y + 9.4], 0.8, P, "x"), engrave(spec.plate).slice(0, 8), { size: 3.4, tone: "hi", anchor: "middle" }));
  }
  return out.join("");
}
const rail = (a, b, z) => {
  const dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy) || 1, nx = (-dy / len) * 9, ny = (dx / len) * 9;
  return L(k.lineOnTop([a[0] + nx, a[1] + ny], [b[0] + nx, b[1] + ny], z, P) + k.lineOnTop([a[0] - nx, a[1] - ny], [b[0] - nx, b[1] - ny], z, P), { tone: "mid" })
    + L(k.lineOnTop([a[0], a[1]], [b[0], b[1]], z, P), { tone: "faint" });
};
function track() {
  if (lineMode) return belt();
  const out = [];
  if (LAYOUT === "loop") STOP.forEach((p, i) => out.push(rail(p, STOP[(i + 1) % N], 0.6)));
  if (LAYOUT === "hub") STOP.slice(1).forEach((p) => out.push(rail(STOP[0], p, 0.6)));
  if (LAYOUT === "stack") {
    for (const y of [-8, 8]) out.push(S(k.cylinder(LIFT_X, y, 2.2, 0, (N - 1) * LEVEL + 20, P, 16), { tone: "mid", crease: "none" }));
    out.push(L(k.lineOnTop([START[0], 0], [LIFT_X, 0], 0.6, P), { tone: "mid" }));
  }
  return out.join("");
}
function shelf(i) {
  if (LAYOUT !== "stack") return "";
  const sh = { x: -LIFT_X - 40, y: -60, w: 2 * LIFT_X + 80, d: 112, r: 6 };
  const z = POS[i][2];
  let out = i ? S(slab(sh, z - 5, 5, 6, 1), { tone: "mid" }) + L(k.planOutline(k.insetPlan(sh, 4), z, P, 6), { tone: "lo" }) : "";
  out += L(k.lineOnTop([-30, 0], [LIFT_X, 0], z + 0.6, P), { tone: "faint" });
  return out;
}
const placed = (i, html) => (html ? `<g data-st="${i}"${lineMode ? "" : ` transform="${tr(POS[i])}"`}>${html}</g>` : "");
const order = ST.map((_, i) => i).sort((a, b) => (LAYOUT === "stack" ? POS[a][2] - POS[b][2] : lineMode ? 0 : k.depthOf(POS[a], P) - k.depthOf(POS[b], P)));
const p0 = { x: -TOK, y: -TOK, w: 2 * TOK, d: 2 * TOK, r: 1 };
const token = S(slab(p0, BELT_Z, 2 * TOK - 2, 2, 0.5), { tone: "hi", lit: true, crease: "lo" })
  + L(k.planOutline(k.insetPlan(p0, 2), BELT_Z + 2 * TOK - 2, P, 2), { tone: "lo" });
const shift = (v, by) => [v[0] + by[0], v[1] + by[1], v[2] + by[2]];
const ANCHORS = parts.map((p, i) => (lineMode ? p.anchor : shift(p.anchor, POS[i])));
const LEGIDX = LEGS.map((leg) => leg.map((v) => { ANCHORS.push([v[0], v[1], v[2] + BELT_Z]); return ANCHORS.length - 1; }));

const svg = k.figureSvg({
  width: WIDTH, height: HEIGHT,
  label: `A ${LAYOUT} machine with stations: ` + ST.map((s, i) => `${i + 1} ${s.name || s.kind} (${s.kind})`).join(", "),
  body: [
    `<g data-st="base">${floor()}</g>`,
    `<g data-st="base">${track()}</g>`,
    ...order.map((i) => `<g data-st="base">${shelf(i)}</g>` + placed(i, (parts[i].back || "") + (parts[i].under || ""))),
    `<g data-part="token" transform="${tr(START)}">${token}</g>`,
    ...order.map((i) => placed(i, (parts[i].over || "") + (parts[i].front || ""))),
    ANCHORS.map(([x, y, z], i) => { const [sx, sy] = at([x, y, z]); return `<circle data-anchor="${i}" cx="${sx}" cy="${sy}" r="0.01" fill="none"/>`; }).join(""),
  ],
});

const live = `
const P = ${JSON.stringify(P)};
const NX = ${JSON.stringify(NX)};
const KINDS = ${JSON.stringify(ST.map((s) => s.kind))};
const tokenEl = document.querySelector('[data-part="token"]');
const bump = (p) => Math.sin(Math.PI * Math.min(1, Math.max(0, (p - 0.15) / 0.6)));
const needleOf = ${needleOf.toString().replace("k.lineOnTop", "lineOnTop")};
window.__draw = (x, y, z, s, p, moving) => {
  tokenEl.setAttribute("transform", translateAlong(P, [x, y, z]));
  KINDS.forEach((kind, i) => {
    const b = !moving && i === s ? bump(p) : 0;
    const el = document.querySelector('[data-move$="-' + i + '"]');
    if (!el) return;
    if (kind === "cabinet") el.setAttribute("transform", translateAlong(P, [0, 14 * b, 0]));
    if (kind === "press") el.setAttribute("transform", translateAlong(P, [0, 0, -4 * b]));
    if (kind === "chamber") el.setAttribute("d", needleOf(NX[i], 0.1 + 0.75 * b));
  });
  tokenEl.style.opacity = s === KINDS.length - 1 && p > 0.85 && !moving ? String(1 - (p - 0.85) / 0.15) : "1";
};
window.__LEGS = ${JSON.stringify(LEGS)}; window.__LEGIDX = ${JSON.stringify(LEGIDX)}; window.__START = ${JSON.stringify(START)};
window.__draw(${START.join(",")}, 0, 0, true);
`;

const mixc = (c, p) => `color-mix(in srgb, ${c} ${p}%, #000)`;
const tint = (sel, c) => `${sel}{--anatomy-hi:${c};--anatomy-mid:${mixc(c, 72)};--anatomy-lo:${mixc(c, 46)};--anatomy-faint:${mixc(c, 26)};--anatomy-lit:${c};--anatomy-top:${mixc(c, 30)};--anatomy-face:${mixc(c, 20)};--anatomy-shade-0:${mixc(c, 10)};--anatomy-shade-1:${mixc(c, 14)};--anatomy-shade-2:${mixc(c, 18)};--anatomy-shade-3:${mixc(c, 23)};--anatomy-dot:${c}}`;
const css = `<style>
.iso{--anatomy-card:#000;--anatomy-page:#000;--anatomy-halo:#000}
body{background:#000!important}.iso-plate{background:#000!important;box-shadow:none!important}
.iso-plate-corner,.iso-keys,.iso-caption,figcaption{visibility:hidden!important}
${tint('[data-st="base"]', "#64748b")}
${ST.map((_, i) => tint(`[data-st="${i}"]`, COLS[i % COLS.length])).join("\n")}
</style>`;
const body = k.plateHtml({ fig: "", title: "", hint: "", readout: "", keys: [], caption: "",
  body: `<div class="iso-stage">${svg}</div>` });
writeFileSync(outPath, k.pageHtml({ title: "Machine", theme: "dark", body: css + body, script: kitScript() + live, width: 960 }));
console.log("wrote", outPath, LAYOUT, "stations", N);
