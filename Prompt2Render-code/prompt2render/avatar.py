"""Avatar photo onboarding: store + preflight the narrator portrait.

The lip-sync stage animates this exact photo, so a bad source (no face,
covered face, motion blur) must fail here with an actionable message --
never mid-render after minutes of GPU work.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from . import cfg

AVATAR_DIR = cfg.ROOT / "assets" / "avatar"
PHOTO_NAME = "photo.png"
MANIFEST_NAME = "manifest.json"

YUNET_MODEL = AVATAR_DIR / "yunet_2023mar.onnx"

MIN_FACE_PX = 128
MIN_FACE_SCORE = 0.5
MIN_LAPLACIAN_VAR = 60.0


def photo_path() -> Path:
    return AVATAR_DIR / PHOTO_NAME


def manifest_path() -> Path:
    return AVATAR_DIR / MANIFEST_NAME


def _detect_faces(img):
    """YuNet faces: rows of [x, y, w, h, 5 landmarks (x, y)*, score]."""
    import cv2

    if not YUNET_MODEL.exists():
        sys.exit(f"[prompt2render] face model missing: {YUNET_MODEL}")
    h, w = img.shape[:2]
    detector = cv2.FaceDetectorYN_create(str(YUNET_MODEL), "", (w, h),
                                         score_threshold=MIN_FACE_SCORE)
    _, faces = detector.detect(img)
    if faces is None:
        return []
    return [row for row in faces if float(row[-1]) >= MIN_FACE_SCORE]


def preflight_photo(path: Path | str) -> tuple[bool, list[str], dict]:
    """Check a portrait; (ok, findings, details with face box + scores)."""
    import cv2
    import numpy as np

    path = Path(path)
    if not path.exists() or not path.is_file():
        return False, [f"photo not found: {path}"], {}
    img = cv2.imread(str(path))
    if img is None:
        return False, [f"could not decode image: {path}"], {}
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    findings: list[str] = []
    details = {"width": w, "height": h,
               "laplacian_var": round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 1),
               "mean_brightness": round(float(np.mean(gray)), 1)}
    faces = _detect_faces(img)
    if len(faces) == 0:
        findings.append("no face detected -- use a front-facing portrait")
        return False, findings, details
    if len(faces) > 1:
        findings.append(f"{len(faces)} faces detected -- portrait must show one person")
        return False, findings, details
    row = faces[0]
    x, y, fw, fh = (int(v) for v in row[:4])
    details["face"] = {"x": x, "y": y, "w": fw, "h": fh,
                       "score": round(float(row[-1]), 3)}
    if fw < MIN_FACE_PX or fh < MIN_FACE_PX:
        findings.append(f"face is {fw}x{fh}px -- move closer (min {MIN_FACE_PX}px)")
    landmarks = [float(v) for v in row[4:14]]
    details["landmarks"] = [round(v, 1) for v in landmarks]
    if any(v < 0 for v in landmarks):
        findings.append("facial landmarks incomplete -- face must be fully visible, "
                        "eyes open and unobstructed")
    if details["laplacian_var"] < MIN_LAPLACIAN_VAR:
        findings.append(f"image looks blurred (sharpness {details['laplacian_var']} "
                        f"< {MIN_LAPLACIAN_VAR}) -- retake in good light")
    if details["mean_brightness"] < 40:
        findings.append("image is very dark -- retake with frontal lighting")
    elif details["mean_brightness"] > 215:
        findings.append("image is overexposed -- retake without harsh backlight")
    return (len(findings) == 0), findings, details


def store_photo(src: Path | str) -> Path:
    """Validate + install a portrait as the channel avatar photo."""
    src = Path(src)
    ok, findings, details = preflight_photo(src)
    if not ok:
        sys.exit("[prompt2render] avatar photo rejected:\n  - "
                 + "\n  - ".join(findings))
    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    import cv2
    img = cv2.imread(str(src))
    dst = photo_path()
    cv2.imwrite(str(dst), img)
    manifest = {
        "photo": PHOTO_NAME,
        "sha256": hashlib.sha256(dst.read_bytes()).hexdigest(),
        "width": details["width"],
        "height": details["height"],
        "face": details.get("face"),
        "scores": {k: v for k, v in details.items()
                   if k in ("laplacian_var", "mean_brightness", "eyes_found")},
    }
    manifest_path().write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    cfg.say(f"avatar photo installed: {dst} "
            f"(face {details.get('face')}, sharpness {details['laplacian_var']})")
    return dst


def load_manifest() -> dict | None:
    try:
        return json.loads(manifest_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
