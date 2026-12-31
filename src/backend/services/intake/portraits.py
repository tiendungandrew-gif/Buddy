"""Validate and normalize employee portraits from uploads or CV attachments."""

import io
import zipfile

from PIL import Image, ImageOps, UnidentifiedImageError

from backend.exceptions import InvalidInputError
from backend.services.shared.pdfium import PDFIUM_LOCK

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 12_000_000


def normalize(data: bytes) -> bytes:
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise InvalidInputError("Ảnh thẻ phải nhỏ hơn 5 MB")
    try:
        with Image.open(io.BytesIO(data)) as original:
            if original.format not in {"JPEG", "PNG"} or original.width * original.height > MAX_PIXELS:
                raise ValueError
            image = ImageOps.exif_transpose(original).convert("RGB")
            if image.width < 200 or image.height < 200:
                raise ValueError
            image.thumbnail((1200, 1200))
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=85)
            return output.getvalue()
    except (OSError, ValueError, UnidentifiedImageError) as exc:
        raise InvalidInputError("Ảnh thẻ cần là JPG/PNG hợp lệ, tối thiểu 200 × 200 px") from exc


def _face_portrait(image: Image.Image) -> bytes | None:
    """Accept exactly one frontal face; never use a whole scanned page as an avatar."""
    import cv2
    import numpy as np

    image = ImageOps.exif_transpose(image).convert("RGB")
    if image.width * image.height > MAX_PIXELS:
        return None
    image.thumbnail((2200, 2200))
    gray = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2GRAY)
    detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    faces = detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=7, minSize=(45, 45))
    if len(faces) > 1:
        raise ValueError("Ambiguous CV: multiple faces")
    if len(faces) == 0:
        return None
    x, y, width, height = (int(value) for value in faces[0])
    # Include hair and shoulders, with a 3:4 portrait frame around the detected face.
    crop_width = width * 2
    crop_height = max(height * 3, crop_width * 4 // 3)
    left = max(0, x + width // 2 - crop_width // 2)
    top = max(0, y - height // 2)
    right = min(image.width, left + crop_width)
    bottom = min(image.height, top + crop_height)
    portrait = image.crop((left, top, right, bottom))
    if min(portrait.size) < 100:
        return None
    if min(portrait.size) < 200:
        portrait = portrait.resize((portrait.width * 2, portrait.height * 2), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    portrait.save(output, format="JPEG", quality=90)
    return normalize(output.getvalue())


def _extract(filename: str, data: bytes) -> bytes | None:
    import hashlib

    portraits: dict[str, bytes] = {}

    def collect(image: Image.Image) -> None:
        portrait = _face_portrait(image)
        if portrait:
            portraits[hashlib.sha256(portrait).hexdigest()] = portrait

    if filename.lower().endswith(".docx"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in archive.infolist():
                if (info.filename.startswith("word/media/")
                        and info.filename.lower().endswith((".jpg", ".jpeg", ".png"))
                        and info.file_size <= MAX_UPLOAD_BYTES):
                    with Image.open(io.BytesIO(archive.read(info))) as image:
                        collect(image)
    elif filename.lower().endswith(".pdf"):
        import pypdfium2 as pdfium

        with PDFIUM_LOCK, pdfium.PdfDocument(data) as document:  # pdfium không an toàn đa luồng
            if len(document) > 10:
                return None
            for index in range(len(document)):
                page = document[index]
                try:
                    width, height = page.get_size()
                    scale = min(3, (MAX_PIXELS / max(1, width * height)) ** 0.5)
                    bitmap = page.render(scale=scale)
                    try:
                        collect(bitmap.to_pil())
                    finally:
                        bitmap.close()
                finally:
                    page.close()
    else:
        with Image.open(io.BytesIO(data)) as image:
            frames = getattr(image, "n_frames", 1)
            if frames > 10:
                return None
            for index in range(frames):
                image.seek(index)
                collect(image)
    return next(iter(portraits.values())) if len(portraits) == 1 else None


def from_cv(filename: str, data: bytes) -> bytes | None:
    """Extract a face locally in a bounded subprocess, including scanned CVs."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[3])
    try:
        result = subprocess.run(
            [sys.executable, "-m", "backend.services.intake.portraits", filename],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=45, check=True, env=environment,
        )
        return normalize(result.stdout) if result.stdout else None
    except (OSError, ValueError, subprocess.SubprocessError, InvalidInputError):
        return None


if __name__ == "__main__":
    import sys

    try:
        photo = _extract(sys.argv[1], sys.stdin.buffer.read())
        if photo:
            sys.stdout.buffer.write(photo)
    except Exception:
        # Untrusted files leave the existing manual photo task available.
        sys.exit(1)
