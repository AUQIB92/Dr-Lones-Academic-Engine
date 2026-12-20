"""Minimal FastAPI dashboard (Phase 1): gallery + gates, no job runner.

Routes (all localhost-only by default via `prompt2render serve`):
    GET  /health                    liveness
    GET  /api/projects              list project slugs
    GET  /api/projects/{slug}       director plan + script gate + QC summary
    GET  /api/projects/{slug}/scenes  per-section manifest/audit gallery rows
    GET  /api/projects/{slug}/script  raw script.md (read-only here; edit on disk)
    POST /api/projects/{slug}/approve  record HITL script approval
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from prompt2render import cfg, director

app = FastAPI(title="Prompt2Render dashboard (Phase 1)")


def _project_or_404(slug: str) -> Path:
    d = cfg.project_dir(slug)
    if not (d / "script.md").exists():
        raise HTTPException(status_code=404, detail=f"unknown project {slug!r}")
    return d


def _read_json(path: Path) -> dict | list | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


@app.get("/health")
def health() -> dict:
    return {"ok": True, "phase": 1}


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return """<!doctype html><html><head><title>Prompt2Render</title></head><body>
<h1>Prompt2Render dashboard (Phase 1)</h1>
<p>Gallery + gates over the CLI pipeline. Run stages in your terminal;
this page only reads what they wrote.</p>
<ul>
<li><a href="/api/projects">/api/projects</a> — project list (JSON)</li>
<li>/api/projects/{slug} — director plan + script gate + QC (JSON)</li>
<li>/api/projects/{slug}/scenes — scene gallery rows (JSON)</li>
</ul>
</body></html>"""


@app.get("/api/projects")
def list_projects() -> dict:
    root = cfg.PROJECTS
    try:
        slugs = sorted(p.name for p in root.iterdir()
                       if p.is_dir() and (p / "script.md").exists())
    except OSError:
        slugs = []
    return {"projects": slugs}


@app.get("/api/projects/{slug}")
def project_overview(slug: str) -> dict:
    d = _project_or_404(slug)
    return {
        "slug": slug,
        "director_plan": director.read_plan(d),
        "script_gate": director.script_gate_status(d),
        "qc": _read_json(d / "out" / "qc.json"),
        "cost_ledger": _read_json(d / "build" / "harness" / "cost_ledger.json"),
    }


@app.get("/api/projects/{slug}/scenes")
def scene_gallery(slug: str) -> dict:
    """Per-section Manim scene source, its render and its preview.

    Used to read the SceneKit stills manifest/audit beside each
    ``build/scenes/scene_*.py`` module. That renderer and both of those files
    are retired, so this now reports the Manim layout: the generated source
    under ``build/manim/``, its rendered clip under ``sections/`` and the
    single final-frame preview under ``build/manim/previews/``.
    """
    d = _project_or_404(slug)
    rows: list[dict] = []

    manim_dir = d / "build" / "manim"
    if manim_dir.is_dir():
        for scene_py in sorted(manim_dir.glob("scene_*.py")):
            stem = scene_py.stem.replace("scene_", "", 1)
            clip = d / "sections" / f"{stem}.mp4"
            preview = manim_dir / "previews" / f"Scene{stem}.png"
            rows.append({
                "stem": stem,
                "scene_module": scene_py.name,
                "renderer": "manim",
                "clip": clip.name if clip.is_file() else None,
                "clip_bytes": clip.stat().st_size if clip.is_file() else 0,
                "preview": preview.name if preview.is_file() else None,
                "source_bytes": scene_py.stat().st_size,
            })

    return {"slug": slug, "scenes": rows}


@app.get("/api/projects/{slug}/script")
def read_script(slug: str) -> dict:
    d = _project_or_404(slug)
    try:
        return {"slug": slug,
                "script_md": (d / "script.md").read_text(encoding="utf-8")}
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/projects/{slug}/approve")
def approve(slug: str) -> dict:
    d = _project_or_404(slug)
    marker = director.approve_script(d)
    return {"slug": slug, "approved": True,
            "marker": str(marker),
            "gate": director.script_gate_status(d)}
