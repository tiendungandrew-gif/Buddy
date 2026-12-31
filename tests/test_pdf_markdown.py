"""Pipeline PDF 5 bước: kiểm tra từng trang → parser/OCR/kết hợp → Markdown trung gian."""

import pytest

from backend.services.pipeline import extract as pdf


def _page_text(n=60):
    return ("Nội dung quy định nội bộ áp dụng cho nhân viên mới trong thời gian thử việc. " * n).strip()


def test_inspect_page_parser_for_clean_text_without_images():
    kind, warnings = pdf.inspect_page(_page_text(), 0)
    assert (kind, warnings) == ("parser", [])


def test_inspect_page_ocr_for_scan_or_sparse_text_with_images():
    assert pdf.inspect_page("", 2) == ("ocr", ["no_native_text"])
    kind, warnings = pdf.inspect_page("vài chữ", 1)
    assert kind == "ocr" and "sparse_native_text" in warnings


def test_inspect_page_blank_without_images_is_parser():
    assert pdf.inspect_page("   ", 0) == ("parser", ["blank_page"])


def test_inspect_page_hybrid_for_text_plus_images():
    kind, warnings = pdf.inspect_page(_page_text(), 3)
    assert kind == "hybrid" and warnings == []


def test_inspect_page_flags_broken_text_layer():
    kind, warnings = pdf.inspect_page("điê2u d ng th c t p " * 10, 0)
    assert kind == "parser" and set(warnings) >= {"suspect_tokens", "fragmented_words"}


def test_native_candidates_prefers_clean_engine():
    assert pdf._native_candidates("", "có chữ") == "có chữ"
    assert pdf._native_candidates("có chữ", "") == "có chữ"
    assert pdf._native_candidates("điê2u d ng " * 20, _page_text(2)) == _page_text(2)


# Trích nguyên văn trang 1 mẫu AK-C02 (eval/datasets/pdf-extract): pypdf vỡ từ và đẩy glyph rớt
# xuống cuối dòng; pdfplumber nguyên từ nhưng map sai vài dấu ("vê2", "lâ2n").
C02_PYPDF = (
    "Đi làm đúng gi , không vê2 s m. Đi mu n quá ờ ớ ộ 15 phút mà không báo tr c đ c ghi m t l â2n ướ ượ ộ\n"
    "vi ph m gi  giâ5c và tr  2 đi m thi đua tháng đó. T  ạ ờ ừ ể ừ 03 lầ\x1fn vi ph m trong m t thángạ ộ , \n"
    "tr ng khoa nh ắ5c nh  bắ2ng vắn b n. Đi mu n có báo tr c vì lý do chính đáng (tai n n, ô5m ưở ở ả ộ ướ ạ\n"
    "đ t xuâ5t, con nh  ô5m) không tính vi ph m khi tr ng khoa xác nh n.ộ ỏ ạ ưở ậ"
)
C02_PLUMBER = (
    "Đi làm đúng giờ, không vê2 sớm. Đi muộn quá 15 phút mà không báo trước được ghi một lâ2n\n"
    "vi phạm giờ giâ5c và trừ 2 điểm thi đua tháng đó. Từ 03 lầ(cid:31)n vi phạm trong một tháng,\n"
    "trưởng khoa nhắ5c nhở bắ2ng vắn bản. Đi muộn có báo trước vì lý do chính đáng (tai nạn, ô5m\n"
    "đột xuâ5t, con nhỏ ô5m) không tính vi phạm khi trưởng khoa xác nhận."
)
# OCR cùng đoạn: đúng từ nhưng rớt dấu xếp chồng ("giác", "lân") và cả dấu chữ thường ("Di", "6m").
C02_OCR = (
    "Đi làm đúng giờ, không về sớm. Đi muộn quá 15 phút mà không báo trước được ghi một lần\n"
    "vi phạm giờ giác và trừ 2 điểm thi đua tháng đó. Từ 03 lân vi phạm trong một tháng,\n"
    "trưởng khoa nhac nhở bang văn bản. Di muộn có báo trước vì lý do chính đáng (tai nạn, 6m\n"
    "đột xuất, con nhỏ 6m) không tính vi phạm khi trưởng khoa xác nhận."
)


def test_native_candidates_prefers_intact_words_over_fewer_suspect_tokens():
    """Hồi quy AK-C02: bản vỡ từ có tỷ lệ token dị dạng THẤP hơn (vỡ từ đẻ thêm token làm loãng
    mẫu số) — xét dị dạng trước là chọn nhầm bản nát."""
    assert pdf._sus_token_rate(C02_PYPDF) < pdf._sus_token_rate(C02_PLUMBER)
    assert pdf._fragmentation_rate(C02_PYPDF) > pdf._fragmentation_rate(C02_PLUMBER) + pdf._FRAG_MARGIN
    assert pdf._native_candidates(C02_PYPDF, C02_PLUMBER) == C02_PLUMBER


def test_unmapped_glyphs_are_flagged_in_both_engine_spellings():
    """Glyph thiếu ToUnicode: pdfplumber in "(cid:31)", pypdf in mã điều khiển — đều là chữ bị mất."""
    assert "unmapped_glyphs" in pdf._page_text_issues(_page_text(2) + " lầ(cid:31)n")
    assert "unmapped_glyphs" in pdf._page_text_issues(_page_text(2) + " lầ\x1fn")
    assert "unmapped_glyphs" not in pdf._page_text_issues(_page_text(2) + "\n\tdòng mới\r\n")


@pytest.mark.parametrize(
    ("native", "ocr", "expected"),
    [
        ("vê2", "về", "về"),  # map sai glyph → tin OCR
        ("“Cấ,p", "Cap", "“Cap"),  # giữ dấu câu của text-layer
        ("phấn", "phân", "phân"),  # thanh thừa trên nguyên âm có mũ
        ("Đa", "Da", None),  # OCR rớt dấu → giữ text-layer
        ("quản", "quan", None),
        ("lầ(cid:31)n", "lân", None),  # glyph rơi: bản nhiều dấu hơn thắng
        ("nghê(cid:29)", "nghề", "nghề"),
        ("gì", "øì", None),  # khác chữ mà text-layer lành lặn → giữ
    ],
)
def test_patched_word_only_trusts_ocr_on_evidence(native, ocr, expected):
    same_key = pdf._word_key(native) == pdf._word_key(ocr)
    assert pdf._patched_word(native, ocr, same_key) == expected


def test_patch_decodes_mark_glyphs_learned_from_the_document():
    """Hồi quy AK-C02: "vê2"/"về" dạy rằng "2" là huyền, "giâ5c"/"giác" dạy "5" là sắc → giải được cả
    chỗ OCR đọc sai ("bắ2ng"/"bang" → "bằng", "ô5m"/"6m" → "ốm"). Chữ text-layer đúng mà OCR rớt dấu
    ("Đi"/"Di") vẫn giữ; khung dòng giữ nguyên. Kết quả phải khớp đáp án đọc từ ảnh trang."""
    learned = pdf._GlyphLearning()
    text, patched = pdf._patch_with_ocr(C02_PLUMBER, C02_OCR, learned)
    assert text == (
        "Đi làm đúng giờ, không về sớm. Đi muộn quá 15 phút mà không báo trước được ghi một lần\n"
        "vi phạm giờ giấc và trừ 2 điểm thi đua tháng đó. Từ 03 lần vi phạm trong một tháng,\n"
        "trưởng khoa nhắc nhở bằng văn bản. Đi muộn có báo trước vì lý do chính đáng (tai nạn, ốm\n"
        "đột xuất, con nhỏ ốm) không tính vi phạm khi trưởng khoa xác nhận."
    )
    assert patched == 10  # "lầ(cid:31)n" lấy lại "lần" đã giải ở "lâ2n" (chữ không đổi)
    # Phiếu cộng dồn sang trang sau: trang chỉ có "câ5m" (OCR "cầm" sai) vẫn giải được nhờ trang trước.
    assert pdf._patch_with_ocr("Nghiêm câ5m nhận tiền", "Nghiêm cầm nhận tiền", learned)[0] == "Nghiêm cấm nhận tiền"


def _mini_pdf(body_lines: list[str], encoding: str = "ascii") -> bytes:
    """PDF một trang thật tối thiểu (Helvetica) để test đường parser end-to-end."""
    content = b"".join(
        b"BT /F1 12 Tf 72 %d Td (%s) Tj ET\n" % (720 - i * 20, line.encode(encoding, errors="ignore"))
        for i, line in enumerate(body_lines)
    )
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n"
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    return out + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % xref


def test_markdown_keeps_page_source_method_and_heading():
    body = ["Noi quy lao dong", "Nhan vien " * 20]
    doc = pdf.extract_pdf_markdown(_mini_pdf(body), "noi-quy.pdf")
    assert len(doc.pages) == 1 and doc.pages[0].kind == "parser"
    assert "<!-- source: noi-quy.pdf | page 1/1 | method: parser -->" in doc.markdown
    assert "Nhan vien" in doc.markdown


def test_markdown_ocr_path_with_mocked_ocr(monkeypatch):
    from backend.services.pipeline import extract as mod

    monkeypatch.setattr(mod, "_render_page_png", lambda data, index: b"png")
    monkeypatch.setattr(mod, "_ocr_page_png", lambda png, languages="vie+eng": ("Van ban quet tu anh", 95.0))
    monkeypatch.setattr(mod, "_page_image_count", lambda page: 2)
    doc = pdf.extract_pdf_markdown(_mini_pdf([""]), "scan.pdf")
    assert doc.pages[0].kind == "ocr"
    assert "Van ban quet tu anh" in doc.markdown
    assert "method: ocr" in doc.markdown


def test_undecodable_glyph_reuses_the_spelling_solved_elsewhere():
    """Hồi quy AK-V03: "Bồ2i" in đậm ("2" chưa đủ phiếu, OCR đọc nhầm "Bồi") lấy lại "Bối" đã giải chắc
    từ "Bô,i" chữ thường cùng tài liệu — không tin chữ OCR."""
    native = "Khoa Cấ,p cứu, Khoa Cấ,p cứu. Bô,i cảnh và Bồ2i cảnh. Thiê2t bị _"
    ocr = "Khoa Cấp cứu, Khoa Cấp cứu. Bồi cảnh và Bồi cảnh. _ Thiết bị"
    text, _ = pdf._patch_with_ocr(native, ocr, pdf._GlyphLearning())
    assert text.startswith("Khoa Cấp cứu, Khoa Cấp cứu. Bối cảnh và Bối cảnh.")


def _char(text, x0, width, font="Caladea-Regular"):
    return {"text": text, "x0": x0, "x1": x0 + width, "top": 10, "bottom": 20, "doctop": 10, "upright": True,
            "fontname": font, "size": 10}


def test_mark_glyphs_are_tagged_by_geometry_and_font():
    """Hồi quy AK-V03: dấu sắc vẽ rời map thành "," cuối từ ("sô," là "số") — chỉ bề rộng 0 phân biệt được
    với dấu phẩy thật; cùng "1" mà chữ thường là huyền, chữ đậm là ngã ("nhiê1m") nên khóa theo font."""

    class Page:
        chars = [
            _char("s", 0, 5), _char("ô", 5, 5), _char(",", 9, 0), _char("2", 20, 5),  # "sô," = "số 2"
            _char("a", 40, 5), _char(",", 45, 2.5),  # dấu phẩy thật
            _char("ê", 60, 5), _char("1", 64, 0), _char("m", 65, 5),
            _char("ê", 80, 5, "Caladea-Bold"), _char("1", 84, 0, "Caladea-Bold"), _char("m", 85, 5, "Caladea-Bold"),
        ]

    marks = {}
    assert pdf.extract_text(pdf._tagged_chars(Page(), marks)) == "sô(mark:0) 2 a, ê(mark:1)m ê(mark:2)m"
    assert marks == {(",", "Caladea-Regular"): 0, ("1", "Caladea-Regular"): 1, ("1", "Caladea-Bold"): 2}
    learned = pdf._GlyphLearning()
    text, _ = pdf._patch_with_ocr("Cấ(mark:0)p cứu, Cấ(mark:0)p cứu, sô(mark:0) 2", "Cấp cứu, Cấp cứu, sô 2", learned)
    assert text == "Cấp cứu, Cấp cứu, số 2"


def _line_chars(words, top):
    """Ký tự của một dòng: mỗi (chữ, x0) đặt liền nhau, mỗi ký tự rộng 5pt."""
    out = []
    for word, x0 in words:
        for offset, letter in enumerate(word):
            out.append({**_char(letter, x0 + 5 * offset, 5), "top": top, "bottom": top + 10, "doctop": top})
    return out


def test_borderless_table_columns_rows_and_wrapped_cells():
    """Hồi quy AK-V03: bảng không kẻ viền. Dòng chỉ có chữ từ cột 2 là chữ xuống hàng trong ô → gộp
    vào hàng đang mở; ngay sau tiêu đề bảng thì là hàng mới (bảng nối từ trang trước)."""
    chars = (
        _line_chars([("Mức", 0), ("Tình", 100), ("Ví", 200)], 10)
        + _line_chars([("tính", 100), ("cao", 200)], 25)  # đuôi hàng từ trang trước
        + _line_chars([("1", 0), ("Đe", 100), ("Ngừng", 200)], 40)
        + _line_chars([("ngay", 100), ("thở", 200)], 55)
        + _line_chars([("2", 0), ("Nguy", 100), ("Đau", 200)], 70)
        + _line_chars([("•", 0), ("Bullet", 20)], 85)  # bullet sau bảng: một khoảng trống, không phải ô
    )
    [(top, bottom, rows)] = pdf._borderless_tables(chars)
    assert (top, bottom) == (10, 80)
    assert rows == [["Mức", "Tình", "Ví"], ["", "tính", "cao"], ["1", "Đe ngay", "Ngừng thở"], ["2", "Nguy", "Đau"]]


def test_structured_text_marks_headings_and_places_tables_in_line():
    """Tiêu đề gắn "#" vào đúng dòng (tiêu đề xuống dòng thì gộp), bảng thay các dòng của nó — không lặp chữ."""
    text = "Lộ trình hội nhập\nĐiều dưỡng\nĐoạn văn.\nMức A B\n1 x y\nKết."
    layout = [(0, 10, 1), (12, 20, 1), (30, 40, 0), (50, 60, 0), (62, 70, 0), (80, 90, 0)]
    tables = [(50, 70, [["Mức", "A", "B"], ["1", "x", "y"]])]
    structured, leftover = pdf._structured_text(text, layout, tables)
    assert structured == (
        "# Lộ trình hội nhập Điều dưỡng\n\nĐoạn văn.\n\n| Mức | A | B |\n| --- | --- | --- |\n| 1 | x | y |\n\nKết."
    )
    assert leftover == []
    assert pdf._structured_text("lệch khung", layout, tables) == ("lệch khung", tables)  # không đoán bừa


def test_hybrid_page_appends_only_text_found_in_images(monkeypatch):
    """Trang có ảnh: chỉ nối dòng OCR mà lớp chữ không có (chữ trong ảnh), không nối cả trang OCR."""
    from backend.services.pipeline import extract as mod

    native = _page_text(3)
    monkeypatch.setattr(mod, "_native_candidates", lambda a, b: native)
    monkeypatch.setattr(mod, "_page_image_count", lambda page: 1)
    monkeypatch.setattr(mod, "_render_page_png", lambda data, index: b"png")
    monkeypatch.setattr(mod, "_ocr_page_png", lambda png, languages=None: (native + "\nCON DẤU BỆNH VIỆN AN KHANG", 95.0))
    doc = pdf.extract_pdf_markdown(_mini_pdf(["x"]), "logo.pdf")
    assert "ocr_image_text" in doc.pages[0].warnings
    assert doc.markdown.count("CON DẤU BỆNH VIỆN AN KHANG") == 1
    assert doc.markdown.count(native.split(".")[0]) == 3  # câu lặp 3 lần trong bản gốc, không nhân đôi


def test_ocr_keeps_tesseract_reading_order(monkeypatch):
    """Hồi quy: khóa block là chuỗi, sort thì block "10" chen lên trước "2" — mục cuối trang nhảy lên giữa."""
    from types import SimpleNamespace

    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    rows = [f"5\t1\t{block}\t1\t1\t1\t0\t0\t9\t9\t95\t{word}" for block, word in ((1, "một"), (2, "hai"), (10, "mười"))]
    tsv = "\n".join([header, *rows]).encode()
    monkeypatch.setattr(pdf.shutil, "which", lambda name: "/usr/bin/tesseract")
    monkeypatch.setattr(pdf.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=tsv))
    assert pdf._ocr_page_png(b"png", "vie")[0] == "một\nhai\nmười"


def test_markdown_rejects_diacritic_stripped_pdf():
    from backend.exceptions import InvalidInputError
    from backend.services.pipeline.extract import _VI_EXTENDED_MARKS

    # Chữ ký mất dấu thật: còn dấu Latin-1 (à á â) mà hết dấu Việt mở rộng (ệ ộ).
    full = "Nội quy lao động của bệnh viện. Nhân viên mới phải hoàn thành đào tạo bắt buộc. " * 4
    stripped = "".join(ch for ch in full if ch not in _VI_EXTENDED_MARKS)
    assert stripped != full
    with pytest.raises(InvalidInputError, match="mất dấu"):
        pdf.extract_pdf_markdown(_mini_pdf([stripped], encoding="latin-1"), "hong.pdf")


def test_heading_title_skips_pdf_source_markers():
    from backend.services.knowledge.preview import heading_title

    text = "<!-- source: x.pdf | page 1/2 | method: parser -->\n\nQuy che dao tao"
    assert heading_title(text, "fallback") == "Quy che dao tao"


class _FakeAnswer:
    def __init__(self, content):
        self.content = content


class _FakeChat:
    def __init__(self, reply=None, error=None):
        self.reply = reply
        self.error = error

    def invoke(self, messages):
        if self.error is not None:
            raise self.error
        return _FakeAnswer(self.reply)


def _patch_llm(monkeypatch, reply=None, error=None):
    from backend.services.shared import llm as llm_module

    monkeypatch.setattr(llm_module, "get_llm", lambda tier="small": _FakeChat(reply, error))


def test_proofread_applies_mark_only_fixes(monkeypatch):
    from backend.services.pipeline.extract import proofread_marks

    garbled = "Nghiêm cầm nhận tiền, quà biều của người bệnh " * 3
    _patch_llm(monkeypatch, "Nghiêm cấm nhận tiền, quà biếu của người bệnh " * 3)
    assert proofread_marks(garbled) == ("Nghiêm cấm nhận tiền, quà biếu của người bệnh " * 3).strip()


def test_proofread_rejects_word_changes_and_errors(monkeypatch):
    from backend.services.pipeline.extract import proofread_marks

    garbled = "Nghiêm cầm nhận tiền, quà biều của người bệnh " * 3
    _patch_llm(monkeypatch, "Nghiêm cấm nhận tiền bo cho bác sĩ " * 3)  # đổi từ → loại
    assert proofread_marks(garbled) is None
    _patch_llm(monkeypatch, error=RuntimeError("llm chết"))
    assert proofread_marks(garbled) is None
    _patch_llm(monkeypatch, "x")
    assert proofread_marks("ngắn") is None  # quá ngắn thì khỏi gọi cho tốn tiền


def test_proofread_fixes_salvageable_sentences_and_keeps_hopeless_ones(monkeypatch):
    from backend.services.pipeline.extract import proofread_marks

    salvageable = "Nghiêm cầm nhận tiền, quà biều của người bệnh và người nhà dưới mọi hình thức. "
    hopeless = "d i m i hình th c không thê đoán được nghĩa vì nát quá nhiều. "
    calls = []

    class _Chat:
        def invoke(self, messages):
            user_text = messages[1]["content"] if isinstance(messages, list) else messages["content"]
            calls.append(user_text)  # câu gọi song song: đọc câu của chính lượt này, không phải calls[-1]
            if "d i m i" in user_text:
                return _FakeAnswer("để miễn hình thức không thể đoán.")  # bịa từ → phải loại
            return _FakeAnswer(user_text.replace("cầm", "cấm").replace("biều", "biếu"))

    from backend.services.shared import llm as llm_module

    monkeypatch.setattr(llm_module, "get_llm", lambda tier="small": _Chat())
    fixed = proofread_marks(salvageable + hopeless)
    assert fixed is not None and "Nghiêm cấm nhận tiền, quà biếu của người bệnh và người nhà" in fixed
    assert "d i m i hình th c không thê đoán" in fixed  # câu nát giữ nguyên
    assert len(calls) == 2  # mỗi câu một lần gọi


def test_proofread_wiring_marks_pages(monkeypatch):
    from backend.services.pipeline import extract as mod

    monkeypatch.setattr(mod, "_native_candidates", lambda a, b: GARBLED_NATIVE)
    monkeypatch.setattr(mod, "_page_image_count", lambda page: 0)
    monkeypatch.setattr(mod, "_render_page_png", lambda data, index: b"png")
    monkeypatch.setattr(mod, "_ocr_page_png", lambda png, languages=None: (CLEAN_OCR, 95.0))
    monkeypatch.setattr(mod, "proofread_marks", lambda text: CLEAN_OCR.replace("Điều", "ĐIỀU"))
    doc = pdf.extract_pdf_markdown(_mini_pdf(["x"]), "hong.pdf", proofread=True)
    assert "proofread_applied" in doc.pages[0].warnings
    doc_plain = pdf.extract_pdf_markdown(_mini_pdf(["x"]), "hong.pdf")
    assert "proofread_applied" not in doc_plain.pages[0].warnings


GARBLED_NATIVE = " ".join(["điê2u d ng th c t p trong ngày đầ2u"] * 12)
CLEAN_OCR = " ".join(["Điều dưỡng thực tập trong ngày đầu"] * 12)


def test_garbled_native_is_replaced_by_clean_ocr(monkeypatch):
    from backend.services.pipeline import extract as mod

    monkeypatch.setattr(mod, "_native_candidates", lambda a, b: GARBLED_NATIVE)
    monkeypatch.setattr(mod, "_page_image_count", lambda page: 0)
    monkeypatch.setattr(mod, "_render_page_png", lambda data, index: b"png")
    monkeypatch.setattr(mod, "_ocr_page_png", lambda png, languages="vie+eng": (CLEAN_OCR, 95.0))
    doc = pdf.extract_pdf_markdown(_mini_pdf(["x"]), "hong.pdf")
    assert doc.pages[0].kind == "ocr"
    assert "native_text_garbled" in doc.pages[0].warnings
    assert CLEAN_OCR.split()[0] in doc.markdown
    assert "điê2u" not in doc.markdown


def test_mismapped_native_is_patched_not_replaced(monkeypatch):
    """Lỗi font lẻ tẻ thì vá từng từ, giữ trang là parser; từ vá cũng được LLM soát dấu như trang OCR."""
    from backend.services.pipeline import extract as mod

    monkeypatch.setattr(mod, "_native_candidates", lambda a, b: C02_PLUMBER)
    monkeypatch.setattr(mod, "_page_image_count", lambda page: 0)
    monkeypatch.setattr(mod, "_render_page_png", lambda data, index: b"png")
    monkeypatch.setattr(mod, "_ocr_page_png", lambda png, languages=None: (C02_OCR, 95.0))
    monkeypatch.setattr(mod, "proofread_marks", lambda text: text.replace("Đi làm", "ĐI LÀM"))
    doc = pdf.extract_pdf_markdown(_mini_pdf(["x"]), "c02.pdf", proofread=True)
    page = doc.pages[0]
    assert page.kind == "parser" and "native_patched:10" in page.warnings
    assert "proofread_applied" in page.warnings and "ĐI LÀM" in doc.markdown


def test_reading_order_is_only_judged_on_the_kept_text_layer(monkeypatch):
    """Trang đã thay bằng OCR thì không cảnh báo thứ tự đọc của lớp chữ đã bỏ đi."""
    from backend.services.pipeline import extract as mod

    monkeypatch.setattr(mod, "_reading_order_ok", lambda page, text: False)
    monkeypatch.setattr(mod, "_native_candidates", lambda a, b: GARBLED_NATIVE)
    monkeypatch.setattr(mod, "_page_image_count", lambda page: 0)
    monkeypatch.setattr(mod, "_render_page_png", lambda data, index: b"png")
    monkeypatch.setattr(mod, "_ocr_page_png", lambda png, languages="vie+eng": (CLEAN_OCR, 95.0))
    doc = pdf.extract_pdf_markdown(_mini_pdf(["x"]), "hong.pdf")
    assert doc.pages[0].kind == "ocr" and "reading_order_suspect" not in doc.pages[0].warnings
    monkeypatch.setattr(mod, "_native_candidates", lambda a, b: _page_text())
    doc = pdf.extract_pdf_markdown(_mini_pdf(["x"]), "sach.pdf")
    assert doc.pages[0].kind == "parser" and "reading_order_suspect" in doc.pages[0].warnings


def test_clean_native_keeps_parker_and_drops_agreeing_ocr(monkeypatch):
    from backend.services.pipeline import extract as mod

    native = _page_text()
    monkeypatch.setattr(mod, "_native_candidates", lambda a, b: native)
    monkeypatch.setattr(mod, "_page_image_count", lambda page: 2)
    monkeypatch.setattr(mod, "_render_page_png", lambda data, index: b"png")
    monkeypatch.setattr(mod, "_ocr_page_png", lambda png, languages="vie+eng": (native, 95.0))
    doc = pdf.extract_pdf_markdown(_mini_pdf(["x"]), "sach.pdf")
    assert doc.pages[0].kind == "hybrid"
    assert "ocr_agrees_with_parser" in doc.pages[0].warnings
    assert doc.markdown.count(native.strip()) == 1  # không nhân đôi nội dung


def test_noisy_ocr_is_dropped_from_hybrid(monkeypatch):
    from backend.services.pipeline import extract as mod

    native = _page_text()
    monkeypatch.setattr(mod, "_native_candidates", lambda a, b: native)
    monkeypatch.setattr(mod, "_page_image_count", lambda page: 2)
    monkeypatch.setattr(mod, "_render_page_png", lambda data, index: b"png")
    monkeypatch.setattr(mod, "_ocr_page_png", lambda png, languages="vie+eng": ("điê2u " * 60, 40.0))
    doc = pdf.extract_pdf_markdown(_mini_pdf(["x"]), "sach.pdf")
    assert "ocr_noisy_dropped" in doc.pages[0].warnings
    assert "điê2u" not in doc.markdown


def test_same_pdf_is_not_ocred_twice(monkeypatch):
    """Xem trước rồi nhập cùng tệp: lần sau dùng lại OCR theo hash PDF."""
    from backend.services.pipeline import extract as mod

    calls = []
    monkeypatch.setattr(mod, "_page_image_count", lambda page: 2)
    monkeypatch.setattr(mod, "_render_page_png", lambda data, index: b"png")
    monkeypatch.setattr(mod, "_ocr_page_png", lambda png, languages=None: calls.append(png) or ("Van ban quet", 95.0))
    data = _mini_pdf([""])
    first = pdf.extract_pdf_markdown(data, "scan.pdf")
    second = pdf.extract_pdf_markdown(data, "scan.pdf")
    assert len(calls) == 1 and first.markdown == second.markdown
    pdf.extract_pdf_markdown(_mini_pdf(["khac"]), "scan.pdf")
    assert len(calls) == 2  # tệp khác thì OCR thật


def test_zero_width_space_glyph_is_a_mark_and_flags_the_page():
    """Hồi quy AK-C01: dấu sắc vẽ rời map thành DẤU CÁCH ("đô c" là "đốc") hay "&" — text không để lại chữ
    ký nào, chỉ bề rộng 0 nhận ra; dấu cách thật có bề rộng nên không bị tính."""

    class Page:
        chars = [_char("đ", 0, 5), _char("ô", 5, 5), _char(" ", 10, 0), _char("c", 10, 5),
                 _char(" ", 15, 3), _char("x", 18, 5), _char("&", 23, 0)]

    assert pdf._detached_mark_count(Page()) == 2
    assert pdf.extract_text(pdf._tagged_chars(Page(), {})) == "đô(mark:0)c x(mark:1)"


def test_two_column_table_with_cells_wrapping_in_any_column():
    """Hồi quy AK-C01 ("Hỏi ai khi cần", "Vị trí các khoa"): bảng 2 cột; ô xuống dòng ở cột 1 hoặc cả hai cột.
    Đệm giữa hàng (18pt) rộng hơn dòng trong ô (13pt) nên khoảng cách quyết định hàng mới; ô đầy sát cột
    sau (khe 5pt < _TABLE_GAP) vẫn tách đúng cột."""
    chars = (
        _line_chars([("Việc", 0), ("Hỏi", 200)], 0)
        + _line_chars([("Không", 0), ("biết", 35), ("Mentor", 200)], 18)
        + _line_chars([("chắc", 0), ("bác", 200)], 31)  # cả hai cột cùng xuống dòng
        + _line_chars([("x" * 39, 0), ("Tầng", 200)], 49)  # ô cột 1 kết thúc ở 195, sát cột 2
        + _line_chars([("trị", 0)], 62)  # chỉ cột 1 xuống dòng
        + _line_chars([("•", 0), ("Bullet", 20)], 100)  # đoạn sau bảng
    )
    [(top, bottom, rows)] = pdf._borderless_tables(chars)
    assert (top, bottom) == (0, 72)
    assert rows == [["Việc", "Hỏi"], ["Không biết chắc", "Mentor bác"], ["x" * 39 + " trị", "Tầng"]]


def test_bullet_and_numbered_lists_are_not_two_column_tables():
    chars = sum((_line_chars([(marker, 0), ("Mục", 20)], 14 * n) for n, marker in enumerate(["•", "•", "1.", "2."])), [])
    assert pdf._borderless_tables(chars) == []


def test_learned_fix_is_reused_ignoring_case_but_never_over_an_ocr_confirmed_word():
    """"Quền" đã sửa thành "Quên" thì "quền" trong ô bảng (không có OCR) cũng sửa được. Nhưng "dẫn" ở font
    thân bài là "dân", ở font tiêu đề lại đúng là "dẫn": OCR đọc khớp chữ gốc thì giữ chữ gốc."""
    learned = pdf._GlyphLearning()
    learned.fixes["quền"]["quên"] += 1
    learned.fixes["dẫn"]["dân"] += 1
    assert pdf._patch_with_ocr("Quền mật khẩu", "", learned)[0] == "Quên mật khẩu"
    assert pdf._patch_with_ocr("hướng dẫn", "hướng dẫn", learned)[0] == "hướng dẫn"
    assert pdf._patch_with_ocr("công dẫn", "", learned)[0] == "công dân"


def test_rendering_from_many_threads_does_not_crash_the_process():
    """pdfium không an toàn đa luồng: không có khoá thì tiến trình chết (SIGTRAP), không có traceback."""
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path

    from backend.services.pipeline.extract import _render_page_png

    data = (Path(__file__).parents[1] / "eval" / "datasets" / "pdf-extract" / "c02-noi-quy-ung-xu.pdf").read_bytes()
    with ThreadPoolExecutor(max_workers=8) as pool:
        pngs = list(pool.map(lambda i: _render_page_png(data, i % 3), range(48)))  # 48: không khoá là sập ~2/3 lần
    assert all(png.startswith(b"\x89PNG") for png in pngs)


def test_parallel_ocr_keeps_each_result_on_its_own_page(monkeypatch):
    import time

    from backend.services.pipeline import extract as mod

    def fake_ocr(data, digest, index, languages):
        time.sleep(0.01 * (5 - index))  # trang sau xong trước: kết quả vẫn phải về đúng trang
        return f"trang {index}", 90.0

    monkeypatch.setattr(mod, "_cached_page_ocr", fake_ocr)
    assert mod._ocr_pages(b"", "d", [4, 0, 2], "vie") == {4: ("trang 4", 90.0), 0: ("trang 0", 90.0), 2: ("trang 2", 90.0)}
    assert mod._ocr_pages(b"", "d", [], "vie") == {}
