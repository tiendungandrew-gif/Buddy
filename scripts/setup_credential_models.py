"""Explicit network-enabled setup. Run using the isolated OCR Python, without any personal input."""

import os
import sys
from pathlib import Path

os.environ["PADDLE_PDX_CACHE_HOME"] = str(Path(sys.prefix) / "models")
os.environ.pop("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", None)

from paddleocr import PaddleOCR  # noqa: E402

PaddleOCR(lang="vi", ocr_version="PP-OCRv3", device="cpu", cpu_threads=2,
          use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False)
print("CPU models installed. Runtime uses local model directories only.")
