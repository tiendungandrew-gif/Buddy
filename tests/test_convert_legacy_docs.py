"""Luật bỏ qua của bộ chuyển .doc — chỗ duy nhất có thể âm thầm làm mất tài liệu.

Bỏ nhầm một tệp nghĩa là quy định đó không bao giờ vào kho, và không ai biết: script in
"bỏ qua (đã có bản .docx)" nghe như chuyện bình thường.
"""

from scripts.convert_legacy_docs import pending


def test_pending_skips_only_what_already_has_a_docx(tmp_path):
    source, outdir = tmp_path / "goc", tmp_path / "daxong"
    (source / "quy-che").mkdir(parents=True)
    outdir.mkdir()
    files = [source / "noi-quy.doc", source / "quy-che" / "dao-tao.doc", source / "lich.doc"]
    for path in files:
        path.write_bytes(b"cu")
    (outdir / "lich.docx").write_bytes(b"da chuyen")

    todo, skipped = pending(files, outdir)
    assert [p.name for p in skipped] == ["lich.doc"]
    # Thư mục con không làm tệp bị bỏ sót. Thứ tự theo ĐƯỜNG DẪN, nên log gom theo thư mục.
    assert [str(p.relative_to(source)) for p in todo] == ["noi-quy.doc", "quy-che/dao-tao.doc"]


def test_pending_without_any_output_converts_everything(tmp_path):
    source, outdir = tmp_path / "goc", tmp_path / "daxong"
    source.mkdir()
    outdir.mkdir()
    files = [source / "a.doc", source / "b.doc"]
    for path in files:
        path.write_bytes(b"cu")

    todo, skipped = pending(files, outdir)
    assert len(todo) == 2 and skipped == []


def docx_with(text: str, path):
    """Một .docx tối thiểu, đủ để text_length đọc được. Không cần thư viện Word."""
    import zipfile

    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", f"<w:document><w:t>{text}</w:t></w:document>")
    return path


def test_text_length_spots_the_almost_empty_output(tmp_path):
    """textutil đoán tệp lạ là văn bản thuần rồi đẻ ra .docx vài ký tự và báo thành công.

    Không bắt ở đây thì HR tải lên mới biết, lúc đó đã mất dấu tệp nào không chuyển được thật.
    """
    from scripts.convert_legacy_docs import MIN_TEXT, text_length

    assert text_length(docx_with("hong", tmp_path / "it.docx")) == 4
    assert text_length(docx_with("Quy chế nhân sự. " * 20, tmp_path / "du.docx")) > MIN_TEXT

    # Tệp không phải zip, hoặc zip thiếu document.xml: coi như rỗng, không được nổ.
    (tmp_path / "rac.docx").write_bytes(b"khong phai zip")
    assert text_length(tmp_path / "rac.docx") == 0
    assert text_length(tmp_path / "khong-ton-tai.docx") == 0
