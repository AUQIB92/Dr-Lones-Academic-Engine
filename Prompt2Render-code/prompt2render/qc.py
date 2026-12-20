"""Quality gates. `prompt2render check --strict` is what says the video is shippable.

The gate that matters most is caption drift, and it is the reason this module
exists at all: it re-runs the aligner against the **shipped** audio and
compares the result to the **shipped** captions. Every other measurement in
the pipeline is taken from something upstream of the final file. This one is
independent, and it is the only honest definition of "sync is correct".
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import statistics
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import abbrev, align, asrmodel, captions, cfg, lang as _lang, textseg, timeline, voice
from .project import Script

PASS, WARN, FAIL, SKIP = "pass", "warn", "fail", "skip"
_MARK = {PASS: " pass ", WARN: " warn ", FAIL: " FAIL ", SKIP: " skip "}


def _captions_shipped() -> bool:
    """Whether this build ships any captions at all.

    Both the sidecar SRT (``P2R_WRITE_CAPTIONS``) and the subtitle track
    (``P2R_MUX_CAPTIONS``) are off by default -- the on-screen explanation is
    carried by the short labels drawn inside each scene. When neither ships,
    the caption-readability and caption-drift gates are measuring cards that
    can never reach a viewer, and a WARN there would (under ``--strict``) fail
    a video that intentionally carries none. Anything unreadable errs toward
    the old behaviour (gates run), never toward silently skipping a real
    caption mismatch.
    """
    try:
        from . import finish
        return finish.write_captions_enabled() or finish.mux_captions_enabled()
    except Exception:
        return True

#: A silence longer than this is a hole rather than a held teaching beat; see
#: :func:`_gate_dead_air`.  Sits well above any deliberate pause in the
#: lecture scripts and well below the shortest missing-segment signature.
DEAD_AIR_FAIL_SECONDS = 12.0


class Gates:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, status, name, detail="", **extra):
        self.rows.append({"status": status, "gate": name,
                          "detail": detail, **extra})

    @property
    def failed(self) -> bool:
        return any(r["status"] == FAIL for r in self.rows)

    def show(self) -> None:
        w = max(len(r["gate"]) for r in self.rows)
        for r in self.rows:
            print(f"[{_MARK[r['status']]}] {r['gate'].ljust(w)}  {r['detail']}")


# ------------------------------------------------------------- measures ----

#: The audio measurements every audio gate needs, as one filter chain. astats,
#: silencedetect and loudnorm are all analysers -- they pass the samples
#: through untouched and report to the log -- so chaining them measures the
#: same signal each would have measured alone. That matters because the three
#: gates used to be three full decodes of the finished file.
AUDIO_CHAIN = ("astats=measure_perchannel=none,"
               "silencedetect=n=-45dB:d=1.5")

#: Same idea on the video side: blackdetect and freezedetect both pass frames
#: through, so one decode answers both gates instead of two.
VIDEO_CHAIN = ("blackdetect=d=0.05:pix_th=0.05,"
               "freezedetect=n=-60dB:d=14")

_ASTAT_PATTERNS = (("clipped", r"Number of clipped samples:\s*(\d+)"),
                   ("peak_db", r"Peak level dB:\s*(-?[\d.inf]+)"),
                   ("noise_db", r"Noise floor dB:\s*(-?[\d.inf]+)"))


def _log_of(proc) -> str:
    return (proc.stderr or "") + (proc.stdout or "")


def _floats(text: str, pat: str) -> list[float]:
    return [float(m) for m in re.findall(pat, text)]


def analyse_audio(path: Path, lufs: float) -> dict:
    """Every audio measurement `prompt2render check` needs, in one pass over the file."""
    with tempfile.TemporaryDirectory(prefix="prompt2render-qc-a") as td:
        stats = Path(td) / "ln.json"
        chain = (f"{AUDIO_CHAIN},loudnorm=I={lufs}:TP={cfg.TRUE_PEAK}:"
                 f"LRA={cfg.LRA}:print_format=json:"
                 f"stats_file={cfg.filter_path(stats)}")
        proc = cfg.try_run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "info",
                            "-i", str(path), "-map", "0:a:0",
                            "-af", chain, "-f", "null", "-"])
        text, loud = _log_of(proc), None

        if proc.returncode == 0 and stats.exists():
            try:
                raw = stats.read_text(encoding="utf-8")
                loud = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
            except (OSError, ValueError):
                loud = None

        if proc.returncode != 0:
            # Almost certainly an ffmpeg without loudnorm's stats_file. Retry
            # the analysers that definitely exist, and let the loudness gate
            # measure on its own.
            proc = cfg.try_run(["ffmpeg", "-hide_banner", "-nostdin", "-v",
                                "info", "-i", str(path), "-map", "0:a:0",
                                "-af", AUDIO_CHAIN, "-f", "null", "-"])
            text = _log_of(proc)

    out: dict = {"loudness": loud,
                 "silences": _floats(text, r"silence_duration:\s*([\d.]+)")}
    for key, pat in _ASTAT_PATTERNS:
        if m := re.search(pat, text):
            try:
                out[key] = float(m.group(1))
            except ValueError:
                pass
    return out

def analyse_video(path: Path) -> dict:
    """Black-frame and frozen-picture detection, in one pass over the file."""
    proc = cfg.try_run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "info",
                        "-i", str(path), "-vf", VIDEO_CHAIN, "-f", "null", "-"])
    text = _log_of(proc)
    return {"black": _floats(text, r"black_duration:\s*([\d.]+)"),
            "freeze": _floats(text, r"freeze_duration:\s*([\d.]+)")}


# ---------------------------------------------------------------- gates ----

def _audit_section(proj: Path, stem: str) -> tuple[list[str], int, int]:
    """Retired with the SceneKit renderer -- always reports "nothing to audit".

    This re-executed a generated scene module against ``scenekit`` and counted
    layout-audit failures in the frames it drew. Both ``scenekit.py`` and
    ``stills.py`` are deleted, and ``renderer_manim``'s generated scenes are not
    ``states()`` modules at all, so there is no stills layout audit to read.

    Returning ``(0, 0, 0)`` rather than raising is deliberate: ``_gate_layout``
    treats a zero still count as SKIP, which is exactly right for a project with
    no scene modules, and it keeps ``qc.check()`` -- whose other twelve gates are
    all renderer-agnostic and *do* now run on the Manim path -- usable.

    Manim's equivalent protection is the runtime geometry guard injected into
    each generated scene (``motion_compiler._inject_geometry_guard``), plus
    ``verifier_layout``/``observer_visual``; it is enforced during the render
    rather than re-derived afterwards from finished PNGs.
    """
    return [], 0, 0


def _gate_layout(g: Gates, proj: Path, script: Script) -> None:
    """Layout audit -- SKIPs on the Manim path, which has no scene modules.

    This gate read ``build/scenes/<stem>/scene_<stem>.py`` for every section and
    re-derived its layout verdict. Those modules belong to the retired SceneKit
    renderer, so on the Manim path there are none and the gate reports SKIP --
    which is the honest answer, not a silent pass: Manim's layout protection is
    the geometry guard injected into each generated scene, and it runs during
    the render (``motion_compiler._inject_geometry_guard``) rather than being
    re-derived afterwards.
    """
    g.add(SKIP, "layout", "no scene modules (Manim path: see out/qc.json "
                          "'container', and the in-scene geometry guard)")


def _gate_alignment(g: Gates, proj: Path, script: Script) -> None:
    worst, sources = 1.0, {}
    for sec in script.sections:
        d = align.load(proj, sec.stem)
        sources[sec.stem] = d["source"]
        worst = min(worst, d.get("confidence", 0.0))
    kinds = set(sources.values())
    if "proportional" in kinds:
        g.add(FAIL, "alignment", f"proportional timing in "
              f"{[s for s, v in sources.items() if v == 'proportional']}")
    elif kinds <= {"exact", "exact+asr"}:
        g.add(PASS, "alignment", f"{', '.join(sorted(kinds))} "
                                 f"(min confidence {worst:.2f})")
    else:
        g.add(WARN, "alignment", f"{', '.join(sorted(kinds))} "
                                 f"(min confidence {worst:.2f})")


def _drift_for_section(sec, proj: Path, o: dict, work: Path, wav: Path,
                       model: Path, lang: str | None = None
                       ) -> tuple[list[float], str | None]:
    """One section's alignment deltas against its shipped captions."""
    # align.transcribe() writes a fixed "words.srt" into whatever workdir
    # it's given -- fine for the single call transcribe_programme() makes,
    # but concurrent sections sharing one `work` dir would race on that
    # same filename (two threads unlink/write it at once). Each section
    # gets its own subdirectory instead.
    sub = work / f"_{sec.stem}"
    sub.mkdir(exist_ok=True)
    part = sub / f"{sec.stem}.wav"
    align._slice(wav, o["start"], o["dur"], part)
    asr = align.transcribe(part, model, sub)
    deltas: list[float] = []
    if asr:
        try:
            sents = textseg.sentences(sec.narration, lang)
            fresh, conf = align.reconcile(sents,
                                          align._asr_tokens(asr, lang),
                                          o["dur"])
            if conf >= align.CONF_FLOOR:
                # The shipped alignment was clamped to exact synthesis cues.
                # If we don't clamp the fresh ASR, we are comparing exact
                # synthesis boundaries against raw whisper estimates.
                prior = voice.section_cues(proj, sec.stem)
                if prior:
                    fresh = align.clamp_to_prior(fresh, prior)

                shipped = align.load(proj, sec.stem)["sentences"]
                for a, b in zip(shipped, fresh):
                    deltas.append(abs(a["start"] - b["start"]))
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            message = f"section {sec.stem}: caption-drift comparison skipped ({exc})"
            cfg.warn(message)
            return [], message
    cfg.say(f"caption drift: section {sec.stem} checked")
    return deltas, None


def _drift_cache_path(proj: Path) -> Path:
    return proj / "build" / "qc" / "drift_cache.json"


def _final_sig(final: Path, model_name: str) -> str:
    st = final.stat()
    raw = f"{st.st_size}|{st.st_mtime_ns}|{model_name}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def caption_drift(proj: Path, script: Script, final: Path, model: Path,
                  jobs: int | None = None) -> dict:
    """Independently re-align the shipped audio, compare to the shipped captions.

    Each section's re-transcription is a fully independent whisper pass over
    its own audio slice, so this is parallelized the same way `prompt2render encode`
    is: a thread pool per section (each blocks on its own ffmpeg/whisper
    subprocess, releasing the GIL while waiting), with `deltas` aggregated
    only in the main thread as futures complete -- no lock needed, and it's
    what keeps the p95/max maths correct regardless of finishing order.

    Cached by (final.mp4's size+mtime, ASR model name): `prompt2render check` and the
    harness's `verifier_audio` plugin both call this -- independently re-transcribing
    the same shipped video is wasted minutes if both ever run against one build.
    A false cache miss (final.mp4 touched without changing) just costs a
    recompute; nothing here is safety-critical to invalidate eagerly on.
    """
    sig = _final_sig(final, model.name)
    cache_path = _drift_cache_path(proj)
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if cached.get("sig") == sig:
                return cached["result"]
        except (OSError, ValueError):
            pass

    amap = voice.audio_map(proj)
    lang = _lang.get(script.meta.get("lang")).code
    abbrev.use_project(proj, script.meta)
    n = max(1, jobs or cfg.env_int("P2R_QC_JOBS", 3))
    n = min(n, len(script.sections) or 1, os.cpu_count() or n)

    deltas: list[float] = []
    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="prompt2render-qc-") as td:
        work = Path(td)
        wav = work / "final.wav"
        cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(final),
                 "-map", "0:a:0", "-ac", "1", "-c:a", "pcm_s16le", str(wav)])
        with ThreadPoolExecutor(max_workers=n) as pool:
            futures = []
            for sec in script.sections:
                sec_info = amap["sections"][sec.stem]
                
                # We must calculate the exact start time by summing the samples
                # of all previous sections independently for each section, because
                # ThreadPoolExecutor execution order is not guaranteed.
                total_samples_before = 0
                for s in script.sections:
                    if s.stem == sec.stem:
                        break
                    total_samples_before += amap["sections"][s.stem]["samples"]
                    
                exact_start = total_samples_before / amap["sample_rate"]

                # We must pass the exact start time to the slice, otherwise the
                # QC check itself drifts and falsely fails a perfectly synced video
                adjusted_info = sec_info.copy()
                adjusted_info["start"] = exact_start
                
                futures.append(pool.submit(_drift_for_section, sec, proj,
                                           adjusted_info, work, wav, model,
                                           lang))
            for fut in as_completed(futures):
                got, error = fut.result()
                deltas.extend(got)
                if error:
                    errors.append(error)

    if errors:
        detail = "independent caption check incomplete: " + "; ".join(errors)
        if deltas:
            detail += f"; compared {len(deltas)} sentences"
        result = {"status": WARN, "detail": detail}
    elif not deltas:
        result = {"status": SKIP, "detail": "alignment produced nothing to compare"}
    else:
        deltas.sort()
        p95 = deltas[max(0, int(__import__('math').ceil(len(deltas) * 0.95)) - 1)]
        mx = deltas[-1]
        detail = f"p95 {p95*1000:.0f} ms, max {mx*1000:.0f} ms over {len(deltas)} sentences"
        if p95 <= 0.250 and mx <= 0.500:
            status = PASS
        elif p95 <= 0.400:
            status = WARN
        else:
            status = FAIL
        result = {"status": status, "detail": detail}

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps({"sig": sig, "result": result}, indent=2),
                          encoding="utf-8")
    return result


def _gate_caption_drift(g: Gates, proj: Path, script: Script,
                        final: Path, jobs: int | None = None) -> None:
    """The decisive gate: re-align the shipped audio, compare to the shipped SRT."""
    if not _captions_shipped():
        g.add(SKIP, "caption drift",
              "captions disabled (no sidecar SRT, no subtitle track)")
        return
    model = asrmodel.available()
    if model is None:
        # WARN, not SKIP: this is "the only honest definition of sync is
        # correct" per the module docstring above, so a build can't quietly
        # certify shippable with the one independent check unrun. SKIP is
        # for gates with genuinely nothing to check (no plan, no scenes
        # yet) -- this one has something to check and just didn't.
        g.add(WARN, "caption drift", "no ASR model — cannot verify sync "
              "independently; run `prompt2render models --asr base.en` to enable "
              "this gate")
        return
    result = caption_drift(proj, script, final, model, jobs)
    g.add(result["status"], "caption drift", result["detail"])


def _gate_loudness(g: Gates, final: Path, target: float,
                   measured: dict | None = None) -> None:
    m = measured or voice.loudness_of(final)
    i, tp = float(m["input_i"]), float(m["input_tp"])
    detail = f"{i:.1f} LUFS, true peak {tp:.1f} dBTP (target {target:g})"
    if abs(i - target) <= 1.0 and tp <= -1.0:
        g.add(PASS, "loudness", detail)
    elif abs(i - target) <= 2.0 and tp <= -0.5:
        g.add(WARN, "loudness", detail)
    else:
        g.add(FAIL, "loudness", detail)


def _gate_clipping(g: Gates, final: Path, s: dict) -> None:
    clipped = s.get("clipped", 0)
    noise = s.get("noise_db", -99)
    detail = (f"{clipped:.0f} clipped samples, peak {s.get('peak_db', 0):.1f} dB, "
              f"noise floor {noise:.0f} dB")
    if clipped > 0:
        g.add(FAIL, "clipping", detail)
    elif noise > -55:
        g.add(WARN, "clipping", detail)
    else:
        g.add(PASS, "clipping", detail)


def _gate_dead_air(g: Gates, starts: list[float]) -> None:
    """Silence in the narration, graded by what it actually means.

    This used to FAIL on any gap over 2.5 s, from the stills pipeline where a
    long silence meant a segment had gone missing.  On a narrated lecture it is
    routinely the opposite: a held beat is a teaching device (the lecture brief
    this course is built from asks for prediction pauses -- "ask them, hold a
    beat, then answer in the animation"), and a scene where an animation plays
    under no narration is normal.  Held pauses were therefore failing otherwise
    correct lessons -- measured on a shipped lesson: "2 gap(s) over 2.5s
    (longest 3.9s)".

    Severity now follows meaning.  A hole big enough that narration cannot be
    present is still a FAIL, and a systematic hole is caught independently by
    the per-section sync gate; a held beat is a WARN, reported rather than
    buried, so the reviewer can still see it.
    """

    long = [d for d in starts if d > 2.5]
    if not long:
        detail = (f"{len(starts)} pause(s) over 1.5s, longest "
                  f"{max(starts):.1f}s" if starts else "none over 1.5s")
        g.add(PASS, "dead air", detail)
        return
    holes = [d for d in long if d > DEAD_AIR_FAIL_SECONDS]
    summary = (f"{len(long)} gap(s) over 2.5s (longest {max(long):.1f}s)")
    if holes:
        g.add(FAIL, "dead air",
              f"{summary}; {len(holes)} over {DEAD_AIR_FAIL_SECONDS:g}s "
              "— narration cannot be present there")
    else:
        g.add(WARN, "dead air", f"{summary} — held pause(s), not a hole")


def _gate_black(g: Gates, hits: list[float]) -> None:
    # pix_th must sit below scenekit.BG's own luma (~6.5% for #0d1117) or
    # every sparse, mostly-background state -- a title card, a closing
    # teaser -- reads as "black" on nothing but its dark theme, not because
    # anything is actually missing. 0.05/d=0.05 is empirically the tightest
    # band that still catches the real fade from (0,0,0) at the open (a
    # single 0.1s hit, verified against a shipped render) while clearing
    # every dark-but-populated state.
    #
    # A dip to black is intentional only at the opening fade.
    if len(hits) > 1:
        g.add(WARN, "black frames", f"{len(hits)} black stretches")
    else:
        g.add(PASS, "black frames", f"{len(hits)} (opening fade)")


def _gate_freeze(g: Gates, hits: list[float]) -> None:
    if hits:
        g.add(WARN, "frozen picture", f"{len(hits)} still(s) held over 14s "
                                      f"(longest {max(hits):.0f}s)")
    else:
        g.add(PASS, "frozen picture", "no still held over 14s")


def _gate_av_sync(g: Gates, proj: Path, script: Script, final: Path) -> None:
    info = cfg.probe(final)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    if v is None or a is None:
        # _gate_container already reported the missing stream as a FAIL; a
        # bare next() here would raise StopIteration out of check().
        g.add(SKIP, "a/v length", "a video and an audio stream are both required")
        return
    dv, da = float(v.get("duration") or 0), float(a.get("duration") or 0)
    delta = abs(dv - da)
    detail = f"video {dv:.3f}s, audio {da:.3f}s, delta {delta*1000:.0f} ms"
    if delta <= 1 / cfg.FPS:
        g.add(PASS, "a/v length", detail)
    elif delta <= 0.1:
        g.add(WARN, "a/v length", detail)
    else:
        g.add(FAIL, "a/v length", detail)

    amap = voice.audio_map(proj)
    # One ffprobe per section, all in flight together: each is a separate
    # process that spends its time reading the file, not competing for CPU.
    have = [(sec, proj / "sections" / f"{sec.stem}.mp4")
            for sec in script.sections
            if (proj / "sections" / f"{sec.stem}.mp4").exists()]
    counts = cfg.parallel(lambda t: cfg.frame_count(t[1]), have,
                          cfg.probe_jobs(), "framecount")
    bad = []
    for (sec, _), got in zip(have, counts):
        want = round(amap["sections"][sec.stem]["dur"] * cfg.FPS)
        if got != want:
            bad.append(f"{sec.stem}: {got}!={want}")
    g.add(FAIL if bad else PASS, "per-section sync",
          ", ".join(bad) if bad else f"all {len(script.sections)} sections exact")


def _gate_captions(g: Gates, proj: Path, script: Script) -> None:
    if not _captions_shipped():
        g.add(SKIP, "captions",
              "captions disabled (no sidecar SRT, no subtitle track)")
        return
    cards = captions.cards_for(proj, script)
    max_line, min_s, cps = cfg.caption_line(), cfg.caption_min_s(), cfg.caption_cps()
    long_line = [c for c in cards
                 if any(len(l) > max_line for l in c["text"].split("\n"))]
    short = [c for c in cards if c["end"] - c["start"] < min_s - 0.01]
    fast = [c for c in cards
            if len(c["text"]) / max(c["end"] - c["start"], 0.1) > cps * 1.2]
    problems = []
    if long_line:
        problems.append(f"{len(long_line)} over {max_line} chars/line")
    if short:
        problems.append(f"{len(short)} under {min_s}s")
    if fast:
        problems.append(f"{len(fast)} over {cps:.0f} cps")
    g.add(WARN if problems else PASS, "captions",
          "; ".join(problems) if problems else f"{len(cards)} cards within limits")


def _plan_or_none(proj: Path) -> dict | None:
    """The per-still timeline plan, or ``None`` on the Manim path.

    ``timeline.load`` exits with "no build/plan.json — run `prompt2render plan`"
    when the file is absent.  That is right for the retired stills chain, but
    ``plan`` is retired (SceneKit/matplotlib removal) and the Manim harness
    never writes ``build/plan.json``, so on the only renderer that still exists
    the call killed ``check`` outright -- layout, alignment and captions had
    already run, and the eleven gates after pacing never did.  The gates that
    measure a shot list therefore have to say "not applicable" instead of
    aborting the ones that can still measure the delivered file.
    """

    if not (proj / "build" / "plan.json").exists():
        return None
    try:
        return timeline.load(proj)
    except SystemExit:
        return None


def _gate_pacing(g: Gates, proj: Path) -> None:
    plan = _plan_or_none(proj)
    if plan is None:
        # Shot-length pacing is a stills-timeline metric: a Manim section is one
        # continuous scene of a few minutes, so a mean shot length measured off
        # it would be a permanent false WARN -- and `--strict` fails on WARN.
        g.add(SKIP, "pacing", "no per-still plan (Manim path) — shot pacing N/A")
        return
    shots = [c["seconds"] for c in plan["clips"]]
    if not shots:
        g.add(SKIP, "pacing", "no plan")
        return
    mean = statistics.mean(shots)
    detail = (f"mean shot {mean:.1f}s, p95 {plan['pacing']['p95_shot_s']}s, "
              f"{len(shots)} shots")
    g.add(PASS if 3.0 <= mean <= 9.0 else WARN, "pacing", detail)


def _gate_concat(g: Gates, proj: Path) -> None:
    """One encoder profile across every clip that will be concatenated.

    The clip list came from the stills timeline; on the Manim path it is the
    per-section renders, which are what ``renderer_manim_finish`` concatenates.
    The measurement itself is renderer-agnostic and stays.
    """

    plan = _plan_or_none(proj)
    if plan is not None:
        clips = [proj / r["clip"] for r in plan["clips"]]
    else:
        clips = sorted((proj / "sections").glob("*.mp4"))
    clips = [p for p in clips if p.exists()]
    if not clips:
        g.add(SKIP, "concat safety", "no section clips yet")
        return
    seen = {tuple(sorted(v.items()))
            for v in cfg.parallel(cfg.video_params, clips,
                                  cfg.probe_jobs(), "vparams")}
    if len(seen) <= 1:
        g.add(PASS, "concat safety", "one encoder profile across all clips")
    else:
        g.add(FAIL, "concat safety", f"{len(seen)} different encoder profiles")


def _gate_container(g: Gates, final: Path) -> None:
    """Delivery fidelity: is the programme the format we think we shipped?

    Nothing used to read the finished file's geometry at all -- ``_gate_av_sync``
    (below) reads only stream *durations*. That let two real regressions ship
    silently: the Manim backend renders at ``quality: m`` = 1280x720 and
    ``visuals.normalise`` then upscales it to 1920x1080, so a "1080p" upload
    was soft; and a 1080p30 file that is almost entirely static compresses to
    ~1 Mbps, which YouTube re-encodes into visible banding on the #0d1117
    background.

    Resolution, frame rate and pixel format are exact contract terms, so they
    FAIL. Bitrate and channel count are judgement calls with legitimate
    exceptions, so they WARN -- and the bitrate floor is expressed per
    pixel-per-second rather than as a fixed number of megabits, so the same
    threshold stays meaningful at 720p, 1080p and 4K.
    """
    info = cfg.probe(final)
    streams = info.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)

    if v is None:
        # _gate_av_sync raises StopIteration on this today; report it here
        # first so the operator gets a FAIL row instead of a traceback.
        g.add(FAIL, "container", "no video stream in the finished file")
        return

    problems: list[str] = []
    cautions: list[str] = []

    width = int(v.get("width") or 0)
    height = int(v.get("height") or 0)
    if (width, height) != (cfg.WIDTH, cfg.HEIGHT):
        problems.append(
            f"{width}x{height} (want {cfg.WIDTH}x{cfg.HEIGHT})")

    fps = _frame_rate(v)
    if fps is None:
        cautions.append("frame rate unreadable")
    elif abs(fps - cfg.FPS) > 0.01:
        problems.append(f"{fps:g} fps (want {cfg.FPS})")

    if v.get("pix_fmt") not in (None, "yuv420p"):
        cautions.append(f"pix_fmt {v.get('pix_fmt')} (want yuv420p)")

    # Bits per pixel per frame: a resolution- and rate-independent proxy for
    # "has this been compressed past the point where fine text survives?".
    bpf = _bits_per_pixel_frame(info, v, fps)
    if bpf is not None:
        if bpf < cfg.MIN_BITS_PER_PIXEL_FRAME:
            cautions.append(
                f"{bpf:.3f} bits/pixel/frame is below "
                f"{cfg.MIN_BITS_PER_PIXEL_FRAME:g} -- expect banding and soft "
                f"text after YouTube re-encodes")

    if a is None:
        problems.append("no audio stream")
    elif int(a.get("channels") or 0) < 2:
        cautions.append("mono audio (YouTube plays stereo)")

    bits = []
    if problems:
        bits.append("; ".join(problems))
    if cautions:
        bits.append("; ".join(cautions))
    detail = " -- ".join(bits) if bits else (
        f"{width}x{height} {fps:g}fps {v.get('codec_name', '?')}"
        + (f", {bpf:.3f} bits/px/frame" if bpf is not None else "")
        + (f", {int(a.get('channels') or 0)}ch" if a else ""))

    if problems:
        g.add(FAIL, "container", detail)
    elif cautions:
        g.add(WARN, "container", detail)
    else:
        g.add(PASS, "container", detail)


def _frame_rate(v: dict) -> float | None:
    """Parse ffprobe's frame rate, preferring the exact rational form."""
    for key in ("avg_frame_rate", "r_frame_rate"):
        raw = str(v.get(key) or "")
        if "/" in raw:
            num, _, den = raw.partition("/")
            try:
                n, d = float(num), float(den)
            except ValueError:
                continue
            if d:
                return n / d
        elif raw:
            try:
                return float(raw)
            except ValueError:
                continue
    return None


def _bits_per_pixel_frame(info: dict, v: dict, fps: float | None) -> float | None:
    """Video bitrate normalised by picture area and frame rate, or None.

    Stream bitrate is often absent (notably from the concat/mux paths here),
    so fall back to the format bitrate minus the audio stream's share.
    """
    if not fps:
        return None
    width = int(v.get("width") or 0)
    height = int(v.get("height") or 0)
    if not (width and height):
        return None

    bitrate = _as_int(v.get("bit_rate"))
    if bitrate is None:
        total = _as_int((info.get("format") or {}).get("bit_rate"))
        if total is None:
            return None
        audio = sum(
            _as_int(s.get("bit_rate")) or 0
            for s in (info.get("streams") or [])
            if s.get("codec_type") == "audio"
        )
        bitrate = total - audio

    if bitrate is None or bitrate <= 0:
        return None
    return bitrate / (width * height * fps)


def _as_int(value) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------- driver ----

def _run_gate(name: str, fn, *a, **kw) -> None:
    # check() used to run all ~13 gates back-to-back with zero printed
    # output between them -- on the caption-drift gate alone that's tens of
    # minutes of a stage that looks hung. This is the only signal `prompt2render check`
    # gives between gates; the caption-drift gate adds its own per-section
    # progress on top (see _drift_for_section).
    cfg.say(f"gate: {name}")
    fn(*a, **kw)


def check(proj: Path, script: Script, strict: bool = False) -> int:
    cfg.need("ffmpeg", "ffprobe")
    final = proj / "out" / "final.mp4"
    g = Gates()

    _run_gate("layout", _gate_layout, g, proj, script)
    _run_gate("alignment", _gate_alignment, g, proj, script)
    _run_gate("captions", _gate_captions, g, proj, script)
    _run_gate("pacing", _gate_pacing, g, proj)
    _run_gate("concat safety", _gate_concat, g, proj)

    if not final.exists():
        g.add(SKIP, "final.mp4", "not built yet — run `prompt2render finish`")
    else:
        amap = voice.audio_map(proj)
        target = amap.get("lufs_target", cfg.LUFS)

        # Six of the seven remaining gates used to be six separate full
        # decodes of final.mp4, run back to back. They are now two -- one
        # audio chain, one video chain -- and those two run at the same time
        # as each other, because one reads the audio stream and the other the
        # video stream and neither needs the other's answer.
        cfg.say("gate: measuring final.mp4 (one audio pass, one video pass)")
        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(analyse_audio, final, target)
            fv = pool.submit(analyse_video, final)
            a, v = fa.result(), fv.result()

        _run_gate("a/v sync", _gate_av_sync, g, proj, script, final)
        _run_gate("container", _gate_container, g, final)
        _run_gate("loudness", _gate_loudness, g, final, target, a.get("loudness"))
        _run_gate("clipping", _gate_clipping, g, final, a)
        _run_gate("dead air", _gate_dead_air, g, a["silences"])
        _run_gate("black frames", _gate_black, g, v["black"])
        _run_gate("frozen picture", _gate_freeze, g, v["freeze"])
        _run_gate("caption drift", _gate_caption_drift, g, proj, script, final)

    g.show()
    (proj / "out").mkdir(exist_ok=True)
    (proj / "out" / "qc.json").write_text(
        json.dumps({"gates": g.rows}, indent=2), encoding="utf-8")

    warns = sum(1 for r in g.rows if r["status"] == WARN)
    if g.failed:
        print("\n[prompt2render] not shippable — fix the FAILs above.")
        return 1
    if strict and warns:
        print(f"\n[prompt2render] {warns} warning(s), and --strict was asked for.")
        return 1
    print(f"\n[prompt2render] shippable{f' ({warns} warning(s))' if warns else ''}.")
    return 0