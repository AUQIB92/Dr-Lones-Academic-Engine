"""AtlasRenderer: real BodyParts3D meshes (via human-atlas) in our renderer.

Registered as the ``atlas`` backend: like ``threejs`` (offline three.js
project -> headless Chromium capture -> ffmpeg), but the stage is built
from real anatomy meshes instead of primitives, with a heartbeat pulse,
FMA labels, and flow particles.


Pipeline: assets/human-atlas/{atlas.json, body-N.bin.gz} (CC BY 4.0,
attribution in assets/human-atlas/ATTRIBUTION.md) -> outdir/scene.html
(+ vendored three.module.js + parts.json + needed chunks)
  -> headless Chromium via Playwright -> frames/ -> ffmpeg -> mp4.

The binary layout mirrors human-atlas' own loader (app/scene.tsx):
per part, positions are float32 x3 at ``positions``, normals are
normalized int16 x3 at ``normals``, indices are uint32 at ``indices``.
Units are meters, Y-up. Featured heart parts are individually
centered so the heartbeat pulse scales each about its own center.
"""
from __future__ import annotations

import gzip
import json
import re
import shutil
from pathlib import Path
from typing import Any

from .base import RenderResult, Renderer

ATLAS_DIR = Path(__file__).resolve().parent.parent.parent / "assets" / "human-atlas"

SYSTEM_COLORS = {
    "skeletal": 0xE2D9BA, "muscular": 0xA85B50, "cardiac": 0xB96760,
    "sensory": 0xB0C8CE, "arterial": 0xC05245, "venous": 0x527C9F,
    "nervous": 0xD8B565, "respiratory": 0xB98991, "digestive": 0xB8916B,
    "urinary": 0xB47961, "lymphatic": 0x879F7C, "endocrine": 0xC5A09A,
    "reproductive": 0xBDA098, "integumentary": 0xBA9B7D,
    "connective": 0xAEC3BB,
}

HEART_EXPLANATION = (
    "The heart is a muscular pump with four chambers. "
    "Its valves direct blood forward through the pulmonary "
    "and systemic circuits."
)

_VESSEL_RE = re.compile(
    r"aorta|pulmonary (artery|vein|trunk)|vena cava|coronary|papillary",
    re.IGNORECASE,
)

#: Brain structures whose names collide with heart terms yet ship with
#: system='cardiac' in the manifest (lateral/third/fourth ventricles,
#: interventricular foramen). Excluded from the heart cast.
_BRAIN_RE = re.compile(
    r"lateral ventricle|third ventricle|fourth ventricle|"
    r"interventricular foramen|telencephalon|diencephalon|choroid",
    re.IGNORECASE,
)


def load_atlas() -> dict[str, Any]:
    path = ATLAS_DIR / "atlas.json"
    if not path.exists():
        raise SystemExit(
            "[prompt2render] human-atlas data missing at "
            f"{ATLAS_DIR} — download atlas.json + body-*.bin.gz from "
            "https://github.com/ashemag/human-atlas (public/models) "
            "and preserve assets/human-atlas/ATTRIBUTION.md (CC BY 4.0)."
        )
    return json.loads(path.read_text(encoding="utf-8"))


def select_heart_parts(atlas: dict[str, Any]) -> list[dict[str, Any]]:
    """Featured pumping-heart cast: cardiac system + great vessels.

    Brain "ventricles" and other name collisions are excluded by
    restricting non-cardiac picks to arterial/venous/muscular systems.
    Deterministic: manifest order.
    """
    out = []
    for p in atlas["parts"]:
        name = p["name"] or ""
        if _BRAIN_RE.search(name):
            continue
        if p["system"] == "cardiac":
            out.append(p)
        elif p["system"] in ("arterial", "venous", "muscular") \
                and _VESSEL_RE.search(name):
            out.append(p)
    return out


#: Brain blood-supply vessels (cerebral/cerebellar/carotid/vertebral/
#: basilar/ophthalmic/choroidal). "Coronary sinus" is cardiac drainage,
#: not brain supply, so coronary names stay out of the brain cast.
_BRAIN_VESSEL_RE = re.compile(
    r"cerebral|cerebell|choroid|ophthalmic|carotid|basilar|vertebral|"
    r"meningeal|sinus|circle",
    re.IGNORECASE,
)

_CORONARY_RE = re.compile(r"coronary", re.IGNORECASE)


def select_brain_parts(atlas: dict[str, Any]) -> list[dict[str, Any]]:
    """Working-brain cast: nervous system + brain blood-supply vessels.

    Covers hemispheres/white matter, lobes, gyri, deep nuclei
    (thalamus, hippocampus, amygdala, ...), brainstem, the visual path
    (optic nerve/chiasm/tract), cerebellum, and the cerebral arteries
    that feed them. Deterministic: manifest order.
    """
    out = []
    for p in atlas["parts"]:
        name = p["name"] or ""
        if p["system"] == "nervous":
            out.append(p)
        elif p["system"] in ("arterial", "venous") \
                and _BRAIN_VESSEL_RE.search(name) \
                and not _CORONARY_RE.search(name):
            out.append(p)
    return out


#: Cast-inference vocabulary: brain wins only on strictly more hits so
#: heart topics (and everything else) keep the historical heart cast.
_BRAIN_CAST_TERMS = (
    "brain", "cerebral", "cerebellum", "cortex", "hippocampus",
    "amygdala", "thalamus", "corpus callosum", "brainstem", "neuron",
    "synapse", "hemisphere", "lobe",
)

_HEART_CAST_TERMS = (
    "heart", "cardiac", "aorta", "mitral", "valve", "atrium",
    "myocardium", "ventricle",
)


def infer_cast(scene: Any) -> str:
    """Choose the atlas cast ("brain" or "heart") from scene text."""
    hay = " ".join([
        str(getattr(getattr(scene, "pedagogy", None), "concept", "") or ""),
        str(getattr(getattr(scene, "narration", None), "text", "") or ""),
    ] + [str(getattr(o, "label", "") or "")
         for o in getattr(scene, "objects", []) or []]).lower()
    brain = sum(hay.count(t) for t in _BRAIN_CAST_TERMS)
    heart = sum(hay.count(t) for t in _HEART_CAST_TERMS)
    return "brain" if brain > heart else "heart"


def short_label(name: str) -> str:
    """Condense FMA names for on-screen labels ("Anterior leaflet of
    mitral valve" -> "mitral valve"). Full names stay in the manifest."""
    s = name or ""
    s = re.sub(
        r"\b(anterior|posterior|left|right|septal|lateral|medial)\b", "",
        s, flags=re.IGNORECASE)
    s = re.sub(r"\bleaflet of\b", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\bcusp of\b", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip(" -")
    return s[:44] or name


def _centers(parts: list[dict[str, Any]]) -> dict[str, list[float]]:
    centers = {}
    for p in parts:
        lo, hi = p["bounds"][0], p["bounds"][1]
        centers[p["id"]] = [(a + b) / 2 for a, b in zip(lo, hi)]
    return centers


def _scene_seed(scene_id: str) -> int:
    import hashlib as _hl
    return int(_hl.sha256(scene_id.encode()).hexdigest()[:8], 16)


#: Anatomy vocabulary scanned in narration to focus a section's
#: highlighted structures (multi-word names first, per cast).
ANATOMY_TERMS = (
    "vena cava", "pulmonary artery", "pulmonary vein", "pulmonary trunk",
    "aortic valve", "mitral valve", "tricuspid valve", "pulmonary valve",
    "corpus callosum", "cerebral hemisphere", "white matter",
    "cerebral artery", "optic nerve", "optic chiasm", "optic tract",
    "frontal lobe", "parietal lobe", "temporal lobe", "occipital lobe",
    "heart", "cardiac", "ventricle", "atrium", "atria", "valve", "mitral",
    "tricuspid", "aortic", "pulmonary", "aorta", "artery", "vein", "blood",
    "septum", "myocardium", "coronary",
    "brain", "cerebral", "cerebellum", "cortex", "hippocampus", "amygdala",
    "thalamus", "hypothalamus", "brainstem", "midbrain", "pons", "medulla",
    "hemisphere", "lobe", "gyrus", "fornix", "insula", "neuron", "synapse",
    "carotid", "vertebral", "basilar",
)


def anatomy_terms(text: str) -> list[str]:
    """Known anatomy terms present in free text (order: specific first)."""
    hay = str(text or "").lower()
    return [t for t in ANATOMY_TERMS if t in hay]


#: Words dropped from storyboard target names before mesh matching
#: (laterality is handled by showing both sides; it keeps "left X" and
#: "right X" lighting the pair instead of splitting them).
_BEAT_STOPWORDS = {"left", "right"}


def _scored_part_ids(target: str,
                       parts: list[dict[str, Any]]) -> list[tuple[float, str]]:
    """(overlap score, part id) for every FMA name matching a target.

    Score = matched words / target words (>= 0.5 kept), sorted by score
    then mesh size, deterministic. ``frontal_lobe`` lights frontal gyri
    and lobes; ``middle_artery`` lights the middle cerebral family plus
    the wider arterial tree.
    """
    words = [w for w in re.sub(r"[\W_]+", " ", str(target or "").lower()).split()
             if len(w) > 2 and w not in _BEAT_STOPWORDS]
    if not words:
        return []
    scored = []
    for p in parts:
        name = (p["name"] or "").lower()
        hits = sum(1 for w in words if w in name)
        if hits / len(words) >= 0.5:
            scored.append((hits / len(words), p["id"]))
    by_id = {p["id"]: p for p in parts}
    scored.sort(key=lambda t: (-t[0], -int(by_id[t[1]]["indexCount"]), t[1]))
    return scored


def match_part_ids(target: str, parts: list[dict[str, Any]],
                   limit: int = 14) -> list[str]:
    """Atlas part ids whose FMA names match a storyboard target name."""
    return [pid for _, pid in _scored_part_ids(target, parts)[:max(1, limit)]]


def _display_short(name: str) -> str:
    """On-screen label: condensed FMA name, leading-capitalized, <= 44."""
    short = short_label(name)[:44] or (name or "")[:44]
    return short[:1].upper() + short[1:] if short else short


def _beat_target_zoom(ids: list[str], parts: list[dict[str, Any]],
                      span: float) -> tuple[list[float], float]:
    """Camera target + zoom for one beat's part ids (mirrors the project
    framing: look at the beat anatomy, zoom past the vessel span)."""
    by_id = {p["id"]: p for p in parts}
    have = [by_id[i] for i in ids if i in by_id]
    if not have:
        return [], 1.0
    centers = _centers(have)
    pts = [centers[p["id"]] for p in have]
    target = [sum(c[i] for c in pts) / len(pts) for i in range(3)]
    solid = [p for p in have if p["system"] not in ("arterial", "venous")]
    pool = solid or have
    zc = [_centers([p])[p["id"]] for p in pool]
    zflo = [min(c[i] for c in zc) for i in range(3)]
    zfhi = [max(c[i] for c in zc) for i in range(3)]
    focus_span = max(
        max(b - a for a, b in zip(zflo, zfhi)),
        max(max(p["bounds"][1][i] - p["bounds"][0][i] for i in range(3))
            for p in pool),
    )
    zoom = min(1.0, max(0.35, (focus_span * 3.2) / (span * 2.6)))
    return target, zoom


def compute_beats(states: list[dict[str, Any]], sents: list[dict[str, Any]],
                  duration: float, cast: str = "brain",
                  max_labels: int = 4) -> list[dict[str, Any]]:
    """Per-state camera/spotlight beats synced to narration sentences.

    Each storyboard state becomes one beat: its motion targets resolve to
    real mesh ids, its window comes from its cue sentence
    (``sents[cue].start`` to the next sentence start, else ``duration``).
    The atlas page eases the camera to each beat's target/zoom and
    spotlights its meshes while dimming the rest -- so the render shows
    the exact part under discussion instead of one static whole-organ
    orbit. Empty when there are no states (legacy static framing).
    """
    try:
        atlas = load_atlas()
    except SystemExit:
        return []
    parts = select_brain_parts(atlas) if cast == "brain" \
        else select_heart_parts(atlas)
    if not parts or not states:
        return []
    by_id = {p["id"]: p for p in parts}
    all_centers = _centers(parts)
    lo_all = [min(c[i] for c in all_centers.values()) for i in range(3)]
    hi_all = [max(c[i] for c in all_centers.values()) for i in range(3)]
    span = max(b - a for a, b in zip(lo_all, hi_all)) or 1.0
    duration = max(1.0, float(duration or 1.0))
    beats: list[dict[str, Any]] = []
    prev_ids: list[str] = []
    for st in states:
        if not isinstance(st, dict):
            continue
        targets: list[str] = []
        for m in (st.get("motion", []) or []):
            if not isinstance(m, dict):
                continue
            for key in ("target", "into", "anchor"):
                value = m.get(key)
                if isinstance(value, str) and value.strip() \
                        and value not in targets:
                    targets.append(value)
        ids: list[str] = []
        best_score = 0.0
        for target in targets:
            for score, pid in _scored_part_ids(target, parts)[:14]:
                best_score = max(best_score, score)
                if pid not in ids:
                    ids.append(pid)
        if not ids:
            ids = list(prev_ids)
        if not ids:
            continue
        cue = st.get("cue", 0)
        try:
            cue = max(0, int(cue))
        except (TypeError, ValueError):
            cue = 0
        if isinstance(sents, list) and 0 <= cue < len(sents):
            sent = sents[cue] or {}
            try:
                t0 = max(0.0, float(sent.get("start", 0.0)))
            except (TypeError, ValueError):
                t0 = 0.0
        else:
            t0 = 0.0
        # Labels come from the top-score group only (a half-matching
        # giant gyrus must not outrank the actual artery), largest first,
        # one label per unique name (L/R twins share FMA names).
        id_score = {pid: 0.0 for pid in ids}
        for target in targets:
            for score, pid in _scored_part_ids(target, parts):
                if pid in id_score:
                    id_score[pid] = max(id_score[pid], score)
        top = max([best_score] + [id_score[pid] for pid in ids])
        labels = []
        seen_shorts: set[str] = set()
        ordered = sorted(
            (pid for pid in ids if id_score[pid] >= top),
            key=lambda pid: -int(by_id[pid]["indexCount"]))
        for pid in ordered:
            if len(labels) >= max(1, max_labels):
                break
            short = _display_short(by_id[pid]["name"] or "")
            if short.lower() in seen_shorts:
                continue
            seen_shorts.add(short.lower())
            labels.append({"id": pid, "short": short})
        target, zoom = _beat_target_zoom(ids, parts, span)
        beats.append({
            "name": str(st.get("name", ""))[:48],
            "t0": round(min(t0, duration), 2),
            "ids": ids,
            "target": [round(v, 4) for v in target] if target else [],
            "zoom": round(zoom, 3),
            "labels": labels,
        })
        prev_ids = ids
    # Windows are [t0, next t0); the last beat runs to duration.
    for i, beat in enumerate(beats):
        beat["t1"] = round(beats[i + 1]["t0"] if i + 1 < len(beats)
                           else duration, 2)
    return beats


def focus_terms_from_scene(scene: Any) -> list[str]:
    """Content terms that select this section's highlighted anatomy.

    Entity labels (heart, atrium, valve, ...) plus anatomy terms scanned
    from the narration (vena cava, aorta, ...) plus the section concept
    title; matched as case-insensitive substrings against atlas part
    names so each section spotlights its own structures.
    """
    terms: list[str] = []
    for o in getattr(scene, "objects", []) or []:
        label = str(getattr(o, "label", "") or "").strip().lower()
        if label and label not in terms:
            terms.append(label)
    narration = str(getattr(getattr(scene, "narration", None), "text", "")
                    or "")
    for term in anatomy_terms(narration):
        if term not in terms:
            terms.append(term)
    concept = str(getattr(getattr(scene, "pedagogy", None), "concept", "")
                  or "").strip().lower()
    for word in re.split(r"\W+", concept):
        if len(word) > 3 and word not in terms:
            terms.append(word)
    return terms


def build_atlas_heart_project(
    outdir: Path,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    duration: float = 10.0,
    beat_bpm: float = 72.0,
    max_labels: int = 5,
    focus: list[str] | None = None,
    phase: float = 0.0,
    cast: str = "heart",
    beats: list[dict[str, Any]] | None = None,
) -> list[Path]:
    """Emit an offline three.js project animating real anatomy meshes.

    ``cast`` selects the ensemble: ``"heart"`` (pumping-heart cast) or
    ``"brain"`` (working-brain cast: nervous system + supply vessels).
    ``focus`` terms highlight matching parts (full opacity + labels +
    camera target) while the rest of the cast dims to context; ``phase``
    offsets the orbit start so sections never open on the same frame.
    Empty/None focus keeps the whole cast highlighted (back-compat).
    The heartbeat pulse only affects cardiac meshes, so the brain cast
    plays steady automatically.
    """
    from .threejs import _VENDOR  # vendored three.module.js (r160)

    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    atlas = load_atlas()
    if cast == "brain":
        parts = select_brain_parts(atlas)
    else:
        parts = select_heart_parts(atlas)
    if not parts:
        raise SystemExit(f"[prompt2render] no {cast} parts in atlas manifest")

    needed_chunks = sorted({int(p["chunk"]) for p in parts})
    for ci in needed_chunks:
        src = ATLAS_DIR / f"body-{ci}.bin.gz"
        if not src.exists():
            raise SystemExit(f"[prompt2render] missing atlas chunk {src}")
        shutil.copy2(src, outdir / f"body-{ci}.bin.gz")

    centers = _centers(parts)
    focus = [t.lower() for t in (focus or []) if t]
    focused = {p["id"] for p in parts
               if any(t in (p["name"] or "").lower() for t in focus)}
    if focus and not focused:
        focused = set()  # no match: dim nothing, label from full cast
        focus_active = False
    else:
        focus_active = bool(focused)
    if not focus_active:
        focused = {p["id"] for p in parts}
    lo_all = [min(c[i] for c in centers.values()) for i in range(3)]
    hi_all = [max(c[i] for c in centers.values()) for i in range(3)]
    span = max(b - a for a, b in zip(lo_all, hi_all)) or 1.0
    # Camera looks at the focused anatomy, not the whole-cast centroid,
    # and zooms to it: framing the full vessel span dwarfs the organ. Long
    # supply vessels stay context, so the zoom is driven by the focused
    # non-vessel parts (cardiac walls for the heart; nuclei, lobes and
    # white matter for the brain).
    fcenters = [centers[pid] for pid in focused]
    target = [sum(c[i] for c in fcenters) / len(fcenters) for i in range(3)]
    solid_focus = [p for p in parts if p["id"] in focused
                   and p["system"] not in ("arterial", "venous")]
    zoom_parts = solid_focus or [p for p in parts if p["id"] in focused]
    zcenters = [centers[p["id"]] for p in zoom_parts]
    zflo = [min(c[i] for c in zcenters) for i in range(3)]
    zfhi = [max(c[i] for c in zcenters) for i in range(3)]
    focus_span = max(
        max(b - a for a, b in zip(zflo, zfhi)),
        max(max(p["bounds"][1][i] - p["bounds"][0][i] for i in range(3))
            for p in zoom_parts),
    )
    zoom = min(1.0, max(0.45, (focus_span * 3.2) / (span * 2.6)))
    # Labels: largest meshes first (walls, valves, great vessels), capped
    # and greedily decluttered so anchors keep a minimum 3D separation.
    label_ids: set[str] = set()
    ordered = sorted(parts, key=lambda p: (p["id"] not in focused,
                                           -p["indexCount"]))
    for p in ordered:
        if len(label_ids) >= max_labels:
            break
        c = centers[p["id"]]
        if all(
            sum((a - b) ** 2 for a, b in zip(c, centers[q])) ** 0.5
            >= span * 0.08
            for q in label_ids
        ):
            label_ids.add(p["id"])

    label_idx = {pid: i for i, pid in enumerate(sorted(label_ids))}
    focus_flags = {p["id"]: (p["id"] in focused) for p in parts}
    # Dedupe display labels ("Wall of left/right atrium" both shorten to
    # "Wall of atrium"): collisions fall back to the full FMA name.
    seen_shorts: set[str] = set()
    display: dict[str, str] = {}
    for p in ordered:
        if p["id"] not in label_ids:
            continue
        s = short_label(p["name"])
        if s.lower() in seen_shorts:
            s = (p["name"] or "")[:44]
        seen_shorts.add(s.lower())
        display[p["id"]] = s
    # Beat-driven pages label per-beat structures, not the global
    # largest meshes: the sprite union covers every beat's labels and the
    # frame loop shows only the active beat's set.
    beat_label_order: list[str] = []
    if beats:
        for beat in beats:
            for entry in beat.get("labels", []) or []:
                pid = entry.get("id")
                if pid and pid not in beat_label_order:
                    beat_label_order.append(pid)
    if beat_label_order:
        label_ids = set(beat_label_order)
        # Slot = position inside the label's first beat, so the visible
        # set of each beat spreads vertically instead of stacking.
        label_idx = {}
        for beat in beats:
            for pos, entry in enumerate(beat.get("labels", []) or []):
                pid = entry.get("id")
                if pid and pid not in label_idx:
                    label_idx[pid] = pos
        for pid in beat_label_order:
            for beat in beats:
                for entry in beat.get("labels", []) or []:
                    if entry.get("id") == pid and entry.get("short"):
                        display[pid] = entry["short"][:44]
    manifest = {
        "source": "human-atlas / BodyParts3D 4.0 (CC BY 4.0)",
        "beat_bpm": beat_bpm,
        "target": target,
        "span": span,
        "chunks": needed_chunks,
        "parts": [
            {
                "id": p["id"], "name": p["name"], "system": p["system"],
                "chunk": int(p["chunk"]),
                "positions": int(p["positions"]), "normals": int(p["normals"]),
                "indices": int(p["indices"]),
                "vertexCount": int(p["vertexCount"]),
                "indexCount": int(p["indexCount"]),
                "center": centers[p["id"]],
                "label": p["id"] in label_ids,
                "label_idx": label_idx.get(p["id"], 0),
                "short": display.get(p["id"], short_label(p["name"])),
                "focus": focus_flags[p["id"]],
            }
            for p in parts
        ],
    }
    (outdir / "parts.json").write_text(json.dumps(manifest), encoding="utf-8")
    shutil.copy2(_VENDOR, outdir / "three.module.js")

    colors_js = json.dumps({k: f"#{v:06x}" for k, v in SYSTEM_COLORS.items()})
    beats = list(beats or [])
    # With beats the opening frame already belongs to beat 0: start the
    # camera there instead of the whole-cast framing.
    if beats and beats[0].get("target"):
        target = [float(v) for v in beats[0]["target"]]
    if beats and beats[0].get("zoom"):
        try:
            zoom = min(1.0, max(0.35, float(beats[0]["zoom"])))
        except (TypeError, ValueError):
            pass
    html = _HTML.replace("Atlas heart", f"Atlas {cast}")
    html = html.replace("Wpx", f"{width}px").replace("Hpx", f"{height}px")
    html = html.replace('width="W"', f'width="{width}"')
    html = html.replace('height="H"', f'height="{height}"')
    html = html.replace("WW", str(width)).replace("HH", str(height))
    html = html.replace("__DUR__", repr(float(duration)))
    html = html.replace("__BEAT__", repr(float(beat_bpm) / 60.0))
    html = html.replace("__COLORS__", colors_js)
    html = html.replace("__TARGET__", json.dumps(target))
    html = html.replace("__SPAN__", repr(float(span)))
    html = html.replace("__PHASE__", repr(float(phase)))
    html = html.replace("__ZOOM__", repr(float(zoom)))
    if beats:
        html = html.replace("__NLABEL__", repr(max(
            len(beat.get("labels", []) or []) for beat in beats)))
    else:
        html = html.replace("__NLABEL__", repr(len(label_ids)))
    html = html.replace("__BEATS__", json.dumps(beats))
    (outdir / "scene.html").write_text(html, encoding="utf-8")
    return [outdir / "scene.html", outdir / "parts.json",
            outdir / "three.module.js"]


_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>Atlas heart</title>
<style>html,body{margin:0;background:#0a0d14;overflow:hidden}#c{width:Wpx;height:Hpx;display:block}#l{position:fixed;left:12px;bottom:10px;color:#8fa3c7;font:12px sans-serif}</style>
</head><body><canvas id="c" width="W" height="H"></canvas><div id="l">BodyParts3D 4.0 (CC BY 4.0) via human-atlas</div>
<script type="module">
import * as THREE from './three.module.js';
const PALETTE = __COLORS__;
const FOCUS = __TARGET__;
const EXTENT = __SPAN__;
const D = __DUR__;
const BEAT_HZ = __BEAT__;
const PHASE = __PHASE__;
const ZOOM = __ZOOM__;
const LABEL_TOTAL = __NLABEL__;
const BEATS = __BEATS__;
const castMeshes = [];
const labelSprites = [];
function beatIndex(t) { let bi = 0; for (let i = 0; i < BEATS.length; i++) { if (t >= BEATS[i].t0) bi = i; } return bi; }
function smooth01(x) { x = Math.min(1, Math.max(0, x)); return x * x * (3 - 2 * x); }
function lerp3(a, b, k) { return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k]; }
const renderer = new THREE.WebGLRenderer({ canvas: document.getElementById('c'), antialias: true });
renderer.setSize(WW, HH);
const view = new THREE.Scene();
view.background = new THREE.Color(0x0a0d14);
view.fog = new THREE.FogExp2(0x0a0d14, 0.25);
const camera = new THREE.PerspectiveCamera(40, WW / HH, 0.001, 50);
const key = new THREE.DirectionalLight(0xffffff, 2.0); key.position.set(0.6, 0.8, 1.0); view.add(key);
const rim = new THREE.DirectionalLight(0x88aaff, 1.1); rim.position.set(-0.7, 0.3, -0.8); view.add(rim);
view.add(new THREE.AmbientLight(0x8fa3c7, 0.9));
const heart = new THREE.Group(); view.add(heart);
const beaters = [];
function addLabel(text, pos, slot, total, pid) {
  const cv = document.createElement('canvas'); cv.width = 512; cv.height = 128;
  const g = cv.getContext('2d');
  g.font = '600 36px sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.shadowColor = 'rgba(0,0,0,0.9)'; g.shadowBlur = 10; g.fillStyle = '#eef2ff';
  g.fillText(String(text).slice(0, 44), 256, 64);
  const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace;
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false }));
  // Labels scale with the camera zoom: zoomed-in casts (narrow focus
  // inside a wide vessel span) would otherwise get billboard sprites
  // sized for the whole extent -- overlapping and clipped off-frame.
  // Whole-organ framings keep ZOOM == 1 and render exactly as before.
  const s = EXTENT * 0.17 * ZOOM;
  // Spread in 2D: alternate sides, distribute heights across the set.
  // Slots are wide enough that adjacent anchors (thalamus next to
  // hypothalamus) still separate on screen instead of stacking.
  const dx = (slot % 2 ? 1 : -1) * EXTENT * 0.11 * ZOOM;
  const dy = EXTENT * (0.18 + (slot - (total - 1) / 2) * 0.20) * ZOOM;
  sp.scale.set(s * 4, s, 1); sp.position.set(pos[0] + dx, pos[1] + dy, pos[2]);
  heart.add(sp);
  if (pid) { sp.userData.pid = pid; labelSprites.push(sp); }
}
async function loadChunk(ci) {
  const res = await fetch('body-' + ci + '.bin.gz');
  const buf = await new Response(res.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  return buf;
}
let loaded = false;
async function build() {
  const manifest = await (await fetch('parts.json')).json();
  const bufs = {};
  for (const ci of manifest.chunks) bufs[ci] = await loadChunk(ci);
  for (const p of manifest.parts) {
    const buf = bufs[p.chunk];
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(buf, p.positions, p.vertexCount * 3), 3));
    geo.setAttribute('normal', new THREE.BufferAttribute(new Int16Array(buf, p.normals, p.vertexCount * 3), 3, true));
    geo.setIndex(new THREE.BufferAttribute(new Uint32Array(buf, p.indices, p.indexCount), 1));
    geo.translate(-p.center[0], -p.center[1], -p.center[2]);
    const color = new THREE.Color(PALETTE[p.system] || '#8899bb');
    const mat = new THREE.MeshStandardMaterial({ color, roughness: 0.45, metalness: 0.15, side: THREE.DoubleSide, transparent: true, opacity: p.focus ? 1.0 : 0.22 });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(p.center[0], p.center[1], p.center[2]);
    mesh.userData.pid = p.id;
    heart.add(mesh); castMeshes.push(mesh);
    if (p.system === 'cardiac') beaters.push(mesh);
    if (p.label) addLabel(p.short || p.name, p.center, p.label_idx || 0, LABEL_TOTAL, p.id);
  }
  loaded = true;
}
const flowN = 360;
const flowGeo = new THREE.BufferGeometry();
flowGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(flowN * 3), 3));
const flowPts = new THREE.Points(flowGeo, new THREE.PointsMaterial({ color: 0xFFD166, size: 0.010 * ZOOM }));
flowPts.frustumCulled = false; heart.add(flowPts);
const buildP = build();
function ease(u) { u = Math.min(1, Math.max(0, u)); return u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2; }
function renderFrame(t) {
  const u = ease(t / D);
  const ang = PHASE + (-1.0 + u * 2.0);
  // Beat-driven explainer framing: ease target/zoom toward the structure
  // under discussion and spotlight its meshes. Empty BEATS keeps the
  // legacy whole-cast orbit bit-for-bit.
  let goal = FOCUS, goalZoom = ZOOM, showIds = null;
  if (BEATS.length) {
    const bi = beatIndex(t);
    const cur = BEATS[bi], nxt = BEATS[bi + 1];
    let k = 0;
    if (nxt) k = smooth01((t - (nxt.t0 - 0.7)) / 1.4);
    if (nxt && nxt.target.length === 3 && cur.target.length === 3) {
      goal = lerp3(cur.target, nxt.target, k);
      goalZoom = cur.zoom + (nxt.zoom - cur.zoom) * k;
    } else if (cur.target.length === 3) {
      goal = cur.target; goalZoom = cur.zoom;
    }
    showIds = (nxt && t > nxt.t0 - 0.25) ? nxt.ids : cur.ids;
  }
  const dist = EXTENT * 2.6 * goalZoom;
  camera.position.set(goal[0] + Math.sin(ang) * dist, goal[1] + EXTENT * 0.35, goal[2] + Math.cos(ang) * dist);
  camera.lookAt(goal[0], goal[1], goal[2]);
  const beat = Math.pow(Math.max(0, Math.sin(t * Math.PI * 2 * BEAT_HZ)), 3);
  for (const m of beaters) { const s = 1 + beat * 0.10; m.scale.set(s, s, s); }
  if (showIds) {
    for (const m of castMeshes) {
      m.material.opacity = showIds.indexOf(m.userData.pid) >= 0 ? 1.0 : 0.08;
    }
    for (const sp of labelSprites) {
      sp.visible = showIds.indexOf(sp.userData.pid) >= 0;
    }
  }
  const pos = flowGeo.attributes.position.array;
  const R = EXTENT * 0.12;
  for (let i = 0; i < flowN; i++) {
    const p = ((t * 0.9) + i / flowN) % 1;
    const a = (i * 2.39996) % (Math.PI * 2);
    pos[i * 3] = goal[0] + Math.cos(a) * R * (0.4 + p * 0.6);
    pos[i * 3 + 1] = goal[1] - EXTENT * 0.45 + p * EXTENT * 0.9;
    pos[i * 3 + 2] = goal[2] + Math.sin(a) * R * (0.4 + p * 0.6);
  }
  flowGeo.attributes.position.needsUpdate = true;
  renderer.render(view, camera);
}
window.__p2r = { renderFrame, duration: D, ready: buildP };
renderer.render(view, camera);
</script></body></html>"""


class AtlasRenderer(Renderer):
    """Real-mesh anatomy backend (human-atlas / BodyParts3D stage)."""

    name = "atlas"

    def preflight(self, scene: Any) -> list[str]:
        from prompt2render.scene_ir import preflight as _preflight
        errors = list(_preflight(scene).errors)
        import shutil as _shutil
        if _shutil.which("ffmpeg") is None:
            errors.append("ffmpeg not found on PATH (required to encode frames)")
        try:
            import playwright  # noqa: F401
        except Exception:
            errors.append("playwright package missing (pip install playwright; "
                          "playwright install chromium)")
        try:
            load_atlas()
        except SystemExit as exc:
            errors.append(str(exc))
        return errors

    def validate(self, scene: Any) -> list[str]:
        from prompt2render.scene_ir import preflight as _preflight
        return list(_preflight(scene, check_tools=False).errors)

    def render(self, scene: Any, out: Path, **opts: Any) -> RenderResult:
        import shutil as _shutil
        import time as _time

        from .presets import quality_preset as _preset
        from .threejs import capture_frames as _capture
        from .threejs import encode_frames as _encode

        t0 = _time.time()
        preset = _preset(str(opts.get("quality", "production")))
        errors = self.preflight(scene)
        if errors:
            return RenderResult(ok=False, requested_renderer="atlas",
                                selected_renderer="atlas", errors=errors,
                                fallback_reason="; ".join(errors),
                                duration=float(scene.duration or 0.0))
        from prompt2render import cfg as _cfgwd
        safe_id = _cfgwd.safe_path_component(scene.scene_id)
        workdir = Path(opts.get("workdir", out.parent / f".p2r_{safe_id}_at")).resolve()
        out = out.resolve() if not out.is_absolute() else out
        project = workdir / "project"
        duration = float(scene.duration or 1.0)
        focus = focus_terms_from_scene(scene)
        phase = (_scene_seed(str(scene.scene_id)) % 360) * 3.1415926535 / 180.0
        composition = getattr(scene, "composition", None) or {}
        beats = composition.get("beats") if isinstance(composition, dict) else None
        build_atlas_heart_project(
            project, preset.width, preset.height, preset.fps, duration,
            beat_bpm=float(opts.get("beat_bpm", 72.0)),
            focus=focus, phase=phase, cast=infer_cast(scene),
            beats=list(beats) if beats else None)
        try:
            _capture(project, workdir / "frames", preset.width,
                     preset.height, preset.fps, duration)
            raw = workdir / "raw.mp4"
            _encode(workdir / "frames", raw, preset.fps)
        except Exception as exc:
            return RenderResult(ok=False, requested_renderer="atlas",
                                selected_renderer="atlas",
                                errors=[f"atlas capture failed: {exc}"[:2000]],
                                duration=float(scene.duration or 0.0))
        try:
            from prompt2render.visuals import normalise as _normalise
            _normalise(raw, out, float(scene.duration or 0.0))
        except Exception:
            _shutil.copy2(raw, out)
        return RenderResult(ok=True, requested_renderer="atlas",
                            selected_renderer="atlas", outputs=[out],
                            duration=float(scene.duration or 0.0),
                            resolution=(preset.width, preset.height),
                            fps=preset.fps,
                            render_time_s=_time.time() - t0)

    def export(self, scene: Any, outdir: Path, **opts: Any) -> list[Path]:
        from .presets import quality_preset as _preset
        preset = _preset(str(opts.get("quality", "production")))
        focus = focus_terms_from_scene(scene)
        phase = (_scene_seed(str(scene.scene_id)) % 360) * 3.1415926535 / 180.0
        composition = getattr(scene, "composition", None) or {}
        beats = composition.get("beats") if isinstance(composition, dict) else None
        return build_atlas_heart_project(
            outdir, preset.width,
            preset.height, preset.fps,
            float(scene.duration or 1.0), focus=focus, phase=phase,
            cast=infer_cast(scene),
            beats=list(beats) if beats else None)

    def cleanup(self, workdir: Path) -> None:
        import shutil as _shutil
        try:
            if Path(workdir).is_dir():
                _shutil.rmtree(workdir, ignore_errors=True)
        except OSError:
            pass
