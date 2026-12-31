"""Bounded CV reading. Raw files and OCR output stay local and are never logged."""

import json
import os
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

from backend.config import get_settings

_READERS = threading.BoundedSemaphore(2)


@dataclass
class CvReading:
    text: str | None = None
    flags: list[str] = field(default_factory=list)


def read_cv(suffix: str, data: bytes) -> CvReading:
    """Isolate parsers and OCR in a killable process; limit parallel CPU/memory use."""
    settings = get_settings()
    options = {
        "ocr": settings.cv_ocr_enabled,
        "max_pages": settings.cv_max_pages,
        "max_pixels": settings.cv_max_pixels,
        "page_timeout": settings.cv_ocr_page_timeout_seconds,
        "language": settings.cv_ocr_languages,
        "min_confidence": settings.cv_ocr_min_confidence,
    }
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[3])
    environment["OMP_THREAD_LIMIT"] = "2"
    with _READERS:
        try:
            process = subprocess.run(
                [sys.executable, "-m", "backend.services.intake.worker", suffix, json.dumps(options)],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=settings.cv_read_timeout_seconds,
                env=environment,
                check=True,
            )
            result = json.loads(process.stdout)
            return CvReading(text=result["text"], flags=result["flags"])
        except subprocess.TimeoutExpired:
            return CvReading(flags=["cv_read_timeout"])
        except (OSError, subprocess.CalledProcessError, ValueError, KeyError):
            return CvReading(flags=["cv_read_failed"])
