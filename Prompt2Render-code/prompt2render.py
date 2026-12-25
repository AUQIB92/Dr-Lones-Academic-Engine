#!/usr/bin/env python3
"""prompt2render — narrated, code-animated explainer videos, built to frame accuracy.

    python prompt2render.py new binary-search
    # write script.md in your own words (or `prompt2render draft binary-search`
    # for a first pass to rewrite), then:
    python prompt2render.py build binary-search

    # or, unattended, topic to checked video in one call (see `auto --help`
    # for the trade-off: no human reads the narration before it ships):
    python prompt2render.py auto binary-search

`build` runs the whole chain. The stages exist separately because each one is
worth inspecting, and because the expensive ones are cached:

    voice    synthesise sentence by sentence, master the programme once
    align    force-align the rendered audio; word-level timings
    scenes   ask the model to storyboard each section against scenekit
    stills   execute those modules, with the layout audit as a gate
    plan     decide when every still appears, to the frame
    encode   one clip per still, with the dissolve at its head
    finish   concat, mux, chapter, caption
    check    the gates that say whether it is shippable

Recorded your voice-over after rendering? `retime` rescales each scene's
baked timing to the new narration and re-renders deterministically:

    retime   late voice-over: voice -> align -> rescale -> re-render

Run `python prompt2render.py doctor` first; it will tell you what is missing.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from prompt2render import cfg, lang, project


def _add_lang_arg(sp):
    """Shared --lang flag (narration language for script + voice + align)."""
    sp.add_argument("--lang", choices=lang.choices(), default=None,
                    help="narration language: en (default), hi (Hindi), "
                         "hi-en (Hinglish: spoken Hindi + Latin-script English "
                         "terms), or ur (Urdu). Narration is drafted and voiced "
                         "in that language; section titles, topics and "
                         "animation briefs stay English.")


def _load(slug: str, course: str | None = None):
    d = cfg.project_dir(slug, course)
    return d, project.parse_script(d / "script.md")


def _load_path(d: Path):
    return d, project.parse_script(d / "script.md")


# --------------------------------------------------- audience / brief helpers --

def _read_brief(brief):
    """Resolve a --brief value: plain text, or '@path' to load from a file."""

    if not brief:
        return None
    b = str(brief).strip()
    if b.startswith("@"):
        p = Path(b[1:]).expanduser()
        if p.exists():
            return p.read_text(encoding="utf-8").strip()
        cfg.warn(f"[audience] brief file not found: {p}")
        return None
    return b


def _resolved_audiences(a) -> list[str]:
    """Ordered, de-duplicated --audience keys (lowercased). Empty if none given."""

    raw = list(getattr(a, "audience", None) or [])
    out: list[str] = []
    seen: set[str] = set()
    for r in raw:
        k = str(r).strip().lower()
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def _apply_audience_to_script(d: Path, key: str, brief) -> None:
    """Write the resolved audience (and optional brief) into script.md front matter."""

    from prompt2render import project
    label, hint = cfg.resolve_audience(key)
    project.set_front_matter_key(d / "script.md", "audience", label)
    if hint:
        project.set_front_matter_key(d / "script.md", "audience_hint", hint)
    if brief:
        project.set_front_matter_key(d / "script.md", "brief", brief)


def cmd_new_course(a):
    """Create just the course folder: projects/<course>/ + course.md."""
    d = project.new_course(a.course, getattr(a, "title", None))
    print(f"\ncreated course {d}\n\nNext: python prompt2render.py new <lecture> --course {d.name}\n")


def cmd_list(a):
    """List courses with their lectures, plus standalone projects."""
    data = cfg.list_projects()
    courses = data.get("courses", {})
    standalone = data.get("standalone", [])
    if courses:
        print("courses:")
        for course, lectures in courses.items():
            print(f"  {course}/")
            if lectures:
                for lec in lectures:
                    print(f"    {lec}   (build: python prompt2render.py build {course}/{lec})")
            else:
                print("    (no lectures yet)")
    else:
        print("courses: (none)")
    if standalone:
        print("standalone projects:")
        for slug in standalone:
            print(f"  {slug}")
    if not courses and not standalone:
        print("\nno projects yet — run: python prompt2render.py new <lecture> --course <course>")


def _build_group_variant(a, key: str, brief) -> None:
    """Build one audience variant by copying the project and re-running the pipeline."""

    import shutil
    from prompt2render import project
    src = cfg.project_dir(a.slug, getattr(a, "course", None))
    target = src.parent / cfg.safe_path_component(f"{src.name}--{key}")
    label, _ = cfg.resolve_audience(key)

    if target.exists():
        cfg.warn(f"[audience] build group target {target} exists — reusing it")
    else:
        shutil.copytree(src, target)

    _apply_audience_to_script(target, key, brief)
    d, s = _load_path(target)
    cfg.say(f"[audience] build group: {label} -> {target}")
    rc = _run_pipeline(d, s, a)
    if rc != 0:
        cfg.warn(f"[audience] build group '{key}' finished with QC code {rc}")


# ------------------------------------------------------------- scaffolding --

#: Steering block prepended to the brief for ``new --shorts`` (and
#: ``auto --shorts``). A short is one idea opened with the payoff, so the
#: outline and the draft both need hook-first instructions rather than the
#: lecture arc (hook/body/recap) they default to.
_SHORTS_BRIEF_PREFIX = (
    "SHORTS MODE: this is a vertical-bound short of about {seconds} "
    "seconds (about {words} words total). Open with the payoff inside the "
    "first 3 seconds -- no greeting, no setup, no channel filler. Exactly "
    "one idea. Short punchy sentences. End with a one-line takeaway, never "
    "a recap and never a next-video teaser."
)


def cmd_new(a):
    """Create a lecture and, when a brief is supplied, automatically generate
    a complete pedagogical script with real section titles, narration, and
    detailed temporal animation storyboards.

    Historical behaviour required ``new --ai`` for an AI outline and left
    narration as placeholders.  That is intentionally no longer the default
    when ``--brief`` is present: ``new`` is now the convenient course-authoring
    entry point.  Existing non-placeholder narration is never overwritten.
    """
    from prompt2render import lang as _lang
    auds = _resolved_audiences(a)
    primary = auds[0] if auds else "undergraduate"
    label, hint = cfg.resolve_audience(primary)
    brief = _read_brief(a.brief)
    course = getattr(a, "course", None)
    lang_code = _lang.normalize(getattr(a, "lang", None))

    # --shorts: a 60-second vertical-bound short. Preset duration (explicit
    # --minutes/--sections still win), hook-first brief steering, and
    # front-matter markers the build later uses for the word budget and the
    # 9:16 export. Narration always auto-generates: a short is one idea
    # that the outline already fully determines.
    shorts = bool(getattr(a, "shorts", False))
    minutes = a.minutes
    sections = a.sections
    target_words = 0
    if shorts:
        if minutes is None:
            minutes = 1.0
        if sections is None:
            sections = 2
        target_words = max(40, round(float(minutes) * 140))
        seconds = round(float(minutes) * 60)
        brief = (_SHORTS_BRIEF_PREFIX.format(seconds=seconds,
                                             words=target_words)
                 + (f"\n{brief}" if brief else ""))

    # ``new`` remains a safe scaffold command when no AI generation was
    # requested.  A supplied brief is the explicit signal that the producer
    # wants the lecture authored automatically.
    auto_script = bool(brief) or bool(getattr(a, "ai", False)) or shorts

    if auto_script:
        from prompt2render import outline
        seed = a.title or a.slug.replace("-", " ").title()
        out = outline.generate(
            seed,
            seed,
            label,
            minutes=minutes,
            sections=sections,
            fixed_title=bool(a.title),
            brief=brief,
            lang_code=lang_code,
        )
        title = a.title or out["title"]
        d = project.new_project_from_sections(
            a.slug,
            title,
            out["sections"],
            minutes=minutes,
            topic=out["topic"],
            course=course,
            overwrite=bool(getattr(a, "force", False)),
        )
    else:
        d = project.new_project(
            a.slug,
            a.title,
            minutes=minutes,
            sections=sections,
            course=course,
            overwrite=bool(getattr(a, "force", False)),
        )

    suggest_voice = " --voice bm_george"
    layout = _resolved_layout(a, course)
    explicit_layout = layout != "video"
    recipe_keys: dict = {}
    want = (getattr(a, "recipe", None) or "auto").strip().lower()
    if want != "off" and d.exists():
        from prompt2render import recipes
        if want in recipes.RECIPES:
            rname, why = want, "--recipe"
        else:
            rname, why = recipes.pick(a.title or d.name, brief or "", shorts=shorts)
        recipe_keys = recipes.front_matter(rname)
        if recipe_keys:
            if explicit_layout:
                recipe_keys.pop("layout", None)
            else:
                layout = recipe_keys.get("layout", layout)
            cfg.say(f"visual recipe: {rname} ({why}) -> layout {layout}, "
                    f"engines {recipe_keys['engines']}"
                    + (", overlay remotion" if recipe_keys.get("overlay") else ""))
    if d.exists():
        for _k, _v in recipe_keys.items():
            if _k != "layout":
                project.set_front_matter_key(d / "script.md", _k, _v)
        project.set_front_matter_key(d / "script.md", "audience", label)
        if hint:
            project.set_front_matter_key(d / "script.md", "audience_hint", hint)
        if brief:
            project.set_front_matter_key(d / "script.md", "brief", brief)
        if not _lang.is_default(lang_code):
            project.set_front_matter_key(d / "script.md", "lang", lang_code)
        # Persist the TTS backend so a later build voices the lecture the way
        # it was authored. Hinglish (hi-en) defaults to the edge backend --
        # kokoro has no Hindi coverage, edge's hi-IN voice reads the mixed
        # Devanagari + Latin text cleanly -- unless --backend overrides it.
        if layout == "glass":
            project.set_front_matter_key(d / "script.md", "layout", "glass")
        if layout == "lecture":
            project.set_front_matter_key(d / "script.md", "layout", "lecture")
            if getattr(a, "code", None):
                src = Path(a.code).expanduser()
                if not src.exists():
                    sys.exit(f"[prompt2render] --code file not found: {src}")
                shutil.copy2(src, d / "code.c")
        backend = getattr(a, "backend", None)
        # Lectures follow the voice default (P2R_TTS_BACKEND, VoiceStudio):
        # build voices each sentence and paces the beats to it. Pass
        # --backend estimate for a silent build + voiceover_cues.md.
        if backend is None and lang_code == "hi-en":
            backend = "edge"
        if backend:
            project.set_front_matter_key(d / "script.md", "tts_backend",
                                         backend)
        # edge picks its voice from the narration language, so a hardcoded
        # kokoro name would only make it warn and fall back.
        if backend == "edge":
            suggest_voice = ""
        if getattr(a, "assets", None):
            project.set_front_matter_key(d / "script.md", "assets_mode",
                                         a.assets)
        if shorts:
            project.set_front_matter_key(d / "script.md", "format", "shorts")
            project.set_front_matter_key(
                d / "script.md", "target_words", str(target_words))

    # The important change: a brief now causes the complete narration pass to
    # run immediately.  ``draft`` is responsible for turning the outline into
    # real narration and visual ANIM storyboards; on a fresh project there are
    # no authored sections to overwrite, while an existing project remains
    # protected because draft(force=False) only fills placeholders.
    if auto_script:
        from prompt2render import draft
        cfg.say(f"generating complete lecture script for {d}...")
        draft.draft(d, force=False)
        cfg.say("script generated: real section titles + narration + animation storyboards")
        # Preserve the canonical course/lecture slug in the suggested build
        # command, including the ``new "Course/Lecture"`` slash form.
        try:
            rel_parts = d.relative_to(cfg.PROJECTS).parts
            build_slug = "/".join(rel_parts)
        except ValueError:
            build_slug = d.name
        build_cmd = (f'python prompt2render.py build "{build_slug}"'
                     if layout == "lecture" else
                     f'python prompt2render.py build "{build_slug}" --harness --manim{suggest_voice}')
        _next = (
            f"\ncreated {d}\n"
            f"\nscript generated: {d / 'script.md'}\n"
            "\nNext: review script.md, then build with:\n"
            f"{build_cmd}\n"
        )
        if shorts:
            _next += ("(marked format: shorts -- the build voices ~"
                      f"{target_words} words and also exports out/"
                      "final_9x16.mp4)\n")
        print(_next)
    else:
        print(
            f"\ncreated {d}\n\nNext: open {d / 'script.md'} and write the narration.\n"
            "Or rerun with --brief to have the lecture script generated automatically.\n"
        )


def cmd_doctor(a):
    from prompt2render import doctor
    sys.exit(doctor.doctor(render_test=getattr(a, "render_test", False)))


def cmd_objects(a):
    from prompt2render.objects.registry import get_registry

    registry = get_registry()
    action = getattr(a, "action", "list")

    if action == "inspect":
        name = a.name
        if not name:
            sys.exit("[prompt2render] usage: prompt2render objects inspect NAME")
        spec = registry.get(name)
        if spec is None:
            known = ", ".join(s.name for s in registry.list())
            sys.exit(f"[prompt2render] unknown object {name!r}. Known objects: {known}")
        print(f"{spec.name}  (domain: {spec.domain}, scientific_accuracy: {spec.scientific_accuracy})")
        print(f"  {spec.description}")
        print(f"  renderers: {', '.join(spec.adapter_cls().get_supported_renderers())}")
        deps = spec.adapter_cls(**spec.defaults()).get_dependencies()
        print(f"  optional dependencies: {', '.join(deps) if deps else '(none)'}")
        if spec.budget_param:
            print(f"  complexity budget applies to: {spec.budget_param}")
        print("  parameters:")
        for p in spec.params:
            print(f"    {p.name}: {p.type_name} = {p.default!r}  -- {p.description}")
        example_args = ", ".join(f"{p.name}={p.default!r}" for p in spec.params)
        print(f'\n  example:\n    self.obj = build_object("{spec.name}", {example_args})')
        return

    # action == "list"
    domain = getattr(a, "domain", None)
    specs = registry.list(domain=domain)
    if not specs:
        if domain:
            sys.exit(f"[prompt2render] no objects registered in domain {domain!r}. "
                      f"Known domains: {', '.join(registry.domains())}")
        sys.exit("[prompt2render] no semantic objects registered")
    current_domain = None
    for spec in specs:
        if spec.domain != current_domain:
            current_domain = spec.domain
            print(f"\n{current_domain}:")
        arg_names = ", ".join(p.name for p in spec.params) or "..."
        print(f"  {spec.name}({arg_names})  [{spec.scientific_accuracy}]  -- {spec.description}")


def cmd_plugins(a):
    from prompt2render.objects.plugins import get_plugin_registry

    action = getattr(a, "action", "list")
    infos = get_plugin_registry().all()
    missing = [i for i in infos if not i.installed]

    for info in infos:
        status = "installed" if info.installed else "missing"
        version = f" ({info.version})" if info.version else ""
        provides = f" -- enhances {', '.join(info.provided_objects)}" if info.provided_objects else ""
        hint = "" if info.installed else f"  {info.install_hint}"
        print(f"[{status:9}] {info.name}{version}{provides}{hint}")

    if action == "check":
        # Every tracked plugin today is optional; a missing one degrades a
        # handful of objects to their native fallback rather than breaking
        # the build. Exit non-zero only if that ever changes (a required
        # plugin declared and absent).
        required_missing = [i for i in missing if i.reliability == "required"]
        if required_missing:
            names = ", ".join(i.name for i in required_missing)
            sys.exit(f"[prompt2render] required plugin(s) missing: {names}")
        if missing:
            print(f"\n{len(missing)} optional plugin(s) not installed (see hints above) -- "
                  f"the objects they enhance still work via their native fallback.")
        sys.exit(0)


def cmd_assets(a):
    from prompt2render.visual_registry.registry import AssetRegistry, get_asset_registry

    action = getattr(a, "action", "list")
    query = getattr(a, "query", None)

    if action == "list":
        registry = get_asset_registry()
        specs = registry.list(domain=getattr(a, "domain", None))
        if not specs:
            sys.exit("[prompt2render] no visual assets registered "
                      f"(domain={a.domain!r})" if getattr(a, "domain", None) else
                      "[prompt2render] no visual assets registered")
        specs = sorted(specs, key=lambda s: (", ".join(s.domains) or "~", s.id))
        current_domain = None
        for spec in specs:
            domain_label = ", ".join(spec.domains) or "(no domain)"
            if domain_label != current_domain:
                current_domain = domain_label
                print(f"\n{current_domain}:")
            print(f"  {spec.id}  [{spec.type}]  tags={list(spec.semantic_tags)}")
        return

    if action == "search":
        if not query:
            sys.exit("[prompt2render] usage: prompt2render assets search QUERY")
        registry = get_asset_registry()
        results = registry.search(subject=query, domain=getattr(a, "domain", None))
        if not results:
            print(f"[prompt2render] no visual assets match {query!r}")
            return
        for spec in results:
            print(f"  {spec.id}  [{spec.type}]  {spec.style or '(no style)'}  tags={list(spec.semantic_tags)}")
        return

    if action == "resolve":
        if not query:
            sys.exit("[prompt2render] usage: prompt2render assets resolve QUERY")
        from prompt2render.visual_registry import resolve

        resolution = resolve(query)
        if not resolution.resolved:
            print(f"[prompt2render] no verified resolution for {query!r} -- "
                  "falls through to freehand Manim generation")
            return
        print(f"capability : {resolution.capability}")
        print(f"asset_id   : {resolution.asset_id}")
        print(f"backend    : {resolution.backend}")
        print(f"adapter    : {resolution.adapter}")
        print(f"confidence : {resolution.confidence:.2f}")
        print(f"rationale  : {resolution.rationale}")
        print(f"call       : {resolution.constraints.get('call', '(n/a)')}")
        return

    if action == "validate":
        registry = AssetRegistry().load()
        errors = registry.load_errors()
        if errors:
            for error in errors:
                print(f"[prompt2render] {error}")
            sys.exit(f"[prompt2render] {len(errors)} validation error(s) in registry.json")
        print(f"[prompt2render] registry.json OK -- {len(registry.list())} asset(s), "
              f"domains: {', '.join(registry.domains())}")
        return

    if action == "cache":
        from prompt2render.visual_registry.cache import get_cache_dir

        cache_dir = get_cache_dir()
        entries = sorted(cache_dir.iterdir()) if cache_dir.exists() else []
        print(f"cache dir: {cache_dir}")
        if not entries:
            print("  (empty)")
        for entry in entries:
            print(f"  {entry.name}  ({entry.stat().st_size} bytes)")
        return


def cmd_draft(a):
    from prompt2render import draft, project
    d = cfg.project_dir(a.slug)
    auds = _resolved_audiences(a)
    brief = _read_brief(a.brief)
    if auds:
        _apply_audience_to_script(d, auds[0], brief)
    elif brief:
        project.set_front_matter_key(d / "script.md", "brief", brief)
    draft.draft(d, force=a.force)


def cmd_director(a):
    """Print (and persist) the director's per-section render plan."""
    from prompt2render import director
    from prompt2render.render_router import allowed_from_env
    d, s = _load(a.slug)
    requested = str(getattr(a, "renderer", None) or "auto")
    plans = director.plan_project(
        d, s, requested=requested, available=allowed_from_env(),
        max_repairs_per_scene=int(getattr(a, "max_repairs", None) or 3),
        max_total_repairs=int(getattr(a, "max_total_repairs", None) or 12),
    )
    out = director.write_plan(d, plans)
    print(director.render_plan_table(plans))
    gate = director.script_gate_status(d)
    print(f"script gate: {'APPROVED' if gate['approved'] and not gate.get('stale') else 'PENDING'}"
          f" — {gate.get('reason', '')}")
    print(f"plan written to {out}")


def cmd_approve(a):
    """Record human approval of script.md (the HITL script gate)."""
    from prompt2render import director
    d = cfg.project_dir(a.slug)
    marker = director.approve_script(d)
    print(f"approved {d / 'script.md'} -> {marker}")


def cmd_docs(a):
    from prompt2render.rag import manim_docs
    if not getattr(a, "manim", False):
        sys.exit("[prompt2render] usage: prompt2render docs --manim [--refresh] [--check]")
    if getattr(a, "check", False):
        ok, msg = manim_docs.check_corpus_version()
        print(f"[prompt2render] {msg}")
        sys.exit(0 if ok and "STALE" not in msg else (0 if ok else 1))
    summary = manim_docs.build_corpus(
        refresh=bool(getattr(a, "refresh", False)),
        progress=lambda link, n, total: print(
            f"[prompt2render] docs {n}/{total}: {link.rsplit('/', 1)[-1]}",
            flush=True),
    )
    if summary.get("warning"):
        print(f"[prompt2render] ! {summary['warning']}")
    if not summary.get("ok"):
        sys.exit(f"[prompt2render] docs build failed: {summary.get('error')}")
    print(f"[prompt2render] manim docs corpus: {summary['entries']} entries, "
          f"{summary['pages']} pages (docs {summary['docs_version']})"
          + (" [resumed]" if summary.get("resumed") else ""))


def cmd_models(a):
    from prompt2render import asrmodel, voice
    if a.asr:
        asrmodel.fetch_asr(a.asr, force=a.force)
    if a.vad:
        asrmodel.fetch_vad(force=a.force)
    if a.kokoro:
        voice.fetch_kokoro(force=a.force, int8=a.kokoro_int8)


def cmd_voices(a):
    import os
    backend = os.environ.get("P2R_TTS_BACKEND", "").strip().lower()
    if getattr(a, "backend", None):
        backend = str(a.backend).strip().lower()
    if backend == "voicebox":
        from prompt2render import voicebox_tts
        names = voicebox_tts.voicebox_voices()
        print(f"{len(names)} voicebox profiles:\n")
        for n in names:
            print(f"  {n}")
        return
    if backend == "voicestudio":
        from prompt2render import voicestudio_tts
        names = voicestudio_tts.voicestudio_voices()
        print(f"{len(names)} voicestudio profiles:\n")
        for n in names:
            print(f"  {n}")
        return
    if backend == "gemini":
        from prompt2render import gemini_tts
        names = gemini_tts.gemini_voices()
        print(f"{len(names)} gemini voices:\n")
        for n in names:
            print(f"  {n}")
        return
    if backend == "edge":
        from prompt2render import edge_tts
        names = edge_tts.edge_voices()
        print(f"{len(names)} edge voices (query all with "
              "`python -m edge_tts --list-voices`):\n")
        for n in names:
            print(f"  {n}")
        return
    from prompt2render import voice
    names = voice.voices()
    print(f"{len(names)} kokoro voices:\n")
    for i in range(0, len(names), 6):
        print("  " + "  ".join(n.ljust(12) for n in names[i:i + 6]))
    print("\nblend two or more, e.g.  --voice \"bm_george:0.7+af_heart:0.3\"")


def cmd_avatar_init(a):
    from prompt2render import avatar
    avatar.store_photo(a.photo)


def cmd_avatar_test(a):
    from prompt2render import avatar, lipsync
    photo = avatar.photo_path()
    if not photo.exists():
        sys.exit("[prompt2render] no avatar photo — run avatar-init first")
    d = cfg.project_dir(a.slug)
    audio = d / "build" / "voice" / a.section / "raw.wav"
    if not audio.exists():
        sys.exit(f"[prompt2render] no voice audio for section {a.section} — "
                 "run `prompt2render voice` first")
    lipsync.render_section(photo, audio,
                           d / "build" / "avatar" / f"{a.section}.mp4",
                           force=a.force)


def cmd_serve(a):
    import uvicorn
    uvicorn.run("prompt2render.web.app:app", host=a.host, port=a.port, reload=a.reload)


# ----------------------------------------------------------------- stages ---

def cmd_voice(a):
    from prompt2render import voice
    d, s = _load(a.slug)
    voice.build(d, s, voice.settings(a, s), only=a.only, force=a.force)


def cmd_align(a):
    from prompt2render import align
    d, s = _load(a.slug)
    align.align(d, s, only=a.only, force=a.force, use_asr=not a.no_asr,
                asr_jobs=a.asr_jobs)


_RETIRED_SCENEKIT = (
    "`{cmd}` belonged to the SceneKit/matplotlib renderer, which is retired: "
    "scenekit.py, stills.py, the per-still timeline plan and their encoders are "
    "deleted, and Manim is the only renderer.\n"
    "      Use `prompt2render build {slug}` instead — it routes through the "
    "harness (generator_manim -> renderer_manim -> renderer_manim_finish) and "
    "runs the verifiers, the repair controller and the final QC suite.\n"
    "      `prompt2render manim {slug} <file.py> <Class>` still renders a "
    "hand-authored Manim scene."
)


def cmd_scenes(a):
    """Retired: the SceneKit scene generator."""
    sys.exit(_RETIRED_SCENEKIT.format(cmd="scenes", slug=a.slug))


def cmd_stills(a):
    """Retired: executed SceneKit modules into PNG stills."""
    sys.exit(_RETIRED_SCENEKIT.format(cmd="stills", slug=a.slug))


def cmd_plan(a):
    """Retired: the per-still frame-exact timeline plan."""
    sys.exit(_RETIRED_SCENEKIT.format(cmd="plan", slug=a.slug))


def cmd_encode(a):
    """Retired: one encoded clip per still-image transition."""
    sys.exit(_RETIRED_SCENEKIT.format(cmd="encode", slug=a.slug))


def cmd_finish(a):
    """Assemble hand-authored Manim sections using the harness muxer."""
    from prompt2render import finish
    d, script = _load(a.slug)
    clips = {sec.stem: d / "sections" / f"{sec.index:02d}.mp4"
             for sec in script.sections}
    final = finish.finish_manim(d, script, clips, burn=a.burn, style=a.style,
                                overlay=a.overlay or os.getenv("P2R_OVERLAY") or "off")
    cfg.say(f"finished {final}")


def cmd_check(a):
    from prompt2render import qc
    d, s = _load(a.slug)
    sys.exit(qc.check(d, s, strict=a.strict))


def _run_social_stage(a, project_dir, script) -> None:
    """Repurpose only after the YouTube stage has produced a final video."""
    from prompt2render import social

    platforms = tuple(getattr(a, "social_platforms", None) or social.PLATFORMS)
    try:
        manifest = social.repurpose(project_dir, script, platforms)
        cfg.say(f"social: manifest ready at {manifest}")
    except Exception as exc:
        cfg.warn(
            f"social repurposing failed gracefully: {type(exc).__name__}: {exc}"
        )


def cmd_social(a):
    from prompt2render import social

    d, s = _load(a.slug)
    manifest = social.repurpose(
        d,
        s,
        tuple(a.social_platforms or social.PLATFORMS),
    )
    print(manifest)


def _run_pipeline(d, s, a) -> int:
    """Retired: the SceneKit stills chain.

    This ran ``voice -> align -> scenes -> stills -> plan -> encode -> finish``
    against ``scenes.generate_all`` and the per-still timeline, both of which
    are deleted along with scenekit.py/stills.py. ``cmd_build`` now routes
    through the harness unconditionally; ``cmd_auto`` calls this only when it
    was not asked for the harness, so point the caller at the right command
    instead of raising an ImportError on modules that no longer exist.
    """
    raise SystemExit(
        "[prompt2render] the stills pipeline is retired (SceneKit/matplotlib "
        "removed; Manim is the only renderer).\n"
        "      Run `prompt2render build <slug>` (or `auto <slug>`) — both now "
        "route through the harness automatically."
    )


def cmd_build(a):
    """The whole chain. Every stage is cached, so re-running is cheap.

    Routes through the harness unconditionally. It used to call the raw
    ``_run_pipeline`` (voice -> align -> scenes -> stills -> plan -> encode ->
    finish) unless ``--harness`` was passed, with ``--manim`` additionally
    *requiring* ``--harness``. Now that Manim is the only renderer and
    ``generator_manim``/``renderer_manim``/``renderer_manim_finish`` are the
    default config, the harness is the only path that can produce a video --
    and it is also the only one that runs the verifiers, the repair controller
    and the final QC suite. ``--harness`` and ``--manim`` are therefore
    accepted and ignored, so existing commands and scripts keep working.
    """
    auds = _resolved_audiences(a)
    if auds:
        _apply_audience_to_script(
            cfg.project_dir(a.slug, getattr(a, "course", None)), auds[0],
            _read_brief(a.brief))
    d, s = _load(a.slug, getattr(a, "course", None))
    from prompt2render import lecture_build
    if lecture_build.is_lecture(s):
        from prompt2render import director as _director
        gate = _director.script_gate_status(d)
        if not gate["approved"] or gate.get("stale"):
            cfg.warn(f"script gate PENDING — {gate.get('reason', '')}. "
                     "Read script.md then run `prompt2render approve <slug>`.")
        with cfg.project_lock(d):
            final = lecture_build.build(d, s, args=a)
        print(f"\n{final}\n")
        return
    try:
        cmd_harness(a)
    finally:
        # Wrap whatever final.mp4 the harness produced -- a failed QC gate
        # exits non-zero, which previously skipped the glass layout entirely.
        if (d / "out" / "final.mp4").exists():
            try:
                _apply_layout(a, d)
            except Exception as e:  # never block delivery on the wrapper
                cfg.warn(f"layout wrapper failed: {e}")
    return


def cmd_oneshot(a):
    """Approved script -> final.mp4 -> strict QC, unattended.

    Refuses an unapproved script (the one human step). Runs `build` in a
    child process and restarts it after a crash (stages are cached, stale
    locks are taken over), then runs `check --strict`.
    """
    import subprocess
    import time
    d, _s = _load(a.slug, getattr(a, "course", None))
    from prompt2render import director as _director
    gate = _director.script_gate_status(d)
    if not gate["approved"] or gate.get("stale"):
        cfg.warn(f"oneshot refused: script gate PENDING -- {gate.get('reason', '')}. "
                 "Read script.md, then `prompt2render approve <slug>`.")
        raise SystemExit(2)
    final = d / "out" / "final.mp4"
    build_cmd = [sys.executable, str(Path(__file__).resolve()), "build", a.slug,
                 "--hitl-mode", a.hitl_mode]
    if a.glass:
        build_cmd.append("--glass")
    rc = 1
    for attempt in range(1, a.retries + 2):
        start = time.time()
        cfg.say(f"oneshot: build attempt {attempt}/{a.retries + 1}")
        rc = subprocess.call(build_cmd)
        built = final.exists() and final.stat().st_mtime >= start
        if built:
            break
        if rc == 0:
            break
        cfg.warn(f"oneshot: build exited {rc} without a fresh final.mp4 -- resuming from cache")
    if not final.exists():
        cfg.warn("oneshot: no final.mp4 after all attempts")
        raise SystemExit(rc or 1)
    qc = subprocess.call([sys.executable, str(Path(__file__).resolve()),
                          "check", a.slug, "--strict"])
    print(f"\n{final}\nQC strict: {'PASS' if qc == 0 else 'FAIL'}\n")
    raise SystemExit(qc)


def _layout_of(a, d) -> str:
    """--glass flag, else front matter `layout:` (glass|lecture|video)."""
    if getattr(a, "glass", False):
        return "glass"
    try:
        return str(project.parse_script(d / "script.md").meta.get("layout", "") or "").strip().lower()
    except Exception:
        return ""


def _apply_layout(a, d) -> None:
    """Post-build layouts that wrap out/final.mp4 (never block delivery)."""
    if _layout_of(a, d) != "glass" or getattr(a, "no_glass", False):
        return
    from prompt2render import glass_layout
    s = project.parse_script(d / "script.md")
    sub = str(s.meta.get("subtitle", "") or s.meta.get("course", "") or "")
    glass_layout.apply(d, title=str(s.title or d.name), subtitle=sub)


def _resolved_layout(a, course: str | None) -> str:
    """--layout, else the course's course.json "layout", else "video"."""
    if getattr(a, "layout", None):
        return a.layout
    parsed_course, _ = cfg.split_course_slug(a.slug, course)
    if parsed_course:
        conf = cfg.course_dir(parsed_course) / "course.json"
        if conf.exists():
            try:
                return str(json.loads(conf.read_text(encoding="utf-8")).get("layout") or "video")
            except (ValueError, OSError):
                cfg.warn(f"ignoring unreadable {conf}")
    return "video"

def _report_self_check(ctx, journal) -> None:
    """Run the harness self-check (P1-3) and surface what it finds.

    Never a gate -- this never raises and never calls sys.exit. It prints
    BLOCKING findings (a real, on-disk inconsistency, not a content
    judgment) and journals a harness.selfcheck summary event either way,
    so "did the harness's own bookkeeping check out" is answered from
    build/harness/events.jsonl even when nobody read the console output.
    """

    try:
        from prompt2render.harness.selfcheck import run_self_check

        findings = run_self_check(ctx)
    except Exception as exc:
        cfg.warn(f"harness self-check itself raised {type(exc).__name__}: {exc}")
        findings = []

    blocking = [f for f in findings if f.get("severity") == "BLOCKING"]

    for finding in blocking:
        cfg.warn(f"harness self-check: {finding.get('detail')}")

    if journal is not None:
        project = ctx.project_dir.name if ctx.project_dir else ""
        journal.append(
            event_type="harness.selfcheck",
            project=project,
            scene_id="__all__",
            status="fail" if blocking else "ok",
            payload={
                "total_findings": len(findings),
                "blocking": len(blocking),
            },
        )


def cmd_agent(a):
    """Goal-directed, budgeted triage/repair loop (holds the project lock).

    Unlike ``harness``, this does not walk a fixed stage list: it observes
    the project's real verification state, chooses an action from a typed
    tool registry, measures the effect, and stops on evidence or budget.
    """
    d, s = _load(a.slug, getattr(a, "course", None))
    with cfg.project_lock(d):
        return _cmd_agent_locked(a, d, s)


def _cmd_agent_locked(a, d, s):
    from prompt2render import agent as agent_pkg
    from prompt2render.harness.context import SceneContext
    from prompt2render.harness.journal import EventJournal
    from prompt2render.harness.loader import (
        build_plugins,
        build_repair_controller,
        load_config,
    )
    from prompt2render.harness.logging_ import StructuredLogger

    config_path = Path(a.config) if getattr(a, "config", None) else None
    cfg_dict = load_config(config_path)

    context = SceneContext(prompt=d / "script.md", project_dir=d)
    repair_controller = None

    if not getattr(a, "no_repair", False):
        # A missing/broken plugin DAG must not stop the agent from running:
        # findings can still be observed, linted and reported without a
        # repair path, and saying so is more useful than exiting.
        try:
            plugins = build_plugins(cfg_dict)
            log_path = d / "build" / "harness" / "log.jsonl"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            repair_controller = build_repair_controller(
                plugins,
                config=cfg_dict,
                logger=StructuredLogger(log_path),
                log_path=d / "build" / "harness" / "repair_log.jsonl",
                journal=EventJournal(d / "build" / "harness" / "events.jsonl"),
            )
        except (Exception, SystemExit) as exc:
            cfg.warn(
                f"agent: repair controller unavailable ({exc}); running in "
                "observe/report mode"
            )
            repair_controller = None

    session = agent_pkg.AgentSession(
        project_dir=d,
        context=context,
        script=s,
        repair_controller=repair_controller,
    )

    budget = agent_pkg.Budget(
        max_steps=int(getattr(a, "max_steps", 8) or 8),
        max_llm_calls=int(getattr(a, "max_llm_calls", 0) or 0),
        max_seconds=float(getattr(a, "minutes", 10) or 10) * 60.0,
        max_mutations=int(getattr(a, "max_mutations", 3) or 0),
    )

    def _print_event(kind, payload):
        if kind == "decide":
            cfg.say(f"  decide: {payload['tool']} {payload['args']} "
                    f"({payload['source']})")
        elif kind == "act":
            status = "ok" if payload["ok"] else f"FAILED: {payload['error']}"
            cfg.say(f"  act:    {payload['tool']} -> {status} "
                    f"[{payload['duration_s']:.2f}s]")
        elif kind == "reflect":
            cfg.say(f"  reflect: {payload['verdict']} "
                    f"confidence {payload['confidence']}/3"
                    + (f" (missing: {', '.join(payload['missing'])})"
                       if payload.get("missing") else ""))

    loop = agent_pkg.AgentLoop(
        session,
        goal=getattr(a, "goal", None) or "",
        budget=budget,
        transcript_path=d / "build" / "agent" / "transcript.jsonl",
        dry_run=bool(getattr(a, "dry_run", False)),
        on_event=_print_event,
    )

    cfg.say(
        f"agent: {d.name} — budget {budget.describe()}"
        + (" (dry run)" if loop.dry_run else "")
    )

    run = loop.run()

    for line in run.transcript.summary_lines():
        cfg.say(line)

    cfg.say("")
    cfg.say(f"agent: {run.summary()}")

    if getattr(a, "json", False):
        print(json.dumps(run.to_dict(), indent=2, ensure_ascii=False))

    report = d / "build" / "agent" / "agent_run.md"
    if any(
        action["tool"] == "write_report" and action["ok"]
        for action in run.actions
    ) and report.exists():
        cfg.say(f"report: {report}")

    if not run.ok:
        raise SystemExit(1)


def cmd_harness(a):
    """Run the harness pipeline explicitly (holds the project run-lock)."""
    d, _ = _load(a.slug, getattr(a, "course", None))
    with cfg.project_lock(d):
        _cmd_harness_locked(a)


def _apply_repair_cli_overrides(a, cfg_dict: dict) -> None:
    """Forward --no-repair/--max-repairs/--max-total-repairs into config.

    --no-repair keeps the router enabled but zeroes both budgets (rather
    than disabling the router outright): with no repair attempts possible,
    every blocking scene finding immediately takes the normal
    budget-exhausted path -- eligible findings downgrade to WARNING,
    exhausted scenes drop from the assembly -- so the run still ships a
    video in a single render -> verify -> assemble pass instead of
    hard-failing on the first defect.
    """
    router_cfg = cfg_dict.setdefault("repair_router", {})
    if getattr(a, "no_repair", False):
        router_cfg["max_repairs_per_scene"] = 0
        router_cfg["max_total_repairs"] = 0
        cfg.say("harness: repairs disabled via --no-repair "
                "(single pass: render -> verify -> assemble; "
                "unfixable scenes downgrade/drop per policy)")
    for attr, key in (("max_repairs", "max_repairs_per_scene"),
                      ("max_total_repairs", "max_total_repairs")):
        value = getattr(a, attr, None)
        if value is not None:
            router_cfg[key] = int(value)


def _cmd_harness_locked(a):
    """Run the harness pipeline explicitly."""
    from prompt2render.harness.context import SceneContext
    from prompt2render.harness.events import EventBus
    from prompt2render.harness.loader import build_plugins, build_repair_router
    from prompt2render.harness.logging_ import StructuredLogger
    from prompt2render.harness.runner import GateFailure, HarnessRunner
    
    d, s = _load(a.slug)
    script_path = d / "script.md"

    # The harness now wraps voice and align natively via GeneratorVoicePlugin
    # and GeneratorAlignPlugin.
    config_path = Path(a.config) if getattr(a, "config", None) else None
    
    from prompt2render.harness.loader import load_config
    cfg_dict = load_config(config_path)
    _apply_repair_cli_overrides(a, cfg_dict)

    # Phase 1 director: persist the per-section render plan (auditable,
    # replayable) and surface the HITL script gate. Never breaks a build.
    try:
        from prompt2render import director as _director
        _rr = cfg_dict.get("repair_router", {}) if isinstance(cfg_dict, dict) else {}
        _plans = _director.plan_project(
            d, s, requested=str(getattr(a, "renderer", None) or "auto"),
            max_repairs_per_scene=int(_rr.get("max_repairs_per_scene", 3) or 3),
            max_total_repairs=int(_rr.get("max_total_repairs", 12) or 12),
        )
        _director.write_plan(d, _plans)
        print(_director.render_plan_table(_plans))
        _gate = _director.script_gate_status(d)
        _unattended = os.environ.get("P2R_AUTO", "").strip() == "1"
        if not _gate["approved"] or _gate.get("stale"):
            _msg = (f"script gate PENDING — {_gate.get('reason', '')}. "
                    "Read script.md then run `prompt2render approve <slug>`.")
            _hitl = str(getattr(a, "hitl_mode", None) or "autonomous").strip().lower()
            if _hitl == "human_approval" and not _unattended:
                sys.exit(f"[prompt2render] {_msg}")
            cfg.warn(_msg)
    except SystemExit:
        raise
    except Exception as _exc:  # noqa: BLE001 -- observability only
        cfg.warn(f"director plan skipped: {_exc}")

    # Forward CLI arguments into the plugin config so the harness wrappers
    # can respect them just like the raw pipeline did.
    if "planner_script" not in cfg_dict:
        cfg_dict["planner_script"] = {}
    cfg_dict["planner_script"]["force"] = getattr(a, "redraft", False)

    if "generator_voice" not in cfg_dict:
        cfg_dict["generator_voice"] = {}
    # Backend precedence: explicit CLI --backend/--manual-voice > script.md
    # front matter (`tts_backend:`, stamped by `new --lang hi-en`) > env >
    # harness config file > chatterbox. Without the front-matter layer the
    # default below always overwrote the authored backend, so a Hinglish
    # project was voiced by the environment default instead of edge.
    _script_backend = (getattr(s, "meta", None) or {}).get("tts_backend")
    _cli_backend = getattr(a, "backend", None)
    if getattr(a, "manual_voice", False):
        _cli_backend = "own"
    cfg_dict["generator_voice"]["backend"] = (
        _cli_backend
        or _script_backend
        or os.environ.get("P2R_TTS_BACKEND", "").strip()
        or cfg_dict["generator_voice"].get("backend")
        or "chatterbox")
    _be = str(cfg_dict["generator_voice"]["backend"]).strip().lower()
    if _be == "voicebox":
        _default_voice = os.environ.get("P2R_VOICEBOX_PROFILE", "ProfLone").strip() or "ProfLone"
    elif _be == "voicestudio":
        from prompt2render import voicestudio_tts
        _default_voice = voicestudio_tts.default_profile()
    elif _be == "chatterbox":
        _default_voice = "default"
    elif _be == "gemini":
        from prompt2render import gemini_tts
        _default_voice = gemini_tts.default_voice()
    elif _be == "edge":
        # Leave unset: voice.build resolves the Edge voice from the narration
        # language (--lang hi-en -> hi-IN-MadhurNeural). P2R_EDGE_VOICE can
        # still pin one explicitly.
        _default_voice = ""
    else:
        _default_voice = "bm_george"
    # Respect an explicit voice in the config file (e.g. a project's pinned
    # professor voice) when the CLI provides no --voice override. Previously
    # this unconditionally fell back to _default_voice, silently re-voicing
    # every section on each harness run.
    _cli_voice = getattr(a, "voice", None)
    if _be == "edge":
        # edge picks its voice from the narration language; a pinned kokoro
        # name (bm_george) would only make it warn and fall back.
        cfg_dict["generator_voice"]["kokoro_voice"] = _cli_voice or ""
    else:
        cfg_dict["generator_voice"]["kokoro_voice"] = (
            _cli_voice
            or cfg_dict["generator_voice"].get("kokoro_voice")
            or _default_voice)
    cfg_dict["generator_voice"]["kokoro_speed"] = getattr(a, "speed", None) or 1.0
    cfg_dict["generator_voice"]["lufs"] = getattr(a, "lufs", None) or cfg.LUFS

    # --blender rides the fetcher_assets plugin (same advisory asset family
    # as the freefetch stage). ON by default: detection is a local audit plus
    # prompt wiring, costs nothing, and is the only way a section ever learns
    # a photoreal still exists for it. `--no-blender` opts out (front matter
    # `blender: off` does the same per project).
    cfg_dict.setdefault("fetcher_assets", {})["blender"] = not bool(
        getattr(a, "no_blender", False))
    # --assets {auto,manim,meshy,blender,off}: the asset strategy for this
    # build (generated-3D opt-in, local-Blender-only, or code-only). Script
    # front matter `assets_mode:` wins over the flag. Meshy itself is only
    # ever used when MESHY_ENABLED/MESHY_API_KEY are set; every other
    # outcome degrades to Blender/Iconify/Manim -- never a build failure.
    _assets_mode = str(getattr(a, "assets", "") or "").strip().lower()
    if _assets_mode:
        cfg_dict.setdefault("fetcher_assets", {})["assets"] = _assets_mode

    if "renderer_encode" not in cfg_dict:
        cfg_dict["renderer_encode"] = {}
    cfg_dict["renderer_encode"]["jobs"] = getattr(a, "jobs", None)
    
    if "renderer_finish" not in cfg_dict:
        cfg_dict["renderer_finish"] = {}
    cfg_dict["renderer_finish"]["burn"] = getattr(a, "burn", False)
    # Opt-in Remotion overlay pass (--overlay remotion / $P2R_OVERLAY).
    # None here lets remotion_overlay.resolve_mode fall back to the env var.
    cfg_dict["renderer_finish"]["overlay"] = (
        getattr(a, "overlay", None)
        or ((getattr(s, "meta", None) or {}).get("overlay") or None))

    # Tier 2 Phase 8-9 (F13 fix): generator_manim/renderer_manim_finish/
    # verifier_manim_final_qc are now normal REGISTRY entries, so selecting
    # Manim mode is pure config toggling resolved by build_plugins() itself
    # -- no post-hoc plugin-list splicing needed. Each Manim/stills pair
    # declares the same effect (code_artifacts / render_artifacts /
    # final_video), so the loader's existing effect-collision rejection is
    # what enforces "exactly one enabled at a time", the same mechanism
    # that already governed renderer_stills/renderer_manim before this fix.
    #
    # A stale config from an earlier experimental run must not inject Manim
    # into ordinary --harness builds. Only an explicit --manim opts in.
    if not getattr(a, "manim", False):
        cfg_dict.setdefault("generator_manim", {})["enabled"] = False
        cfg_dict.setdefault("renderer_manim", {})["enabled"] = False
        cfg_dict.setdefault("renderer_manim_finish", {})["enabled"] = False
        cfg_dict.setdefault("verifier_manim_final_qc", {})["enabled"] = False
        # Tier 3 Phase 11/12: only meaningful for Manim clips; nothing to
        # observe on the stills path.
        cfg_dict.setdefault("observer_visual", {})["enabled"] = False
        cfg_dict.setdefault("verifier_motion", {})["enabled"] = False
    else:
        cfg_dict.setdefault("generator_code", {})["enabled"] = False
        cfg_dict.setdefault("generator_manim", {})["enabled"] = True
        cfg_dict.setdefault("renderer_stills", {})["enabled"] = False
        cfg_dict.setdefault("renderer_manim", {})["enabled"] = True
        cfg_dict.setdefault("renderer_finish", {})["enabled"] = False
        cfg_dict.setdefault("renderer_manim_finish", {})["enabled"] = True
        # verifier_final_qc now runs on the Manim path too. It used to be
        # force-disabled here, which meant the production path ran with *no*
        # qc.check() suite at all -- no loudness, clipping, dead-air, a/v-sync,
        # caption-drift, container-fidelity or black/freeze measurement -- while
        # the stills path got all of them. Its only renderer-specific gate is
        # `layout`, which reads scenekit audit records and already SKIPs
        # cleanly when a project has no scene modules; everything else is
        # measured from out/final.mp4 and the alignment, so it is
        # renderer-agnostic. renderer_manim_finish is ordered before it (that
        # stage declares final_video, which this verifier depends on).
        cfg_dict.setdefault("verifier_final_qc", {})["enabled"] = True
        # verifier_manim_final_qc is now a thin delegator to the same
        # qc.check() suite, so enabling it too would be a strict subset of the
        # work -- and both declare the `final_qc` effect, which the loader
        # rejects as a collision.
        cfg_dict.setdefault("verifier_manim_final_qc", {})["enabled"] = False
        # Tier 3 Phase 11 (F3/F4): closes the loop for the Manim path --
        # RenderArtifact.audit was always None there before this, so
        # verifier_spatial always reported skip.
        cfg_dict.setdefault("observer_visual", {})["enabled"] = True
        # Tier 3 Phase 12: first real producer of the "motion" quality
        # dimension (quality_report.py).
        cfg_dict.setdefault("verifier_motion", {})["enabled"] = True
        # Manim produces one complete clip per section directly -- the
        # stills-only per-frame Ken-Burns plan/encode stages (F12: this used
        # to mean the whole production tail was disabled and --manim could
        # never reach a shippable final video) are simply not needed.
        cfg_dict.setdefault("generator_timeline", {})["enabled"] = False
        cfg_dict.setdefault("renderer_encode", {})["enabled"] = False
        # generator_publish/verifier_audio no longer force-disabled: both
        # only need out/final.mp4 to exist, which renderer_manim_finish now
        # produces within the harness itself (verifier_audio's old comment,
        # "assemble runs *after* the harness", no longer applies).
        cfg.say("harness: running in experimental --manim mode")

    # --fast-draft (opt-in): draft-speed Manim at 480p15 with the Tier-3
    # visual observers off. Default quality path is untouched.
    if getattr(a, "fast_draft", False):
        os.environ["P2R_MANIM_QUALITY"] = "l"
        cfg_dict.setdefault("observer_visual", {})["enabled"] = False
        cfg_dict.setdefault("verifier_motion", {})["enabled"] = False
        cfg.say("fast-draft: 480p15 Manim, observer_visual/verifier_motion off")

    # Tier 4: HITL extension -- three modes over the SAME hitl_feedback.json
    # contract (SS18, "must be extended, not replaced"). AUTONOMOUS is
    # today's unchanged behaviour (default): verifier_hitl_approval stays
    # off, a hard GateFailure just exits. HUMAN_APPROVAL turns on the new
    # publish-blocking approval gate. HUMAN_ON_FAILURE doesn't touch any
    # plugin at all -- see the GateFailure handler below, where it drafts a
    # review-needed file instead of just exiting.
    hitl_mode = str(getattr(a, "hitl_mode", None) or "autonomous").strip().lower()

    if hitl_mode not in ("autonomous", "human_on_failure", "human_approval"):
        cfg.warn(f"unknown --hitl-mode {hitl_mode!r}; falling back to autonomous")
        hitl_mode = "autonomous"

    cfg_dict.setdefault("verifier_hitl_approval", {})["enabled"] = (
        hitl_mode == "human_approval"
    )

    plugins = build_plugins(config=cfg_dict)

    # Publish renderer routing inputs for scenes.generate (the pre-codegen
    # decision point): the allowed set derives from the enabled consumer
    # plugins, and an explicit non-auto --renderer overrides per STEP 19.
    # Neither changes any plugin's own behavior; unset env preserves the
    # historical manim/matplotlib routing exactly.
    import os as _os
    from prompt2render.render_router import export_allowed_env
    export_allowed_env([p.name for p in plugins])
    _cli_renderer = str(getattr(a, "renderer", None) or "auto").strip().lower()
    if _cli_renderer == "manim3d":
        # Deprecated alias: same unified Manim pipeline, 3D forced at
        # compile time. Normalize early so every downstream consumer sees
        # the primary name.
        cfg.say("renderer 'manim3d' is deprecated: using unified 'manim' "
                "pipeline (ThreeDScene selected per scene at compile time)")
        _cli_renderer = "manim"
    if _cli_renderer in {"manim", "threejs", "hybrid", "matplotlib",
                           "atlas"}:
        _os.environ["P2R_RENDERER"] = _cli_renderer
        cfg.say(f"renderer override: P2R_RENDERER={_cli_renderer}")
    else:
        _os.environ.pop("P2R_RENDERER", None)

    log_path = d / "build" / "harness" / "log.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = StructuredLogger(log_path)
    bus = EventBus()

    # Durable, append-only build event journal -- the replayable record of
    # what happened to each scene, distinct from log.jsonl (per-plugin
    # invocation) and repair_log.jsonl (per-repair-cycle decisions). See
    # harness/journal.py's module docstring for why this is a separate
    # file rather than a reformatting of either.
    from prompt2render.harness.journal import EventJournal

    journal = EventJournal(d / "build" / "harness" / "events.jsonl")

    # The repair controller is the single authority over the repair
    # lifecycle: detect -> snapshot -> repair -> re-verify every scene
    # verifier -> compare against the accepted scene -> accept or restore.
    # The router underneath it only routes and executes; it no longer
    # decides whether a repair worked.
    from prompt2render.harness.loader import build_repair_controller

    repair_controller = build_repair_controller(
        plugins,
        config=cfg_dict,
        logger=logger,
        log_path=d / "build" / "harness" / "repair_log.jsonl",
        journal=journal,
    )

    if repair_controller is not None:
        repair_controller.router.attach(bus=bus)

    # Clear any candidate trees left by an interrupted earlier run so a
    # stale sidecar can never be mistaken for this run's work.
    from prompt2render.harness import workspace as _workspace

    _workspace.cleanup_candidates(d)


    # Attach live progress UI if running in a TTY
    progress = None
    import sys
    if sys.stdout.isatty():
        from prompt2render.harness.progress import HarnessProgressUI
        progress = HarnessProgressUI(total_stages=len(plugins))
        progress.attach(bus)
        
    ctx = SceneContext(prompt=script_path, project_dir=d)
    runner = HarnessRunner(
        plugins,
        logger,
        bus,
        repair_controller=repair_controller,
        journal=journal,
    )

    cfg.say(f"running harness over {a.slug}: " + " -> ".join(p.name for p in plugins))
    try:
        ctx = runner.run(ctx)
    except GateFailure as e:
        if progress:
            progress.stop()
        # Tier 3 Phase 10: written on both outcomes -- check_results is only
        # known-complete once the runner has finished, and the report is
        # arguably most useful exactly when the run failed. write_quality_report
        # never raises, so this can't mask the real GateFailure below.
        from prompt2render.harness.quality_report import write_quality_report
        write_quality_report(ctx.check_results, ctx.project_dir)

        # Canonical per-scene reports (section 3)
        try:
            from prompt2render.harness.scene_report import write_scene_report, archive_revision
            for _stem in list(getattr(ctx, "scene_plan", []) or []):
                _s = str(getattr(_stem, "stem", "") or "").strip()
                if _s:
                    write_scene_report(ctx, _s)
                    archive_revision(ctx, _s)
            for _s in list(getattr(ctx, "code_artifacts", {}) or {}):
                if _s and _s not in {str(getattr(e, "stem", "")) for e in (getattr(ctx, "scene_plan", []) or [])}:
                    write_scene_report(ctx, _s)
                    archive_revision(ctx, _s)
        except Exception:
            pass

        # P1-2: backfill build/harness/revisions.json for any scene that
        # reached a positive revision this run but has no repair-cycle
        # history yet (never repaired, or repaired in an earlier process
        # whose in-memory scene_versions did not survive). Never raises.
        from prompt2render.harness.revision_history import seed_from_context
        seed_from_context(ctx.project_dir, ctx)

        # P1-3: the harness's own consistency audit -- never a new gate,
        # only a printed/journaled fact. See selfcheck.py's module
        # docstring: this is what stands between "an LLM said it fixed
        # it" and an actual answer about what is on disk.
        _report_self_check(ctx, journal)

        # P2-1: run metrics -- pure aggregation over the repair
        # controller's own decision log and log.jsonl's already-recorded
        # duration_s. Never raises.
        from prompt2render.harness.metrics import write_metrics_report
        write_metrics_report(
            ctx.project_dir,
            repair_controller.decisions if repair_controller is not None else [],
            log_path=log_path,
        )

        # Experiment summary (section 19): same aggregation discipline as
        # metrics/quality_report -- pure function over already-produced
        # evidence, never raises, written on both outcomes so a failed run's
        # trajectory is still reportable.
        try:
            from prompt2render.harness.experiment_summary import write_experiment_summary
            write_experiment_summary(
                ctx.project_dir,
                ctx,
                repair_controller.decisions if repair_controller is not None else [],
                log_path=log_path,
            )
        except Exception:
            pass

        # Tier 3 Phase 15: same reasoning -- the repair controller's
        # decision log is complete regardless of the final gate outcome,
        # and a hard-failed run's repair episodes are exactly the ones
        # worth remembering for next time. Never raises.
        #
        # Bug fix: this used to read ctx.repair_records, a list only the
        # OLD router-owned repair path ever populated -- RepairController
        # (the current repair owner) never wrote to it, so
        # experience_memory.jsonl was never actually produced by any real
        # run. from_decision_records reads the controller's own
        # authoritative decisions instead.
        from prompt2render.harness.experience import (
            append_experience,
            from_decision_records,
        )
        if repair_controller is not None:
            append_experience(
                ctx.project_dir,
                from_decision_records(repair_controller.decisions),
            )

        # Tier 4, HUMAN_ON_FAILURE mode: draft hitl_review_needed.json from
        # this exact failure's findings instead of leaving the human to
        # hand-author reject entries from scratch by reading logs (today's
        # only documented workflow, HITL_WORKFLOW.md). Never raises, and
        # never touches hitl_feedback.json itself -- see harness/hitl.py's
        # docstring for why a separate, inert draft file is the safe choice.
        if hitl_mode == "human_on_failure":
            from prompt2render.harness.hitl import write_review_draft

            draft_path = write_review_draft(ctx.project_dir, e.findings)

            if draft_path is not None:
                cfg.say(
                    f"HUMAN_ON_FAILURE: drafted {draft_path} -- review it, "
                    "then edit/rename it to hitl_feedback.json (see "
                    "HITL_WORKFLOW.md) and re-run."
                )

        sys.exit(f"[prompt2render] harness hard gate failed: {e}")
    finally:
        if progress:
            progress.stop()

    from prompt2render.harness.quality_report import write_quality_report
    write_quality_report(ctx.check_results, ctx.project_dir)

    # Canonical per-scene reports (section 3): one JSON per scene under
    # build/reports/scenes/<id>.json plus per-revision archives. Written on
    # both success and GateFailure so the next generation sees evidence.
    try:
        from prompt2render.harness.scene_report import write_scene_report, archive_revision
        for _stem in list(getattr(ctx, "scene_plan", []) or []):
            _s = str(getattr(_stem, "stem", "") or "").strip()
            if _s:
                write_scene_report(ctx, _s)
                archive_revision(ctx, _s)
        # Also cover stems that have a code artifact but no scene_plan entry
        for _s in list(getattr(ctx, "code_artifacts", {}) or {}):
            if _s and _s not in {str(getattr(e, "stem", "")) for e in (getattr(ctx, "scene_plan", []) or [])}:
                write_scene_report(ctx, _s)
                archive_revision(ctx, _s)
    except Exception:
        pass

    # P1-2: see the matching comment in the GateFailure branch above.
    from prompt2render.harness.revision_history import seed_from_context
    seed_from_context(ctx.project_dir, ctx)

    # P1-3: see the matching comment in the GateFailure branch above.
    _report_self_check(ctx, journal)

    # P2-1: see the matching comment in the GateFailure branch above.
    from prompt2render.harness.metrics import write_metrics_report
    write_metrics_report(
        ctx.project_dir,
        repair_controller.decisions if repair_controller is not None else [],
        log_path=log_path,
    )

    try:
        from prompt2render.harness.experiment_summary import write_experiment_summary
        write_experiment_summary(
            ctx.project_dir,
            ctx,
            repair_controller.decisions if repair_controller is not None else [],
            log_path=log_path,
        )
    except Exception:
        pass

    # Bug fix: write_self_correction_report(final_pass=True) was never
    # called anywhere -- the three existing call sites are all inside
    # runner.py's failure paths (gate failure, stage exception,
    # finalization failure). A successful run therefore left
    # out/self_correction_report.json either absent or holding a stale
    # report from the project's last *failed* attempt, silently claiming
    # final_pass=False for a build that just shipped out/final.mp4. Called
    # unguarded here, matching every existing call site inside
    # runner.py's own failure paths (none of them wrap it either).
    #
    # The True passed here is not taken on trust:
    # write_self_correction_report re-validates it against
    # compute_final_pass (logging_.py:542-544) and downgrades it with a
    # recorded reason, so this cannot contradict experiment_summary.json.
    # Passing the computed value instead would only skip that redundant
    # second computation -- but the *reason* is otherwise only visible
    # inside self_correction_report.json, so surface it on the console too
    # rather than letting a run quietly not be certifiably PASS.
    from prompt2render.harness.logging_ import (
        compute_final_pass,
        write_self_correction_report,
    )
    _final_pass, _final_reason = compute_final_pass(ctx)
    if not _final_pass:
        cfg.warn(
            "harness run finished without a gate failure, but is not "
            f"certifiably PASS: {_final_reason}"
        )
    write_self_correction_report(
        ctx,
        final_pass=True,
        repair_controller=repair_controller,
    )

    # Tier 3 Phase 15: durable, cross-run experience memory -- see
    # harness/experience.py's module docstring for the gap this closes
    # (repair_context is deleted on success; self_correction_report.json is
    # overwritten every run; nothing previously survived across builds).
    #
    # Bug fix: see the matching comment in the GateFailure branch above --
    # ctx.repair_records is never populated by the current repair
    # controller; from_decision_records(repair_controller.decisions) is.
    from prompt2render.harness.experience import (
        append_experience,
        from_decision_records,
    )
    if repair_controller is not None:
        append_experience(
            ctx.project_dir,
            from_decision_records(repair_controller.decisions),
        )

    # The default harness now runs timeline -> encode -> finish -> final QC ->
    # publish natively. Do not run qc.check a second time; it would repeat the
    # expensive independent caption-drift transcription. The final-QC plugin
    # has already recorded the authoritative result in the harness log.
    if getattr(a, "manim", False):
        # --- Hard assembly gate: no stale assembly after HITL regeneration ---
        # Blocking conditions (any one aborts assembly):
        #  1. Any BLOCKING fail in any check_results (including non-gate plugins
        #     that emitted BLOCKING for the repaired stems).
        #  2. Non-empty repair_context — a regenerated stem has not yet been
        #     re-rendered and re-verified through execution + temporal + semantic.
        #  3. Stale or missing clip for any repaired/HITL stem (render artifact
        #     absent or older than its code artifact).
        #  4. Missing PASS from execution/temporal/semantic for a repaired stem
        #     (a verifier that only emitted "skip" is not proof of correctness).
        import json as _json
        blocking: list[str] = []
        for plugin_name, findings in ctx.check_results.items():
            for f in (findings or []):
                if not isinstance(f, dict):
                    continue
                if str(f.get("status", "")).lower() == "fail" and str(f.get("severity", "")) == "BLOCKING":
                    stem = f.get("stem") or f.get("scene_id") or "?"
                    blocking.append(f"{plugin_name}:{stem}:{f.get('finding_type','?')}:{f.get('detail') or f.get('message','')[:120]}")
        if blocking:
            sys.exit("[prompt2render] aborting assembly: unresolved BLOCKING findings:\n  " + "\n  ".join(blocking))

        # HITL rejects still on disk are authoritative even if the in-memory
        # repair_context was deduplicated this pass.  While any reject
        # remains, assembly must not run — the user explicitly asked for
        # regeneration of those sections (same hitl.json → generate again).
        hitl_rejects: set[str] = set()
        hitl_file = d / "hitl_feedback.json"
        if hitl_file.exists():
            try:
                data = _json.loads(hitl_file.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    for k, v in data.items():
                        if isinstance(v, dict) and v.get("status") == "reject":
                            hitl_rejects.add(str(k))
            except Exception:
                pass
        if hitl_rejects:
            # Do NOT allow assembly while HITL still lists rejects, even if
            # clips look fresh and verifiers pass — the fresh render is the
            # *result* of the reject, but the reject itself must be cleared
            # by the user to signal acceptance.  This prevents the stale-
            # assembly bug where 01/07 were regenerated but immediately
            # assembled without a blocking gate.
            sys.exit(
                "[prompt2render] aborting assembly: HITL rejects remain for "
                f"{sorted(hitl_rejects)} in {hitl_file}. "
                "Regenerated sections have fresh clips but assembly is blocked "
                "until you remove those entries from hitl_feedback.json or set "
                'them to {"status":"accept"}.'
            )

        pending_stems: set[str] = set(ctx.repair_context.keys()) | hitl_rejects

        # Stems that were repaired but whose render artifact is stale/missing
        # must block assembly — otherwise sections/01.mp4 would still be the
        # old clip padded to the narration length.
        stale: list[str] = []
        missing_pass: list[str] = []
        for stem in sorted(pending_stems):
            art = ctx.code_artifacts.get(stem)
            rend = ctx.render_artifacts.get(stem)
            # A pending stem must have a fresh render artifact with a non-empty manifest
            if not rend or not getattr(rend, "manifest", None):
                stale.append(f"{stem}: missing render artifact (regenerated code has not been re-rendered)")
                continue
            # Prefer clip manifest entry, fall back to sections/XX.mp4 mtime
            try:
                code_mtime = art.path.stat().st_mtime if art and art.path and art.path.exists() else 0
            except Exception:
                code_mtime = 0
            clip_path = None
            try:
                # renderer_manim stores sections/XX.mp4 in manifest[0].mp4
                if rend.manifest and isinstance(rend.manifest[0], dict):
                    cand = rend.manifest[0].get("mp4")
                    if cand:
                        from pathlib import Path as _P
                        cand_p = _P(cand)
                        if cand_p.exists():
                            clip_path = cand_p
                if clip_path is None:
                    # Fallback to on-disk section clip
                    cand2 = d / "sections" / f"{stem}.mp4"
                    if cand2.exists():
                        clip_path = cand2
                    else:
                        # Not hard-coded to "1080p30": Manim names that
                        # directory after the resolution/fps it actually
                        # rendered at, so a literal stops matching the moment
                        # P2R_MANIM_QUALITY or the fps moves.
                        from prompt2render.visuals import latest_manim_clip
                        cand3 = latest_manim_clip(d, stem)
                        if cand3 is not None:
                            clip_path = cand3
            except Exception:
                clip_path = None
            if clip_path is None or not clip_path.exists():
                stale.append(f"{stem}: clip file missing on disk")
                continue
            try:
                clip_mtime = clip_path.stat().st_mtime
            except Exception:
                clip_mtime = 0
            # Allow 1s clock granularity; fresh clip must be >= code mtime
            if code_mtime and clip_mtime + 0.5 < code_mtime:
                stale.append(f"{stem}: stale clip (clip {clip_mtime:.0f} < code {code_mtime:.0f} at {clip_path})")
                continue
            if clip_path.stat().st_size < 1024:
                stale.append(f"{stem}: clip truncated (<1k) at {clip_path}")
                continue

            # Execution / temporal / semantic must have an explicit PASS for this stem,
            # not merely an absent failure (skip is not a pass).
            for verifier in ("verifier_execution", "verifier_temporal", "verifier_semantic"):
                results = ctx.check_results.get(verifier, [])
                stem_results = [r for r in results if isinstance(r, dict) and str(r.get("stem") or r.get("scene_id") or "") == str(stem)]
                has_pass = any(str(r.get("status", "")).lower() == "pass" for r in stem_results)
                has_blocking_fail = any(str(r.get("status", "")).lower() == "fail" and str(r.get("severity","")) == "BLOCKING" for r in stem_results)
                if has_blocking_fail:
                    missing_pass.append(f"{stem}: {verifier} still BLOCKING")
                elif not has_pass:
                    # Temporal verifier emits "skip" when clip missing — that is not verification.
                    # For a repaired stem we require a real pass.
                    missing_pass.append(f"{stem}: {verifier} has no PASS (results={stem_results[:1]})")
        if stale or missing_pass:
            msgs = []
            if stale:
                msgs.append("stale/missing clips: " + "; ".join(stale))
            if missing_pass:
                msgs.append("unverified repaired stems: " + "; ".join(missing_pass))
            if pending_stems:
                msgs.append(f"pending repair_context/hitl stems: {sorted(pending_stems)}")
            sys.exit("[prompt2render] aborting assembly: regenerated sections have not completed fresh render + execution/temporal/semantic gates:\n  " + "\n  ".join(msgs))

        # Also block if *any* repair_context remains for non-HITL stems
        if ctx.repair_context:
            sys.exit(f"[prompt2render] aborting assembly: non-empty repair_context remains: {sorted(ctx.repair_context.keys())}")

        # Manim mode: renderer_manim_finish already built out/final.mp4 via
        # finish.finish_manim (branded: outro + watermark). The stills-path
        # assemble.assemble() must NOT run here -- it rebuilds final.mp4
        # from sections/*.mp4 with no branding, silently dropping the
        # outro every run. Instead, verify the harness-built final is
        # fresh and complete (outro included), rebuilding deterministically
        # via finish_manim only if it is missing, stale, or outro-less.
        from prompt2render import finish as _finish_mod
        final = d / "out" / "final.mp4"
        need_rebuild = False
        rebuild_reason = ""
        if not final.exists() or final.stat().st_size < 1024:
            need_rebuild, rebuild_reason = True, "missing or trivial"
        else:
            try:
                newest_clip = max(
                    (d / "sections" / f"{sec.stem}.mp4").stat().st_mtime
                    for sec in s.sections
                    if (d / "sections" / f"{sec.stem}.mp4").exists()
                )
                if final.stat().st_mtime + 1.0 < newest_clip:
                    need_rebuild, rebuild_reason = True, "older than section clips"
                else:
                    try:
                        import json as _branding_json
                        _branding = _branding_json.loads(
                            (d / "build" / "branding.json").read_text(encoding="utf-8")
                        )
                        _outro_dur = float(_branding.get("outro_duration_s", 0.0) or 0.0)
                    except Exception:
                        _outro_dur = 0.0
                    try:
                        from prompt2render import voice as _voice_mod
                        _amap = _voice_mod.audio_map(d)
                        _program_dur = sum(
                            float(_amap["sections"][sec.stem]["dur"]) for sec in s.sections
                        )
                    except Exception:
                        _program_dur = 0.0
                    if _program_dur > 0:
                        _actual = cfg.duration(final)
                        if _actual + 2.0 < _program_dur + _outro_dur:
                            need_rebuild, rebuild_reason = (
                                True,
                                f"outro missing (final {_actual:.1f}s < "
                                f"program {_program_dur:.1f}s + outro {_outro_dur:.1f}s)",
                            )
            except Exception as _verify_exc:
                need_rebuild, rebuild_reason = True, f"verification failed: {_verify_exc}"
        if need_rebuild:
            cfg.say(f"harness: rebuilding Manim final video ({rebuild_reason})...")
            section_clips = {
                sec.stem: d / "sections" / f"{sec.stem}.mp4" for sec in s.sections
            }
            _finish_mod.finish_manim(
                d, s, section_clips, burn=getattr(a, "burn", False),
                overlay=(getattr(a, "overlay", None)
                         or (s.meta or {}).get("overlay") or None),
            )
            if not final.exists() or final.stat().st_size < 1024:
                sys.exit("[prompt2render] Manim assembly did not produce a valid out/final.mp4")
        else:
            cfg.say("harness: keeping harness-built Manim final (fresh, outro included)")
        # Thumbnail is always refreshed from the branded final so it can
        # never depict a stale or unbranded cut.
        try:
            _total = cfg.duration(final)
            _seek = max(0.0, _total * 0.45)
            cfg.run([
                "ffmpeg", "-y", "-v", "error",
                "-ss", f"{_seek:.2f}", "-i", str(final),
                "-frames:v", "1", str(d / "out" / "thumb_source.png"),
            ])
        except Exception as _thumb_exc:
            cfg.warn(f"thumbnail refresh failed: {_thumb_exc}")
        cfg.say(f"harness: Manim final video ready at {final}")
        if _finish_mod.want_vertical(d):
            try:
                _finish_mod.export_vertical(d)
            except (Exception, SystemExit) as _vexc:  # noqa: BLE001
                cfg.warn(f"vertical export skipped: {_vexc}")
        if getattr(a, "social", False):
            _run_social_stage(a, d, s)
        # Manim has no still/timeline plan, so the Scenekit final-QC plugin is
        # intentionally not run here. The section-clip assembly is complete;
        # run `prompt2render check` only for a Scenekit build.
        sys.exit(0)

    # Shorts vertical export (stills path): success-only, same advisory
    # contract as the raw pipeline hook above.
    _qc_results = ctx.check_results.get("verifier_final_qc") or []
    _qc_ok = not _qc_results or all(
        r.get("status") in {"pass", "warn", "skip"} for r in _qc_results)
    if _qc_ok:
        try:
            from prompt2render import finish as _finish_vertical
            if _finish_vertical.want_vertical(d):
                _finish_vertical.export_vertical(d)
        except (Exception, SystemExit) as _vexc:  # noqa: BLE001
            cfg.warn(f"vertical export skipped: {_vexc}")
    final_results = ctx.check_results.get("verifier_final_qc")
    if final_results:
        if (
            all(r.get("status") in {"pass", "warn", "skip"} for r in final_results)
            and getattr(a, "social", False)
        ):
            _run_social_stage(a, d, s)
        sys.exit(0 if all(r.get("status") in {"pass", "warn", "skip"} for r in final_results) else 1)
    if getattr(a, "social", False):
        _run_social_stage(a, d, s)
    sys.exit(0)


def cmd_ablation(a):
    """Run the Stage 5 Phase A detection-only ablation matrix.

    F16 (docs/ARCHITECTURE_AUDIT.md SS12): tools/ablation_runner.py
    previously had no CLI wiring at all -- this is a thin wrapper over its
    own run_ablation(), the same function the standalone
    `python tools/ablation_runner.py` entry point now also calls.
    """
    from prompt2render.tools.ablation_runner import run_ablation

    run_ablation(
        a.slug,
        config_path=Path(a.config) if a.config else None,
        out_path=Path(a.out) if a.out else None,
    )


def cmd_events(a):
    """Print durable build events from build/harness/events.jsonl (P1-4).

    Purely read-only inspection over an artifact the harness already
    writes (harness/journal.py) -- no SceneContext is reconstructed, no
    plugin runs.
    """
    from prompt2render.harness.journal import EventJournal

    d, _ = _load(a.slug)
    path = d / "build" / "harness" / "events.jsonl"

    if not path.exists():
        sys.exit(
            f"[prompt2render] no {path} -- run `prompt2render harness "
            f"{a.slug}` at least once first"
        )

    records = EventJournal(path).read(
        scene_id=getattr(a, "scene", None),
        event_type=getattr(a, "type", None),
        limit=getattr(a, "limit", None),
    )

    if getattr(a, "json", False):
        import json as _json
        print(_json.dumps(records, ensure_ascii=False, indent=2))
        return

    for record in records:
        payload = record.get("payload") or {}
        detail = ""

        if payload:
            import json as _json
            detail = " " + _json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

        print(
            f"[{record.get('seq')}] {record.get('timestamp')} "
            f"{record.get('event_type')} scene={record.get('scene_id')} "
            f"rev={record.get('revision')} status={record.get('status')}{detail}"
        )


def cmd_scene_history(a):
    """Print a scene's persisted revision history (P1-4).

    Reads build/harness/revisions.json (harness/revision_history.py)
    directly -- no SceneContext, no plugin runs.
    """
    from prompt2render.harness.revision_history import load_revision_history

    d, _ = _load(a.slug)
    stem = f"{a.section:02d}" if isinstance(a.section, int) else str(a.section)

    data = load_revision_history(d)
    scene = data.get("scenes", {}).get(stem)

    if scene is None:
        sys.exit(
            f"[prompt2render] no revision history for scene {stem!r} in "
            f"{a.slug} -- run `prompt2render harness {a.slug}` first, or "
            "check the section number"
        )

    print(f"scene {stem}: current={scene.get('current')} accepted={scene.get('accepted')}")

    for entry in scene.get("revisions", []):
        contract = entry.get("repair_contract") or {}
        diff = entry.get("finding_diff") or {}
        print(
            f"  rev {entry.get('revision')} (parent {entry.get('parent_revision')}) "
            f"{entry.get('timestamp')} decision={entry.get('decision')} "
            f"reason={entry.get('reason')!r}"
        )
        if contract.get("category"):
            print(
                f"    contract: category={contract.get('category')} "
                f"allowed={contract.get('allowed_changes')} "
                f"protected={contract.get('protected_properties')}"
            )
        if diff.get("resolved") or diff.get("introduced"):
            print(
                f"    findings: resolved={diff.get('resolved')} "
                f"introduced={diff.get('introduced')} unchanged={diff.get('unchanged')}"
            )


def _stem_arg(a) -> str:
    return f"{a.section:02d}" if isinstance(a.section, int) else str(a.section)


def cmd_verify(a):
    """Deterministically verify one scene from its on-disk artifacts (no LLM)."""
    import json as _json
    from prompt2render.harness.scene_ops import verify_scene

    d, _ = _load(a.slug)
    stem = _stem_arg(a)
    result = verify_scene(d, stem)
    print(_json.dumps(result, ensure_ascii=False, indent=2, default=str))

    if result.get("status") == "missing":
        sys.exit(f"[prompt2render] {result.get('detail')}")

    if result.get("blocking_count"):
        sys.exit(
            f"[prompt2render] verify {a.slug} scene {stem}: "
            f"{result['blocking_count']} blocking finding(s)"
        )


def cmd_repair(a):
    """Run one regression-safe repair cycle for one scene."""
    import json as _json
    from prompt2render.harness.scene_ops import repair_scene

    d, _ = _load(a.slug)
    stem = _stem_arg(a)
    result = repair_scene(
        d,
        stem,
        manim=getattr(a, "manim", False),
        config_path=Path(a.config) if getattr(a, "config", None) else None,
        dry_run=getattr(a, "dry_run", False),
    )
    print(_json.dumps(result, ensure_ascii=False, indent=2, default=str))

    decision = str(result.get("decision", ""))

    if decision == "accepted":
        cfg.say(
            f"repair {a.slug} scene {stem}: accepted revision "
            f"{result.get('candidate_revision')}"
        )
        return

    if decision == "no_findings":
        cfg.say(f"repair {a.slug} scene {stem}: nothing to repair")
        return

    sys.exit(
        f"[prompt2render] repair {a.slug} scene {stem}: {decision} — "
        f"{result.get('rejection_reason') or result.get('detail') or ''}"
    )


def cmd_revisions(a):
    """Alias of scene-history (Phase 22 naming)."""
    cmd_scene_history(a)


def cmd_rollback(a):
    """Restore an archived revision as the accepted scene."""
    import json as _json
    from prompt2render.harness.scene_ops import rollback_scene

    d, _ = _load(a.slug)
    stem = _stem_arg(a)

    try:
        result = rollback_scene(d, stem, a.revision)
    except FileNotFoundError as exc:
        sys.exit(f"[prompt2render] {exc}")

    print(_json.dumps(result, ensure_ascii=False, indent=2, default=str))
    cfg.say(
        f"rollback {a.slug} scene {stem}: accepted revision is now "
        f"{result.get('rolled_back_to')}"
    )


def cmd_retime(a):
    """Rescale baked Manim timing to new narration audio (late voice-over)."""
    import json as _json
    from prompt2render import retime as _retime
    d, s = _load(a.slug)
    stem = _stem_arg(a) if getattr(a, "section", None) is not None else None
    try:
        results = _retime.run_retime(
            d, s, stem,
            voice_opts=_retime.voice_options(
                getattr(a, "audio_profile", None) or "voice"),
            dry_run=getattr(a, "dry_run", False),
            from_align=getattr(a, "from_align", None),
            force_voice=getattr(a, "force", False),
        )
    except _retime.RetimeError as exc:
        sys.exit(f"[prompt2render] retime: {exc}")
    print(_json.dumps(results, ensure_ascii=False, indent=2, default=str))
    bad = [r for r in results
           if r.get("status") not in ("ok", "skipped", "dry-run")]
    if bad:
        sys.exit(f"[prompt2render] retime: {len(bad)} section(s) failed")


def cmd_replay(a):
    """Deterministically re-render and re-verify one scene (no LLM)."""
    import json as _json
    from prompt2render.harness.scene_ops import replay_scene

    d, _ = _load(a.slug)
    stem = _stem_arg(a)
    result = replay_scene(d, stem)
    print(_json.dumps(result, ensure_ascii=False, indent=2, default=str))

    if result.get("status") == "missing":
        sys.exit(f"[prompt2render] {result.get('detail')}")

    if not result.get("replayed"):
        sys.exit(
            f"[prompt2render] replay {a.slug} scene {stem}: render failed — "
            f"{result.get('render_error')}"
        )


def _load_context_for_selfcheck(project_dir):
    """Best-effort SceneContext reconstruction from on-disk artifacts alone.

    Not a general-purpose project loader -- SceneContext is not persisted
    (a known, documented limitation; see revision_history.seed_from_context's
    docstring), and building a full one would mean re-deriving scene_plan,
    narration, and every artifact exactly as the real plugins do. This is
    scoped to precisely what harness/selfcheck.py's checks read: code
    artifacts (existence + revision, from revisions.json), render artifacts
    (manifest, from build/scenes/<stem>/manifest.json), and scene_versions.
    """
    from prompt2render.harness.context import CodeArtifact, RenderArtifact, SceneContext
    from prompt2render.harness.revision_history import load_revision_history

    ctx = SceneContext(project_dir=project_dir)
    history = load_revision_history(project_dir)

    for stem, scene in history.get("scenes", {}).items():
        revision = int(scene.get("current", 0) or 0)

        if revision <= 0:
            continue

        ctx.scene_versions[stem] = revision

        for code_dir in ("build/scenes", "build/manim"):
            candidate = project_dir / code_dir / f"scene_{stem}.py"

            if candidate.exists():
                ctx.code_artifacts[stem] = CodeArtifact(
                    stem=stem, path=candidate, generated=True,
                    accepted=(revision == int(scene.get("accepted", 0) or 0)),
                    revision=revision,
                )
                break

        manifest_path = project_dir / "build" / "scenes" / stem / "manifest.json"

        if manifest_path.exists():
            try:
                import json as _json
                manifest = _json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                manifest = []

            ctx.render_artifacts[stem] = RenderArtifact(
                stem=stem,
                outdir=manifest_path.parent,
                manifest=manifest if isinstance(manifest, list) else [],
                source_revision=revision,
            )

    return ctx


def cmd_harness_check(a):
    """Run the harness self-check standalone against a project's current
    on-disk state (P1-3), without re-running the pipeline.
    """
    from prompt2render.harness.selfcheck import run_self_check

    d, _ = _load(a.slug)
    ctx = _load_context_for_selfcheck(d)
    findings = run_self_check(ctx)

    if not findings:
        cfg.say(f"harness-check {a.slug}: consistent -- no findings")
        return

    blocking = [f for f in findings if f.get("severity") == "BLOCKING"]

    for finding in findings:
        marker = "FAIL" if finding.get("severity") == "BLOCKING" else "WARN"
        print(f"[{marker}] {finding.get('stem')}: {finding.get('detail')}")

    if blocking:
        sys.exit(
            f"[prompt2render] harness-check {a.slug}: {len(blocking)} "
            f"blocking inconsistency(ies)"
        )


def cmd_report(a):
    """Produce the experiment summary report (section 19) for a project.

    Reads ``build/harness/experiment_summary.json`` if already produced by a
    prior ``harness`` run, otherwise builds it on the fly from the current
    on-disk state (check_results from self_correction_report, repair decisions
    from repair_log, etc.) and writes it. Never requires a live LLM or render.
    """
    import json as _json
    from pathlib import Path as _Path

    d, _ = _load(a.slug)
    # Try to build from live context if harness was just run, otherwise fall back to persisted files
    summary_path = d / "build" / "harness" / "experiment_summary.json"
    if summary_path.exists() and not getattr(a, "rebuild", False):
        try:
            data = _json.loads(summary_path.read_text(encoding="utf-8"))
            print(_json.dumps(data, ensure_ascii=False, indent=2))
            if getattr(a, "json", False):
                return
            # Also print human-readable summary
            print(f"\nExperiment summary for {a.slug}:")
            for k in ["total_scenes", "successful_scenes", "failed_scenes", "blocking_findings", "warnings", "repair_attempts", "accepted_repairs", "rejected_repairs", "regression_rejections", "verification_unavailable_events", "render_failures", "mean_repair_cycles", "median_repair_cycles", "repair_success_rate", "regression_rate", "mean_temporal_error", "mean_layout_score", "mean_semantic_score", "mean_pedagogical_score", "render_time", "verification_time", "inference_cost", "final_pass"]:
                print(f"  {k}: {data.get(k)}")
            return
        except Exception:
            pass

    # Fallback: reconstruct minimal ctx from on-disk artifacts
    ctx = _load_context_for_selfcheck(d)
    # Also load check_results from self_correction_report if available
    sc_path = d / "out" / "self_correction_report.json"
    if sc_path.exists():
        try:
            sc = _json.loads(sc_path.read_text(encoding="utf-8"))
            ctx.check_results = sc.get("verification_results", {}) or ctx.check_results
        except Exception:
            pass
    # Load decisions from repair_log.jsonl
    decisions = []
    repair_log = d / "build" / "harness" / "repair_log.jsonl"
    if repair_log.exists():
        try:
            for line in repair_log.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    decisions.append(_json.loads(line))
                except Exception:
                    continue
        except Exception:
            pass
    from prompt2render.harness.experiment_summary import build_experiment_summary, write_experiment_summary
    log_path = d / "build" / "harness" / "log.jsonl"
    summary = build_experiment_summary(ctx, decisions, log_path=log_path)
    # Also write it
    try:
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(_json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    except Exception:
        pass
    print(_json.dumps(summary, ensure_ascii=False, indent=2))


def cmd_auto(a):
    """script.md -> script.md, if it doesn't exist yet -> final.mp4, unattended.

    `new --ai` + `draft` + `build`, chained: a topic and a slug in, a checked
    final.mp4 out, with no manual pause to read the narration first. That is
    a real trade against this project's default stance (see `draft.py`,
    `outline.py`, README) that narration should get a human read before it is
    voiced -- opted into here because the caller asked for exactly that.

    With ``--audience`` (repeatable) this builds one video variant per
    audience group; otherwise the first/primary audience is used.
    """
    if getattr(a, "manim", False) and not getattr(a, "harness", False):
        sys.exit(
            "[prompt2render] --manim requires the harness path; "
            "use `auto SLUG --harness --manim`"
        )
    from prompt2render import draft, outline
    from prompt2render import lang as _lang
    lang_code = _lang.normalize(getattr(a, "lang", None))
    auds = _resolved_audiences(a)
    brief = _read_brief(a.brief)
    shorts = bool(getattr(a, "shorts", False))
    auto_minutes = a.minutes
    auto_sections = a.sections
    auto_target_words = 0
    if shorts:
        if auto_minutes is None:
            auto_minutes = 1.0
        if auto_sections is None:
            auto_sections = 2
        auto_target_words = max(40, round(float(auto_minutes) * 140))
        auto_seconds = round(float(auto_minutes) * 60)
        brief = (_SHORTS_BRIEF_PREFIX.format(seconds=auto_seconds,
                                             words=auto_target_words)
                 + (f"\n{brief}" if brief else ""))
    primary = auds[0] if auds else "undergraduate"
    label, hint = cfg.resolve_audience(primary)
    # The positional may be a raw title ("auto 'How X: ...'"); it is
    # sanitized identically inside new_project_from_sections /
    # cfg.project_dir, so the existence check, creation, and every later
    # lookup resolve the same directory (including "course/lecture" and
    # --course forms). The human-readable title still lands verbatim in
    # script.md metadata.
    course = getattr(a, "course", None)
    parsed_course, lecture = cfg.split_course_slug(a.slug, course)
    if parsed_course:
        d = cfg.course_dir(parsed_course) / cfg.safe_path_component(lecture)
    else:
        d = cfg.PROJECTS / cfg.safe_path_component(a.slug)
    if d.exists():
        cfg.say(f"project {d} already exists — using its current script.md")
        if auds:
            _apply_audience_to_script(d, auds[0], brief)
        elif brief:
            project.set_front_matter_key(d / "script.md", "brief", brief)
    else:
        out = outline.generate(a.title or a.slug.replace("-", " ").title(),
                               a.title or a.slug.replace("-", " ").title(),
                               label, minutes=auto_minutes, sections=auto_sections,
                               fixed_title=bool(a.title), brief=brief,
                               lang_code=lang_code)
        title = a.title or out["title"]
        d = project.new_project_from_sections(a.slug, title, out["sections"],
                                              minutes=auto_minutes, topic=out["topic"],
                                              course=course)
        project.set_front_matter_key(d / "script.md", "audience", label)
        if hint:
            project.set_front_matter_key(d / "script.md", "audience_hint", hint)
        if brief:
            project.set_front_matter_key(d / "script.md", "brief", brief)
        if shorts:
            project.set_front_matter_key(d / "script.md", "format", "shorts")
            project.set_front_matter_key(
                d / "script.md", "target_words", str(auto_target_words))
        cfg.say(f"scaffolded {d} with an AI-suggested outline")
    if getattr(a, "lang", None) and not _lang.is_default(lang_code):
        project.set_front_matter_key(d / "script.md", "lang", lang_code)
    draft.draft(d, force=a.redraft)
    cfg.warn("narration above was AI-drafted and is about to be voiced and "
             "shipped with no human read -- that's what `auto` means. If "
             "this goes out close to as-is, set the synthetic-content "
             "disclosure in YouTube Studio (see out/upload.md's checklist).")
    os.environ["P2R_AUTO"] = "1"  # unattended by definition: bypass script gate
    # Always the harness now: it is the only path that can render a video, and
    # its default config is Manim (generator_manim -> renderer_manim ->
    # renderer_manim_finish). `--harness` and `--manim` remain accepted (and
    # ignored) so existing invocations and scripts keep working.
    if auds:
        _apply_audience_to_script(d, auds[0], brief)
    cmd_harness(a)
    return


# ------------------------------------------------- scene IR (Phase 2) --

def cmd_preflight(a):
    """Validate a Scene IR file without rendering (harness preflight gate)."""
    import json as _json
    from prompt2render.scene_ir import load_scene_ir, preflight
    path = Path(a.file).expanduser().resolve()
    try:
        data = _json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        sys.exit(f"[prompt2render] cannot read Scene IR {path}: {exc}")
    try:
        scene = load_scene_ir(data)
    except ValueError as exc:
        sys.exit(f"[prompt2render] Scene IR FAIL: {exc}")
    result = preflight(scene)
    for warning in result.warnings:
        cfg.warn(f"preflight: {warning}")
    if result.ok:
        cfg.say(f"preflight PASS for {scene.scene_id} "
                f"(renderer={scene.renderer}, {scene.duration}s)")
    else:
        for error in result.errors:
            print(f"[FAIL] {error}")
        sys.exit(f"[prompt2render] preflight FAIL for {scene.scene_id}: "
                 f"{len(result.errors)} error(s)")


def cmd_capabilities(a):
    """Print renderer capability table incl. live availability (STEP 12)."""
    from prompt2render.scene_ir import RENDERER_CAPABILITIES
    from prompt2render.renderers.presets import QUALITY_PRESETS
    from prompt2render.render_router import (
        CAPABILITY_MATRIX,
        availability_reason,
        detect_availability,
    )
    from prompt2render import cinematic as _cine
    import json as _json
    availability = detect_availability()
    print(_json.dumps({
        "renderers": {
            name: {
                "available": availability.get(name, False),
                "unavailable_reason": availability_reason(name)
                if not availability.get(name, False) else "",
                "summary": CAPABILITY_MATRIX.get(name, {}).get("summary", ""),
                "strong": CAPABILITY_MATRIX.get(name, {}).get("strong", []),
            }
            for name in ("manim", "manim3d", "threejs", "hybrid")
        },
        "scene_ir_capabilities": RENDERER_CAPABILITIES,
        "quality_presets": {k: {"width": v.width, "height": v.height,
                                "fps": v.fps, "manim_quality": v.manim_quality}
                            for k, v in QUALITY_PRESETS.items()},
        "cameras": list(_cine.BEHAVIORS),
        "transitions": list(_cine.TRANSITIONS),
    }, indent=2, sort_keys=True))
    for name in ("manim", "manim3d", "threejs", "hybrid"):
        state = "AVAILABLE" if availability.get(name) else "UNAVAILABLE"
        extra = f" ({availability_reason(name)})" if state == "UNAVAILABLE" else ""
        print(f"{name.upper():10} {state}{extra}")


def cmd_cache(a):
    """Inspect/clear the deterministic Scene IR segment cache."""
    from prompt2render.scene_ir import cache_root, clear_cache
    action = getattr(a, "action", "list")
    if action == "clear":
        removed = clear_cache(getattr(a, "scene", None))
        cfg.say(f"cache cleared: {removed} file(s) under {cache_root()}")
        return
    root = cache_root()
    if not root.exists():
        print(f"cache dir: {root} (empty)")
        return
    files = sorted(root.rglob("*.json"))
    print(f"cache dir: {root} ({len(files)} entr{'y' if len(files) == 1 else 'ies'})")
    for f in files[:50]:
        print(f"  {f.relative_to(root)} ({f.stat().st_size} bytes)")


def cmd_render_scene(a):
    """Preflight -> route -> render a Scene IR file (multi-backend)."""
    import json as _json
    import time as _time
    from prompt2render.scene_ir import cache_key, load_scene_ir, preflight
    from prompt2render.renderers import renderer_registry, select_renderer
    from prompt2render.renderers.presets import quality_preset
    t0 = _time.time()
    path = Path(a.file).expanduser().resolve()
    try:
        data = _json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        sys.exit(f"[prompt2render] cannot read Scene IR {path}: {exc}")
    try:
        scene = load_scene_ir(data)
    except ValueError as exc:
        sys.exit(f"[prompt2render] Scene IR FAIL: {exc}")
    quality = getattr(a, "quality", None) or "production"
    try:
        preset = quality_preset(quality)
    except ValueError as exc:
        sys.exit(f"[prompt2render] {exc}")
    if getattr(a, "flush_cache", False):
        from prompt2render.scene_ir import clear_cache
        clear_cache(scene.scene_id)
    result = preflight(scene)
    if not result.ok:
        for error in result.errors:
            print(f"[FAIL] {error}")
        sys.exit("[prompt2render] render aborted: preflight failed")
    requested = getattr(a, "renderer", None) or scene.renderer or "auto"
    if str(requested).strip().lower() == "manim3d":
        cfg.say("renderer 'manim3d' is deprecated: using unified 'manim' "
                "pipeline (ThreeDScene selected per scene at compile time)")
        requested = "manim"
    decision = select_renderer(scene, requested)
    if decision.fallback_reason:
        cfg.warn(f"renderer fallback: {decision.fallback_reason} "
                 f"(requested={decision.requested} selected={decision.selected})")
    cls = renderer_registry.get(decision.selected)
    if cls is None:
        sys.exit(f"[prompt2render] unknown renderer {decision.selected!r}")
    out = Path(getattr(a, "out", None) or
               f"out/scene_ir/{scene.scene_id}_{decision.selected}.mp4")
    if getattr(a, "export_only", False):
        paths = cls().export(scene, out.parent / f"{scene.scene_id}_{decision.selected}")
        for p in paths:
            print(f"exported {p}")
        return
    key = cache_key(scene)
    cfg.say(f"cache key: {key} (renderer={decision.selected} quality={preset.name})")
    res = cls().render(scene, out, quality=preset.name)
    wall = _time.time() - t0
    bar = "=" * 54
    print(f"{bar}\n         PROMPT2RENDER\n{bar}\n"
          f"\nScene: {scene.scene_id}\nRenderer: {res.selected_renderer.upper()} "
          f"(requested={res.requested_renderer})")
    if res.fallback_reason:
        print(f"Fallback: {res.fallback_reason}")
    print(f"Harness: {'PASS' if res.ok else 'FAIL'}")
    print(f"Resolution: {res.resolution[0]}x{res.resolution[1]}  FPS: {res.fps}  "
          f"Duration: {res.duration}s\nRender: {res.render_time_s:.1f}s  "
          f"Total: {wall:.1f}s")
    for w in res.warnings:
        cfg.warn(w)
    if not res.ok:
        for e in res.errors:
            print(f"[FAIL] {e}")
        sys.exit(f"[prompt2render] render FAIL ({decision.selected})")
    print(f"\nSTATUS: READY ({out})")


# ---------------------------------------------------------- escape hatches --

def cmd_adopt(a):
    """Adopt an externally-authored Manim scene file as a section's source.

    The pipeline must have produced the first copy already
    (``build/manim/scene_<stem>.py``); the pasted file is validated through
    the same gates as generation and, on success, installed as the accepted
    copy with the previous version archived under
    ``build/revisions/<stem>/manual_<n>/``.
    """
    from prompt2render import adopt as _adopt
    d, _ = _load(a.slug, getattr(a, "course", None))
    if a.src == "-":
        cfg.say("paste the scene source, then end with Ctrl+Z Enter "
                "(Windows) / Ctrl+D (Unix):")
        source = sys.stdin.read()
    else:
        src = Path(a.src).expanduser()
        if not src.is_file():
            sys.exit(f"[prompt2render] scene file not found: {src}")
        source = src.read_text(encoding="utf-8")
    adopted = _adopt.adopt_scene(d, a.stem, source)
    print(f"\nadopted {adopted}\n\nNext: re-render the section "
          f"(harness repair/verify) or run the full harness.\n")


def cmd_review(a):
    """Interactive per-scene review: keep the generated file or paste better.

    For each section (or just ``--stem``), shows the generated Manim source
    status (validates clean or lists errors), the current clip if any, then
    asks: [K]eep it, or [P]aste an improved version (validated + adopted on
    the spot via the same ``adopt`` flow). Keep records ``accept`` in
    ``hitl_feedback.json`` (locks the section); a pasted version is adopted
    and then also marked ``accept``. Anything skipped is left untouched.
    """
    import json
    from prompt2render import adopt as _adopt
    from prompt2render import scenes as _scenes

    try:
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass

    d, s = _load(a.slug, getattr(a, "course", None))
    only = (getattr(a, "stem", None) or "").strip().zfill(2) or None
    sections = [sec for sec in s.sections
                if only is None or sec.stem == only]
    if only and not sections:
        sys.exit(f"[prompt2render] no section {only} in script.md")

    feedback_path = d / "hitl_feedback.json"
    try:
        feedback = json.loads(feedback_path.read_text(encoding="utf-8") or "{}")
        if not isinstance(feedback, dict):
            feedback = {}
    except Exception:
        feedback = {}

    # The harness writes what it kept-but-flagged here (a residual overlap that
    # did not become a hard gate failure). Surface those reasons next to the
    # source so the human knows exactly what to fix before pasting a version.
    review_path = d / "hitl_review_needed.json"
    try:
        review_needed = json.loads(
            review_path.read_text(encoding="utf-8") or "{}")
        if not isinstance(review_needed, dict):
            review_needed = {}
    except Exception:
        review_needed = {}

    def _clip_info(stem):
        for ext in (".mp4",):
            p = d / "sections" / f"{stem}{ext}"
            if p.exists() and p.stat().st_size > 1024:
                try:
                    dur = cfg.duration(p)
                    return f"{p.name} ({dur:.1f}s, {p.stat().st_size // 1024} KB)"
                except Exception:
                    return p.name
        return "(no clip yet)"

    quit_all = False
    for sec in sections:
        if quit_all:
            break
        src = d / "build" / "manim" / f"scene_{sec.stem}.py"
        print(f"\n=== section {sec.stem}: {sec.title} ===")
        if not src.exists():
            print(f"  source: MISSING ({src.name} not generated yet -- "
                  f"run the harness first, then review)")
            continue
        try:
            errors = _scenes.validate_manim_source(
                src.read_text(encoding="utf-8"))
        except Exception as exc:
            errors = [f"unreadable source: {exc}"]
        if errors:
            print(f"  source: {src.stat().st_size // 1024} KB, "
                  f"{len(errors)} validation error(s):")
            for err in errors[:5]:
                print(f"    - {err[:160]}")
        else:
            print(f"  source: {src.stat().st_size // 1024} KB, validates clean")
        print(f"  clip: {_clip_info(sec.stem)}")
        print(f"  full source: {src}")

        flagged = review_needed.get(sec.stem)
        if isinstance(flagged, dict) and str(flagged.get("reason") or ""):
            print(f"  GATE FLAG: {flagged['reason']}")

        while True:
            choice = input("  [K]eep / [P]aste improved / [S]kip "
                           "section / [Q]uit? ").strip().lower()
            if choice in ("k", "keep", ""):
                feedback[sec.stem] = {
                    "status": "accept",
                    "reason": "reviewed: keep generated copy",
                }
                print(f"  section {sec.stem}: kept + locked.")
                break
            if choice in ("q", "quit"):
                quit_all = True
                break
            if choice in ("s", "skip"):
                print(f"  section {sec.stem}: skipped (untouched).")
                break
            if choice in ("p", "paste"):
                print("  paste the improved scene below; end with a "
                      "single line containing only: END")
                lines = []
                while True:
                    try:
                        line = input()
                    except EOFError:
                        break
                    if line.strip() == "END":
                        break
                    lines.append(line)
                pasted = "\n".join(lines)
                if not pasted.strip():
                    print("  empty paste -- nothing adopted.")
                    continue
                try:
                    _adopt.adopt_scene(d, sec.stem, pasted)
                except SystemExit as exc:
                    print(f"  NOT adopted: {exc}")
                    print("  fix the errors and paste again, or keep/skip.")
                    continue
                feedback[sec.stem] = {
                    "status": "accept",
                    "reason": "reviewed: pasted improved copy adopted",
                }
                print(f"  section {sec.stem}: pasted copy adopted + locked.")
                break
            print("  please answer K, P, S, or Q.")

    feedback_path.write_text(json.dumps(feedback, indent=2) + "\n",
                             encoding="utf-8")
    print(f"\nreview recorded in {feedback_path}")


def cmd_fetch_assets(a):
    """Fetch real-world imagery from free, keyless APIs into the project.

    Downloads Iconify vector icons and Wikimedia Commons photos into
    ``build/assets/free/`` (+ ``manifest.json`` with attribution), which
    generated scenes then reference via ``build_object("Icon"/"WorldPhoto")``.
    Network happens only here -- renders stay offline-safe.
    """
    from prompt2render import freefetch as _fetch

    d, s = _load(a.slug, getattr(a, "course", None))
    if getattr(a, "suggest", False):
        from prompt2render import assetplan as _plan

        suggestion = _plan.suggest_queries(
            str(getattr(s, "title", "") or ""),
            _plan.collect_brief_text(
                list(getattr(s, "sections", []) or [])))
        import json as _json

        print(_json.dumps({"suggested": suggestion}, indent=2))
        print("\nPin these in script.md front matter to fetch verbatim:\n"
              "assets:\n"
              f"  icons: {suggestion['icons']}\n"
              f"  photos: {suggestion['photos']}\n"
              f"  videos: {suggestion['videos']}\n"
              "Or leave front matter unset for auto (capped), "
              "or set `assets: off` to skip.")
        return
    summary = _fetch.fetch_assets(
        d,
        icons=list(getattr(a, "icon", None) or []),
        photos=list(getattr(a, "photo", None) or []),
        videos=list(getattr(a, "video", None) or []),
        limit=int(getattr(a, "limit", 1) or 1),
    )
    fetched = summary["fetched"]
    failed = summary["failed"]
    for record in fetched:
        cfg.say(f"fetched {record['key']} "
                f"({record['bytes'] // 1024} KB <- {record['source_url'][:80]})")
    for item in failed:
        cfg.warn(f"fetch failed for {item['query']!r}: {item['error'][:200]}")
    manifest = _fetch.load_manifest(d)
    print(f"\nmanifest: {len(manifest.get('assets', {}))} asset(s) cached, "
          f"{len(failed)} failed "
          f"at {_fetch.manifest_path(d)}\n")
    if failed:
        sys.exit(1)


def cmd_kb(a):
    """Pin a photo/stock source for Ken Burns sections (timeline passthrough).

    ``kb SLUG --list`` shows cached photos/videos with manifest keys.
    ``kb SLUG --section 03 --photo <key> [--motion zoom_in]`` pins the
    source; ``prompt2render plan`` then builds a full-motion clip for that
    section instead of stills. ``--section all`` pins the best-matching
    photo per section for every opted-in brief (see kenburns.TRIGGERS).
    """
    from prompt2render import freefetch as _fetch
    from prompt2render.renderers import kenburns as _kb

    d, s = _load(a.slug, getattr(a, "course", None))
    if getattr(a, "list", False):
        manifest = _fetch.load_manifest(d)
        assets = manifest.get("assets", {})
        if not assets:
            print("no cached assets -- run `fetch-assets` first")
            return
        for key in sorted(assets):
            entry = assets[key]
            print(f"  {entry.get('kind', '?'):>6}  {key}")
        return
    section = str(getattr(a, "section", "") or "").strip().lower()
    if not section:
        sys.exit("[prompt2render] kb needs --section NN (or 'all') or --list")
    stems = [sec.stem for sec in s.sections]
    if section == "all":
        wanted = [sec for sec in s.sections
                  if _kb.wants_kenburns(str(getattr(sec, "anim", "") or ""),
                                        str(getattr(sec, "title", "") or ""))]
        if not wanted:
            print("no sections opt into Ken Burns "
                  f"(triggers: {sorted(_kb.TRIGGERS)})")
            return
    else:
        want = section.zfill(2)
        wanted = [sec for sec in s.sections if sec.stem == want]
        if not wanted:
            sys.exit(f"[prompt2render] no section {want} in script.md "
                     f"(have: {stems})")
    motion = str(getattr(a, "motion", "") or "auto").strip().lower() or "auto"
    if motion not in ("auto", *_kb.MOTIONS):
        sys.exit(f"[prompt2render] unknown motion {motion!r} "
                 f"(want auto or one of {_kb.MOTIONS})")
    for sec in wanted:
        photo_key = str(getattr(a, "photo", "") or "").strip()
        if not photo_key:
            photo_key = _kb.best_photo_for(
                d, sec.stem, title=str(getattr(sec, "title", "") or ""),
                brief=str(getattr(sec, "anim", "") or "")) or ""
        if not photo_key:
            cfg.warn(f"section {sec.stem}: no cached photo matches -- "
                     "run `fetch-assets --photo ...` first")
            continue
        if _kb.manifest_photo(d, photo_key) is None:
            cfg.warn(f"section {sec.stem}: key {photo_key!r} has no cached "
                     "file -- run `fetch-assets` first")
            continue
        _kb.write_record(d, sec.stem, photo_key, motion=motion)
        cfg.say(f"section {sec.stem}: pinned {photo_key} (motion={motion})")


def cmd_import(a):
    from prompt2render import visuals
    d, _ = _load(a.slug)
    visuals.import_sections(d, Path(a.src).expanduser().resolve())


def cmd_placeholders(a):
    from prompt2render import visuals
    d, s = _load(a.slug)
    for sec in s.sections:
        p = d / "sections" / f"{sec.stem}.mp4"
        # A truncated clip from an interrupted render is worse than no clip:
        # it exists, so it gets skipped, and then breaks concat much later.
        if not p.exists() or p.stat().st_size < 1024:
            cfg.say(f"placeholder for section {sec.stem}")
            visuals.stock_card(d, sec.index, sec.title)


def cmd_diagram(a):
    from prompt2render.anatomy_fast import render_project
    d, script = _load(a.slug)
    try:
        print(render_project(d, script, a.preview, a.speed))
    except (OSError, ValueError, TypeError, KeyError, IndexError) as e:
        sys.exit(f"[diagram] Check anatomy.json and aligned sections: {e}")


def cmd_manim(a):
    from prompt2render import visuals
    d, s = _load(a.slug)
    visuals.manim_scene(d, s, Path(a.pyfile).expanduser().resolve(),
                        a.scene, a.index)


def cmd_lecture(a):
    """Render the side-by-side Remotion ``Lecture`` composition.

    Unlike every other renderer stage, this one is **not** allowed to degrade
    gracefully: a missing manifest or a missing section clip raises. A silent
    fallback here would ship a Manim-only video, which is the one outcome this
    lecture's contract explicitly forbids.

    Resolves the project directly rather than through ``_load`` -- the stage
    consumes the shared timeline and the section clips, never the script, so a
    lecture can still be re-assembled if ``script.md`` is unavailable.
    """
    from prompt2render import lecture_stage

    d = cfg.project_dir(a.slug)
    final = lecture_stage.render_lecture(
        d,
        manifest_path=(Path(a.manifest).expanduser().resolve()
                       if getattr(a, "manifest", None) else None),
        concurrency=getattr(a, "concurrency", None),
        want_audio=not getattr(a, "no_audio", False),
        write_timeline_files=not getattr(a, "no_timeline", False),
        stage=not getattr(a, "no_stage", False),
        dry_run=getattr(a, "dry_run", False),
    )
    print(f"\n{final}\n")


def cmd_assemble(a):
    from prompt2render import assemble as asm
    from prompt2render import publish
    d, s = _load(a.slug)
    asm.assemble(d, s, burn_captions=a.burn)
    publish.build_packet(d, s)


def cmd_publish(a):
    from prompt2render import publish, voice
    d, s = _load(a.slug)
    try:
        amap = voice.audio_map(d)
        for sec in s.sections:
            o = amap["sections"][sec.stem]
            sec.start, sec.dur = o["start"], o["dur"]
    except SystemExit:
        cfg.warn("no audio map — chapter times will be zero")
    print(f"\nwrote {publish.build_packet(d, s)}\n")


def cmd_mail(a):
    """Email a finished lesson: the video plus its publishing packet.

    The delivery stage of the pipeline, kept as its own command rather than a
    flag on ``build`` for the same reason ``publish`` is: a finished lesson
    outlives the build that produced it, and re-sending one (a corrected
    master, a delivery that bounced) must not mean re-rendering it.  The
    re-encode that fits the provider's attachment ceiling is cached at
    ``out/final_email.mp4`` and reused while it is newer than the master.
    """

    from prompt2render import notify
    d = cfg.project_dir(a.slug)
    if not (d / "script.md").exists():
        sys.exit(f"[prompt2render] no lesson at {d}")
    title = getattr(a, "title", None) or d.name

    result = notify.notify_lesson(
        d, a.slug,
        title=title,
        to=getattr(a, "to", None),
        attach_video=not getattr(a, "no_video", False),
    )
    if result.ok:
        print(f"[prompt2render] mailed \"{title}\" via {result.provider} "
              f"(id {result.message_id or '-'})")
        for name, size in result.attachments:
            print(f"    attached  {name}  ({size / (1024 * 1024):.1f} MB)")
        return
    sys.exit(f"[prompt2render] mail failed: {result.detail}")


def cmd_animate(a):
    sys.exit(
        "[prompt2render] `animate` is retired.\n"
        "      The Code2Video path rendered at 480p15, could not run its own\n"
        "      layout critic on a Gemini key, and produced clips with no cue\n"
        "      structure — which is what forced the hold-last-frame sync hack.\n"
        "      Use `prompt2render scenes` instead. See docs/RETIRED.md.")


# -------------------------------------------------------------------- cli ---

def _warn_if_outside_venv() -> None:
    """Nudge toward the project interpreter before a long run starts.

    The repo venv (``.venv``) is where the tool binaries live. Running
    under a system interpreter used to break every Manim re-render
    ("missing required tool(s): manim"); ``cfg.manim_cmd()`` now covers
    that, but the venv remains the supported path, so say so once
    instead of failing obscurely hours later.
    """
    try:
        venv_dir = cfg.ROOT / ".venv"
        venv_py = venv_dir / ("Scripts" if cfg.IS_WINDOWS else "bin") / (
            "python.exe" if cfg.IS_WINDOWS else "python"
        )
        if not venv_py.exists():
            return
        if venv_dir.resolve() not in Path(sys.executable).resolve().parents:
            cfg.warn(
                "not running under the project venv "
                f"({sys.executable}); prefer "
                f"{venv_py} for pipeline runs"
            )
    except Exception:
        pass


def _enable_cross_process_llm_state() -> None:
    """Share learned key/quota state between builds (a machine-level cache).

    ``llm.py``'s sweep-and-learn is correct but per process, so a direct
    ``build`` re-proved ~100 already-spent (model, key) pairs at ~10 s each --
    about seventeen minutes -- on every run, plus every revoked key in the
    ring. The queue runner has always opted in via ``P2R_QUOTA_STATE``; this
    gives a one-off build the same memory. An explicit value in ``.env`` wins
    (including an empty one, which means "keep it process-local").
    """

    if "P2R_QUOTA_STATE" in os.environ:
        return

    try:
        root = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache"))
        path = root / "prompt2render" / "quota_state.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        os.environ["P2R_QUOTA_STATE"] = str(path)
    except Exception:
        # A cache directory we cannot create is not a reason to refuse a build.
        pass


def main() -> None:
    cfg.load_env()
    _enable_cross_process_llm_state()
    p = argparse.ArgumentParser(
        prog="prompt2render", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        sp = sub.add_parser(name, help=help_)
        sp.set_defaults(fn=fn)
        return sp

    def add_audience_args(sp):
        """--audience/--brief: steer generation toward an audience group and a
        producer-supplied brief. Repeat --audience for build groups."""
        presets = ", ".join(cfg.audience_presets().keys())
        sp.add_argument("--audience", action="append", metavar="GROUP",
                        help=f"Audience group (repeatable). Generic presets: {presets}. "
                             "Multiple values build one variant per audience (build groups). "
                             "Unknown names are used verbatim as a custom label.")
        sp.add_argument("--brief", default=None,
                        help="Detailed producer brief/requirements that steer generation. "
                             "Plain text, or '@path/to/brief.txt' to load from a file.")

    def add_course_arg(sp):
        sp.add_argument("--course", default=None,
                        help="course name: the lecture is created/looked up as "
                             "projects/<course>/<slug>/. The course folder is "
                             "created first. Alternatively pass "
                             "SLUG as 'course/lecture'.")

    n = add("new", cmd_new, "create a lecture; --brief automatically generates the complete script")
    n.add_argument("slug",
                   help="lecture name, or 'course/lecture' to place it in a course")
    n.add_argument("--title")
    add_course_arg(n)
    n.add_argument("--minutes", type=float,
                   help="target length; scales the number of body sections "
                        "(default 10 min = 6 sections, the old fixed template)")
    n.add_argument("--sections", type=int,
                   help="exact section count instead of deriving it from "
                        "--minutes")
    n.add_argument("--ai", action="store_true",
                    help="legacy alias: generate an AI outline and complete the "
                         "script; --brief already enables automatic generation")
    n.add_argument("--force", action="store_true",
                    help="delete the existing project directory first if it "
                         "already exists (script, sections, audio, build, out)")
    n.add_argument("--shorts", action="store_true",
                    help="60-second vertical-bound short: 2-section ~140-word "
                         "outline with hook-first auto narration (format: "
                         "shorts); the build also exports out/final_9x16.mp4")
    n.add_argument("--assets", choices=("auto", "manim", "meshy", "blender",
                                         "off"),
                   default=None, dest="assets",
                   help="record the asset strategy in the script front "
                        "matter (assets_mode:); build/auto honour it")
    n.add_argument("--backend", default=None,
                   choices=["kokoro", "kokoclone", "chatterbox", "voicebox",
                            "voicestudio", "gemini", "edge", "own",
                            "estimate"],
                   help="TTS backend the later build/voice stage should use, "
                        "recorded in script.md as `tts_backend:`. Defaults to "
                        "edge for --lang hi-en (Hinglish); otherwise the "
                        "voice-stage default.")
    n.add_argument("--layout", choices=("video", "lecture", "glass"), default=None,
                   help="lecture = C code on the left, animation on the right, "
                        "for the whole video (build takes the lecture path). "
                        "glass = the finished video wrapped in a glassmorphic "
                        "frame with chapter rail and sound effects. "
                        "Defaults to the course's course.json \"layout\", else video.")
    n.add_argument("--recipe", default=None,
                   help="visual recipe (engines + layout + overlay): auto (default, "
                        "picked from the topic), off, or one of math-proof, "
                        "algorithm-code, systems-pipeline, hardware-3d, "
                        "short-explainer, concept-explainer")
    n.add_argument("--code", default=None,
                   help="C file shown on the left in a lecture; copied into the "
                        "project as code.c (otherwise taken from the brief)")
    _add_lang_arg(n)
    add_audience_args(n)

    dr = add("draft", cmd_draft, "ask Gemini to draft narration for script.md")
    dr.add_argument("slug")
    dr.add_argument("--force", action="store_true",
                    help="overwrite sections that already have real narration")
    add_audience_args(dr)

    di = add("director", cmd_director, "show the director's per-section render plan (no LLM, no render)")
    di.add_argument("slug")
    di.add_argument("--renderer", default="auto",
                    choices=["auto", "manim", "manim3d", "threejs", "hybrid",
                             "matplotlib", "atlas"])
    di.add_argument("--max-repairs", type=int, default=None, dest="max_repairs")
    di.add_argument("--max-total-repairs", type=int, default=None,
                    dest="max_total_repairs")

    ap = add("approve", cmd_approve, "approve script.md after reading it (HITL script gate)")
    ap.add_argument("slug")

    dc = add("doctor", cmd_doctor,
             "check the environment before you spend an hour")
    dc.add_argument("--render-test", action="store_true", dest="render_test",
                    help="also render a real Manim smoke scene and verify it "
                         "is 1920x1080 at 30 fps (slower; needs manim)")

    ob = add("objects", cmd_objects,
             "list/inspect the semantic object registry (GalaxyField, BlochSphere, ...)")
    ob.add_argument("action", nargs="?", default="list", choices=["list", "inspect"],
                     help="list (default) or inspect a single object")
    ob.add_argument("name", nargs="?", default=None,
                     help="object name, required for `objects inspect NAME`")
    ob.add_argument("--domain", default=None,
                     help="restrict `objects list` to one domain, e.g. astronomy")

    pl = add("plugins", cmd_plugins,
             "list/check optional scientific-library plugins (scipy, astropy, ...)")
    pl.add_argument("action", nargs="?", default="list", choices=["list", "check"],
                     help="list (default) availability, or check and exit non-zero "
                          "only if a required plugin is missing")

    asset = add("assets", cmd_assets,
                "list/search/resolve/validate/cache the Visual Asset & Animation Registry")
    asset.add_argument("action", nargs="?", default="list",
                        choices=["list", "search", "resolve", "validate", "cache"],
                        help="list (default), search/resolve a query, validate registry.json, "
                             "or inspect the local asset cache")
    asset.add_argument("query", nargs="?", default=None,
                        help="subject text, required for `assets search`/`assets resolve`")
    asset.add_argument("--domain", default=None,
                        help="restrict `assets list`/`assets search` to one domain, e.g. astronomy")

    m = add("models", cmd_models, "download the models `voice`/`align` need")
    m.add_argument("--asr", default="base.en",
                   help="tiny.en | base.en | small.en")
    m.add_argument("--vad", action="store_true")
    m.add_argument("--kokoro", action="store_true",
                   help="the TTS voice weights (~350 MB, one time)")
    m.add_argument("--kokoro-int8", action="store_true", dest="kokoro_int8",
                   help="~92 MB instead of ~326 MB, small quality cost")
    m.add_argument("--force", action="store_true")

    vs = add("voices", cmd_voices, "list the available voices for the TTS backend")
    vs.add_argument("--backend", choices=["kokoro", "kokoclone", "chatterbox", "voicebox", "voicestudio", "gemini", "edge"],
                    default=None,
                    help="backend to list (default: $P2R_TTS_BACKEND)")

    dc = add("docs", cmd_docs, "build/check the local Manim API-docs corpus (feeds codegen RAG)")
    dc.add_argument("--manim", action="store_true",
                    help="crawl the Manim reference into prompt2render/rag/manim_docs/")
    dc.add_argument("--refresh", action="store_true",
                    help="refetch every page instead of resuming from the manifest")
    dc.add_argument("--check", action="store_true",
                    help="verify a version-consistent corpus exists (no fetch)")

    av = add("avatar-init", cmd_avatar_init,
             "install a portrait as the narrator avatar (face preflight)")
    av.add_argument("--photo", required=True,
                    help="portrait file: frontal, eyes open, plain background")

    at = add("avatar-test", cmd_avatar_test,
             "lip-sync one section's voice with the avatar photo")
    at.add_argument("slug")
    at.add_argument("--section", default="01",
                    help="section stem (default 01)")
    at.add_argument("--force", action="store_true")

    sv = add("serve", cmd_serve, "start the local web dashboard")
    sv.add_argument("--host", default="127.0.0.1",
                    help="127.0.0.1 is local-only (default) — 0.0.0.0 exposes "
                         "unauthenticated pipeline/Gemini triggers to your LAN")
    sv.add_argument("--port", type=int, default=8787)
    sv.add_argument("--reload", action="store_true")

    # --- stages -------------------------------------------------------------
    v = add("voice", cmd_voice, "synthesise and master the narration")
    v.add_argument("slug")
    v.add_argument("--backend", choices=["kokoro", "kokoclone", "chatterbox", "voicebox", "voicestudio", "gemini", "edge", "own", "estimate"],
                     help="estimate: silent word-count timing for render-first "
                          "(record + retime afterwards; no synthesiser runs)")
    v.add_argument("--manual-voice", action="store_true", dest="manual_voice",
                   help="use your own recordings from <project>/audio/ "
                        "instead of TTS (same as --backend own)")
    v.add_argument("--voice", help="voice name, or a Kokoro blend "
                   "\"a+b\" / \"a:0.7+b:0.3\"")
    v.add_argument("--speed", type=float)
    v.add_argument("--lang", choices=lang.choices(), default=None,
                   help="override the narration language for TTS phonemisation "
                        "(default: script.md front matter `lang:`, else en)")
    v.add_argument("--lufs", type=float)
    v.add_argument("--audio-profile", choices=["tts", "voice"], dest="audio_profile")
    v.add_argument("--pause-sentence", type=int, dest="pause_sentence")
    v.add_argument("--pause-paragraph", type=int, dest="pause_paragraph")
    v.add_argument("--only", help="section stem, e.g. 03")
    v.add_argument("--force", action="store_true")
    
    nc = add("new-course", cmd_new_course, "create a course folder: projects/<course>/")
    nc.add_argument("course", help="course name (e.g. physics-101)")
    nc.add_argument("--title", default=None, help="human-readable course title for course.md")

    ls = add("list", cmd_list, "list courses with their lectures + standalone projects")

    hr = add("harness", cmd_harness, "run the full harness pipeline (evaluation & repair)")
    hr.add_argument("slug", help="lecture name, or 'course/lecture'")
    add_course_arg(hr)
    hr.add_argument("--config", help="path to harness config.yaml")
    hr.add_argument("--manim", action="store_true",
                    help="experimental: use Manim to generate scenes instead of scenekit")
    hr.add_argument("--fast-draft", action="store_true", dest="fast_draft",
                    help="draft-speed run: Manim renders at 480p15 and the "
                         "Tier-3 visual observers are skipped (same as build "
                         "--fast-draft). Opt-in only.")
    hr.add_argument("--no-repair", action="store_true", dest="no_repair",
                    help="disable the LLM repair loop: single pass of "
                         "render -> verify -> assemble (see build --no-repair)")
    hr.add_argument("--max-repairs", type=int, default=None, dest="max_repairs",
                    help="override repair_router.max_repairs_per_scene (default 3)")
    hr.add_argument("--max-total-repairs", type=int, default=None,
                     dest="max_total_repairs",
                     help="override repair_router.max_total_repairs (default 12)")
    hr.add_argument("--renderer", default="auto",
                    choices=["auto", "manim", "manim3d", "threejs", "hybrid",
                             "atlas"],
                    help="renderer selection (default auto): MANIM is the "
                         "single primary renderer (Scene vs ThreeDScene "
                         "auto-selected); 'manim3d' is a deprecated alias. "
                         "Auto routes each section by visual requirements; "
                         "explicit values override subject to availability.")

    ag = add("agent", cmd_agent,
             "goal-directed, budgeted triage/repair loop over a project's "
             "verified defects (zero model calls unless --max-llm-calls)")
    ag.add_argument("slug", help="lecture name, or 'course/lecture'")
    add_course_arg(ag)
    ag.add_argument("--config", help="path to harness config.yaml")
    ag.add_argument("--goal", default=None,
                    help="free-text objective recorded in the run report")
    ag.add_argument("--max-steps", type=int, default=8, dest="max_steps",
                    help="hard ceiling on agent steps (default 8)")
    ag.add_argument("--max-mutations", type=int, default=3, dest="max_mutations",
                    help="hard ceiling on artifact-mutating actions (default 3)")
    ag.add_argument("--max-llm-calls", type=int, default=0, dest="max_llm_calls",
                    help="LLM round trips the agent itself may make "
                         "(default 0 = fully deterministic, no spend)")
    ag.add_argument("--minutes", type=float, default=10.0,
                    help="wall-clock ceiling in minutes (default 10)")
    ag.add_argument("--dry-run", action="store_true", dest="dry_run",
                    help="plan and preview only: mutations are generated and "
                         "judged but never promoted")
    ag.add_argument("--no-repair", action="store_true", dest="no_repair",
                    help="observe/lint/report only; do not build a repair "
                         "controller")
    ag.add_argument("--json", action="store_true",
                    help="print the full run record as JSON")

    ab = add("ablation", cmd_ablation,
             "Stage 5 Phase A: 4-condition detection-only ablation matrix "
             "(verifier_spatial x verifier_lifecycle on/off)")
    ab.add_argument("slug")
    ab.add_argument("--config", help="path to harness config.yaml")
    ab.add_argument("--out", help="output JSON path (default: "
                                   "<project>/build/harness/ablation_results.json)")

    ev = add("events", cmd_events,
             "inspect build/harness/events.jsonl (the durable per-scene "
             "build event log)")
    ev.add_argument("slug")
    ev.add_argument("--scene", help="filter to one scene stem, e.g. 07")
    ev.add_argument("--type", help="filter to one event_type, e.g. scene.rollback")
    ev.add_argument("--limit", type=int, help="keep only the last N matching events")
    ev.add_argument("--json", action="store_true", help="print raw JSON records")

    sh = add("scene-history", cmd_scene_history,
             "print one scene's persisted revision history "
             "(build/harness/revisions.json)")
    sh.add_argument("slug")
    sh.add_argument("--section", type=int, required=True, help="section number, e.g. 7")

    vf = add("verify", cmd_verify,
             "deterministically verify one scene's current artifacts "
             "(preflight + report + evidence; no LLM)")
    vf.add_argument("slug")
    vf.add_argument("--section", type=int, required=True, help="section number, e.g. 7")

    rv = add("repair", cmd_repair,
             "run one regression-safe repair cycle for one scene "
             "(generate candidate -> render -> re-verify -> accept or rollback)")
    rv.add_argument("slug")
    rv.add_argument("--section", type=int, required=True, help="section number, e.g. 7")
    rv.add_argument("--manim", action="store_true",
                    help="repair through the Manim backend instead of SceneKit")
    rv.add_argument("--config", help="path to harness config.yaml")
    rv.add_argument("--dry-run", action="store_true", dest="dry_run",
                    help="evaluate the candidate but never commit it")

    vs = add("revisions", cmd_revisions,
             "print one scene's persisted revision history (alias of "
             "scene-history)")
    vs.add_argument("slug")
    vs.add_argument("--section", type=int, required=True, help="section number, e.g. 7")

    rb = add("rollback", cmd_rollback,
             "restore an archived revision as the accepted scene")
    rb.add_argument("slug")
    rb.add_argument("--section", type=int, required=True, help="section number, e.g. 7")
    rb.add_argument("--revision", type=int, required=True,
                    help="archived revision number to restore")

    py = add("replay", cmd_replay,
             "deterministically re-render and re-verify one scene (no LLM)")
    py.add_argument("slug")
    py.add_argument("--section", type=int, required=True, help="section number, e.g. 7")

    rt = add("retime", cmd_retime,
             "record the voice-over AFTER rendering: rescale each accepted "
             "Manim scene's baked timing to the new narration and re-render "
             "deterministically (no LLM)")
    rt.add_argument("slug")
    rt.add_argument("--section", type=int, default=None,
                    help="section number, e.g. 7 (default: every section with a recording)")
    rt.add_argument("--dry-run", action="store_true", dest="dry_run",
                    help="run voice+align to learn the new timing but change "
                         "no scene code and re-render nothing")
    rt.add_argument("--audio-profile", choices=["tts", "voice"], default="voice",
                    help="mastering chain for your recordings (default voice: "
                         "real-mic cleanup)")
    rt.add_argument("--from-align", default=None,
                    help="old timing snapshot JSON (only needed if alignment "
                         "was already overwritten before retiming)")
    rt.add_argument("--force", action="store_true",
                    help="force voice re-decode even if the recording is unchanged")

    hc = add("harness-check", cmd_harness_check,
             "run the harness self-check against a project's current "
             "on-disk state, without re-running the pipeline")
    hc.add_argument("slug")

    rp = add("report", cmd_report,
             "print the experiment summary (section 19: total scenes, repair rates, scores, timings)")
    rp.add_argument("slug")
    rp.add_argument("--json", action="store_true", help="only print JSON")
    rp.add_argument("--rebuild", action="store_true", help="rebuild the summary from on-disk state instead of using the cached file")

    pf = add("preflight", cmd_preflight,
             "validate a Scene IR v1 file without rendering (fail early)")
    pf.add_argument("file", help="path to scene.json (Scene IR v1)")

    cp = add("capabilities", cmd_capabilities,
             "print the Scene IR renderer capability table")

    cc = add("cache", cmd_cache,
             "inspect/clear the deterministic Scene IR segment cache")
    cc.add_argument("action", nargs="?", default="list",
                    choices=["list", "clear"],
                    help="list (default) or clear cached segments")
    cc.add_argument("--scene", default=None,
                    help="restrict cache clear to one scene_id")

    rs = add("render", cmd_render_scene,
             "preflight -> route -> render a Scene IR v1 file (multi-backend)")
    rs.add_argument("file", help="path to scene.json (Scene IR v1)")
    rs.add_argument("--renderer", default=None,
                    choices=["auto", "manim", "manim3d", "threejs", "hybrid", "asset"],
                    help="override the scene's renderer (default: from file; "
                         "'manim3d' is a deprecated alias for unified manim)")
    rs.add_argument("--out", default=None,
                    help="output mp4 path (default: out/scene_ir/<id>_<renderer>.mp4)")
    rs.add_argument("--quality", default="production",
                    choices=["draft", "preview", "production", "cinematic"],
                    help="quality preset (default production)")
    rs.add_argument("--flush-cache", action="store_true", dest="flush_cache",
                    help="clear this scene's IR cache entry before rendering")
    rs.add_argument("--disable-cache", action="store_true", dest="disable_cache",
                    help="skip cache-key reporting (render unconditionally)")
    rs.add_argument("--export-only", action="store_true", dest="export_only",
                    help="only export backend source (no ffmpeg encode)")

    al = add("align", cmd_align, "force-align the narration to word level")
    al.add_argument("slug"); al.add_argument("--only")
    al.add_argument("--force", action="store_true")
    al.add_argument("--no-asr", action="store_true", dest="no_asr",
                    help="skip whisper; use the exact synthesis timings only")
    al.add_argument("--asr-jobs", type=int, default=None, dest="asr_jobs",
                    help="transcribe this many chunks of the programme at "
                         "once, split on section joins (default 1, or "
                         "$P2R_ASR_JOBS). The slowest local step in a build; "
                         "raising this trades a little cross-section context "
                         "for close to linear wall-clock")

    sc = add("scenes", cmd_scenes, "storyboard each section with the model")
    sc.add_argument("slug"); sc.add_argument("--section", type=int)
    sc.add_argument("--retries", type=int, default=0,
                    help="positive N caps total attempts at N+1; default 0 continues "
                         "until validation passes; set $P2R_MAX_SCENE_ATTEMPTS>0 for a cap")
    sc.add_argument("--jobs", type=int, default=None,
                    help="storyboard this many sections concurrently "
                         "(default 3, or $P2R_SCENE_JOBS; lower it if the "
                         "free tier starts returning 429s)")
    add_audience_args(sc)

    st = add("stills", cmd_stills, "render the scene modules to PNG")
    st.add_argument("slug"); st.add_argument("--section", type=int)
    st.add_argument("--check", action="store_true", help="audit without writing")
    st.add_argument("--force", action="store_true",
                    help="re-render even where the stills are already current")
    st.add_argument("--jobs", type=int, default=None,
                    help="render this many sections concurrently "
                         "(default: one per core up to 4, or $P2R_STILLS_JOBS)")

    pl = add("plan", cmd_plan, "decide when every still appears")
    pl.add_argument("slug")
    pl.add_argument("--motion", choices=["none", "dissolve", "dissolve+reveal"])
    pl.add_argument("--lead-ms", type=int, dest="lead_ms")

    en = add("encode", cmd_encode, "render the clips (resumable)")
    en.add_argument("slug")
    en.add_argument("--limit", type=int, default=10)
    en.add_argument("--all", action="store_true")
    en.add_argument("--preview", action="store_true", help="fast nvenc pass")
    en.add_argument("--jobs", type=int, default=None,
                    help="encode this many clips concurrently (default 1, or "
                         "3 on NVENC; $P2R_ENCODE_JOBS overrides). Each clip "
                         "is its own ffmpeg process, so this can never change "
                         "the bitstream — time it and keep what is faster")

    fi = add("finish", cmd_finish, "concat, mux, caption, chapter")
    fi.add_argument("slug")
    fi.add_argument("--burn", dest="burn", action="store_true", default=False,
                    help="burn captions into the picture (requires libass)")
    fi.add_argument("--no-burn", dest="burn", action="store_false",
                    help="keep captions as a soft, selectable track only")
    fi.add_argument("--style", choices=["srt", "ass"], default="srt")
    fi.add_argument("--overlay", choices=["off", "remotion"], default=None,
                    help="post-finish Remotion overlay pass: word-synced "
                         "animated captions + emoji + branding (default off; "
                         "$P2R_OVERLAY also enables it)")

    so = add("social", cmd_social, "derive Instagram, Facebook, and LinkedIn assets")
    so.add_argument("slug")
    so.add_argument(
        "--social-platforms",
        nargs="+",
        choices=["instagram", "facebook", "linkedin"],
        default=None,
    )

    ck = add("check", cmd_check, "run the quality gates")
    ck.add_argument("slug")
    # `check` is the diagnostic that answers "is this shippable?", so it is
    # strict by default: a warning that cannot fail is a warning nobody acts
    # on. `--no-strict` reports the same gates with FAILs still fatal but
    # warnings advisory. Note that `build` is deliberately NOT strict (see
    # _run_pipeline) so an advisory warning can never abort a long encode.
    ck.add_argument("--strict", dest="strict", action="store_true", default=True,
                    help="treat warnings as failures (default)")
    ck.add_argument("--no-strict", dest="strict", action="store_false",
                    help="report warnings without failing")

    ml = add("mail", cmd_mail,
             "email a finished lesson (video + captions + thumbnail + upload packet)")
    ml.add_argument("slug")
    ml.add_argument("--to", default=None,
                    help="override P2R_MAIL_TO for this send")
    ml.add_argument("--title", default=None,
                    help="subject/body title (default: the project folder name)")
    ml.add_argument("--no-video", action="store_true", dest="no_video",
                    help="send the packet only, not the MP4")

    def add_pipeline_args(sp):
        """--motion/--speed/.../--scene-jobs: the flags `_run_pipeline` reads,
        shared between `build` (script.md already written) and `auto`."""
        sp.add_argument("--motion", choices=["none", "dissolve", "dissolve+reveal"])
        sp.add_argument("--backend",
                        choices=["kokoro", "kokoclone", "chatterbox", "voicebox", "voicestudio", "gemini", "edge", "own", "estimate"],
                        default=None,
                        help="TTS backend (default: $P2R_TTS_BACKEND, else kokoro). "
                             "kokoclone re-voices Kokoro output in your voice "
                             "from MyVoice.wav via a Kanade model in "
                             ".kokoclone-venv. voicebox uses the local "
                             "Voicebox server (ProfLone by default). "
                             "voicestudio uses the local VoiceStudio "
                             "(OmniVoice) server, Dr.Lone by default. "
                             "gemini uses gemini-3.8-flash-tts with a voice_... "
                             "ID from Voice replication (P2R_GEMINI_VOICE_ID). "
                             "`own` uses your recordings from <project>/audio/ "
                             "(same as --manual-voice). `estimate` renders "
                             "first on silent word-count timing (no "
                             "synthesiser); record afterwards + retime.")
        sp.add_argument("--manual-voice", action="store_true", dest="manual_voice",
                        help="use your own recordings from <project>/audio/ "
                             "(one <NN>.<wav|flac|mp3|m4a|aac|ogg> per section) "
                             "instead of TTS. Same as --backend own; "
                             "fails with instructions if a section has no recording.")
        sp.add_argument("--speed", type=float)
        sp.add_argument("--voice", help="voice name, or a Kokoro blend "
                        "\"a+b\" / \"a:0.7+b:0.3\"")
        sp.add_argument("--lufs", type=float)
        sp.add_argument("--burn", action="store_true")
        sp.add_argument("--overlay", choices=["off", "remotion"], default=None,
                        help="post-finish Remotion overlay pass: word-synced "
                             "animated captions + emoji + branding (default "
                             "off; $P2R_OVERLAY also enables it)")
        sp.add_argument("--jobs", type=int, default=None,
                        help="parallel encode workers (default 1, or 3 on "
                             "NVENC, or $P2R_ENCODE_JOBS)")
        sp.add_argument("--scene-jobs", type=int, default=None, dest="scene_jobs",
                        help="parallel storyboard calls (default 3, "
                             "or $P2R_SCENE_JOBS)")
        sp.add_argument("--harness", action="store_true", 
                        help="route the build through the new harness layer (evaluation & repair)")
        sp.add_argument("--manim", action="store_true",
                        help="experimental: use Manim to generate scenes instead of scenekit")
        sp.add_argument("--no-blender", action="store_true",
                        help="disable the Blender real-object stage for this "
                             "build. It is ON by default: local detection "
                             "plus per-section BlenderPhoto wiring, with "
                             "headless rendering for real objects the kit "
                             "doesn't have yet and an Iconify fallback when "
                             "Blender can't produce one. Front matter "
                             "`blender: off` does the same per project.")
        sp.add_argument("--assets", choices=("auto", "manim", "meshy",
                                             "blender", "off"),
                        default=None, dest="assets",
                        help="asset strategy (default auto): auto = every "
                             "backend, Meshy only when MESHY_ENABLED + key "
                             "are set; meshy = ask for generated 3D objects "
                             "and warn loudly when the provider is "
                             "unavailable; blender = local Blender only; "
                             "manim = code-drawn visuals only; off = skip "
                             "external assets. Front matter `assets_mode:` "
                             "overrides. A missing or failing Meshy NEVER "
                             "fails the build: assets degrade to existing "
                             "cache -> Blender -> Iconify -> Manim.")
        sp.add_argument("--fast-draft", action="store_true", dest="fast_draft",
                        help="draft-speed run: Manim renders at 480p15 and "
                             "the Tier-3 visual observers are skipped. "
                             "Opt-in only; the default stays full quality.")
        sp.add_argument(
            "--social",
            action="store_true",
            help="derive validated social assets after YouTube succeeds",
        )
        sp.add_argument(
            "--social-platforms",
            nargs="+",
            choices=["instagram", "facebook", "linkedin"],
            default=None,
            help="platforms for --social (default: instagram facebook linkedin)",
        )
        sp.add_argument("--hitl-mode", dest="hitl_mode",
                         choices=["autonomous", "human_on_failure", "human_approval"],
                         default="autonomous",
                         help="Tier 4 HITL mode over the same hitl_feedback.json contract: "
                              "autonomous (default, today's behaviour), human_on_failure "
                              "(drafts hitl_review_needed.json on a hard gate failure instead "
                              "of just exiting), human_approval (blocks generator_publish "
                              "until every section has an explicit hitl_feedback.json accept)")
        sp.add_argument("--no-repair", action="store_true", dest="no_repair",
                        help="disable the LLM repair loop: single pass of "
                             "render -> verify -> assemble. Findings are still "
                             "reported; scenes that would have been repaired "
                             "are instead accepted-with-caveat or dropped per "
                             "the normal budget-exhaustion policy. Use for a "
                             "fast, bounded run to a shippable video.")
        sp.add_argument("--max-repairs", type=int, default=None, dest="max_repairs",
                        help="override repair_router.max_repairs_per_scene "
                             "(default 3). Lower it (1-2) to bound slow runs.")
        sp.add_argument("--max-total-repairs", type=int, default=None,
                         dest="max_total_repairs",
                         help="override repair_router.max_total_repairs "
                              "(default 12).")
        sp.add_argument("--renderer", default="auto",
                        choices=["auto", "manim", "manim3d", "threejs", "hybrid",
                                 "atlas"],
                        help="renderer selection (default auto): MANIM is the "
                             "single primary renderer (Scene vs native "
                             "ThreeDScene auto-selected per scene); "
                             "'manim3d' is a deprecated alias for manim 3D "
                             "mode. Explicit values override subject to "
                             "availability.")

    os_ = add("oneshot", cmd_oneshot, "approved script -> final.mp4 -> strict QC, auto-resume on crash")
    os_.add_argument("slug")
    os_.add_argument("--glass", action="store_true")
    os_.add_argument("--retries", type=int, default=2)
    os_.add_argument("--hitl-mode", dest="hitl_mode", default="human_on_failure",
                     choices=["autonomous", "human_on_failure", "human_approval"])
    add_course_arg(os_)

    bd = add("build", cmd_build, "voice -> align -> scenes -> ... -> check")
    bd.add_argument("slug", help="lecture name, or 'course/lecture'")
    bd.add_argument("--config", help="path to harness config.yaml")
    bd.add_argument("--glass", action="store_true",
                    help="wrap the result in the glass layout (same as `layout: glass`)")
    bd.add_argument("--no-glass", dest="no_glass", action="store_true",
                    help="skip the glass layout even if script.md asks for it")
    add_course_arg(bd)
    add_pipeline_args(bd)
    add_audience_args(bd)

    au = add("auto", cmd_auto,
             "new --ai -> draft -> build, unattended: topic in, checked video out")
    au.add_argument("slug", help="lecture name, or 'course/lecture'")
    au.add_argument("--title")
    add_course_arg(au)
    au.add_argument("--minutes", type=float,
                    help="target length for a fresh project (default 10 "
                         "min = 6 sections); ignored if the project already "
                         "exists")
    au.add_argument("--sections", type=int,
                    help="exact section count for a fresh project instead "
                         "of deriving it from --minutes")
    au.add_argument("--redraft", action="store_true",
                    help="redraft every section's narration even if it's "
                         "already written, not just the placeholders")
    au.add_argument("--shorts", action="store_true",
                    help="60-second vertical-bound short: 2-section ~140-word "
                         "outline with hook-first auto narration (format: "
                         "shorts); the build also exports out/final_9x16.mp4")
    _add_lang_arg(au)
    add_pipeline_args(au)
    add_audience_args(au)

    # --- escape hatches -----------------------------------------------------
    fa = add("fetch-assets", cmd_fetch_assets, "fetch free real-world "
             "imagery (Iconify icons, Commons photos, Commons stock video) "
             "into the project cache")
    fa.add_argument("slug", help="lecture name, or 'course/lecture'")
    fa.add_argument("--icon", action="append", default=[],
                    help="icon query or exact 'prefix:name' (repeatable)")
    fa.add_argument("--photo", action="append", default=[],
                    help="photo query or exact 'File:...' title (repeatable)")
    fa.add_argument("--video", action="append", default=[],
                    help="stock-footage query or exact 'File:...' title "
                         "(repeatable; Commons filetype:video, <=50 MB)")
    fa.add_argument("--limit", type=int, default=1,
                    help="hits to fetch per text query (default 1)")
    fa.add_argument("--suggest", action="store_true",
                    help="print what auto-suggest would fetch for this "
                         "script (no downloads) and exit")
    add_course_arg(fa)

    kb = add("kb", cmd_kb, "pin photos for Ken Burns motion sections "
                           "(photo -> slow zoom/pan clip in the timeline)")
    kb.add_argument("slug", help="lecture name, or 'course/lecture'")
    kb.add_argument("--section", default="",
                    help="two-digit section number, e.g. 03, or 'all' for "
                         "every opted-in brief")
    kb.add_argument("--photo", default="",
                    help="manifest key, e.g. 'photo:File:...@1280' "
                         "(default: best keyword match)")
    kb.add_argument("--motion", default="auto",
                    help="auto (deterministic per section) or one of "
                         "zoom_in zoom_out pan_left pan_right pan_up pan_down")
    kb.add_argument("--list", action="store_true",
                    help="list cached photos/videos with manifest keys")
    add_course_arg(kb)

    im = add("import", cmd_import, "import section clips from a folder")
    im.add_argument("slug"); im.add_argument("src")

    ad = add("adopt", cmd_adopt, "adopt an external Manim scene file as a "
             "section's accepted source (first copy must exist)")
    ad.add_argument("slug", help="lecture name, or 'course/lecture'")
    ad.add_argument("stem", help="two-digit section number, e.g. 07")
    ad.add_argument("--from", dest="src", required=True,
                    help="scene .py file to adopt, or - to paste via stdin")
    add_course_arg(ad)

    rv = add("review", cmd_review, "interactively review each generated "
             "Manim scene: keep it or paste an improved version")
    rv.add_argument("slug", help="lecture name, or 'course/lecture'")
    rv.add_argument("--stem", default=None,
                    help="review only one section, e.g. --stem 07")
    add_course_arg(rv)

    ph = add("placeholders", cmd_placeholders, "title cards for missing sections")
    ph.add_argument("slug")

    diagram = add("diagram", cmd_diagram, "render aligned anatomy.json with cached sections")
    diagram.add_argument("slug")
    diagram.add_argument("--preview", type=int, help="preview the first five seconds of one section")
    diagram.add_argument("--speed", choices=["fast", "balanced", "quality"])

    mn = add("manim", cmd_manim, "render one hand-authored Manim scene")
    mn.add_argument("slug"); mn.add_argument("pyfile"); mn.add_argument("scene")
    mn.add_argument("index", type=int)

    le = add("lecture", cmd_lecture,
             "render the side-by-side Remotion lecture (C left, Manim right)")
    le.add_argument("slug")
    le.add_argument("--manifest", default=None,
                    help="Override the shared lecture manifest path.")
    le.add_argument("--concurrency", type=int, default=None,
                    help="Remotion render concurrency (default: auto).")
    le.add_argument("--no-audio", action="store_true",
                    help="Drop the audio track from the delivery file.")
    le.add_argument("--no-timeline", action="store_true",
                    help="Do not regenerate build/timeline/section_NN.json.")
    le.add_argument("--no-stage", action="store_true",
                    help="Do not copy the clips into sections/.")
    le.add_argument("--dry-run", action="store_true",
                    help="Verify the manifest and clips, then stop.")

    ab = add("assemble", cmd_assemble, "legacy sync path, for imported clips")
    ab.add_argument("slug"); ab.add_argument("--burn", action="store_true")

    pb = add("publish", cmd_publish, "write the upload packet")
    pb.add_argument("slug")

    an = add("animate", cmd_animate, "(retired — use `scenes`)")
    an.add_argument("slug", nargs="?")

    a = p.parse_args()
    try:
        _warn_if_outside_venv()
        a.fn(a)
    except KeyboardInterrupt:
        sys.exit("\n[prompt2render] interrupted")
    except SystemExit:
        raise
    except Exception as exc:
        sys.exit(f"[prompt2render] {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()