"""Bounded image decoding and isolated CPU OCR; no document data sent to an LLM."""

import io
import json
import subprocess
import threading
import warnings
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from backend.exceptions import InvalidInputError

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 20_000_000
_ocr_slot = threading.BoundedSemaphore(1)


def inspect_image(data: bytes) -> dict:
    if not data or len(data) > MAX_BYTES:
        raise InvalidInputError("Ảnh phải từ 1 byte đến 5 MB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as source:
                if source.format not in ("PNG", "JPEG") or getattr(source, "n_frames", 1) != 1:
                    raise InvalidInputError("Chỉ nhận ảnh PNG/JPEG một khung hình")
                if source.width * source.height > MAX_PIXELS:
                    raise InvalidInputError("Ảnh vượt 20 triệu pixel")
                mime = Image.MIME[source.format]
                source.verify()
            with Image.open(io.BytesIO(data)) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise InvalidInputError("Ảnh hỏng hoặc không giải mã an toàn được") from exc
    if min(image.size) < 200:
        raise InvalidInputError("Ảnh quá nhỏ; cần chụp lại rõ toàn bộ giấy tờ")
    import cv2
    import numpy as np

    grayscale = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2GRAY)
    sharpness = float(cv2.Laplacian(grayscale, cv2.CV_64F).var())
    flags = ["CHECK_ALL_CORNERS_AND_PAGES"]
    if sharpness < 60:
        flags.append("POSSIBLY_BLURRY")
    if min(image.size) < 800:
        flags.append("LOW_RESOLUTION")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return {"mime": mime, "width": image.width, "height": image.height, "flags": flags,
            "sharpness": round(sharpness, 2), "normalized_png": buffer.getvalue()}


def recognize(pages: list[bytes], python_path: str | None, timeout: int = 60) -> dict:
    if not python_path:
        return {"technical_status": "FAILED", "error_code": "OCR_NOT_CONFIGURED", "lines": []}
    if not _ocr_slot.acquire(blocking=False):
        return {"technical_status": "FAILED", "error_code": "OCR_BUSY", "lines": []}
    try:
        lines = []
        runner = Path(__file__).with_name("ocr_runner.py")
        for page, data in enumerate(pages, 1):
            image = inspect_image(data)
            proc = subprocess.run([python_path, str(runner)], input=image["normalized_png"],
                                  capture_output=True, timeout=timeout, check=False)
            if proc.returncode:
                return {"technical_status": "FAILED", "error_code": "OCR_ENGINE_FAILED", "lines": []}
            output = json.loads(proc.stdout)
            variant_counts = {}
            for line_number, line in enumerate(output["lines"], 1):
                variant = line.pop("variant", "base")
                variant_counts[variant] = variant_counts.get(variant, 0) + 1
                line["page"] = page
                line["line_id"] = f"p{page}-{variant}-l{variant_counts[variant]}"
                line["provenance"] = ("FULL_PAGE_OCR" if variant == "base" else
                                      "TARGETED_LICENSE_RECOGNITION" if variant == "license-number-consensus" else
                                      "TARGETED_HEADER_OCR")
                lines.append(line)
        return {"technical_status": "SUCCEEDED", "error_code": None, "lines": lines,
                "engine": output["engine"], "model": "PP-OCRv3/vi/cpu", "preprocess_version": "exif-rgb-header-red-2"}
    except subprocess.TimeoutExpired:
        return {"technical_status": "FAILED", "error_code": "OCR_TIMEOUT", "lines": []}
    except (OSError, ValueError, KeyError):
        return {"technical_status": "FAILED", "error_code": "OCR_ENGINE_FAILED", "lines": []}
    finally:
        _ocr_slot.release()
