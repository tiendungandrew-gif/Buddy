"""Offline PDF/DOCX/image reader. stdin bytes -> stdout JSON; no model or network calls.

Native words and grid tables retain spatial order. OCR uses Tesseract's automatic
page segmentation, including its block/paragraph/line order, rather than sorting
all words top-to-bottom (which interleaves two-column CVs).
"""

import contextlib
import csv
import io
import json
import math
import shutil
import statistics
import subprocess
import sys
import tempfile
import zipfile
from collections import OrderedDict
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageOps, ImageStat

MIN_CHARS = 50
MAX_XML_BYTES = 20 * 1024 * 1024
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DEFAULTS = {
    "ocr": True,
    "max_pages": 10,
    "max_pixels": 16_000_000,
    "page_timeout": 30,
    "language": "vie+eng",
    "min_confidence": 70,
}


class CvReadError(Exception):
    pass


def usable(text, minimum=MIN_CHARS):
    meaningful = sum(c.isalnum() for c in text)
    bad = sum(c == "\ufffd" or (ord(c) < 32 and c not in "\n\t\r") for c in text)
    bad += sum(text.count(marker) for marker in ("Ã", "Â", "á»", "áº"))
    return len(text.strip()) >= minimum and meaningful >= minimum * 0.5 and bad / max(1, len(text)) < 0.02


def ordered_blocks(blocks, width):
    """Read columns in bands separated by spanning headings/tables.

    Only split when both sides contain several lines and a real gutter. This
    avoids treating a date next to a sentence as an independent text column.
    """
    if len(blocks) < 6:
        return sorted(blocks, key=lambda b: (b[1], b[0]))
    candidates = []
    for cut in sorted({b[0] for b in blocks} | {b[2] for b in blocks}):
        if not width * 0.18 < cut < width * 0.82:
            continue
        left = [b for b in blocks if b[2] <= cut]
        right = [b for b in blocks if b[0] >= cut]
        spanning = [b for b in blocks if b[0] < cut < b[2]]
        if len(left) < 3 or len(right) < 3 or len(spanning) > max(3, len(blocks) * 0.2):
            continue
        gutter = min(b[0] for b in right) - max(b[2] for b in left)
        if gutter >= width * 0.035:
            candidates.append((gutter, cut, spanning))
    if not candidates:
        return sorted(blocks, key=lambda b: (b[1], b[0]))
    # Prefer cuts crossing fewer lines before widening the gutter; otherwise a
    # slightly longer sentence in the sidebar can be mistaken for a heading.
    _, cut, spanning = max(candidates, key=lambda item: (-len(item[2]), item[0]))
    result, pending = [], list(blocks)
    for header in sorted(spanning, key=lambda b: (b[1], b[0])):
        before = [b for b in pending if b is not header and b[3] <= header[1] + 2]
        result.extend(sorted([b for b in before if b[2] <= cut], key=lambda b: (b[1], b[0])))
        result.extend(sorted([b for b in before if b[2] > cut], key=lambda b: (b[1], b[0])))
        result.append(header)
        pending = [b for b in pending if b not in before and b is not header]
    result.extend(sorted([b for b in pending if b[2] <= cut], key=lambda b: (b[1], b[0])))
    result.extend(sorted([b for b in pending if b[2] > cut], key=lambda b: (b[1], b[0])))
    return result


def native_page(page):
    tables = page.find_tables()
    boxes = [table.bbox for table in tables]
    words = [
        word
        for word in page.extract_words()
        if not any(
            x0 <= (word["x0"] + word["x1"]) / 2 <= x1 and top <= (word["top"] + word["bottom"]) / 2 <= bottom
            for x0, top, x1, bottom in boxes
        )
    ]
    rows = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if not rows or abs(rows[-1][0]["top"] - word["top"]) > 3:
            rows.append([])
        rows[-1].append(word)
    blocks = []
    for row in rows:
        pieces = [[]]
        for word in sorted(row, key=lambda w: w["x0"]):
            if pieces[-1] and word["x0"] - pieces[-1][-1]["x1"] > max(18, page.width * 0.04):
                pieces.append([])
            pieces[-1].append(word)
        for piece in pieces:
            blocks.append(
                (
                    piece[0]["x0"],
                    min(w["top"] for w in piece),
                    piece[-1]["x1"],
                    max(w["bottom"] for w in piece),
                    " ".join(w["text"] for w in piece),
                )
            )
    for table in tables:
        text = "\n".join(" | ".join((cell or "").replace("\n", " ") for cell in row) for row in table.extract())
        blocks.append((*table.bbox, text))
    return "\n".join(b[4] for b in ordered_blocks(blocks, page.width))


def ocr_page(image, options):
    if not options["ocr"]:
        raise CvReadError("cv_ocr_disabled")
    binary = shutil.which("tesseract")
    if not binary:
        raise CvReadError("cv_ocr_unavailable")
    image = ImageOps.exif_transpose(image).convert("RGB")
    if image.width * image.height > options["max_pixels"]:
        image.thumbnail((int(math.sqrt(options["max_pixels"])),) * 2)
    # Blank pages are harmless; a portrait alone is not counted as useful CV text.
    gray = image.convert("L")
    if ImageStat.Stat(gray).mean[0] > 253 and ImageStat.Stat(gray).stddev[0] < 5:
        return "", ["cv_blank_page"]
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    try:
        process = subprocess.run(
            [binary, "stdin", "stdout", "-l", options["language"], "--psm", "3", "tsv"],
            input=buffer.getvalue(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=options["page_timeout"],
        )
    except subprocess.TimeoutExpired as error:
        raise CvReadError("cv_read_timeout") from error
    except (OSError, subprocess.CalledProcessError) as error:
        raise CvReadError("cv_ocr_failed") from error
    lines, confidence = OrderedDict(), []
    for row in csv.DictReader(io.StringIO(process.stdout.decode("utf-8")), delimiter="\t"):
        if row["level"] != "5" or not row["text"].strip():
            continue
        key = (row["block_num"], row["par_num"], row["line_num"])
        lines.setdefault(key, []).append(row)
        confidence.extend([float(row["conf"])] * len(row["text"]))
    text_lines = []
    for words in lines.values():
        char_width = statistics.median(int(w["width"]) / max(1, len(w["text"])) for w in words)
        parts, previous = [], None
        for word in words:
            gap = int(word["left"]) - (int(previous["left"]) + int(previous["width"])) if previous else 0
            parts.append((" | " if gap > char_width * 4 else " ") + word["text"])
            previous = word
        text_lines.append("".join(parts).strip())
    text = "\n".join(text_lines)
    flags = ["cv_ocr_used"]
    if not confidence or statistics.mean(confidence) < options["min_confidence"]:
        flags.append("cv_ocr_low_confidence")
    if not usable(text, minimum=20):
        raise CvReadError("cv_ocr_unreadable")
    return text, flags


def read_pdf(data, options):
    import pdfplumber
    import pypdfium2 as pdfium

    texts, flags = [], set()
    with contextlib.ExitStack() as stack:
        renderer = stack.enter_context(pdfium.PdfDocument(data))
        try:
            document = stack.enter_context(pdfplumber.open(io.BytesIO(data)))
        except Exception:
            document = None
        if len(renderer) > options["max_pages"]:
            raise CvReadError("cv_page_limit")
        for index in range(len(renderer)):
            text, large_image = "", False
            try:
                page = document.pages[index] if document is not None else None
                if page is not None:
                    text = native_page(page)
                    large_image = any(
                        (img["x1"] - img["x0"]) * (img["bottom"] - img["top"]) > page.width * page.height * 0.45
                        for img in page.images
                    )
            except Exception:
                text = ""  # Broken font/text layer: try rendering the page instead.
            if not usable(text) or large_image:
                rendered_page = renderer[index]
                try:
                    width, height = rendered_page.get_size()
                    scale = min(300 / 72, math.sqrt(options["max_pixels"] / (width * height)))
                    bitmap = rendered_page.render(scale=scale)
                    try:
                        image = bitmap.to_pil().copy()
                    finally:
                        bitmap.close()
                finally:
                    rendered_page.close()
                text, more = ocr_page(image, options)
                flags.update(more)
            if text:
                texts.append(f"[Trang {index + 1}]\n{text}")
    return "\n\n".join(texts), flags


def read_docx(data, options):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.getinfo("word/document.xml").file_size > MAX_XML_BYTES:
            raise CvReadError("cv_read_failed")
        root = ET.fromstring(archive.read("word/document.xml"))
    body = root.find(f"{W}body")
    if body is None:
        raise CvReadError("cv_read_failed")
    parts = []
    for node in body:
        if node.tag == f"{W}tbl":
            for row in node.findall(f"{W}tr"):
                parts.append(
                    " | ".join(" ".join(t.text or "" for t in cell.iter(f"{W}t")) for cell in row.findall(f"{W}tc"))
                )
        else:
            parts.extend(
                "".join(t.text or "" for t in paragraph.iter(f"{W}t"))
                for paragraph in ([node] if node.tag == f"{W}p" else node.iter(f"{W}p"))
            )
    text = "\n".join(part for part in parts if part.strip())
    # Large embedded images may hold a scanned page; portrait-sized images do not.
    large_image = any(
        int(node.get("cx", 0)) > 3 * 914400 and int(node.get("cy", 0)) > 3 * 914400
        for node in root.iter("{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent")
    )
    if usable(text) and not large_image:
        return text, set()
    binary = shutil.which("libreoffice") or shutil.which("soffice")
    if not binary:
        raise CvReadError("cv_docx_converter_unavailable")
    with tempfile.TemporaryDirectory(prefix="cv-read-") as folder:
        directory = Path(folder)
        source = directory / "cv.docx"
        source.write_bytes(data)
        try:
            subprocess.run(
                [
                    binary,
                    "-env:UserInstallation=" + (directory / "profile").as_uri(),
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    folder,
                    str(source),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=options["page_timeout"],
            )
            return read_pdf((directory / "cv.pdf").read_bytes(), options)
        except subprocess.TimeoutExpired as error:
            raise CvReadError("cv_read_timeout") from error


def read_document(suffix, data, options=None):
    options = DEFAULTS | (options or {})
    try:
        if suffix == "pdf":
            text, flags = read_pdf(data, options)
        elif suffix == "docx":
            text, flags = read_docx(data, options)
        else:
            with Image.open(io.BytesIO(data)) as image:
                if getattr(image, "n_frames", 1) > options["max_pages"]:
                    raise CvReadError("cv_page_limit")
                if image.width * image.height > options["max_pixels"]:
                    raise CvReadError("cv_image_limit")
                texts, flags = [], set()
                for index in range(getattr(image, "n_frames", 1)):
                    image.seek(index)
                    if image.width * image.height > options["max_pixels"]:
                        raise CvReadError("cv_image_limit")
                    text, more = ocr_page(image.copy(), options)
                    texts.append(text)
                    flags.update(more)
                text = "\n\n".join(texts)
        return {"text": text if usable(text) else None, "flags": sorted(flags)}
    except CvReadError as error:
        # Never silently personalise from a partially read document.
        return {"text": None, "flags": [str(error)]}
    except Exception:
        return {"text": None, "flags": ["cv_read_failed"]}


if __name__ == "__main__":
    result = read_document(sys.argv[1], sys.stdin.buffer.read(), json.loads(sys.argv[2]))
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=True).encode("utf-8"))
