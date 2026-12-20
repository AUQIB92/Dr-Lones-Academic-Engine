"""ThreeJSRenderer: optional advanced-3D layer (Python orchestrates, browser captures).

Pipeline: Scene IR -> outdir/scene.html (+ vendored three.module.js)
  -> headless Chromium via Playwright (software WebGL) -> frames/ -> ffmpeg
  -> mp4. Offline and deterministic: three.js r160 is vendored, layout is
seeded by scene_id. Missing capture deps yield an explicit fallback
decision instead of a silent downgrade.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .base import RenderResult, Renderer
from .presets import quality_preset

_LIB = Path(__file__).with_name("threejs_lib.js")
_VENDOR = Path(__file__).with_name("three_vendor") / "three.module.js"

_ROLE_COLORS = {
    "prover": 0x4C9AFF, "verifier": 0x57D9A3, "artifact": 0xFFC857,
    "subject": 0x4C9AFF,
}

#: Per-type colors so content-derived entities read distinctly.
_TYPE_COLORS = {
    "gravity_well": 0x23233A, "photon": 0xFFE66D, "trajectory": 0xFFD166,
    "grid": 0x4C9AFF, "chamber": 0x95D5B2, "observer": 0xF4F1DE,
    "orbiter": 0x57D9A3, "marker": 0xEF476F, "particle_field": 0xFFD166,
}

#: Object type -> JS builder function (unknown types use addNode).
_TYPE_BUILDERS = {
    "gravity_well": "addWell", "photon": "addPhoton",
    "trajectory": "addTrajectory", "grid": "addGrid",
    "chamber": "addChamber", "observer": "addObserver",
    "orbiter": "addOrbiter", "marker": "addMarker",
    "particle_field": "addFieldAnchor",
}


def _seed(scene_id: str) -> int:
    return int(hashlib.sha256(scene_id.encode()).hexdigest()[:8], 16)


def build_threejs_project(scene: Any, outdir: Path, width: int = 1920,
                          height: int = 1080, fps: int = 30) -> list[Path]:
    """Deterministically emit scene.html + scene.json (+ vendored three.js)."""
    outdir.mkdir(parents=True, exist_ok=True)
    data = scene.to_dict()
    (outdir / "scene.json").write_text(json.dumps(data, indent=2, sort_keys=True),
                                       encoding="utf-8")
    shutil.copy2(_LIB, outdir / "threejs_lib.js")
    shutil.copy2(_VENDOR, outdir / "three.module.js")
    duration = float(scene.duration or 1.0)
    camera = data.get("camera", {"type": "static"})
    seed = _seed(scene.scene_id)
    objects = list(data.get("objects", []))
    n = max(1, len(objects))
    # Seeded per-scene layout: identical object skeletons used to land on
    # identical coordinates for every section, producing near-identical
    # videos. Slots spread nodes horizontally with a deterministic
    # scene-seeded rotation/offset so each section composes differently.
    order = list(range(n))
    rot = seed % max(1, n)
    order = order[rot:] + order[:rot]
    slots: dict[str, tuple[float, float, float]] = {}
    for pos, i in enumerate(order):
        x = (pos - (n - 1) / 2) * 3.4 + ((seed >> (pos * 3)) % 5 - 2) * 0.22
        y = 0.2 + ((seed >> (pos * 2 + 1)) % 3 - 1) * 0.55
        z = -((seed >> (pos + 4)) % 3) * 0.7
        slots[objects[i]["id"]] = (round(x, 3), round(y, 3), round(z, 3))
    objs = []
    for o in objects:
        color = _TYPE_COLORS.get(o.get("type", ""),
                                 _ROLE_COLORS.get(o.get("role", ""), 0x8899BB))
        oid = json.dumps(o["id"])
        label = json.dumps(o.get("label") or o["id"])
        x, y, z = slots[o["id"]]
        builder = _TYPE_BUILDERS.get(o.get("type", ""), "addNode")
        objs.append(f"      {builder}({oid}, {x}, {y}, {z}, {hex(color)}, {label});")
    flows = []
    for a in data.get("animations", []):
        d = a.get("detail", {})
        if a.get("type") in ("particle_flow", "signal") and d.get("from") and d.get("to"):
            flows.append(
                f"      addFlow({json.dumps(d['from'])}, {json.dumps(d['to'])}, "
                f"{float(a.get('start', 0))}, {float(a.get('end', duration))});")
    html = """<!doctype html>
<html><head><meta charset="utf-8"><title>SCENE_ID</title>
<style>html,body{margin:0;background:#05070d;overflow:hidden}#c{width:Wpx;height:Hpx;display:block}</style>
</head><body><canvas id="c" width="W" height="H"></canvas>
<script type="module">
import * as THREE from './three.module.js';
const SEED = SEEDVAL;
function rng() { SEED_V = (SEED_V * 1664525 + 1013904223) >>> 0; return SEED_V / 4294967296; }
let SEED_V = SEED;
const renderer = new THREE.WebGLRenderer({ canvas: document.getElementById('c'), antialias: true });
renderer.setSize(W, H);
// Film-like tone response. Without this, a bright key light clips to flat white
// and every material reads as plastic. ACESFilmic is three's filmic curve and
// costs nothing at render time. Verified to apply under the software WebGL
// (swiftshader) this pipeline uses.
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.0;
const view = new THREE.Scene();
view.background = new THREE.Color(0x05070d);
view.fog = new THREE.FogExp2(0x05070d, 0.012);
const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 1000);
const key = new THREE.DirectionalLight(0xffffff, 1.6); key.position.set(4, 6, 6); view.add(key);
const rim = new THREE.DirectionalLight(0x88aaff, 0.9); rim.position.set(-5, 2, -4); view.add(rim);
view.add(new THREE.AmbientLight(0x8fa3c7, 0.7));

// Image-based lighting. The materials below are MeshStandardMaterial with real
// metalness, and a metallic surface is DARKNESS without something to reflect --
// a directional light alone gives one hard highlight. An environment map is the
// single biggest realism win available here, and it costs no API calls.
//
// Built procedurally from a small equirect gradient through PMREMGenerator, so
// there is no HDRI asset to vendor, download, or license. Verified on this
// toolchain: pmrem.fromEquirectangular() succeeds and a metalness:1.0 sphere
// renders non-black under swiftshader (centre pixel 24,33,90 before grading).
try {
  const pmrem = new THREE.PMREMGenerator(renderer);
  const EW = 64, EH = 32;
  const data = new Uint8Array(EW * EH * 4);
  for (let y = 0; y < EH; y++) {
    for (let x = 0; x < EW; x++) {
      const i = (y * EW + x) * 4;
      // Cool sky above, warm floor below: gives metals a two-tone reflection
      // instead of a uniform wash.
      const t = y / (EH - 1);
      data[i]     = Math.round(150 + 80 * Math.sin(x / 8) - 60 * t);
      data[i + 1] = Math.round(160 + 60 * Math.sin(y / 4) - 40 * t);
      data[i + 2] = Math.round(190 - 90 * t);
      data[i + 3] = 255;
    }
  }
  const envTex = new THREE.DataTexture(data, EW, EH, THREE.RGBAFormat);
  envTex.mapping = THREE.EquirectangularReflectionMapping;
  envTex.colorSpace = THREE.SRGBColorSpace;
  envTex.needsUpdate = true;
  view.environment = pmrem.fromEquirectangular(envTex).texture;
} catch (e) {
  // A missing environment must degrade to the old flat-lit look, never fail the
  // render: the lights above still make every object visible.
  window.__p2r_envError = String(e);
}
const group = new THREE.Group(); view.add(group);
const nodes = {};
function addLabel(text, x, y, z, color) {
  const cv = document.createElement('canvas'); cv.width = 512; cv.height = 128;
  const g = cv.getContext('2d');
  g.font = '600 44px sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.shadowColor = 'rgba(0,0,0,0.9)'; g.shadowBlur = 10;
  g.fillStyle = '#eef2ff';
  const s = String(text).slice(0, 42);
  g.fillText(s, 256, 64);
  const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace;
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false }));
  sp.scale.set(2.6, 0.65, 1); sp.position.set(x, y, z);
  group.add(sp); return sp;
}
function addShell(id, pos, r, color) {
  const shell = new THREE.Mesh(new THREE.SphereGeometry(r, 24, 16),
    new THREE.MeshBasicMaterial({ color, wireframe: true, transparent: true, opacity: 0.25 }));
  shell.position.copy(pos); group.add(shell); nodes[id + ':shell'] = shell;
}
function addNode(id, x, y, z, color, label) {
  const mat = new THREE.MeshStandardMaterial({ color, roughness: 0.3, metalness: 0.45 });
  const m = new THREE.Mesh(new THREE.SphereGeometry(1.0, 48, 32), mat);
  m.position.set(x, y, z); group.add(m); nodes[id] = m;
  addShell(id, m.position, 1.25, color);
  addLabel(label, x, y + 1.75, z, color);
}
function addWell(id, x, y, z, color, label) {
  const m = new THREE.Mesh(new THREE.SphereGeometry(1.35, 48, 32),
    new THREE.MeshStandardMaterial({ color: 0x0b0b18, roughness: 0.9, metalness: 0.1 }));
  m.position.set(x, y, z); group.add(m); nodes[id] = m;
  const disk = new THREE.Mesh(new THREE.TorusGeometry(2.1, 0.22, 16, 72),
    new THREE.MeshStandardMaterial({ color: 0xFF9F1C, emissive: 0xFF7B00, emissiveIntensity: 1.1, roughness: 0.4 }));
  disk.rotation.x = Math.PI / 2.25; disk.position.copy(m.position); group.add(disk);
  addLabel(label, x, y + 2.1, z, color);
}
function addPhoton(id, x, y, z, color, label) {
  const m = new THREE.Mesh(new THREE.SphereGeometry(0.3, 24, 18),
    new THREE.MeshBasicMaterial({ color }));
  m.position.set(x, y, z); group.add(m); nodes[id] = m;
  addLabel(label, x, y + 0.95, z, color);
}
function addTrajectory(id, x, y, z, color, label) {
  const a = new THREE.Vector3(x - 2.2, y + 0.9, z);
  const b = new THREE.Vector3(x, y - 0.55, z);
  const c = new THREE.Vector3(x + 2.2, y + 0.9, z);
  const curve = new THREE.QuadraticBezierCurve3(a, b, c);
  const tube = new THREE.Mesh(new THREE.TubeGeometry(curve, 40, 0.07, 8, false),
    new THREE.MeshBasicMaterial({ color }));
  group.add(tube);
  const anchor = new THREE.Object3D(); anchor.position.set(x, y, z);
  group.add(anchor); nodes[id] = anchor;
  addLabel(label, x, y + 1.75, z, color);
}
function addGrid(id, x, y, z, color, label) {
  const geo = new THREE.PlaneGeometry(7.5, 4.5, 20, 12);
  const pos = geo.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const px = pos.getX(i), py = pos.getY(i);
    pos.setZ(i, -Math.exp(-(px * px + py * py) / 9) * 1.1);
  }
  geo.computeVertexNormals();
  const m = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color, wireframe: true, transparent: true, opacity: 0.55 }));
  m.rotation.x = -Math.PI / 3; m.position.set(x, y - 0.6, z - 0.5);
  group.add(m); nodes[id] = m;
  addLabel(label, x, y + 1.5, z, color);
}
const chambers = [];
function addChamber(id, x, y, z, color, label) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(2.0, 2.0, 2.0),
    new THREE.MeshStandardMaterial({ color, transparent: true, opacity: 0.28, roughness: 0.6 }));
  m.position.set(x, y, z); group.add(m); nodes[id] = m; chambers.push(m);
  const edges = new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry),
    new THREE.LineBasicMaterial({ color }));
  edges.position.copy(m.position); group.add(edges);
  addLabel(label, x, y + 1.7, z, color);
}
function addObserver(id, x, y, z, color, label) {
  const m = new THREE.Mesh(new THREE.OctahedronGeometry(0.55),
    new THREE.MeshStandardMaterial({ color, roughness: 0.35, metalness: 0.5 }));
  m.position.set(x, y, z); group.add(m); nodes[id] = m;
  addLabel(label, x, y + 1.3, z, color);
}
function addOrbiter(id, x, y, z, color, label) {
  const m = new THREE.Mesh(new THREE.SphereGeometry(0.55, 32, 24),
    new THREE.MeshStandardMaterial({ color, roughness: 0.4, metalness: 0.4 }));
  m.position.set(x, y, z); group.add(m); nodes[id] = m;
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.95, 0.06, 10, 48),
    new THREE.MeshBasicMaterial({ color }));
  ring.rotation.x = Math.PI / 2.5; ring.position.copy(m.position); group.add(ring);
  addLabel(label, x, y + 1.45, z, color);
}
function addMarker(id, x, y, z, color, label) {
  const m = new THREE.Mesh(new THREE.TorusGeometry(0.45, 0.1, 12, 32),
    new THREE.MeshBasicMaterial({ color }));
  m.position.set(x, y, z); group.add(m); nodes[id] = m;
  addLabel(label, x, y + 1.2, z, color);
}
function addFieldAnchor(id, x, y, z, color, label) {
  const anchor = new THREE.Object3D(); anchor.position.set(x, y, z);
  group.add(anchor); nodes[id] = anchor;
  const halo = new THREE.Mesh(new THREE.IcosahedronGeometry(0.8, 1),
    new THREE.MeshBasicMaterial({ color, wireframe: true, transparent: true, opacity: 0.3 }));
  halo.position.copy(anchor.position); group.add(halo);
}
const flows = [];
function addFlow(from, to, start, end) { flows.push({ from, to, start, end }); }
const flowPts = new THREE.Points(
  new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(new Float32Array(600 * 3), 3)),
  new THREE.PointsMaterial({ color: 0xFFD166, size: 0.07 }));
flowPts.frustumCulled = false; view.add(flowPts);
OBJECTS
FLOWS
function ease(u) { u = Math.min(1, Math.max(0, u)); return u < 0.5 ? 2*u*u : 1 - Math.pow(-2*u+2, 2)/2; }
function renderFrame(t) {
  const D = DUR;
  // Resting heartbeat (~72 bpm): chamber meshes visibly pump.
  const beat = Math.pow(Math.max(0, Math.sin(t * 7.54)), 3);
  for (const c of chambers) { const s = 1 + beat * 0.1; c.scale.set(s, s, s); }
  for (const f of flows) {
    const a = nodes[f.from], b = nodes[f.to];
    if (!a || !b) continue;
    const u = Math.min(1, Math.max(0, (t - f.start) / Math.max(f.end - f.start, 1e-3)));
    const pos = flowPts.geometry.attributes.position.array;
    for (let i = 0; i < 200; i++) {
      const p = (u * 1.2 - i / 200 * 0.35 + 1) % 1;
      const k = Math.max(0, Math.min(1, p));
      pos[i*3] = a.position.x + (b.position.x - a.position.x) * k;
      pos[i*3+1] = a.position.y + (b.position.y - a.position.y) * k + Math.sin(k * Math.PI) * 0.5;
      pos[i*3+2] = 0.6;
    }
    flowPts.geometry.attributes.position.needsUpdate = true;
  }
  const B = BEHAVIOR, T = TARGET;
  const u = ease(t / D);
  const cx = camera.position;
  if (B === 'slow_orbit' || B === 'orbit') {
    const ang = -0.6 + u * 1.2;
    cx.set(Math.sin(ang) * 5.5, 1.0 + u * 0.8, Math.cos(ang) * 5.5);
  } else if (B === 'push_in') { cx.set(0, 0.9, 7 - u * 3); }
  else if (B === 'pull_out') { cx.set(0, 1.0, 3.5 + u * 3.5); }
  else if (B === 'dolly' || B === 'arc') { cx.set(-4.5 + u * 9, 1.0, 5); }
  else if (B === 'fly_through') { cx.set(0, 0.6, 6 - u * 7); }
  else { cx.set(0, 1.0, 5.5); }
  camera.lookAt(0, 0.2, 0);
  renderer.render(view, camera);
}
window.__p2r = { renderFrame, duration: DUR };
renderer.render(view, camera);
</script></body></html>"""
    html = (html.replace("SCENE_ID", scene.scene_id)
            .replace("Wpx", f"{width}px").replace("Hpx", f"{height}px")
            .replace('width="W"', f'width="{width}"').replace('height="H"', f'height="{height}"')
            .replace("SEEDVAL", str(_seed(scene.scene_id)))
            .replace("W, H", f"{width}, {height}").replace("W / H", f"{width} / {height}")
            .replace("OBJECTS", "\n".join(objs)).replace("FLOWS", "\n".join(flows))
            .replace("DUR", repr(duration))
            .replace("BEHAVIOR", json.dumps(camera.get("type", "static")))
            .replace("TARGET", json.dumps(camera.get("target", ""))))
    (outdir / "scene.html").write_text(html, encoding="utf-8")
    return [outdir / "scene.json", outdir / "threejs_lib.js",
            outdir / "three.module.js", outdir / "scene.html"]


def capture_frames(project_dir: Path, frames_dir: Path,
                   width: int, height: int, fps: int,
                   duration: float) -> int:
    """Screenshot scene.html frame-by-frame via headless Chromium.

    Served over loopback HTTP: ES-module imports are blocked by CORS on
    file://, so an ephemeral threaded server wraps the project dir.
    """
    import functools
    import threading
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    from playwright.sync_api import sync_playwright
    frames_dir.mkdir(parents=True, exist_ok=True)
    total = max(1, round(duration * fps))
    handler = functools.partial(SimpleHTTPRequestHandler,
                                directory=str(project_dir.resolve()))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    js_errors: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = browser.new_page(viewport={"width": width, "height": height})
            page.on("pageerror", lambda exc: js_errors.append(str(exc)[:500]))
            page.goto(f"http://127.0.0.1:{port}/scene.html")
            page.wait_for_function("window.__p2r !== undefined", timeout=30000)
            # Atlas pages fetch + decompress mesh chunks asynchronously;
            # __p2r.ready resolves when geometry is on stage. Plain
            # primitive pages expose no ready promise: the expression
            # below then resolves immediately.
            page.evaluate("window.__p2r.ready ? window.__p2r.ready : true")
            for i in range(total):
                t = min(duration, i / fps)
                page.evaluate(f"window.__p2r.renderFrame({t!r})")
                page.screenshot(path=str(frames_dir / f"f{i:05d}.png"))
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)
    if js_errors:
        raise RuntimeError(f"scene JS errors: {js_errors[0]}")
    return total


def encode_frames(frames_dir: Path, out: Path, fps: int) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-v", "error", "-framerate", str(fps),
           "-i", str(frames_dir / "f%05d.png"),
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
           str(out)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg frame encode failed: {proc.stderr[-2000:]}")


class ThreeJSRenderer(Renderer):
    name = "threejs"

    def preflight(self, scene: Any) -> list[str]:
        from prompt2render.scene_ir import preflight as _preflight
        errors = list(_preflight(scene).errors)
        if shutil.which("ffmpeg") is None:
            errors.append("ffmpeg not found on PATH (required to encode frames)")
        try:
            import playwright  # noqa: F401
        except Exception:
            errors.append("playwright package missing (pip install playwright; "
                          "playwright install chromium)")
        return errors

    def validate(self, scene: Any) -> list[str]:
        from prompt2render.scene_ir import preflight as _preflight
        return list(_preflight(scene, check_tools=False).errors)

    def render(self, scene: Any, out: Path, **opts: Any) -> RenderResult:
        t0 = time.time()
        preset = quality_preset(str(opts.get("quality", "production")))
        errors = self.preflight(scene)
        if errors:
            return RenderResult(ok=False, requested_renderer="threejs",
                                selected_renderer="threejs", errors=errors,
                                fallback_reason="; ".join(errors),
                                duration=float(scene.duration or 0.0))
        from prompt2render import cfg as _cfgwd
        safe_id = _cfgwd.safe_path_component(scene.scene_id)
        workdir = Path(opts.get("workdir", out.parent / f".p2r_{safe_id}_tj")).resolve()
        out = out.resolve() if not out.is_absolute() else out
        project = workdir / "project"
        build_threejs_project(scene, project, preset.width, preset.height, preset.fps)
        try:
            capture_frames(project, workdir / "frames", preset.width,
                           preset.height, preset.fps, float(scene.duration or 1.0))
            raw = workdir / "raw.mp4"
            encode_frames(workdir / "frames", raw, preset.fps)
        except Exception as exc:
            return RenderResult(ok=False, requested_renderer="threejs",
                                selected_renderer="threejs",
                                errors=[f"threejs capture failed: {exc}"[:2000]],
                                duration=float(scene.duration or 0.0))
        try:
            from prompt2render.visuals import normalise as _normalise
            _normalise(raw, out, float(scene.duration or 0.0))
        except Exception:
            shutil.copy2(raw, out)
        return RenderResult(ok=True, requested_renderer="threejs",
                            selected_renderer="threejs", outputs=[out],
                            duration=float(scene.duration or 0.0),
                            resolution=(preset.width, preset.height),
                            fps=preset.fps,
                            render_time_s=time.time() - t0)

    def export(self, scene: Any, outdir: Path, **opts: Any) -> list[Path]:
        preset = quality_preset(str(opts.get("quality", "production")))
        return build_threejs_project(scene, outdir, preset.width,
                                     preset.height, preset.fps)
