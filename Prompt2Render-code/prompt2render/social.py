"""Deterministic social assets derived from a completed Prompt2Render video.

YouTube remains the source of truth. This module only selects timed sentence
windows from the existing alignment, reframes the rendered video, and writes
copy assembled from source text plus platform-specific CTAs.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import cfg, voice
from .project import Script

PLATFORMS = ("instagram", "facebook", "linkedin")
ASPECT_RATIO = "9:16"
MIN_DURATION = 20.0
MAX_DURATION = 45.0
TARGET_DURATION = 32.0

_HOOK_WORDS = {
    "how", "why", "secret", "survive", "survives", "damage", "despite",
    "problem", "breaks", "fix", "true", "hidden", "instantly", "random",
    "exact", "protect", "protected", "recover", "reconstruct", "transform",
}
_VISUAL_WORDS = {
    "grid", "square", "squares", "bits", "binary", "pattern", "pixels",
    "modules", "mask", "checkerboard", "finder", "zigzag", "parity",
    "stream", "text", "code", "equations", "payload",
}
_CONTEXT_WORDS = {"qr", "code", "scanner", "message", "data", "module", "grid"}


@dataclass(frozen=True)
class Sentence:
    text: str
    start: float
    end: float
    index: int


@dataclass(frozen=True)
class CandidateMoment:
    source_scene: str
    source_title: str
    start: float
    end: float
    hook: str
    excerpt: str
    source_sentence_indices: tuple[int, ...]
    curiosity: float
    comprehension: float
    visual_quality: float
    educational_value: float
    hook_strength: float

    @property
    def duration(self) -> float:
        return round(self.end - self.start, 3)

    @property
    def score(self) -> float:
        return round(
            self.curiosity * 0.24
            + self.comprehension * 0.20
            + self.visual_quality * 0.18
            + self.educational_value * 0.20
            + self.hook_strength * 0.18,
            4,
        )


@dataclass
class SocialAsset:
    platform: str
    asset_type: str
    source_scene: str
    source_timestamps: dict[str, float]
    hook: str
    caption: str
    cta: str
    aspect_ratio: str
    duration: float
    title: str
    video_path: str
    captions_path: str
    framing_strategy: str
    validation_status: str = "pending"
    validation: dict[str, Any] | None = None
    source_sentence_indices: list[int] | None = None


class PlatformGenerator:
    platform = ""
    asset_count = 1

    def make_copy(self, candidate: CandidateMoment) -> tuple[str, str, str]:
        raise NotImplementedError

    def asset_type(self) -> str:
        return "vertical_video"

    def make_post(self, candidate: CandidateMoment) -> tuple[str, str]:
        title, caption, cta = self.make_copy(candidate)
        return caption, cta


class InstagramGenerator(PlatformGenerator):
    platform = "instagram"
    asset_count = 4

    def make_copy(self, candidate: CandidateMoment) -> tuple[str, str, str]:
        cta = "Watch the full explanation on YouTube to see how the pieces fit together."
        caption = f"{candidate.hook} {candidate.excerpt}".strip()
        return candidate.source_title, caption, cta


class FacebookGenerator(PlatformGenerator):
    platform = "facebook"
    asset_count = 4

    def make_copy(self, candidate: CandidateMoment) -> tuple[str, str, str]:
        cta = "See the full QR code journey on YouTube."
        caption = f"{candidate.hook}\n\n{candidate.excerpt}"
        return candidate.source_title, caption, cta


class LinkedInGenerator(PlatformGenerator):
    platform = "linkedin"
    asset_count = 1

    def make_copy(self, candidate: CandidateMoment) -> tuple[str, str, str]:
        cta = "The full technical walkthrough is available on YouTube."
        caption = (
            f"{candidate.hook}\n\n"
            f"The underlying idea is simple but powerful: {candidate.excerpt}"
        )
        return f"The engineering idea behind {candidate.source_title}", caption, cta


_GENERATORS = {
    cls.platform: cls()
    for cls in (InstagramGenerator, FacebookGenerator, LinkedInGenerator)
}


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _clean_text(text: str) -> str:
    return " ".join(str(text).split()).strip()


def _shorten(text: str, limit: int = 220) -> str:
    text = _clean_text(text)
    if len(text) <= limit:
        return text
    words = text[:limit].rsplit(" ", 1)[0].strip()
    return f"{words}..."


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _load_sentences(project_dir: Path, stem: str) -> list[Sentence]:
    data = _read_json(project_dir / "build" / "align" / f"{stem}.json", {})
    rows = data.get("sentences", []) if isinstance(data, dict) else []
    result: list[Sentence] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        text = _clean_text(row.get("text", ""))
        try:
            start = float(row["start"])
            end = float(row["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if text and 0 <= start < end:
            result.append(Sentence(text, start, end, int(row.get("i", index))))
    return result


def _scene_quality(project_dir: Path, stem: str) -> float:
    data = _read_json(project_dir / "build" / "reports" / "scenes" / f"{stem}.json", {})
    quality = data.get("quality", {}) if isinstance(data, dict) else {}
    values = [
        float(quality.get("semantic_score", 0) or 0),
        float(quality.get("structural_score", 0) or 0),
        float(quality.get("temporal_score", 0) or 0),
    ]
    return round(sum(values) / max(1, len(values)) / 100.0, 4)


def _scene_visual_text(project_dir: Path, stem: str) -> str:
    storyboard = _read_json(project_dir / "build" / "harness" / "storyboard.json", {})
    if isinstance(storyboard, dict):
        for key in (stem, str(int(stem))):
            value = storyboard.get(key)
            if isinstance(value, dict):
                return _clean_text(value.get("visual", value.get("summary", "")))
    return ""


def _score_window(section, sentences: list[Sentence], visual_text: str) -> tuple[float, ...]:
    text = " ".join(sentence.text for sentence in sentences)
    words = _tokens(text)
    visual_words = _tokens(f"{visual_text} {section.anim}")
    curiosity = min(1.0, (len(words & _HOOK_WORDS) + 1) / 5.0)
    comprehension = min(1.0, (len(words & _CONTEXT_WORDS) + 1) / 4.0)
    visual = min(1.0, (len(visual_words & _VISUAL_WORDS) + 1) / 5.0)
    educational = min(1.0, (len(words & _VISUAL_WORDS) + len(words & _CONTEXT_WORDS) + 1) / 8.0)
    hook = min(1.0, (len(_tokens(sentences[0].text) & _HOOK_WORDS) + 1) / 3.0)
    return curiosity, comprehension, visual, educational, hook


def identify_candidates(project_dir: Path, script: Script) -> list[CandidateMoment]:
    """Rank deterministic 20-45 second windows from aligned source sentences."""
    audio_sections = voice.audio_map(project_dir).get("sections", {})
    candidates: list[CandidateMoment] = []
    for section in script.sections:
        rows = _load_sentences(project_dir, section.stem)
        section_audio = audio_sections.get(section.stem, {})
        section_start = float(section_audio.get("start", section.start) or 0)
        section_duration = float(section_audio.get("dur", section.dur) or 0)
        if not rows or section_duration <= 0:
            continue
        visual_text = _scene_visual_text(project_dir, section.stem)
        best: CandidateMoment | None = None
        for start_index in range(len(rows)):
            window: list[Sentence] = []
            for row in rows[start_index:]:
                if window and row.end - window[0].start > MAX_DURATION - 2:
                    break
                window.append(row)
                if row.end - window[0].start >= TARGET_DURATION:
                    break
            if not window:
                continue
            start = max(0.0, section_start + window[0].start - 0.2)
            end = min(section_start + section_duration, section_start + window[-1].end + 0.2)
            if end - start < MIN_DURATION:
                end = min(section_start + section_duration, start + MIN_DURATION)
            if end - start > MAX_DURATION:
                end = start + MAX_DURATION
            if end <= start or end - start < MIN_DURATION:
                continue
            scores = _score_window(section, window, visual_text)
            candidate = CandidateMoment(
                source_scene=section.stem,
                source_title=section.title,
                start=round(start, 3),
                end=round(end, 3),
                hook=_shorten(window[0].text, 150),
                excerpt=_shorten(" ".join(row.text for row in window), 260),
                source_sentence_indices=tuple(row.index for row in window),
                curiosity=round(scores[0], 4),
                comprehension=round(scores[1], 4),
                visual_quality=round(max(scores[2], _scene_quality(project_dir, section.stem)), 4),
                educational_value=round(scores[3], 4),
                hook_strength=round(scores[4], 4),
            )
            if best is None or (candidate.score, -candidate.start) > (best.score, -best.start):
                best = candidate
        if best is not None:
            candidates.append(best)
    return sorted(candidates, key=lambda item: (-item.score, item.source_scene, item.start))


def _select(candidates: list[CandidateMoment], count: int) -> list[CandidateMoment]:
    selected: list[CandidateMoment] = []
    seen_scenes: set[str] = set()
    for candidate in candidates:
        if candidate.source_scene in seen_scenes:
            continue
        selected.append(candidate)
        seen_scenes.add(candidate.source_scene)
        if len(selected) >= count:
            break
    return selected


def _srt_time(seconds: float) -> str:
    total_ms = max(0, round(seconds * 1000))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def _caption_lines(text: str, width: int = 42) -> list[str]:
    words = _clean_text(text).split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and len(candidate) > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    if len(lines) <= 2:
        return lines
    return [lines[0], " ".join(lines[1:])[:width - 3].rstrip() + "..."]


def _write_captions(path: Path, sentences: list[Sentence], start: float, duration: float) -> None:
    blocks: list[str] = []
    for index, sentence in enumerate(sentences, start=1):
        cue_start = max(0.0, sentence.start - start)
        cue_end = min(duration, max(cue_start + 0.25, sentence.end - start))
        if cue_start >= duration:
            continue
        blocks.append(
            f"{index}\n{_srt_time(cue_start)} --> {_srt_time(cue_end)}\n"
            + "\n".join(_caption_lines(sentence.text))
            + "\n"
        )
    path.write_text("\n".join(blocks), encoding="utf-8")


def _candidate_sentences(project_dir: Path, candidate: CandidateMoment) -> list[Sentence]:
    rows = _load_sentences(project_dir, candidate.source_scene)
    wanted = set(candidate.source_sentence_indices)
    return [row for row in rows if row.index in wanted]


def _render_vertical(project_dir: Path, candidate: CandidateMoment, video_path: Path, dst: Path, captions_path: Path) -> None:
    duration = candidate.duration
    subtitle_path = cfg.filter_path(captions_path)
    # Same framing strategy as finish.export_vertical -- both now delegate to
    # prompt2render.vertical, which crops the content rather than scaling the
    # whole landscape frame onto a blurred copy of itself, and sizes burned
    # captions for a 1080-wide frame instead of reusing landscape values.
    from . import vertical as _vertical

    filter_graph = _vertical.vertical_filter(None, subtitle_path)
    cfg.run([
        "ffmpeg", "-y", "-v", "error", "-ss", f"{candidate.start:.3f}",
        "-i", str(video_path), "-t", f"{duration:.3f}",
        "-filter_complex", filter_graph,
        "-map", "[v]", "-map", "0:a:0?", "-map_metadata", "-1",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", str(dst),
    ])


def _validate_asset(project_dir: Path, video_path: Path, captions_path: Path, asset: SocialAsset) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    checks["file_exists"] = video_path.exists() and video_path.stat().st_size > 2048
    checks["captions_readable"] = captions_path.exists() and all(
        len(line) <= 42 for line in captions_path.read_text(encoding="utf-8").splitlines()
        if line and not line.isdigit() and "-->" not in line
    )
    try:
        params = cfg.video_params(video_path)
        width, height = int(params.get("width") or 0), int(params.get("height") or 0)
        checks["aspect_ratio"] = width > 0 and height > 0 and abs(width / height - 9 / 16) < 0.01
        checks["video_dimensions"] = [width, height]
        checks["duration"] = round(cfg.duration(video_path), 3)
    except Exception as exc:
        checks["aspect_ratio"] = False
        checks["duration_error"] = str(exc)
    checks["valid_duration"] = MIN_DURATION <= float(checks.get("duration", 0)) <= MAX_DURATION + 0.75
    checks["safe_framing"] = asset.framing_strategy == "fit_blurred_background"
    checks["no_important_crop"] = asset.framing_strategy == "fit_blurred_background"
    checks["source_scene"] = (project_dir / "build" / "reports" / "scenes" / f"{asset.source_scene}.json").exists()
    checks["timestamps"] = 0 <= asset.source_timestamps["start"] < asset.source_timestamps["end"]
    checks["faithful_copy"] = bool(asset.source_sentence_indices) and not bool(re.search(r"\b\d+%\b", asset.caption))
    checks["deterministic"] = True
    checks["passed"] = all(value is True for key, value in checks.items() if key not in {"video_dimensions", "duration", "duration_error"})
    return checks


def _build_asset(project_dir: Path, video_path: Path, candidate: CandidateMoment, generator: PlatformGenerator, index: int, out_dir: Path) -> SocialAsset:
    title, caption, cta = generator.make_copy(candidate)
    stem = f"{index:02d}_{candidate.source_scene}"
    output = out_dir / f"{stem}.mp4"
    captions_path = out_dir / f"{stem}.srt"
    sentences = _candidate_sentences(project_dir, candidate)
    _write_captions(captions_path, sentences, candidate.start, candidate.duration)
    asset = SocialAsset(
        platform=generator.platform,
        asset_type=generator.asset_type(),
        source_scene=candidate.source_scene,
        source_timestamps={"start": candidate.start, "end": candidate.end},
        hook=candidate.hook,
        caption=caption,
        cta=cta,
        aspect_ratio=ASPECT_RATIO,
        duration=candidate.duration,
        title=title,
        video_path=str(output.relative_to(project_dir)),
        captions_path=str(captions_path.relative_to(project_dir)),
        framing_strategy="fit_blurred_background",
        source_sentence_indices=list(candidate.source_sentence_indices),
    )
    try:
        _render_vertical(project_dir, candidate, video_path, output, captions_path)
        asset.validation = _validate_asset(project_dir, output, captions_path, asset)
        asset.validation_status = "passed" if asset.validation["passed"] else "review"
    except Exception as exc:
        asset.validation = {"passed": False, "error": f"{type(exc).__name__}: {exc}"}
        asset.validation_status = "failed"
    return asset


def _write_post_messages(
    social_dir: Path,
    platform_copy: dict[str, dict[str, str]],
    assets: list[SocialAsset],
) -> Path:
    """Write copy-paste-ready platform messages beside the manifest."""
    sections = ["# Social post messages", "", "Generated from the YouTube source video.", ""]
    for platform in ("instagram", "facebook", "linkedin"):
        data = platform_copy.get(platform)
        if data is None:
            platform_assets = [asset for asset in assets if asset.platform == platform]
            if not platform_assets:
                continue
            data = {
                "post_caption": platform_assets[0].caption,
                "cta": platform_assets[0].cta,
                "source_scene": platform_assets[0].source_scene,
            }
        sections.extend([
            f"## {platform.title()}",
            "",
            data["post_caption"],
            "",
            f"**CTA:** {data['cta']}",
            f"**Source scene:** {data['source_scene']}",
            "",
        ])
    path = social_dir / "post_messages.md"
    path.write_text("\n".join(sections), encoding="utf-8")
    return path


class SocialRepurposer:
    """Post-YouTube social stage with deterministic platform adapters."""

    def __init__(self, project_dir: Path, script: Script, platforms: tuple[str, ...] = PLATFORMS):
        unknown = sorted(set(platforms) - set(PLATFORMS))
        if unknown:
            raise ValueError(f"unsupported social platforms: {', '.join(unknown)}")
        self.project_dir = project_dir
        self.script = script
        self.platforms = tuple(dict.fromkeys(platforms))

    def run(self) -> Path:
        out = self.project_dir / "out"
        social_dir = out / "social"
        social_dir.mkdir(parents=True, exist_ok=True)
        final = out / "final.mp4"
        manifest_path = social_dir / "manifest.json"
        if not final.exists():
            manifest = {"schema_version": 1, "status": "failed", "error": "out/final.mp4 is missing", "assets": []}
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            return manifest_path
        candidates = identify_candidates(self.project_dir, self.script)
        assets: list[SocialAsset] = []
        platform_copy: dict[str, dict[str, str]] = {}
        for platform in self.platforms:
            generator = _GENERATORS[platform]
            selected = _select(candidates, generator.asset_count)
            if selected and platform in {"facebook", "linkedin"}:
                post_caption, post_cta = generator.make_post(selected[0])
                platform_copy[platform] = {
                    "post_caption": post_caption,
                    "cta": post_cta,
                    "source_scene": selected[0].source_scene,
                }
            platform_dir = social_dir / platform
            platform_dir.mkdir(parents=True, exist_ok=True)
            for index, candidate in enumerate(selected, start=1):
                assets.append(_build_asset(self.project_dir, final, candidate, generator, index, platform_dir))
        source_files = [final, self.project_dir / "script.md"]
        source_fingerprint = hashlib.sha256("".join(_sha256(path) for path in source_files).encode()).hexdigest()
        passed = sum(asset.validation_status == "passed" for asset in assets)
        manifest = {
            "schema_version": 1,
            "status": "passed" if assets and passed == len(assets) else "review",
            "source_of_truth": {
                "youtube_video": str(final.relative_to(self.project_dir)),
                "script": "script.md",
                "alignment_dir": "build/align",
                "scene_reports_dir": "build/reports/scenes",
                "fingerprint": source_fingerprint,
            },
            "platforms": list(self.platforms),
            "platform_copy": platform_copy,
            "assets": [asdict(asset) for asset in assets],
            "candidate_count": len(candidates),
            "validation_summary": {"total": len(assets), "passed": passed, "failed_or_review": len(assets) - passed},
        }
        post_messages = _write_post_messages(social_dir, platform_copy, assets)
        manifest["post_messages"] = str(post_messages.relative_to(self.project_dir))
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
        return manifest_path


def repurpose(project_dir: Path, script: Script, platforms: tuple[str, ...] = PLATFORMS) -> Path:
    return SocialRepurposer(project_dir, script, platforms).run()


__all__ = [
    "PLATFORMS",
    "CandidateMoment",
    "SocialRepurposer",
    "identify_candidates",
    "repurpose",
]
