"""Chunking theo cấu trúc: mục, trang, danh sách, bảng của Markdown trung gian."""

import re

import pytest

from backend.services.pipeline.chunk import MIN_SECTION_TOKENS, chunk_markdown, document_text


def words(text: str) -> int:
    """Bộ đếm token cho test: một từ một token, đọc là hiểu ngay chunk dài bao nhiêu."""
    return len(text.split())


def marker(page: int, total: int = 3) -> str:
    return f"<!-- source: x.pdf | page {page}/{total} | method: parser | warnings: native_patched:3 -->"


def filler(word: str, n: int) -> str:
    return " ".join([word] * n) + "."


def test_chunks_never_span_two_sections_and_carry_the_section_path():
    md = "\n".join([
        marker(1), "", "# Nội quy", "", filler("mở", MIN_SECTION_TOKENS),
        "## Giờ giấc", "", filler("giờ", MIN_SECTION_TOKENS),
        "## Trang phục", "", filler("áo", MIN_SECTION_TOKENS),
    ])
    chunks = chunk_markdown(md, max_tokens=400, counter=words)
    assert [c.section for c in chunks] == ["Nội quy", "Nội quy > Giờ giấc", "Nội quy > Trang phục"]
    assert all(len(set(re.findall(r"\w+", c.content))) == 1 for c in chunks)  # mỗi chunk chỉ một mục


def test_page_markers_become_metadata_not_content():
    md = "\n".join([marker(1), "", "## Bảng giờ", "", filler("a", 50), "", "---", "", marker(2), "", filler("b", 50)])
    [chunk] = chunk_markdown(md, max_tokens=400, counter=words)
    assert "<!--" not in chunk.content and "source" not in chunk.content and "---" not in chunk.content
    assert (chunk.page_start, chunk.page_end, chunk.page_label) == (1, 2, "tr. 1–2")


def test_short_section_merges_into_the_next_and_keeps_its_heading_text():
    """Mục 2 dòng thành chunk riêng thì vector quá yếu: gộp với mục sau, tên mục sau vẫn nằm trong nội dung."""
    md = "\n".join(["## Liên hệ", "", "Gọi 115.", "## Ca trực", "", filler("trực", 100)])
    [chunk] = chunk_markdown(md, max_tokens=400, counter=words)
    assert chunk.section == "Liên hệ"
    assert chunk.content.startswith("Gọi 115.\nCa trực\ntrực trực")


def test_long_list_is_cut_between_items_never_inside_one():
    items = [f"{n}. Việc {n}: " + filler(f"v{n}", 30) for n in range(1, 13)]
    md = "\n".join(["## Việc bắt buộc", "", *items])
    chunks = chunk_markdown(md, max_tokens=100, counter=words)
    assert len(chunks) > 1 and all(words(c.content) <= 100 for c in chunks)
    for chunk in chunks:
        lines = chunk.content.split("\n")
        assert all(re.match(r"\d+\. Việc \d+: ", line) for line in lines)  # mỗi dòng là trọn một việc
    assert sum(len(c.content.split("\n")) for c in chunks) == 12


def test_wrapped_pdf_lines_of_a_list_item_stay_with_their_item():
    md = "## Ca trực\n\n• Điều dưỡng mới không làm ca đêm một mình trong 03 tháng đầu; từ\ntháng thứ 2 làm ca đêm kèm người hướng dẫn.\n• Mục hai."
    [chunk] = chunk_markdown(md, max_tokens=400, counter=words)
    assert chunk.content.split("\n") == [
        "• Điều dưỡng mới không làm ca đêm một mình trong 03 tháng đầu; từ tháng thứ 2 làm ca đêm kèm người hướng dẫn.",
        "• Mục hai.",
    ]


def test_long_paragraph_is_cut_at_sentence_boundaries():
    sentences = [f"Câu số {n} " + " ".join(["chữ"] * 20) + "." for n in range(10)]
    chunks = chunk_markdown("## Quy định\n\n" + " ".join(sentences), max_tokens=60, counter=words)
    assert len(chunks) > 1 and all(words(c.content) <= 60 for c in chunks)
    assert all(c.content.endswith(".") and c.content.startswith("Câu số") for c in chunks)


def test_big_table_is_split_by_rows_and_repeats_the_header():
    header = "| Mức | Tình trạng | Thời gian |\n| --- | --- | --- |"
    rows = [f"| {n} | " + " ".join(["nặng"] * 10) + f" | {n * 10} phút |" for n in range(1, 9)]
    chunks = chunk_markdown("## Phân loại\n\n" + header + "\n" + "\n".join(rows), max_tokens=60, counter=words)
    assert len(chunks) > 1
    for chunk in chunks:
        lines = chunk.content.split("\n")
        assert lines[:2] == header.split("\n")  # phần nào cũng đọc được cột nào là gì
        assert all(line.startswith("| ") and line.endswith(" |") for line in lines)  # không cắt giữa hàng
    assert sum(len(c.content.split("\n")) - 2 for c in chunks) == 8


def test_table_continued_on_next_page_is_one_table_without_repeated_header():
    header = "| Mức | Thời gian |\n| --- | --- |"
    md = "\n".join([
        marker(2), "", "## Phân loại", "", "Thang 5 mức.", "", header, "| 1 | Ngay |",
        "", "---", "", marker(3), "", header, "| 4 | 60 phút |",
    ])
    [chunk] = chunk_markdown(md, max_tokens=400, counter=words)
    assert chunk.content == "Thang 5 mức.\n\n| Mức | Thời gian |\n| --- | --- |\n| 1 | Ngay |\n| 4 | 60 phút |"
    assert chunk.page_label == "tr. 2–3"


def test_text_without_structure_falls_back_to_sentence_packing():
    text = " ".join(f"Câu {n} có năm chữ." for n in range(40))
    chunks = chunk_markdown(text, max_tokens=50, counter=words)
    assert len(chunks) > 1 and all(c.section == "" and c.page_label == "" for c in chunks)
    assert all(words(c.content) <= 50 and c.content.endswith(".") for c in chunks)
    assert " ".join(c.content for c in chunks) == text  # không mất, không lặp chữ nào


def test_nothing_is_lost_or_duplicated_on_a_real_document_shape():
    md = "\n".join([
        marker(1), "", "## Lộ trình", "", "Tài liệu mô phỏng.", "", "## Việc bắt buộc", "",
        *[f"{n}. " + filler(f"việc{n}", 25) for n in range(1, 6)],
        "", "## Bảng", "", "| A | B |", "| --- | --- |", "| 1 | 2 |",
    ])
    chunks = chunk_markdown(md, max_tokens=60, counter=words)
    headings = {"Lộ trình", "Việc bắt buộc", "Bảng"}
    body = [line for line in md.split("\n") if not line.startswith(("#", "<!--"))]
    # Chữ nội dung: mỗi chữ đúng một lần. Tên mục chỉ được chép vào nội dung khi gộp mục ngắn — tối đa một lần.
    lines = [line for c in chunks for line in c.content.split("\n")]
    assert sorted(re.findall(r"\w+", " ".join(line for line in lines if line not in headings))) == sorted(
        re.findall(r"\w+", " ".join(body))
    )
    assert all(lines.count(name) <= 1 for name in headings)
    assert not any(c.content.split("\n")[0] == c.section.split(" > ")[-1] for c in chunks)  # không lặp mục
    assert chunks == chunk_markdown(md, max_tokens=60, counter=words)  # tất định


def test_tiny_budget_is_rejected():
    with pytest.raises(ValueError):
        chunk_markdown("abc", max_tokens=4)


def test_document_text_keeps_every_heading_and_contains_every_chunk_line():
    """Toàn văn cho màn so sánh, trích bộ yêu cầu và trích dẫn: dựng từ cùng khối với chunk, nên mọi dòng của
    chunk tìm lại được; mục cha không có chữ riêng vẫn được in; marker nguồn và xuống dòng PDF bị bỏ."""
    md = "\n".join([
        marker(1), "", "# Chương 1", "## Điều 1", "", "Nhân viên mới", "đến lúc 7h30.",
        "- Mang CCCD", "", marker(2), "", "| Ca | Giờ |", "| --- | --- |", "| Sáng | 7h |",
        "## Điều 2", "", filler("nghỉ", MIN_SECTION_TOKENS),
    ])
    text = document_text(md)
    assert text.startswith("# Chương 1\n\n## Điều 1\n\nNhân viên mới đến lúc 7h30.\n- Mang CCCD")
    assert "<!--" not in text and "\n\n| Ca | Giờ |\n| --- | --- |\n| Sáng | 7h |\n\n## Điều 2" in text
    for chunk in chunk_markdown(md, max_tokens=400, counter=words):
        assert all(line in text for line in chunk.content.splitlines())
