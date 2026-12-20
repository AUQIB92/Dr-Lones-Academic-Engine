"""Lesson delivery by email.

The pipeline finishes a lesson by writing ``out/final.mp4`` plus a small
publishing packet (captions, thumbnail, ``upload.md``).  Everything before
this module is local and free; this is the one stage that leaves the
machine, so it is deliberately isolated:

* the provider is a single HTTP call behind :func:`send_message`, with
  Resend as the reference implementation and SMTP as a dependency-free
  fallback;
* a lesson video is far larger than most mail APIs accept, so the master is
  re-encoded to a size target (:func:`compress_for_email`) before it is
  attached -- and the re-encode is what actually decides delivery success,
  so it happens first and the attachment size is asserted, never assumed;
* nothing here raises into a caller that is mid-build.  A failed send
  returns a :class:`MailResult` with ``ok=False``; the lesson stays on disk
  and can be re-sent with ``prompt2render mail <slug>``.

Configuration is environment-only (see ``.env``)::

    P2R_MAIL_PROVIDER=resend          # resend | smtp
    P2R_MAIL_API_KEY=re_...
    P2R_MAIL_FROM=Prompt2Render <onboarding@resend.dev>
    P2R_MAIL_TO=you@example.com
    P2R_MAIL_ATTACH_MB=23             # attachment ceiling for the video

SMTP fallback uses ``P2R_SMTP_HOST``, ``P2R_SMTP_PORT``, ``P2R_SMTP_USER``,
``P2R_SMTP_PASS`` and the same FROM/TO keys.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import cfg

#: Resend accepts a 40 MB message, but Gmail rejects anything over 25 MB --
#: and that ceiling counts base64 encoding, which inflates the raw MP4 by
#: a third.  So the number that actually matters is raw bytes x 4/3 < 25 MB,
#: i.e. ~18 MB, and the default targets 16 MB to leave room for the
#: captions, thumbnail and upload packet attached beside the video.
DEFAULT_ATTACH_MB = 16.0

#: Video bitrate floor.  A safety rail against a nonsense budget, not a
#: quality promise: a 9-minute lesson in a 16 MB budget comes out near
#: 180 kbps whatever this says, and a floor that actually binds would make
#: the ceiling unreachable -- which is exactly what happened when this was
#: 180 and three retries all produced the same oversized file.
#:
#: It is honoured whenever the budget can afford it.  On a long lecture it
#: cannot: 100 kbps of picture plus 64 kbps of audio over 23 minutes is 28 MB
#: whatever the ceiling says, so the three retries produced the same oversized
#: file all over again -- measured, 23.2 MB against a 16 MB limit.  Refusing to
#: deliver is worse than a softer preview, so below this the rail yields to the
#: budget and the picture takes whatever is left.
MIN_VIDEO_KBPS = 100

#: The rate below which an email preview stops carrying code panels at all, so
#: spending even less is pointless: the encode genuinely cannot fit.
PREVIEW_VIDEO_FLOOR_KBPS = 45

#: Speech is mono narration, so its rate is a judgement call rather than a
#: quality trade-off.  A tight budget (a long lecture) drops it to 40 kbps --
#: still clear for speech -- and hands the difference to the picture.
TIGHT_AUDIO_KBPS = 40
TIGHT_BUDGET_KBPS = 130.0

#: Resend sits behind Cloudflare, which answers a request from a bare
#: python-urllib user agent with ``error code: 1010`` before it ever reaches
#: the API -- an error that reads like an auth problem and is not one.
USER_AGENT = "Prompt2Render/1.0 (+https://arwaalabs.com; lesson delivery)"


@dataclass
class MailResult:
    ok: bool
    provider: str = ""
    detail: str = ""
    message_id: str = ""
    attachments: list[tuple[str, int]] = field(default_factory=list)
    skipped: bool = False

    def __bool__(self) -> bool:  # pragma: no cover - convenience only
        return self.ok


# ---------------------------------------------------------------------------
# configuration
# ---------------------------------------------------------------------------


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def mail_to() -> str:
    return _env("P2R_MAIL_TO")


def mail_from() -> str:
    return _env("P2R_MAIL_FROM")


def mail_provider() -> str:
    return (_env("P2R_MAIL_PROVIDER", "resend") or "resend").lower()


def attach_limit_bytes() -> int:
    raw = _env("P2R_MAIL_ATTACH_MB")
    try:
        mb = float(raw) if raw else DEFAULT_ATTACH_MB
    except ValueError:
        mb = DEFAULT_ATTACH_MB
    return int(mb * 1024 * 1024)


def configured() -> bool:
    provider = mail_provider()
    if provider == "smtp":
        return bool(_env("P2R_SMTP_HOST")) and bool(mail_to())
    return bool(_env("P2R_MAIL_API_KEY")) and bool(mail_to())


# ---------------------------------------------------------------------------
# ffprobe / ffmpeg
# ---------------------------------------------------------------------------


def _ffprobe_duration(path: Path) -> float:
    exe = shutil.which("ffprobe") or "ffprobe"
    out = subprocess.run(
        [exe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True)
    try:
        return float((out.stdout or "").strip().splitlines()[0])
    except (ValueError, IndexError):
        return 0.0


def _has_audio(path: Path) -> bool:
    exe = shutil.which("ffprobe") or "ffprobe"
    out = subprocess.run(
        [exe, "-v", "error", "-select_streams", "a",
         "-show_entries", "stream=index", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True)
    return bool((out.stdout or "").strip())


def delivery_gate(project_dir: Path) -> tuple[bool, str]:
    """Refuse to send a master that is not the whole programme.

    A harness run can end with a scene dropped -- an unrecoverable finding
    whose repair budget ran out -- and the resulting ``final.mp4`` is a
    perfectly valid file that is simply *missing several minutes*.  Nothing
    downstream would notice: ffprobe reports a duration, the size is
    plausible, and the lesson would be emailed and watched before anyone
    realised.  The narration's own length is the ground truth here, because it
    is fixed before any picture is rendered.

    Tolerance is 2% or 6 s, whichever is larger: the encoder matches pictures
    to narration and a section can legitimately land a second or two short.
    """

    project_dir = Path(project_dir)
    final = project_dir / "out" / "final.mp4"
    actual = _ffprobe_duration(final)
    if actual <= 0:
        return False, "final.mp4 has no readable duration"
    if not _has_audio(final):
        return False, "final.mp4 has no audio stream"

    expected = 0.0
    audio_map = project_dir / "build" / "audio_map.json"
    try:
        data = json.loads(audio_map.read_text(encoding="utf-8"))
        expected = max(
            (float(o.get("start", 0.0)) + float(o.get("dur", 0.0))
             for o in (data.get("sections") or {}).values()),
            default=0.0)
    except Exception:
        expected = 0.0

    if expected > 0:
        gap = actual - expected
        tolerance = max(6.0, expected * 0.02)
        if abs(gap) > tolerance:
            return False, (
                f"final is {actual:.1f}s but the narration runs {expected:.1f}s "
                f"(gap {gap:+.1f}s) -- a section is missing or truncated")
    return True, ""


def _preview_rates(total_kbps: float, audio_kbps: int) -> tuple[int, int]:
    """Split a per-second byte budget into ``(video_kbps, audio_kbps)``.

    Kept pure and separate from the encode so the arithmetic that decides
    whether a lecture *can* be delivered is testable without running ffmpeg.

    ``MIN_VIDEO_KBPS`` is honoured whenever the budget can afford it, which is
    every normal-length lesson.  A long lecture cannot afford it: the rail
    would push the output past the ceiling, three retries would produce the
    same oversized file, and the lesson would never be sent.  So the rail
    yields -- the audio drops to ``TIGHT_AUDIO_KBPS`` first, then the picture
    takes whatever is left, down to ``PREVIEW_VIDEO_FLOOR_KBPS``.  A lecture
    long enough that even that floor overshoots still fails, which is correct:
    no preview at that rate would be usable.
    """

    if total_kbps < TIGHT_BUDGET_KBPS:
        audio_kbps = min(audio_kbps, TIGHT_AUDIO_KBPS)
    affordable = total_kbps - audio_kbps
    if affordable >= MIN_VIDEO_KBPS:
        return int(affordable), audio_kbps
    return int(max(PREVIEW_VIDEO_FLOOR_KBPS, affordable)), audio_kbps


def _encode_once(src: Path, dst: Path, *, budget_bytes: int, audio_kbps: int) -> None:
    """One two-pass encode of ``src`` aimed at ``budget_bytes``."""

    duration = _ffprobe_duration(src)
    if duration <= 0:
        raise RuntimeError(f"cannot probe duration of {src}")

    total_kbps = (budget_bytes * 8.0 / duration) / 1000.0
    video_kbps, audio_kbps = _preview_rates(total_kbps, audio_kbps)

    # A 9 min lesson into a 16 MB budget is ~250 kbps, which 1080p cannot
    # carry legibly -- scale down until the pixel rate is plausible.
    if video_kbps < 300:
        scale = "854:480"
    elif video_kbps < 550:
        scale = "1280:720"
    elif video_kbps < 900:
        scale = "1600:900"
    else:
        scale = "1920:1080"

    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        passlog = str(Path(tmp) / "p2r")
        common = [
            ffmpeg, "-y", "-v", "error", "-i", str(src),
            "-c:v", "libx264", "-preset", "slow", "-tune", "animation",
            "-profile:v", "high", "-level", "4.1",
            "-b:v", f"{video_kbps}k", "-maxrate", f"{int(video_kbps * 1.6)}k",
            "-bufsize", f"{int(video_kbps * 4)}k",
            "-vf", f"scale={scale}:flags=lanczos",
            "-pix_fmt", "yuv420p", "-passlogfile", passlog,
        ]
        # -pass 1 must discard audio and write to a null muxer.
        null = "NUL" if os.name == "nt" else "/dev/null"
        subprocess.run(common + ["-pass", "1", "-an", "-f", "mp4", null],
                       check=True, capture_output=True, text=True)
        subprocess.run(
            common + [
                "-pass", "2", "-c:a", "aac", "-ac", "1",
                "-b:a", f"{audio_kbps}k",
                "-movflags", "+faststart", str(dst),
            ],
            check=True, capture_output=True, text=True)


def compress_for_email(
    src: Path,
    dst: Path,
    *,
    max_bytes: int | None = None,
    audio_kbps: int = 64,
) -> Path:
    """Re-encode ``src`` so it fits ``max_bytes``, written to ``dst``.

    Two-pass rather than CRF: the deliverable is a hard size ceiling set by
    a mail provider, and CRF cannot be reasoned about against a ceiling --
    pass one measures the actual complexity and pass two spends exactly the
    budget.  Two settings are not defaults because the content is not
    general video: Manim output is flat fills and hard edges, so
    ``-tune animation`` buys a lot of legibility per bit, and narration is
    mono speech, so 64 kbps mono audio costs nothing anybody hears while
    handing ~30 kbps back to the picture.

    A two-pass target is an average, not a promise -- measured output came
    back 2% over on a 9-minute lesson, because VBV spikes and container
    overhead are not in the arithmetic.  So the first attempt aims at 92% of
    the ceiling and a miss is re-encoded tighter rather than reported as a
    failure: the only outcome that matters is a file the provider accepts.
    """

    src = Path(src)
    dst = Path(dst)
    limit = max_bytes or attach_limit_bytes()

    attempt_budget = int(limit * 0.92)
    for attempt in range(3):
        _encode_once(src, dst, budget_bytes=attempt_budget, audio_kbps=audio_kbps)
        if dst.exists() and dst.stat().st_size > 0 and dst.stat().st_size <= limit:
            return dst
        attempt_budget = int(attempt_budget * 0.85)

    size = dst.stat().st_size if dst.exists() else 0
    raise RuntimeError(
        f"compress could not fit {src.name} into {limit / (1024 * 1024):.1f} MB "
        f"(best {size / (1024 * 1024):.1f} MB)")


# ---------------------------------------------------------------------------
# sending
# ---------------------------------------------------------------------------


def _post_json(url: str, payload: dict, headers: dict) -> tuple[int, str]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", USER_AGENT)
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:  # network-level; report, never raise
        return 0, f"{type(exc).__name__}: {exc}"


def _send_resend(subject, html, text, attachments) -> MailResult:
    """POST /emails with base64 attachments.

    Resend's API takes a JSON body -- ``attachments: [{filename, content}]``
    with ``content`` base64 -- not multipart.  Getting that wrong is not a
    loud failure: a multipart body is answered by the edge with a plain
    Cloudflare ``error code: 1010`` that says nothing about the field being
    wrong, so this stays JSON and asserts on the decoded size instead.
    """

    api_key = _env("P2R_MAIL_API_KEY")
    sender = mail_from() or "Prompt2Render <onboarding@resend.dev>"
    payload: dict = {
        "from": sender,
        "to": [mail_to()],
        "subject": subject,
        "html": html,
        "text": text,
    }
    encoded: list[dict] = []
    for path in attachments:
        path = Path(path)
        encoded.append({
            "filename": path.name,
            "content": base64.b64encode(path.read_bytes()).decode("ascii"),
        })
    if encoded:
        payload["attachments"] = encoded

    status, raw = _post_json(
        "https://api.resend.com/emails", payload,
        {"Authorization": f"Bearer {api_key}"})
    ok = 200 <= status < 300
    message_id = ""
    if ok:
        try:
            message_id = json.loads(raw).get("id", "")
        except Exception:
            message_id = ""
    return MailResult(ok, "resend", raw[:500], message_id)


def _send_smtp(subject, html, text, attachments) -> MailResult:
    import smtplib
    from email.message import EmailMessage

    host = _env("P2R_SMTP_HOST")
    port = int(_env("P2R_SMTP_PORT", "587") or 587)
    user = _env("P2R_SMTP_USER")
    password = _env("P2R_SMTP_PASS")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = mail_from() or user
    msg["To"] = mail_to()
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    for path in attachments:
        path = Path(path)
        ctype, _ = mimetypes.guess_type(path.name)
        maintype, subtype = (ctype or "application/octet-stream").split("/", 1)
        msg.add_attachment(path.read_bytes(), maintype=maintype,
                           subtype=subtype, filename=path.name)
    try:
        with smtplib.SMTP(host, port, timeout=180) as smtp:
            smtp.ehlo()
            if port != 25:
                smtp.starttls()
                smtp.ehlo()
            if user:
                smtp.login(user, password)
            smtp.send_message(msg)
    except Exception as exc:
        return MailResult(False, "smtp", f"{type(exc).__name__}: {exc}")
    return MailResult(True, "smtp", "accepted")


def send_message(subject, html, text, attachments=()) -> MailResult:
    """Send one message; never raises for a delivery problem."""

    if not configured():
        return MailResult(False, mail_provider(),
                          "mail not configured (P2R_MAIL_API_KEY/P2R_MAIL_TO)")
    for path in attachments:
        if not Path(path).exists():
            return MailResult(False, mail_provider(), f"missing attachment: {path}")
    if mail_provider() == "smtp":
        return _send_smtp(subject, html, text, attachments)
    return _send_resend(subject, html, text, attachments)


# ---------------------------------------------------------------------------
# lesson-level delivery
# ---------------------------------------------------------------------------


def _human_mb(n: int) -> str:
    return f"{n / (1024 * 1024):.1f} MB"


def _duration_str(seconds: float) -> str:
    seconds = int(round(seconds))
    return f"{seconds // 60}m {seconds % 60:02d}s"


def lesson_paths(project_dir: Path) -> dict:
    d = Path(project_dir)
    return {
        "final": d / "out" / "final.mp4",
        "captions": d / "out" / "captions.srt",
        "thumb": d / "out" / "thumb_source.png",
        "qa_contact": d / "out" / "qa_contact.png",
        "upload_md": d / "out" / "upload.md",
        "qc": d / "out" / "qc.json",
        "report": d / "out" / "self_correction_report.json",
    }


def _email_body(title: str, slug: str, project_dir: Path, video: Path,
                duration: float, compressed: bool, extra: dict) -> tuple[str, str]:
    master = project_dir / "out" / "final.mp4"
    rows = [
        f"<b>{title}</b>",
        f"<p>Lesson: <code>{slug}</code><br>"
        f"Duration: {_duration_str(duration)}<br>"
        f"Attached: {video.name} ({_human_mb(video.stat().st_size)})"
        + (" &mdash; re-encoded to fit the mail size limit" if compressed else "")
        + f"</p>",
    ]
    checked = []
    if extra.get("qc_summary"):
        checked.append(extra["qc_summary"])
    if extra.get("sections"):
        checked.append(f"{extra['sections']} sections rendered")
    if checked:
        rows.append("<p>" + "<br>".join(checked) + "</p>")
    rows.append(
        "<p>Full-quality master on disk:<br>"
        f"<code>{master}</code></p>")
    rows.append(
        "<p>Captions: not included in the video or the attachments "
        "(you supply your own). The generated SRT stays on disk at "
        f"<code>{project_dir / 'out' / 'captions.srt'}</code>.</p>")
    rows.append("<p>Still rendering the next lesson &mdash; this mailbox gets one "
                "message per finished video.</p>")
    html = "\n".join(rows)
    text = re.sub(r"<[^>]+>", "", html).replace("&mdash;", "-")
    return html, text


def notify_lesson(
    project_dir: Path,
    slug: str,
    *,
    title: str = "",
    to: str | None = None,
    attach_video: bool = True,
    extra: dict | None = None,
    tag: str | None = None,
) -> MailResult:
    """Compress and email a finished lesson.  Returns a result, never raises.

    ``tag`` is the bracketed course prefix on the subject line.  It defaults to
    ``P2R_MAIL_TAG`` and then to ``"JKSSB"`` so the existing course's subjects
    are byte-identical, while a second course's queue can label its own mail
    without every lesson arriving under another course's name.
    """

    project_dir = Path(project_dir)
    title = title or slug
    extra = dict(extra or {})
    if to:
        os.environ["P2R_MAIL_TO"] = to

    paths = lesson_paths(project_dir)
    if not paths["final"].exists() or paths["final"].stat().st_size < 2048:
        return MailResult(False, "", f"no finished video at {paths['final']}")

    whole, why = delivery_gate(project_dir)
    if not whole:
        return MailResult(False, "", f"not sending a broken master: {why}")

    # The caption policy belongs to the finish stage, but a master built
    # before the policy changed -- or by a long-running process that imported
    # finish.py earlier -- still carries a track the producer has said they do
    # not want.  Delivery is the last moment the file is still ours, so the
    # invariant is enforced here as well; it is a stream copy, seconds, not a
    # re-encode.  Failures are ignored on purpose: a caption that could not be
    # stripped must not stop the lesson from being delivered.
    try:
        from . import finish as _finish
        if not _finish.mux_captions_enabled():
            if _finish.strip_captions(paths["final"]):
                _finish.cfg.say(
                    f"captions: stripped the subtitle track from "
                    f"{paths['final'].name}")
    except Exception:
        pass

    limit = attach_limit_bytes()
    attachments: list[Path] = []
    compressed = False
    video = paths["final"]
    if paths["final"].stat().st_size > limit:
        video = project_dir / "out" / "final_email.mp4"
        # A re-send (bounced, corrected subject, second recipient) must not
        # pay for a multi-minute two-pass encode again.  The cached copy is
        # only trusted while it is newer than the master it was made from.
        reuse = (video.exists()
                 and video.stat().st_mtime >= paths["final"].stat().st_mtime
                 and 0 < video.stat().st_size <= limit)
        if not reuse:
            try:
                compress_for_email(paths["final"], video, max_bytes=limit)
                compressed = True
            except Exception as exc:
                return MailResult(False, mail_provider(),
                                  f"compress failed: {type(exc).__name__}: {exc}")
        if video.stat().st_size > limit:
            return MailResult(
                False, mail_provider(),
                f"compressed video still {_human_mb(video.stat().st_size)} "
                f"> limit {_human_mb(limit)}")
    attachments.append(video)
    if attach_video is False:
        attachments = []
    # captions.srt is deliberately NOT attached: the producer supplies their
    # own short captions, so the only thing a second, differently-timed set
    # would do is invite the wrong one being used.  The file still exists at
    # out/captions.srt for anyone who wants it.
    #
    # The contact sheet IS attached: eight frames, one per section, so the
    # lesson can be checked at a glance -- a verifier score cannot say which
    # minute needs looking at, and a broken recap diagram is obvious here.
    for key in ("thumb", "qa_contact", "upload_md"):
        if paths[key].exists():
            attachments.append(paths[key])

    duration = _ffprobe_duration(paths["final"])
    html, text = _email_body(title, slug, project_dir, video, duration, compressed, extra)
    subject = (f"[{tag or _env('P2R_MAIL_TAG') or 'JKSSB'}] {title} — "
               f"lesson ready ({_duration_str(duration)})")
    result = send_message(subject, html, text, attachments)
    result.attachments = [(p.name, p.stat().st_size) for p in attachments]
    return result
