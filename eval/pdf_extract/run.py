"""PDF → Markdown so với đáp án đọc tay: `python -m eval.pdf_extract.run [nhãn]` (cần tesseract + gói vie).

Bộ dữ liệu ở eval/datasets/pdf-extract/: mỗi `<tên>.pdf` đi kèm `<tên>.truth.md`, các trang tách bằng
dòng `<!-- page N -->`. Đáp án chép theo ẢNH render của trang (chữ người đọc thấy), không theo lớp chữ
của PDF — lớp chữ chính là thứ đang bị đo. Bảng ghi theo ô (hàng → cột) chứ không theo dòng hiển thị:
thứ tự ô mới giữ được nghĩa khi chunking.

Thước đo là tỷ lệ từ sai: Levenshtein trên token chữ/số chia số token đáp án (dấu câu, bullet, cú pháp
Markdown, xuống dòng bỏ qua). Hai số: giữ dấu (mỗi lỗi dấu là một từ sai) / bỏ dấu (chỉ còn lỗi từ và
thứ tự — thứ tìm kiếm không dấu còn chịu được). Đo từng engine thô và Markdown pipeline thật, không
proofread (LLM không tất định). Ghi eval/results/pdf_extract.md, hoặc pdf_extract-<nhãn>.md.
"""

import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import pdfplumber  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from backend.security import fold  # noqa: E402
from backend.services.pipeline.extract import (  # noqa: E402
    _ocr_languages,
    _ocr_page_png,
    _render_page_png,
    extract_pdf_markdown,
)

DATASET = ROOT / "eval" / "datasets" / "pdf-extract"
OUT = ROOT / "eval" / "results" / "pdf_extract.md"
ENGINES = ("pypdf", "pdfplumber", "ocr", "pipeline")


def tokens(text: str, marks: bool) -> list[str]:
    text = unicodedata.normalize("NFC", text)
    return re.findall(r"[^\W_]+", text if marks else fold(text))


def edits(ref: list[str], hyp: list[str]) -> int:
    """Levenshtein trên token: thay, thêm, bớt một từ đều là một lỗi."""
    previous = list(range(len(hyp) + 1))
    for i, expected in enumerate(ref, 1):
        current = [i]
        for j, got in enumerate(hyp, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (expected != got)))
        previous = current
    return previous[-1]


def page_reads(pdf: Path) -> list[tuple[dict[str, str], object]]:
    """(văn bản từng engine, PageReport của pipeline) cho mỗi trang."""
    data = pdf.read_bytes()
    reader = PdfReader(pdf)
    languages, _ = _ocr_languages()
    doc = extract_pdf_markdown(data, pdf.name)
    blocks = re.split(r"<!-- source: .*? -->", doc.markdown)[1:]  # marker nguồn không phải nội dung
    reads = []
    with pdfplumber.open(pdf) as plumber:
        for index, page in enumerate(plumber.pages):
            texts = {
                "pypdf": reader.pages[index].extract_text() or "",
                "pdfplumber": page.extract_text() or "",
                "ocr": _ocr_page_png(_render_page_png(data, index), languages)[0],
                "pipeline": blocks[index],
            }
            reads.append((texts, doc.pages[index]))
    return reads


def main() -> None:
    label = sys.argv[1] if len(sys.argv) > 1 else ""
    lines = [
        f"# PDF → Markdown so với đáp án ({date.today()})",
        "",
        "Tỷ lệ từ sai, giữ dấu / bỏ dấu. `python -m eval.pdf_extract.run` — cách đo xem docstring.",
        "",
        "| Tài liệu | Trang | " + " | ".join(ENGINES) + " | Cách đọc | Cảnh báo |",
        "|" + " --- |" * (len(ENGINES) + 4),
    ]
    totals = {engine: [0, 0, 0] for engine in ENGINES}  # lỗi giữ dấu, lỗi bỏ dấu, số token đáp án
    for pdf in sorted(DATASET.glob("*.pdf")):
        truth_text = pdf.with_suffix(".truth.md").read_text(encoding="utf-8")
        truth = re.split(r"^<!-- page \d+ -->$", truth_text, flags=re.M)[1:]
        reads = page_reads(pdf)
        if len(truth) != len(reads):
            sys.exit(f"{pdf.name}: đáp án có {len(truth)} trang, PDF có {len(reads)} trang")
        for number, (expected, (texts, report)) in enumerate(zip(truth, reads, strict=True), 1):
            cells = []
            for engine in ENGINES:
                marked = edits(tokens(expected, True), tokens(texts[engine], True))
                folded = edits(tokens(expected, False), tokens(texts[engine], False))
                count = len(tokens(expected, True))
                for slot, value in enumerate((marked, folded, count)):
                    totals[engine][slot] += value
                cells.append(f"{marked / count:.1%} / {folded / count:.1%}")
            warnings = ", ".join(report.warnings) or "-"
            lines.append(f"| {pdf.stem} | {number} | " + " | ".join(cells) + f" | {report.kind} | {warnings} |")
    overall = [f"**{m / n:.1%} / {f / n:.1%}**" for m, f, n in totals.values()]
    lines.append("| **Tổng** | | " + " | ".join(overall) + " | | |")
    report_text = "\n".join(lines) + "\n"
    out = OUT.with_name(f"pdf_extract-{label}.md") if label else OUT
    out.write_text(report_text, encoding="utf-8")
    print(report_text + f"\n→ {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
