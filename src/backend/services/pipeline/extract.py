"""Extract stage of the data pipeline: uploaded bytes -> Markdown/text for chunking.

Pure w.r.t. the database — no session, no repositories. DB orchestration that
consumes this text lives in `knowledge.ingest`. CV/roster extraction stays in
`intake.files` (PII/OCR riêng), this module is knowledge documents only.
"""

import difflib
import functools
import hashlib
import io
import logging
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import unicodedata
import zipfile
from collections import Counter, OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pdfplumber.utils import extract_text
from pypdf import PdfReader

from backend.config import get_settings
from backend.exceptions import InvalidInputError
from backend.security import fold
from backend.services.intake.files import docx_text as _docx_text
from backend.services.shared.pdfium import PDFIUM_LOCK

logger = logging.getLogger(__name__)

ALLOWED = {".pdf", ".doc", ".docx", ".md", ".txt"}
DOC_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")
# Giới hạn vận hành của pipeline nằm ở config/pipeline.py (đổi bằng env, không sửa code).


# ---- Types: báo cáo từng trang + Markdown trung gian (Bước 5) ----
PageKind = Literal["parser", "ocr", "hybrid"]


@dataclass
class PageReport:
    """Kết quả xử lý một trang: đọc bằng gì, được bao nhiêu chữ, có gì đáng ngờ."""

    index: int  # 0-based
    kind: PageKind
    chars: int
    text: str
    warnings: list[str] = field(default_factory=list)
    tables: int = 0


@dataclass
class PdfMarkdown:
    """Markdown trung gian của cả tài liệu — HR/operator đọc file này để đối chiếu
    trước khi chunking. `pages` cho biết trang nào OCR, trang nào parser."""

    markdown: str
    pages: list[PageReport]
    source: str

# ---- Cổng chất lượng trích xuất PDF: phát hiện mất dấu tiếng Việt ----
# PDF tiếng Việt xuất từ một số font/máy in thiếu bảng ToUnicode: pypdf im lặng bỏ mọi
# glyph không map được (thường đúng nhóm Việt mở rộng ệ ộ ớ ữ…), trong khi nhóm Latin-1
# (à á â ô…) còn — ra thứ "Tài li u mô ph ng". Check độ dài 80 ký tự không bắt được vì
# text hỏng vẫn dài, nên đo thêm mật độ dấu. Cổng này chặn text hỏng vào kho, vì chunk hỏng
# làm LLM trích xuất bộ yêu cầu bắt buộc đọc sai theo (câu trích không khớp, mục bị loại).
_VI_EXTENDED_MARKS = frozenset(
    "ăâêôơưĂÂÊÔƠƯ" + "".join(chr(code) for code in range(0x1EA0, 0x1F00))
)
_VI_LATIN1_MARKS = frozenset("àáâãèéêìíòóôõùúýÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝ")
# NOTE: đ/Đ (U+0110/U+0111) cố tình KHÔNG nằm trong tập extended: font lỗi vẫn map được đ
# nên nó không phân biệt được bản sạch với bản mất dấu — cho vào chỉ làm nhiễu ngưỡng.
_GATE_MIN_LETTERS = 50  # ít chữ hơn thì không đủ mẫu để kết luận mất dấu, chấp nhận như cũ
_PROBE_MARGIN = 0.005  # chênh ratio đủ để coi là engine kia đọc tốt hơn (chống nhiễu làm tròn)
# Map sai glyph (PDF lỗi ánh xạ một ký tự sang "2u", "giầBy", "điê2u"…): mật độ dấu vẫn cao
# nên cổng ratio mù với kiểu này. Chữ ký thay thế là token dị dạng — văn bản thật gần như
# không có, còn text map sai thì đầy:
# - số đứng đầu ("2u", "2n"): chữ-số chính quy ("7h00", "3x4", mã "V06"/"P-145") không khớp;
# - số dính giữa ("điê2u", "phầ2n"): từ có chữ-số-chữ gần như không tồn tại trong tiếng Việt;
# - hoa kẹp giữa ("giầBy", "HêBt"): viết thường-xen-hoa trong một token (loại trừ "mIU",
#   "TCCB", "Phiên" — hoa ở cuối/đầu/cả từ đều không tính).
# Chỉ dùng để CHỌN engine, không chặn (tài liệu thuốc men có "5mg" lẻ vẫn phải nhập được).
_SUS_TOKEN_RE = re.compile(r"\d+[a-zà-ỹ]{1,3}")
_SUS_MID_DIGIT_RE = re.compile(r"[a-zà-ỹ]+\d{1,2}[a-zà-ỹ]{1,3}")
# Glyph không có trong bảng ToUnicode: pdfplumber in "(cid:31)", pypdf in thẳng mã điều khiển "\x1f".
# Khác token dị dạng (heuristic), đây chắc chắn là chữ bị mất — một chỗ cũng đủ báo.
_UNMAPPED_GLYPH_RE = re.compile(r"\(cid:\d+\)|[\x00-\x08\x0b\x0c\x0e-\x1f]")
# Hiệu chuẩn: văn bản map sai ~0.03–0.08 ở cấp tài liệu, ~0.008 ở excerpt 5 dòng;
# văn bản thật ~0.0 ("5mg", "2A" lẻ trong vài trăm token chỉ ~0.003). Ngưỡng 0.005 bắt
# được cả excerpt ngắn mà vẫn trên nhiễu — và tín hiệu này chỉ CHỌN engine (không chặn)
# nên nhầm lẫn chỉ đổi sang engine đọc bằng máy khác, không mất tài liệu.
_SUS_MARGIN = 0.005
# Glyph dấu vẽ rời (bề rộng 0 ngay sau chữ cái, xem `_is_detached_mark`): font chuẩn không có, trang hỏng
# có hàng chục. 2 để một glyph lạ đơn lẻ không bắt OCR cả trang.
_MIN_DETACHED_MARKS = 2
# Từ vỡ vụn ("Th c t p sinh nh n th"): engine tách từ theo khoảng trắng glyph mà font
# lỗi giãn cách bất thường. Văn bản thật cũng có token một ký tự ("y" trong "y tế", "nhà A")
# nhưng lẻ tẻ (mẫu sạch ~0.05); text vỡ thì đặc kín (mẫu hỏng ~0.45). Dùng để CHỌN
# bản đọc tốt hơn, và CHẶN ở cấp tài liệu khi nát khắp các trang.
_FRAG_MARGIN = 0.10
_PDF_MAX_FRAG_RATIO = 0.30
# Hiệu chuẩn (xem các test pdf_* trong tests/test_knowledge_preview.py): văn bản quy định Việt sạch có
# extended_ratio ~0.10+, bản mất dấu ~0.00–0.01. Chặn khi văn bản rõ là tiếng Việt
# (latin1_ratio đủ cao) mà extended_ratio gần như bằng 0 — đúng chữ ký của lỗi này.
# Văn bản tiếng Anh/không dấu (cả hai ratio ~0) vẫn cho qua như cũ.
_PDF_MIN_EXTENDED_RATIO = 0.03
_PDF_MIN_LATIN1_RATIO = 0.02


# ---- Chữ ký hỏng text-layer: đo để chọn bản đọc và chặn text nát ----


def _letter_ratios(text: str) -> tuple[float, float]:
    """(extended_ratio, latin1_ratio) trên tổng số chữ cái: đặc trưng mất dấu của PDF lỗi."""
    letters = sum(1 for ch in text if ch.isalpha())
    if not letters:
        return 0.0, 0.0
    extended = sum(1 for ch in text if ch in _VI_EXTENDED_MARKS)
    latin1 = sum(1 for ch in text if ch in _VI_LATIN1_MARKS)
    return extended / letters, latin1 / letters


def _passes_vietnamese_gate(text: str) -> bool:
    """Text đọc từ PDF có dùng được không: đủ dấu mở rộng, hoặc không phải tiếng Việt.

    Văn bản ít chữ hơn _GATE_MIN_LETTERS thì bỏ qua cổng (không đủ mẫu để kết luận).
    """
    letters = sum(1 for ch in text if ch.isalpha())
    if letters < _GATE_MIN_LETTERS:
        return True
    extended, latin1 = _letter_ratios(text)
    if extended >= _PDF_MIN_EXTENDED_RATIO:
        return True
    # Không phải tiếng Việt (tiếng Anh/không dấu): không có bằng chứng mất dấu, cho qua.
    return latin1 < _PDF_MIN_LATIN1_RATIO


def _has_sandwiched_caps(token: str) -> bool:
    """Hoa kẹp giữa chữ thường trong một token ("giầBy", "HêBt") — chữ ký map sai glyph."""
    seen_lower = seen_upper_after_lower = False
    for ch in token:
        if ch.islower():
            if seen_upper_after_lower:
                return True
            seen_lower = True
        elif ch.isupper():
            if seen_lower:
                seen_upper_after_lower = True
    return False


def _sus_token_rate(text: str) -> float:
    """Tỷ lệ token dị dạng (số dính chữ, hoa kẹp giữa, glyph không map được) — chữ ký của glyph bị map sai."""
    lowered = re.findall(r"[^\W_]+", text.lower())
    if not lowered:
        return 0.0
    raw = re.findall(r"[^\W_]+", text)
    mixed = sum(
        1 for token in lowered
        if _SUS_TOKEN_RE.fullmatch(token) or _SUS_MID_DIGIT_RE.fullmatch(token)
    )
    mixed += sum(1 for token in raw if _has_sandwiched_caps(token))
    mixed += len(_UNMAPPED_GLYPH_RE.findall(text))
    return mixed / len(lowered)


def _fragmentation_rate(text: str) -> float:
    """Tỷ lệ token một ký tự đứng riêng ("Th c t p sinh nh n th") — engine tách từ sai
    vì khoảng trắng glyph bất thường. Dùng để chọn bản đọc và chặn tài liệu nát toàn phần."""
    tokens = re.findall(r"[^\W_]+", text)
    if not tokens:
        return 0.0
    return sum(1 for token in tokens if len(token) == 1 and token.isalpha()) / len(tokens)


# ---- Bước 2–3: kiểm tra từng trang → chọn parser/OCR/kết hợp ----


def _native_candidates(pypdf_text: str, plumber_text: str) -> str:
    """Chọn bản text-layer tốt hơn của một trang: vỡ từ, rồi token dị dạng, rồi mật độ dấu.

    Ba kiểu hỏng đã gặp trên PDF thật (AK-V06, AK-V07, AK-C02):
    - Vỡ từ ("Th c t p"): tỷ lệ token một ký tự. Xét TRƯỚC vì vỡ từ đẻ thêm token, làm loãng
      tỷ lệ token dị dạng — AK-C02 bản pypdf nát (vỡ 0.44, dị dạng 0.05) từng thắng bản
      pdfplumber nguyên từ (vỡ 0.004, dị dạng 0.08) chỉ vì dị dạng được xét trước.
    - Map sai glyph ("điê 2u"): mật độ dấu mù, chỉ tỷ lệ token dị dạng phân biệt được.
    - Rớt glyph: phát hiện bằng extended_ratio.
    Hòa thì giữ pypdf (nhanh).
    """
    a, b = pypdf_text or "", plumber_text or ""
    if not a:
        return b
    if not b:
        return a
    sus_a, frag_a, ext_a = _sus_token_rate(a), _fragmentation_rate(a), _letter_ratios(a)[0]
    sus_b, frag_b, ext_b = _sus_token_rate(b), _fragmentation_rate(b), _letter_ratios(b)[0]
    if abs(frag_a - frag_b) > _FRAG_MARGIN:
        return a if frag_a < frag_b else b
    if abs(sus_a - sus_b) > _SUS_MARGIN:
        return a if sus_a < sus_b else b
    if abs(ext_a - ext_b) > _PROBE_MARGIN:
        return a if ext_a > ext_b else b
    return a  # hòa: giữ pypdf (nhanh)


def inspect_page(native_text: str, image_count: int) -> tuple[PageKind, list[str]]:
    """Bước 2–3 thuần túy: từ chữ đọc thử + số vùng ảnh, quyết định đọc bằng gì.

    - parser: chữ tốt, không cần OCR.
    - ocr: scan hoặc thiếu chữ (trắng/cụt mà có vùng ảnh).
    - hybrid: vừa chữ vừa ảnh — lấy cả hai, đối chiếu trùng lặp lúc ráp.
    """
    warnings: list[str] = []
    min_native_chars = get_settings().pdf_min_native_chars
    chars = len((native_text or "").strip())
    if chars == 0:
        if image_count > 0:
            return "ocr", ["no_native_text"]
        return "parser", ["blank_page"]
    if chars < min_native_chars:
        if image_count > 0:
            return "ocr", ["sparse_native_text"]
        return "parser", ["short_page"]
    issues = _page_text_issues(native_text or "")
    if image_count > 0:
        if issues:
            warnings.extend(issues)
        return "hybrid", warnings
    warnings.extend(issues)
    return "parser", warnings


def _page_text_issues(text: str) -> list[str]:
    """Các chữ ký hỏng của text-layer: token dính số, glyph không map được, vỡ từ, mất dấu."""
    issues = []
    if _sus_token_rate(text) > _SUS_MARGIN:
        issues.append("suspect_tokens")
    if _UNMAPPED_GLYPH_RE.search(text):
        issues.append("unmapped_glyphs")
    if _fragmentation_rate(text) > _FRAG_MARGIN:
        issues.append("fragmented_words")
    if not _passes_vietnamese_gate(text):
        issues.append("diacritic_loss")
    return issues


def _structural_score(text: str) -> float:
    """Độ nát cấu trúc (không tính dấu): vỡ từ + token dính số.

    Dấu bỏ ra ngoài vì text mất dấu vẫn đúng từ (OCR-eng) tốt hơn text nát
    mà đầy dấu giả — embedding và tìm kiếm fold đều chịu được không dấu.
    """
    return _sus_token_rate(text) + _fragmentation_rate(text)


def _page_image_count(plumber_page: Any) -> int:
    """Số vùng ảnh trên trang (dấu hiệu scan). Tách hàm riêng để test được đường OCR."""
    try:
        return len(plumber_page.images or [])
    except Exception:
        return 0


# ---- Bố cục trang: bảng, tiêu đề, thứ tự đọc ----


_TABLE_GAP = 12.0  # pt: khoảng trống tách hai ô trên một dòng (cách chữ thường ~3pt)
_COLUMN_SLACK = 5.0  # pt: chữ trong ô thẳng mép trái cột tiêu đề; đoạn văn sau bảng lùi ra ngoài hơn thế
_LIST_MARKER = re.compile(r"^(?:[•▪◦·*+\-–]|\d{1,3}[.)])$")


def _page_tables(
    plumber_page: Any, chars: list[dict], learned: "_GlyphLearning"
) -> tuple[list[tuple[float, float, list[list[str]]]], list[str]]:
    """([(top, bottom, hàng)], cảnh báo): bảng kẻ viền (pdfplumber) + bảng không viền. Chữ trong ô giải
    glyph rác bằng bảng đã học của tài liệu. Bảng lệch cột (ragged) thì báo chứ không bỏ."""
    warnings: list[str] = []
    try:
        found = plumber_page.find_tables()
        raw = [(table.bbox, table.extract()) for table in found]
    except Exception:
        logger.warning("pdf_table_extract_failed")
        return [], ["table_extract_failed"]
    outside = [
        ch for ch in chars
        if not any(x0 <= ch["x0"] and ch["x1"] <= x1 and top <= ch["top"] and ch["bottom"] <= bottom
                   for (x0, top, x1, bottom), _ in raw)
    ]
    borderless = _borderless_tables(outside)
    if borderless:
        warnings.append("borderless_table")
    candidates = [(bbox[1], bbox[3], rows) for bbox, rows in raw] + borderless
    tables, cells = [], 0
    for top, bottom, table in sorted(candidates, key=lambda item: item[0]):
        rows = [[_patch_with_ocr(" ".join((cell or "").split()), "", learned)[0] for cell in row] for row in table]
        rows = [row for row in rows if any(row)]
        if not rows:
            continue
        if len({len(row) for row in rows}) > 1:
            warnings.append("ragged_table")
        cells += sum(len(row) for row in rows)
        if cells > get_settings().pdf_max_table_cells:
            warnings.append("table_truncated")
            break
        tables.append((top, bottom, rows))
    return tables, warnings


def _borderless_tables(chars: list[dict]) -> list[tuple[float, float, list[list[str]]]]:
    """Bảng không kẻ viền (pdfplumber không thấy): các dòng có ≥2 cụm chữ cách xa nhau, thẳng cột với dòng
    đầu (tiêu đề bảng). Dòng gạch đầu dòng/đánh số chỉ có một khoảng trống sau dấu đầu dòng nên bị loại.
    Ô xuống dòng: khi bảng có hai cỡ khoảng cách dòng (đệm giữa hàng rộng hơn dòng trong cùng ô) thì
    khoảng cách quyết định dòng mới hay dòng tiếp của ô — "Phòng Tổ chức cán bộ / (TCCB)", kể cả khi cả
    hai cột cùng xuống dòng; bảng không đệm thì dòng trống cột 1 mới là dòng tiếp."""
    from pdfplumber.utils import extract_words

    lines: list[list[dict]] = []
    for word in sorted(extract_words(chars), key=lambda w: (w["top"], w["x0"])):
        if lines and abs(word["top"] - lines[-1][-1]["top"]) < 2:
            lines[-1].append(word)
        else:
            lines.append([word])
    segments = []
    for line in lines:
        line.sort(key=lambda w: w["x0"])
        groups = [[line[0]]]
        for left, right in zip(line, line[1:]):
            if right["x0"] - left["x1"] > _TABLE_GAP:
                groups.append([right])
            else:
                groups[-1].append(right)
        segments.append(groups)

    def row_like(groups: list[list[dict]]) -> bool:
        return len(groups) >= 2 and not _LIST_MARKER.match(" ".join(w["text"] for w in groups[0]))

    def fits(groups: list[list[dict]], starts: list[float]) -> bool:
        if len(groups) == len(starts) >= 3:
            return True  # đủ cột thì nhận cả khi cột số căn phải
        return len(groups) <= len(starts) and all(
            any(abs(group[0]["x0"] - x) <= _COLUMN_SLACK for x in starts) for group in groups
        )

    tables, index = [], 0
    while index < len(lines):
        if not row_like(segments[index]):
            index += 1
            continue
        starts = [group[0]["x0"] for group in segments[index]]
        height = statistics.median(w["bottom"] - w["top"] for w in lines[index])
        end = index + 1
        while (end < len(lines) and fits(segments[end], starts)
               and lines[end][0]["top"] - lines[end - 1][0]["top"] < 2.2 * height):
            end += 1
        # Bảng 2 cột dễ trùng với văn bản hai cụm hơn: cần tiêu đề + ≥2 hàng.
        if sum(row_like(groups) for groups in segments[index:end]) < (2 if len(starts) >= 3 else 3):
            index += 1
            continue
        tops = [lines[i][0]["top"] for i in range(index, end)]
        pitches = [below - above for above, below in zip(tops, tops[1:])]
        tight, loose = min(pitches), max(pitches)
        padded = loose > tight * 1.15
        rows: list[list[str]] = []
        for offset, line in enumerate(lines[index:end]):
            cells = [""] * len(starts)
            # Xếp từng từ theo mép cột (không theo cụm): ô đầy sát cột sau ("Phòng Hành chính quản|Tầng 1")
            # thì khe hở dưới _TABLE_GAP, cụm dính liền hai ô.
            for word in line:
                column = max((c for c, x in enumerate(starts) if x <= word["x0"] + _COLUMN_SLACK), default=0)
                cells[column] = f"{cells[column]} {word['text']}".strip()
            if offset == 0 or (pitches[offset - 1] > (tight + loose) / 2 if padded else cells[0] or len(rows) < 2):
                rows.append(cells)
            else:
                rows[-1] = [f"{old} {new}".strip() for old, new in zip(rows[-1], cells)]
        tables.append((lines[index][0]["top"], max(w["bottom"] for w in lines[end - 1]), rows))
        index = end
    return tables


def _line_layout(plumber_page: Any) -> list[tuple[float, float, int]]:
    """(top, bottom, cấp tiêu đề) cho từng dòng — cùng thứ tự dòng với extract_text. Cấp 1 khi cỡ chữ
    ≥1.4x trung vị (tên tài liệu), cấp 2 khi ≥1.15x (tiêu đề mục, 14pt trên nền 12pt), 0 là chữ thường."""
    lines = [line for line in plumber_page.extract_text_lines(return_chars=True) if line["chars"]]
    sizes = [float(ch["size"]) for line in lines for ch in line["chars"]]
    median = statistics.median(sizes) if sizes else 0.0
    layout = []
    for line in lines:
        size = sum(float(ch["size"]) for ch in line["chars"]) / len(line["chars"])
        text = line["text"].strip()
        level = 0
        if median > 0 and 3 <= len(text) <= 120 and not text.endswith((".", ":", ";")):
            level = 1 if size >= median * 1.4 else 2 if size >= median * 1.15 else 0
        layout.append((line["top"], line["bottom"], level))
    return layout


def _structured_text(
    text: str, layout: list[tuple[float, float, int]], tables: list[tuple[float, float, list[list[str]]]]
) -> tuple[str, list[tuple[float, float, list[list[str]]]]]:
    """(text, bảng chưa đặt được). Gắn "#"/"##" vào đúng dòng tiêu đề (gộp tiêu đề xuống dòng) và thay
    các dòng thuộc bảng bằng bảng Markdown ngay tại chỗ — không chèn thêm nên không lặp chữ. Text đã
    lệch khung dòng của pdfplumber thì trả nguyên, bảng để cuối trang như cũ."""
    lines = text.split("\n")
    if not layout or len(lines) < len(layout):
        return text, tables
    out: list[str] = []
    placed: set[int] = set()
    previous_level = 0
    for (top, bottom, level), line in zip(layout, lines):
        hit = next((k for k, (t0, t1, _) in enumerate(tables) if t0 - 1 <= top and bottom <= t1 + 1), None)
        if hit is not None:
            if hit not in placed:
                placed.add(hit)
                out += ["", _tables_to_markdown([tables[hit][2]]), ""]
            level = 0
        elif level and level == previous_level:
            out[-2] += " " + line.strip()
        elif level:
            out += ["", "#" * level + " " + line.strip(), ""]
        else:
            out.append(line)
        previous_level = level
    out += lines[len(layout):]
    structured = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    return structured, [table for k, table in enumerate(tables) if k not in placed]


def _reading_order_ok(plumber_page: Any, text: str) -> bool:
    """Từ sắp theo (dòng, cột) có khớp thứ tự text trích ra không. Hỏng thì cho qua (True)."""
    try:
        words = plumber_page.extract_words() or []
        if len(words) < 5 or len((text or "").strip()) < 50:
            return True
        ordered = " ".join(w["text"] for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])))
        probe = " ".join((text or "").split())
        return difflib.SequenceMatcher(None, ordered[:2000], probe[:2000]).ratio() >= 0.6
    except Exception:
        logger.warning("pdf_reading_order_check_failed")
        return True


# ---- OCR trang scan: render PNG → Tesseract TSV ----


def _render_page_png(data: bytes, index: int) -> bytes:
    """Render một trang PDF thành PNG để OCR. Lỗi render thì báo InvalidInputError."""
    try:
        import pypdfium2 as pdfium
        from PIL import Image

        with PDFIUM_LOCK:  # pdfium không an toàn đa luồng; Tesseract sau đó mới chạy song song
            document = pdfium.PdfDocument(data)
            try:
                page = document[index]
                try:
                    bitmap = page.render(scale=get_settings().pdf_ocr_scale)
                    try:
                        image = bitmap.to_pil().copy()  # to_pil dùng chung bộ đệm với bitmap sắp đóng
                    finally:
                        bitmap.close()
                finally:
                    page.close()
            finally:
                document.close()
        if not isinstance(image, Image.Image):
            image = Image.fromarray(image)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")  # nén PNG ngoài khoá: phần chậm nhất, không đụng pdfium
        return buffer.getvalue()
    except InvalidInputError:
        raise
    except Exception as exc:
        raise InvalidInputError(f"Không render được trang {index + 1} để OCR") from exc


@functools.lru_cache(maxsize=1)
def _tesseract_available_langs() -> frozenset[str]:
    """Ngôn ngữ Tesseract đã cài. Docker image có vie+eng; máy dev thiếu thì biết để fallback."""
    try:
        result = subprocess.run(["tesseract", "--list-langs"], capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return frozenset()
    return frozenset(line.strip() for line in result.stdout.decode().splitlines()[1:] if line.strip())


def _ocr_languages() -> tuple[str, bool]:
    """(ngôn ngữ OCR, có fallback không). Thiếu gói vie thì đọc tạm bằng eng + báo rõ,
    chứ không trả text mất dấu im lặng — Docker image luôn có vie nên đường này chỉ chạm ở dev."""
    settings = get_settings()
    wanted = settings.pdf_ocr_languages.split("+")
    available = _tesseract_available_langs()
    if not available or all(lang in available for lang in wanted):
        return settings.pdf_ocr_languages, False
    if "eng" in available:
        logger.warning("ocr_vie_unavailable_fallback_eng")
        return "eng", True
    return settings.pdf_ocr_languages, False


def _ocr_page_png(png: bytes, languages: str | None = None) -> tuple[str, float]:
    """(text, độ tin cậy trung bình) từ Tesseract TSV. Thiếu binary thì báo cấu hình."""
    settings = get_settings()
    languages = languages or settings.pdf_ocr_languages
    timeout = settings.pdf_ocr_page_timeout
    psm = str(settings.pdf_ocr_psm)
    binary = shutil.which("tesseract")
    if not binary:
        raise InvalidInputError("Trang scan cần OCR nhưng máy chủ chưa cài Tesseract")
    try:
        result = subprocess.run(
            [binary, "stdin", "stdout", "-l", languages, "--psm", psm, "tsv"],
            input=png, capture_output=True, timeout=timeout, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise InvalidInputError(f"OCR trang PDF quá lâu (>{timeout}s)") from exc
    if result.returncode:
        raise InvalidInputError("Tesseract đọc trang scan thất bại")
    lines = result.stdout.decode("utf-8", errors="ignore").splitlines()
    # TSV levels: 1 page, 2 block, 3 para, 4 line, 5 word — chữ nằm ở level 5.
    # Tesseract đã xuất theo thứ tự đọc: giữ thứ tự chèn, KHÔNG sort — khóa là chuỗi nên sort
    # đẩy block "10" lên trước "2", cả mục cuối trang nhảy lên giữa trang.
    grouped: dict[tuple[str, str, str], list[tuple[str, float]]] = {}
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) < 12 or parts[0] != "5" or not parts[11].strip():
            continue
        try:
            confidence = float(parts[10])
        except ValueError:
            continue
        if confidence < 0:
            continue
        key = (parts[2], parts[3], parts[4])
        grouped.setdefault(key, []).append((parts[11].strip(), confidence))
    texts = [" ".join(word for word, _ in words) for words in grouped.values()]
    confidences = [conf for words in grouped.values() for _, conf in words]
    mean_conf = sum(confidences) / len(confidences) if confidences else 0.0
    return unicodedata.normalize("NFC", "\n".join(texts).strip()), mean_conf


# Kết quả OCR theo (sha256 PDF, trang, ngôn ngữ): HR thả tệp → xem trước (OCR) → bấm nhập (OCR lại cùng
# tệp). Cache để lần nhập dùng lại; proofread LLM vẫn chỉ chạy lúc nhập như trước.
# ponytail: cache trong tiến trình, mỗi worker một bản và mất khi restart — chuyển sang bảng DB nếu
# chạy nhiều worker mà tỷ lệ trúng cache thấp.
_OCR_CACHE: OrderedDict[tuple[str, int, str], tuple[str, float]] = OrderedDict()
_OCR_CACHE_PAGES = 512  # chữ một trang ~3KB → trần ~1.5MB RAM
_OCR_CACHE_LOCK = threading.Lock()


def _cached_page_ocr(data: bytes, digest: str, index: int, languages: str) -> tuple[str, float]:
    key = (digest, index, languages)
    with _OCR_CACHE_LOCK:
        if key in _OCR_CACHE:
            _OCR_CACHE.move_to_end(key)
            return _OCR_CACHE[key]
    result = _ocr_page_png(_render_page_png(data, index), languages)
    with _OCR_CACHE_LOCK:
        _OCR_CACHE[key] = result
        while len(_OCR_CACHE) > _OCR_CACHE_PAGES:
            _OCR_CACHE.popitem(last=False)
    return result


# Tesseract là tiến trình riêng: OCR song song theo số CPU. Một trang ~1.5s, PDF lỗi glyph (c01) phải
# OCR mọi trang; 6 trang nối tiếp 8.9s → 4 luồng 2.8s. Mỗi tiến trình tự đa luồng nhưng gần như không lợi.
OCR_WORKERS = max(1, min(4, os.cpu_count() or 1))


def _ocr_pages(data: bytes, digest: str, indexes: list[int], languages: str) -> dict[int, tuple[str, float]]:
    """{trang: (text, độ tin cậy)} cho các trang cần OCR, chạy song song. Lỗi một trang ném lên như trước."""
    if not indexes:
        return {}
    with ThreadPoolExecutor(max_workers=min(OCR_WORKERS, len(indexes))) as pool:
        results = pool.map(lambda index: _cached_page_ocr(data, digest, index, languages), indexes)
        return dict(zip(indexes, results, strict=True))


# ---- Kết hợp: vá text-layer bằng chữ OCR ----
# Đo trên eval/datasets/pdf-extract: OCR đọc đúng TỪ (bỏ dấu chỉ sai ~1%) nhưng hay rớt dấu xếp chồng
# ("lần" → "lân"); text-layer lỗi font thì sai kiểu khác — map sai glyph ("vê2", "Cấ,p") hoặc thêm
# thanh vào nguyên âm có mũ ("phân" → "phấn"). Thay cả trang bằng OCR là đổi lỗi này lấy lỗi kia,
# nên giữ text-layer làm khung (dòng, dấu câu) và chỉ thay đúng những từ có bằng chứng hỏng.
_TONE_MARKS = frozenset("\u0300\u0301\u0303\u0309\u0323")  # huyền sắc ngã hỏi nặng (dạng tổ hợp)
_MODIFIED_VOWELS = frozenset("âăêôơưÂĂÊÔƠƯ")
_WORD_EDGES = re.compile(r"^([\W_]*)(.*?)([\W_]*)$", re.S)  # "_" là \w nhưng OCR hay nhả "_" thay bullet
# Glyph rác trong một từ: glyph không map được, hoặc "(mark:N)" — glyph bề rộng 0 vẽ chồng lên chữ trước
# (dấu thanh vẽ rời), đánh dấu theo (ký tự, font) ở `_tagged_chars`.
_GLYPH_TOKEN_RE = re.compile(r"\(mark:\d+\)|" + _UNMAPPED_GLYPH_RE.pattern)


def _split_word(chunk: str) -> tuple[str, str, str]:
    """(dấu câu đầu, lõi, dấu câu cuối) của một từ, đã bỏ glyph không map được."""
    return _WORD_EDGES.match(_GLYPH_TOKEN_RE.sub("", chunk)).groups()


def _word_key(chunk: str) -> str:
    """Khóa căn từ: lõi bỏ dấu — cùng một chữ thì OCR và text-layer khớp nhau dù dấu lệch."""
    return fold(_split_word(chunk)[1])


def _mark_glyphs(chunk: str) -> list[tuple[str, str | None]]:
    """Lõi từ text-layer thành [(chữ, glyph rác dính ngay sau chữ đó)]. Font lỗi vẽ thanh thành glyph
    riêng rồi map glyph đó ra rác: glyph không map được ("lầ(cid:31)n"), hoặc số / chữ hoa / phẩy /
    nháy dính sau chữ thường có dấu ("vê2", "dâKn", "Cấ,p") — chữ Việt thật không viết như vậy."""
    core = _raw_core(chunk)
    out: list[tuple[str, str | None]] = []
    for piece in re.split(f"({_GLYPH_TOKEN_RE.pattern})", core):
        if _GLYPH_TOKEN_RE.fullmatch(piece):
            if out and out[-1][1] is None:
                out[-1] = (out[-1][0], piece)
            continue
        for ch in piece:
            prev = out[-1][0] if out and out[-1][1] is None else ""
            if prev.islower() and not prev.isascii() and (ch.isdigit() or ch.isupper() or ch in ",'"):
                out[-1] = (prev, ch)
            else:
                out.append((ch, None))
    return out


def _looks_mismapped(chunk: str) -> bool:
    """Từ text-layer có glyph rác (xem `_mark_glyphs`). Rộng hơn `_sus_token_rate` (bắt cả số cuối từ
    như "vê2") vì ở đây chỉ chọn giữa hai cách đọc của CÙNG một từ, không quyết định OCR cả trang."""
    return bool(_GLYPH_TOKEN_RE.search(chunk)) or any(glyph for _, glyph in _mark_glyphs(chunk))


def _mark_count(word: str) -> int:
    return sum(1 for ch in unicodedata.normalize("NFD", word) if unicodedata.combining(ch))


def _tone_of(ch: str) -> str | None:
    return next((c for c in unicodedata.normalize("NFD", ch) if c in _TONE_MARKS), None)


def _with_tone(ch: str, tone: str | None) -> str:
    """`ch` bỏ thanh cũ (giữ mũ/trăng/móc) rồi đặt thanh `tone`."""
    bare = "".join(c for c in unicodedata.normalize("NFD", ch) if c not in _TONE_MARKS)
    return unicodedata.normalize("NFC", bare + (tone or ""))


def _learn_mark_glyphs(native: str, ocr: str, votes: dict[str, Counter]) -> None:
    """Một cặp từ đã căn: chữ có glyph rác mà OCR đọc ra thanh → một phiếu "glyph rác này là thanh đó"."""
    glyphs = _mark_glyphs(native)
    ocr_core = _split_word(ocr)[1]
    bare = "".join(ch for ch, _ in glyphs)
    if len(bare) != len(ocr_core) or fold(bare) != fold(ocr_core):
        return
    for (_, glyph), seen in zip(glyphs, ocr_core):
        if glyph and (tone := _tone_of(seen)):
            votes[glyph][tone] += 1


def _decoded_word(native: str, votes: dict[str, Counter]) -> str | None:
    """Từ text-layer với glyph rác đổi thành thanh đã học, hoặc None nếu có glyph chưa đủ phiếu."""
    table = {}
    for glyph, counter in votes.items():
        tone, count = counter.most_common(1)[0]
        if count >= 2 and count >= 0.6 * sum(counter.values()):  # một phiếu lẻ hay phiếu chia đôi thì chưa tin
            table[glyph] = tone
    glyphs = _mark_glyphs(native)
    if not any(glyph for _, glyph in glyphs) or any(glyph and glyph not in table for _, glyph in glyphs):
        return None
    lead, _, trail = _split_word(native)
    return lead + "".join(_with_tone(ch, table[glyph]) if glyph else ch for ch, glyph in glyphs) + trail


def _only_false_tones(native: str, ocr: str) -> bool:
    """Chỗ khác duy nhất là thanh trên nguyên âm có mũ/trăng/móc mà OCR đọc trần ("phấn"/"phân"):
    chữ ký font map glyph "â" thành "ấ". Thanh thật của font lỗi vẽ rời nên đã lộ ra ở text-layer
    thành số/cid ("phấ1n") — từ chỉ còn thanh mà không có rác đi kèm thì thanh đó là thừa."""
    if len(native) != len(ocr):
        return False
    return all(a == b or (b in _MODIFIED_VOWELS and _with_tone(a, None) == b) for a, b in zip(native, ocr))


def _patched_word(native: str, ocr: str, same_key: bool) -> str | None:
    """Từ thay cho `native` (giữ dấu câu hai đầu của text-layer), hoặc None nếu giữ nguyên."""
    lead, core, trail = _split_word(native)
    ocr_core = _split_word(ocr)[1]
    if core == ocr_core:
        return None
    if not same_key:  # khác cả chữ: chỉ tin OCR khi text-layer có bằng chứng hỏng
        use_ocr = _looks_mismapped(native)
    elif _GLYPH_TOKEN_RE.search(native):  # glyph rơi là rơi một dấu: bản nhiều dấu hơn đúng hơn
        use_ocr = _mark_count(ocr_core) > _mark_count(core)
    else:
        use_ocr = _only_false_tones(core, ocr_core)
    return lead + ocr_core + trail if use_ocr else None


@dataclass
class _GlyphLearning:
    """Học dồn qua các trang của MỘT tài liệu: phiếu "glyph rác → thanh", và cách viết (chữ thường)
    của những từ đã giải chắc chắn, theo khóa bỏ dấu."""

    votes: defaultdict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    spellings: defaultdict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    marks: dict[tuple[str, str], int] = field(default_factory=dict)  # (ký tự, font) → N của "(mark:N)"
    # Từ text-layer (nguyên glyph) → chữ OCR đã sửa nó. Cùng chuỗi glyph trong một tài liệu là cùng một
    # chữ, nên sửa được cả chỗ không có OCR để đối chiếu (ô bảng, dòng OCR bỏ sót).
    fixes: defaultdict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))


def _raw_core(chunk: str) -> str:
    """Lõi từ còn nguyên glyph rác (chỉ bỏ dấu câu hai đầu)."""
    lead, _, trail = _split_word(chunk)
    return chunk[len(lead):len(chunk) - len(trail)]


def _is_detached_mark(char: dict, previous: dict | None) -> bool:
    """Glyph dấu vẽ rời: bề rộng 0, cùng dòng, ngay sau một chữ cái. Nhận bằng hình học chứ không bằng ký
    tự — font hỏng map nó thành bất cứ gì: "," "2" (c02, v03), cả dấu cách "đô c" và "&" ")" "$" (c01),
    trong khi dấu phẩy, dấu cách thật đều có bề rộng."""
    return (
        previous is not None and previous["text"].isalpha()
        and char["x1"] - char["x0"] < 0.01 and abs(char["top"] - previous["top"]) < 1
        and not unicodedata.combining(char["text"][:1])  # dấu tổ hợp map đúng thì để NFC ghép
    )


def _detached_mark_count(plumber_page: Any) -> int:
    chars = plumber_page.chars
    return sum(_is_detached_mark(char, previous) for previous, char in zip([None, *chars], chars))


def _tagged_chars(plumber_page: Any, marks: dict[tuple[str, str], int]) -> list[dict]:
    """Ký tự pdfplumber, mỗi glyph dấu vẽ rời (`_is_detached_mark`) đổi thành "(mark:N)". N riêng theo
    (ký tự, font): cùng "1" mà chữ thường là huyền, chữ đậm lại là ngã."""
    chars, previous = [], None
    for char in plumber_page.chars:
        original = char
        if _is_detached_mark(char, previous):
            mark = marks.setdefault((char["text"], char["fontname"]), len(marks))
            char = {**char, "text": f"(mark:{mark})"}
        chars.append(char)
        previous = original
    return chars


def _remembered_word(native: str, spellings: dict[str, Counter]) -> str | None:
    """Từ có glyph rác chưa giải được mà nơi khác trong tài liệu đã giải chắc ĐÚNG MỘT cách viết cho cùng
    khóa bỏ dấu ("Bồ2i" in đậm ↔ "Bô,i" chữ thường đã giải ra "Bối") → dùng lại cách viết đó."""
    bare = "".join(ch for ch, _ in _mark_glyphs(native))
    known = spellings.get(fold(bare))
    if not known or len(known) != 1:
        return None
    word = next(iter(known))
    lead, _, trail = _split_word(native)
    return lead + (word[:1].upper() + word[1:] if bare[:1].isupper() else word) + trail


def _patch_with_ocr(native: str, ocr: str, learned: _GlyphLearning) -> tuple[str, int]:
    """(text-layer đã vá, số từ đã vá). Căn từ theo khóa bỏ dấu trên cả trang — hai bản cùng thứ tự
    đọc nên một lần căn là đủ; chỗ không căn được thì giữ nguyên text-layer.

    Từ có glyph rác được giải mã trước, bằng bảng "glyph rác → thanh" học ngay trong tài liệu (`learned`
    cộng dồn qua các trang): "Cấ,p" vẫn đủ thông tin, chỉ cần biết "," là dấu sắc — đúng hơn lấy chữ
    OCR, vốn rớt dấu xếp chồng ("Cap"). Glyph chưa đủ phiếu thì dùng cách viết đã giải ở chỗ khác
    trong tài liệu, cuối cùng mới lấy chữ OCR."""
    parts = re.split(r"(\s+)", native)
    slots = [index for index, part in enumerate(parts) if _word_key(part)]
    theirs = [chunk for chunk in ocr.split() if _word_key(chunk)]
    matcher = difflib.SequenceMatcher(
        None, [_word_key(parts[index]) for index in slots], [_word_key(chunk) for chunk in theirs],
        autojunk=False,
    )
    pairs = [
        (tag, slot, ocr_word)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes() if i2 - i1 == j2 - j1
        for slot, ocr_word in zip(slots[i1:i2], theirs[j1:j2])
    ]
    for _, slot, ocr_word in pairs:
        _learn_mark_glyphs(parts[slot], ocr_word, learned.votes)
    changed = set()
    for slot in slots:
        if (word := _decoded_word(parts[slot], learned.votes)) is not None:
            parts[slot] = word
            changed.add(slot)
            core = _split_word(word)[1]
            learned.spellings[fold(core)][core.lower()] += 1
    for slot in slots:
        if slot not in changed and _looks_mismapped(parts[slot]):
            if (word := _remembered_word(parts[slot], learned.spellings)) is not None:
                parts[slot] = word
                changed.add(slot)
    # OCR đọc ra đúng chữ gốc thì chữ gốc đúng: không đè bằng cách sửa đã học — cùng chuỗi "dẫn" ở font
    # thân bài là "dân", ở font tiêu đề lại đúng là "dẫn".
    confirmed = {slot for _, slot, ocr_word in pairs if _split_word(ocr_word)[1] == _split_word(parts[slot])[1]}
    for tag, slot, ocr_word in pairs:
        if slot not in changed and (word := _patched_word(parts[slot], ocr_word, same_key=tag == "equal")):
            learned.fixes[_raw_core(parts[slot]).lower()][_split_word(word)[1].lower()] += 1
            parts[slot] = word
            changed.add(slot)
    for slot in slots:
        if slot in changed or slot in confirmed:
            continue
        known = learned.fixes.get(_raw_core(parts[slot]).lower())
        if known and len(known) == 1:
            lead, core, trail = _split_word(parts[slot])
            word = next(iter(known))
            if core.isupper() and len(core) > 1:
                word = word.upper()
            elif core[:1].isupper():
                word = word[:1].upper() + word[1:]
            parts[slot] = lead + word + trail
            changed.add(slot)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "replace" and i2 - i1 != j2 - j1 and any(_looks_mismapped(parts[s]) for s in slots[i1:i2]):
            # Lệch số từ (từ bị tách hoặc dính) mà còn glyph rác chưa giải được: thay cả cụm bằng bản OCR.
            parts[slots[i1]] = " ".join(theirs[j1:j2])
            for index in range(slots[i1] + 1, slots[i2 - 1] + 1):
                parts[index] = "\n" * parts[index].count("\n")  # giữ khung dòng cho bước đặt tiêu đề/bảng
            changed.update(slots[i1:i2])
    return "".join(parts), len(changed)  # glyph chưa giải giữ lại cho `_finish_glyphs` cuối tài liệu


def _finish_glyphs(text: str, learned: _GlyphLearning) -> str:
    """Lượt cuối, sau khi đọc hết tài liệu: giải nốt glyph rác bằng mọi thứ đã học — trang đầu (thường là
    trang bìa, ít mẫu) cũng hưởng phiếu học ở trang sau — rồi bỏ phần không giải được. Chỉ đụng từ còn
    glyph rác: từ đã giải/vá không còn là chuỗi glyph gốc, sửa theo `fixes` nữa là sửa nhầm."""

    def finish(match: re.Match) -> str:
        chunk = match.group()
        if not _GLYPH_TOKEN_RE.search(chunk):
            return chunk
        word = _decoded_word(chunk, learned.votes) or _remembered_word(chunk, learned.spellings) or chunk
        return _GLYPH_TOKEN_RE.sub("", word)

    return re.sub(r"\S+", finish, text)


def _ocr_only_lines(text: str, ocr: str) -> str:
    """Dòng OCR mà lớp chữ không có — chữ nằm trong ảnh (logo, con dấu, sơ đồ chụp). Trang hybrid chỉ nối
    những dòng này chứ không nối cả trang OCR, để phần chữ trùng không vào kho hai lần."""
    ours = [key for key in (_word_key(word) for word in text.split()) if key]
    lines = [[word for word in line.split() if _word_key(word)] for line in ocr.splitlines()]
    owner = [index for index, line in enumerate(lines) for _ in line]
    matcher = difflib.SequenceMatcher(None, ours, [_word_key(word) for line in lines for word in line], autojunk=False)
    matched = Counter(owner[j] for block in matcher.get_matching_blocks() for j in range(block.b, block.b + block.size))
    return "\n".join(
        " ".join(line) for index, line in enumerate(lines) if line and matched[index] < 0.5 * len(line)
    )


def _ocr_replaces_native(native: str, ocr_text: str) -> bool:
    """Thay CẢ trang bằng OCR chỉ khi lớp chữ vô dụng: vỡ vụn, hoặc mất sạch dấu mà OCR còn dấu.
    Lỗi lẻ tẻ (map sai vài glyph) thì vá từng từ bằng `_patch_with_ocr`."""
    if len(ocr_text.strip()) < 0.5 * len(native.strip()):
        return False  # OCR cụt lủn thì không thay
    if not _passes_vietnamese_gate(native) and _passes_vietnamese_gate(ocr_text):
        return True
    return (
        _fragmentation_rate(native) > _FRAG_MARGIN
        and _structural_score(ocr_text) + 0.02 < _structural_score(native)
    )


# ---- Ráp Markdown (Bước 5) + entry chính ----


PROOFREAD_SYSTEM = (
    "Bạn soát lỗi dấu thanh và dấu chữ tiếng Việt trong văn bản OCR. "
    "Chỉ được sửa dấu (sắc huyền hỏi ngã nặng, â ă ê ô ơ ư đ): "
    "văn bản trả về sau khi bỏ hết dấu phải GIỐNG HỆT văn bản gốc, từng từ, "
    "từng thứ tự. Không thêm, bớt, thay từ; không giải thích. "
    "Chỉ trả về văn bản đã sửa, giữ nguyên xuống dòng."
)


_SENTENCE_BOUNDARY = re.compile(r"(\n\s*\n|(?<=[.!?…:;])\s+)")
PROOFREAD_WORKERS = 16  # câu độc lập, chờ mạng chứ không tốn CPU: 8 → 16 thì c15 17.7s → 9.6s, không lỗi rate limit
# Một pool cho cả tiến trình: mọi trang, mọi lượt nhập cùng chia chỗ gọi LLM — chạy các trang song
# song mà không nhân số request đồng thời lên theo số trang (dễ dính rate limit của nhà cung cấp).
_PROOFREAD_POOL = ThreadPoolExecutor(max_workers=PROOFREAD_WORKERS, thread_name_prefix="proofread")


def _proofread_segment(llm: Any, segment: str) -> str | None:
    """Một đoạn văn: chỉ nhận bản sửa khi fold giống hệt (không thêm/bớt từ)."""
    answer = llm.invoke([
        {"role": "system", "content": PROOFREAD_SYSTEM},
        {"role": "user", "content": segment},
    ])
    content = answer.content
    fixed = content if isinstance(content, str) else "".join(
        block.get("text", "") for block in content if isinstance(block, dict)
    )
    fixed = fixed.strip()
    if not fixed or fold(fixed) != fold(segment.strip()):
        logger.info("pdf_proofread_rejected")
        return None
    return fixed


def proofread_marks(text: str) -> str | None:
    """LLM sửa dấu tiếng Việt theo từng câu, trả None khi không sửa được gì.

    An toàn theo cấu trúc: mỗi câu chỉ nhận bản sửa khi fold (bỏ dấu) của nó
    giống hệt bản gốc — LLM không thể bịa thêm/bớt từ mà qua được cổng này.
    Câu nát quá thì giữ nguyên câu đó chứ không bỏ cả trang. Lỗi gì cũng giữ gốc.
    """
    stripped = (text or "").strip()
    if len(stripped) < 50:
        return None
    try:
        from backend.services.shared.llm import get_llm

        llm = get_llm("small")
    except Exception:
        logger.warning("pdf_proofread_unavailable", exc_info=True)
        return None
    parts = _SENTENCE_BOUNDARY.split(stripped)

    def fix(part: str) -> str | None:
        if len(part.strip()) < 50:
            return None
        try:
            return _proofread_segment(llm, part)
        except Exception:
            logger.warning("pdf_proofread_unavailable", exc_info=True)
            return None  # câu lỗi giữ nguyên, câu khác vẫn được sửa

    fixes = list(_PROOFREAD_POOL.map(fix, parts[::2]))  # chỉ số lẻ là khoảng trắng/ngắt đoạn giữa các câu
    out, changed = list(parts), False
    for slot, fixed in zip(range(0, len(parts), 2), fixes, strict=True):
        if fixed is not None and fixed != parts[slot].strip():
            out[slot], changed = fixed, True
    return "".join(out) if changed else None


def _tables_to_markdown(tables: list[list[list[str]]]) -> str:
    blocks = []
    for rows in tables:
        width = max(len(row) for row in rows)
        padded = [row + [""] * (width - len(row)) for row in rows]
        header, body = padded[0], padded[1:]
        blocks.append("\n".join([
            "| " + " | ".join(header) + " |",
            "| " + " | ".join("---" for _ in header) + " |",
            *["| " + " | ".join(row) + " |" for row in body],
        ]))
    return "\n\n".join(blocks)


def _page_block(report: PageReport, source: str, total: int) -> str:
    """Một trang thành Markdown: marker nguồn + text (tiêu đề, bảng đã nằm đúng chỗ trong text)."""
    marker = f"<!-- source: {source} | page {report.index + 1}/{total} | method: {report.kind}"
    if report.warnings:
        marker += f" | warnings: {','.join(report.warnings)}"
    marker += " -->"
    parts = [marker]
    if report.text.strip():
        parts.append(report.text.strip())
    return "\n\n".join(parts)


def extract_pdf_markdown(
    data: bytes, filename: str, *, proofread: bool = False, max_pages: int | None = None
) -> PdfMarkdown:
    """Pipeline PDF 5 bước cho kho tri thức. Bước 1 (lưu nguyên bản) do
    knowledge_uploads.body đảm nhận trước khi tới đây.

    Trả Markdown giữ số trang, tiêu đề, nguồn từng trang + báo cáo từng trang
    (đọc bằng gì, cảnh báo gì) để HR đối chiếu trước khi chunking.
    `proofread=True` cho LLM sửa dấu các trang OCR hoặc đã vá bằng chữ OCR (giữ nguyên khi LLM bịa từ).
    `max_pages` chỉ đọc vài trang đầu (xem trước): PDF scan không phải OCR cả tài liệu để đoán tên.
    """
    if not data or len(data) > get_settings().intake_max_file_bytes:
        raise InvalidInputError("Tệp rỗng hoặc vượt quá giới hạn dung lượng")
    try:
        reader = PdfReader(io.BytesIO(data))
        count = len(reader.pages)
    except Exception as exc:
        raise InvalidInputError("Tệp không phải PDF hợp lệ") from exc
    if count > get_settings().max_pdf_pages:
        raise InvalidInputError(f"PDF vượt quá {get_settings().max_pdf_pages} trang")
    try:
        import pdfplumber

        plumber = pdfplumber.open(io.BytesIO(data))
    except Exception:
        plumber = None
    source = Path(filename).name
    reports: list[PageReport] = []
    blocks: list[str] = []
    settings = get_settings()
    min_native_chars, min_confidence = settings.pdf_min_native_chars, settings.pdf_ocr_min_confidence
    ocr_languages, ocr_fallback = _ocr_languages()
    learned = _GlyphLearning()
    digest = hashlib.sha256(data).hexdigest()
    pending: list[tuple] = []  # trang đã đọc, chờ lượt giải glyph cuối tài liệu
    try:
        # Lượt 1: dò từng trang (rẻ) để biết CHÍNH XÁC trang nào cần OCR; lượt 2 làm phần còn lại.
        probes = []
        for index in range(count if max_pages is None else min(count, max_pages)):
            try:
                pypdf_text = reader.pages[index].extract_text() or ""
            except Exception:
                pypdf_text = ""
            plumber_page, plumber_text, image_count = None, "", 0
            if plumber is not None:
                try:
                    plumber_page = plumber.pages[index]
                    plumber_text = plumber_page.extract_text() or ""
                    image_count = _page_image_count(plumber_page)
                except Exception:
                    logger.warning("pdf_page_probe_failed", extra={"page": index + 1})
            native = unicodedata.normalize("NFC", _native_candidates(pypdf_text, plumber_text))
            kind, warnings = inspect_page(native, image_count)
            # Dấu vẽ rời map thành dấu cách/"&" (c01) không để lại chữ ký nào trong text: chỉ hình học thấy.
            detached = 0
            if plumber_page is not None:
                try:
                    detached = _detached_mark_count(plumber_page)
                except Exception:
                    logger.warning("pdf_mark_probe_failed", extra={"page": index + 1})
            if detached >= _MIN_DETACHED_MARKS:
                warnings.append("detached_marks")
            native_issues = bool(len(native.strip()) >= min_native_chars
                                 and (_page_text_issues(native) or detached >= _MIN_DETACHED_MARKS))
            probes.append((index, plumber_page, plumber_text, pypdf_text, native, kind, warnings, native_issues))
        ocr_results = _ocr_pages(data, digest, [
            index for index, _, _, _, _, kind, _, native_issues in probes if kind in ("ocr", "hybrid") or native_issues
        ], ocr_languages)
        for index, plumber_page, plumber_text, pypdf_text, native, kind, warnings, native_issues in probes:
            text, tables, patched = native, [], 0
            # Khung dòng của pdfplumber (tiêu đề, bảng, đánh dấu glyph) chỉ áp được khi text lấy từ nó.
            from_plumber = plumber_page is not None and native == unicodedata.normalize("NFC", plumber_text)
            if kind in ("ocr", "hybrid") or native_issues:
                ocr_text, confidence = ocr_results[index]
                if ocr_fallback:
                    warnings.append("ocr_vie_unavailable_fallback_eng")
                if confidence < min_confidence:
                    warnings.append("ocr_low_confidence")
                if kind == "ocr":
                    if not ocr_text.strip():
                        warnings.append("blank_page")
                    text = ocr_text
                elif native_issues and _ocr_replaces_native(native, ocr_text):
                    text, kind = ocr_text, "ocr"
                    warnings.append("native_text_garbled")
                else:
                    if native_issues and ocr_text.strip():
                        layer = native
                        if from_plumber:
                            try:
                                layer = unicodedata.normalize("NFC", extract_text(_tagged_chars(plumber_page, learned.marks)))
                            except Exception:
                                logger.warning("pdf_mark_tagging_failed", extra={"page": index + 1})
                        text, patched = _patch_with_ocr(layer, ocr_text, learned)
                        if patched:
                            warnings.append(f"native_patched:{patched}")
                    if kind == "hybrid" and ocr_text.strip():
                        if _structural_score(ocr_text) > 0.08:
                            warnings.append("ocr_noisy_dropped")
                        elif extra := _ocr_only_lines(text, ocr_text):
                            text = text + "\n\n" + extra
                            warnings.append("ocr_image_text")
                        else:
                            warnings.append("ocr_agrees_with_parser")
            # Chỉ đo thứ tự đọc của lớp chữ khi còn dùng nó: trang đã thay bằng OCR thì cảnh báo
            # này nói về text đã bỏ đi, chỉ gây nhiễu.
            if plumber_page is not None and kind != "ocr" and not _reading_order_ok(plumber_page, native):
                warnings.append("reading_order_suspect")
            if kind == "parser" and plumber_page is None and not pypdf_text:
                warnings.append("no_text_layer")
            found = 0
            if from_plumber and kind != "ocr":  # trang thay bằng OCR: bảng/tiêu đề của lớp chữ không còn khớp
                try:
                    tables, table_warnings = _page_tables(
                        plumber_page, _tagged_chars(plumber_page, learned.marks), learned
                    )
                    warnings.extend(w for w in table_warnings if w not in warnings)
                    found = len(tables)
                    text, tables = _structured_text(text, _line_layout(plumber_page), tables)
                except Exception:
                    logger.warning("pdf_layout_failed", extra={"page": index + 1})
            pending.append((index, kind, text, warnings, found, [rows for _, _, rows in tables], patched))
    finally:
        if plumber is not None:
            plumber.close()
    finished = []
    for index, kind, text, warnings, found, leftover, patched in pending:
        if kind != "ocr":
            text = _finish_glyphs(text, learned)
            leftover = [[[_finish_glyphs(cell, learned) for cell in row] for row in rows] for rows in leftover]
        finished.append((index, kind, text, warnings, found, leftover, patched))
    # Proofread các trang cùng lúc (trước đây từng trang một: c01 ~19s chờ LLM). Luồng ở đây chỉ chờ;
    # số request LLM đồng thời vẫn do `_PROOFREAD_POOL` giới hạn.
    wanted = [proofread and (kind == "ocr" or patched) for _, kind, *_, patched in finished]  # vá từ OCR cũng rớt dấu
    fixes: list[str | None] = [None] * len(finished)
    if any(wanted):
        with ThreadPoolExecutor(max_workers=min(16, sum(wanted))) as pages:
            fixes = list(pages.map(lambda page, want: proofread_marks(page[2]) if want else None, finished, wanted))
    for (index, kind, text, warnings, found, leftover, patched), fixed in zip(finished, fixes, strict=True):
        if fixed is not None and fixed != text:
            text = fixed
            warnings.append("proofread_applied")
        report = PageReport(index=index, kind=kind, chars=len(text.strip()), text=text,
                            warnings=warnings, tables=found)
        reports.append(report)
        block = _page_block(report, source, count)
        if leftover:  # không đặt được vào đúng dòng thì để cuối trang
            block += "\n\n" + _tables_to_markdown(leftover)
        blocks.append(block)
    markdown = unicodedata.normalize("NFC", "\n\n---\n\n".join(blocks)).strip()
    if not _passes_vietnamese_gate(" ".join(blocks)):
        raise InvalidInputError(
            "PDF này đọc lên bị vỡ chữ/mất dấu tiếng Việt (kiểm tra bản xem trước) — "
            "hãy tải lên bản DOCX, MD hoặc TXT để giữ đúng nội dung quy định."
        )
    content_pages = [report for report in reports if report.chars >= min_native_chars]
    if content_pages and all(
        _fragmentation_rate(report.text) > _PDF_MAX_FRAG_RATIO for report in content_pages
    ):
        # Chữ vỡ vụn khắp các trang thì vô dụng cho trích xuất (câu trích không bao giờ
        # khớp) — chặn chứ không cho text nát vào kho.
        raise InvalidInputError(
            "PDF này đọc lên bị vỡ chữ/mất dấu tiếng Việt (kiểm tra bản xem trước) — "
            "hãy tải lên bản DOCX, MD hoặc TXT để giữ đúng nội dung quy định."
        )
    return PdfMarkdown(markdown=markdown, pages=reports, source=source)


# ---- Định dạng khác: ZIP, DOC, DOCX (giữ nguyên) ----


def extract_archive(data: bytes) -> tuple[list[tuple[str, bytes]], list[str]]:
    """(tệp đọc được, tên các tệp bỏ qua) trong một ZIP, không ghi đường dẫn nào ra đĩa.

    Từ chối cả ZIP khi gặp traversal, tệp mã hoá, ZIP lồng, quá cỡ hay tỷ lệ nén bất thường —
    đó là dấu hiệu tấn công, không phải chuyện định dạng.

    Riêng ĐỊNH DẠNG chưa hỗ trợ (.xls đời cũ) thì bỏ qua từng tệp chứ không chặn cả ZIP:
    thư mục xuất từ hệ văn thư gần như luôn lẫn vài tệp như vậy, và bắt HR tự lọc tay một thư
    mục 50 tệp là cách chắc chắn để không ai dùng ZIP nữa. Bù lại, danh sách bỏ qua phải đi
    ngược lên tận giao diện và vào audit_log — bỏ qua im lặng mới là cái nguy hiểm.
    """
    if not data or len(data) > get_settings().intake_max_file_bytes:
        raise InvalidInputError("Tệp ZIP rỗng hoặc vượt quá giới hạn tải lên")
    limits = get_settings()
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        entries = [item for item in archive.infolist() if not item.is_dir()]
    except (zipfile.BadZipFile, OSError) as exc:
        raise InvalidInputError("Tệp không phải ZIP hợp lệ") from exc
    if not entries or len(entries) > limits.max_archive_files:
        raise InvalidInputError(f"ZIP phải có từ 1 đến {limits.max_archive_files} tệp")
    total = 0
    supported = []
    unsupported = []
    for item in entries:
        path = Path(item.filename)
        suffix = path.suffix.lower()
        if path.is_absolute() or ".." in path.parts or "\\" in item.filename or item.flag_bits & 1:
            raise InvalidInputError("ZIP chứa đường dẫn không an toàn hoặc tệp được mã hóa")
        if suffix == ".zip":
            raise InvalidInputError("Không hỗ trợ ZIP lồng nhau")
        total += item.file_size
        if item.file_size > limits.max_archive_member_bytes or total > limits.max_archive_bytes:
            raise InvalidInputError("ZIP vượt quá giới hạn giải nén")
        if item.file_size and item.file_size / max(item.compress_size, 1) > 200:
            raise InvalidInputError("ZIP có tỷ lệ nén bất thường, từ chối để bảo vệ hệ thống")
        if suffix not in ALLOWED:
            unsupported.append(item.filename)
            continue
        try:
            content = archive.read(item)
        except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
            raise InvalidInputError(f"Không đọc được {item.filename} trong ZIP") from exc
        supported.append((item.filename, content))
    if not supported:
        names = ", ".join(unsupported[:5]) or "không tệp nào"
        raise InvalidInputError(
            f"ZIP không có tệp nào đọc được ({names}). Cần PDF có lớp chữ, DOC, DOCX, MD hoặc TXT."
        )
    return supported, unsupported


def _doc_text(data: bytes) -> str:
    if not data.startswith(DOC_SIGNATURE):
        raise InvalidInputError("Tệp DOC không hợp lệ hoặc không phải Word 97–2003")
    if sys.platform == "darwin":
        command = ["/usr/bin/textutil", "-convert", "txt", "-stdin", "-stdout", "-format", "doc"]
        try:
            result = subprocess.run(command, input=data, capture_output=True, timeout=60, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise InvalidInputError("Không đọc được tệp DOC") from exc
        if result.returncode:
            raise InvalidInputError("Không đọc được tệp DOC")
        return result.stdout.decode("utf-8")

    converter = shutil.which("soffice") or shutil.which("libreoffice")
    if not converter:
        raise InvalidInputError("Máy chủ chưa cài LibreOffice để đọc tệp DOC")
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "source.doc"
        output_dir = Path(directory) / "out"
        output_dir.mkdir()
        source.write_bytes(data)
        profile = (Path(directory) / "profile").as_uri()
        command = [converter, f"-env:UserInstallation={profile}", "--headless", "--norestore",
                   "--convert-to", "docx", "--outdir", str(output_dir), str(source)]
        try:
            result = subprocess.run(command, capture_output=True, timeout=60, check=False)
            if result.returncode or not (output_dir / "source.docx").is_file():
                raise InvalidInputError("Không đọc được tệp DOC")
            return _docx_text((output_dir / "source.docx").read_bytes())
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise InvalidInputError("Không đọc được tệp DOC") from exc


def extract_document(filename: str, data: bytes, *, proofread: bool = False, max_pages: int | None = None) -> str:
    """Text/Markdown để chunking. PDF đi pipeline 5 bước → Markdown giữ số trang,
    tiêu đề, nguồn (`extract_pdf_markdown`); loại khác giữ nguyên như cũ."""
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED:
        raise InvalidInputError("Chỉ hỗ trợ PDF, DOC, DOCX, MD hoặc TXT")
    if not data or len(data) > get_settings().intake_max_file_bytes:
        raise InvalidInputError("Tệp rỗng hoặc vượt quá giới hạn dung lượng")
    try:
        if suffix == ".pdf":
            content = extract_pdf_markdown(data, filename, proofread=proofread, max_pages=max_pages).markdown
        elif suffix == ".docx":
            content = _docx_text(data)
        elif suffix == ".doc":
            content = _doc_text(data)
        else:
            content = data.decode("utf-8-sig")
    except InvalidInputError:
        raise
    except Exception as exc:
        raise InvalidInputError("Không trích xuất được văn bản; tệp có thể hỏng hoặc cần OCR") from exc
    visible = re.sub(r"<!--.*?-->", "", content, flags=re.DOTALL)
    if len(visible.strip()) < 80:
        raise InvalidInputError("Không đủ văn bản để lập chỉ mục; kiểm tra tệp scan")
    return content
