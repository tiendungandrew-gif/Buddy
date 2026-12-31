"""Layout, per-page fallback and failure isolation; no personal CV fixtures."""

import io
import subprocess
import zipfile

import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter

from backend.domain import IntakeFlag
from backend.services.intake import reader as cv_reader
from backend.services.intake import worker as reader

from .builders import docx, pdf

TEXT = "Experience: 5 years in nursing. Skills: patient care and emergency response. Systems: HIS and EMR."


def scan():
    image = Image.new("RGB", (600, 800), "white")
    ImageDraw.Draw(image).text((30, 40), TEXT, fill="black")
    buffer = io.BytesIO()
    image.save(buffer, "PDF")
    return buffer.getvalue()


def combine(*documents):
    writer = PdfWriter()
    for data in documents:
        writer.append(PdfReader(io.BytesIO(data)))
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_native_text_does_not_call_ocr(monkeypatch):
    def unexpected(*args):
        pytest.fail("native text should not need OCR")

    monkeypatch.setattr(reader, "ocr_page", unexpected)
    result = reader.read_document("pdf", pdf(TEXT))
    assert TEXT in result["text"]
    assert "cv_ocr_used" not in result["flags"]


def test_hybrid_two_pages_only_ocrs_the_scan(monkeypatch):
    calls = []

    def recognize(image, options):
        calls.append(image.size)
        return "Second page: " + TEXT, ["cv_ocr_used"]

    monkeypatch.setattr(reader, "ocr_page", recognize)
    result = reader.read_document("pdf", combine(pdf(TEXT), scan()))
    assert len(calls) == 1
    assert result["text"].index(TEXT) < result["text"].index("Second page")
    assert result["flags"] == ["cv_ocr_used"]


def test_failure_on_later_page_never_silently_uses_partial_cv(monkeypatch):
    def failure(*args):
        raise reader.CvReadError("cv_ocr_failed")

    monkeypatch.setattr(reader, "ocr_page", failure)
    assert reader.read_document("pdf", combine(pdf(TEXT), scan())) == {"text": None, "flags": ["cv_ocr_failed"]}


def test_page_limit_rejects_instead_of_truncating():
    assert reader.read_document("pdf", combine(pdf(TEXT), pdf(TEXT)), {"max_pages": 1}) == {
        "text": None,
        "flags": ["cv_page_limit"],
    }


def test_two_columns_follow_header_then_left_then_right():
    blocks = [(20, 10, 580, 30, "Header")]
    blocks += [(20, y, 220, y + 10, "Left " + str(y)) for y in (50, 70, 90)]
    blocks += [(330, y, 580, y + 10, "Right " + str(y)) for y in (50, 70, 90)]
    assert [b[4] for b in reader.ordered_blocks(blocks, 600)] == [
        "Header",
        "Left 50",
        "Left 70",
        "Left 90",
        "Right 50",
        "Right 70",
        "Right 90",
    ]


def test_spanning_table_separates_two_column_sections():
    blocks = [(10, y, 210, y + 8, "Left") for y in (10, 30, 80, 100)]
    blocks += [(330, y, 580, y + 8, "Right") for y in (10, 30, 80, 100)]
    blocks.append((10, 50, 580, 65, "Date | Role"))
    assert [b[4] for b in reader.ordered_blocks(blocks, 600)] == [
        "Left",
        "Left",
        "Right",
        "Right",
        "Date | Role",
        "Left",
        "Left",
        "Right",
        "Right",
    ]


def test_real_pdf_columns_and_grid_tables():
    from scripts.evaluate_cv_reader import native_pdf

    columns = reader.read_document("pdf", native_pdf(columns=True))["text"]
    assert columns.index("HIS and EMR") < columns.index("EXPERIENCE")
    table = reader.read_document("pdf", native_pdf(table=True))["text"]
    assert "2019-2024 | Nurse in Internal medicine" in table


def test_docx_table_preserves_cell_boundaries():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="' + reader.W[1:-1] + '"><w:body>'
            "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>2019-2024</w:t></w:r></w:p></w:tc>"
            "<w:tc><w:p><w:r><w:t>" + TEXT + "</w:t></w:r></w:p></w:tc>"
            "</w:tr></w:tbl></w:body></w:document>",
        )
    assert reader.read_document("docx", buffer.getvalue())["text"] == "2019-2024 | " + TEXT


def test_docx_native_vietnamese_is_unchanged():
    text = "Nguyễn Văn Nam, điều dưỡng 5 năm tại khoa Ngoại. Sử dụng HIS và EMR."
    assert reader.read_document("docx", docx(text))["text"] == text


def test_image_size_limit_before_ocr(monkeypatch):
    image = Image.new("RGB", (100, 100), "white")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    assert reader.read_document("png", buffer.getvalue(), {"max_pixels": 100})["flags"] == ["cv_image_limit"]


def test_missing_ocr_has_an_actionable_flag(monkeypatch):
    monkeypatch.setattr(reader.shutil, "which", lambda name: None)
    assert reader.read_document("pdf", scan())["flags"] == ["cv_ocr_unavailable"]


def test_bad_unicode_text_is_not_accepted():
    assert not reader.usable("Experience " + "\ufffd" * 100)


def test_ocr_low_confidence_requires_hr_review(monkeypatch):
    monkeypatch.setattr(reader.shutil, "which", lambda name: "tesseract")
    tsv = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
    tsv += "5\t1\t1\t1\t1\t1\t10\t10\t500\t20\t40\t" + TEXT + "\n"
    monkeypatch.setattr(reader.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, tsv.encode()))
    image = Image.new("RGB", (600, 800), "white")
    ImageDraw.Draw(image).rectangle((10, 10, 500, 100), fill="black")
    text, flags = reader.ocr_page(image, reader.DEFAULTS)
    assert TEXT == text
    assert "cv_ocr_low_confidence" in flags
    assert IntakeFlag.blocks(flags, instruction_acknowledged=False)


def test_worker_timeout_is_not_a_server_error(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("reader", 120)

    monkeypatch.setattr(cv_reader.subprocess, "run", timeout)
    assert cv_reader.read_cv("pdf", b"file").flags == ["cv_read_timeout"]
