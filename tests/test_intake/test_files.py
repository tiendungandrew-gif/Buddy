"""CV text extraction and roster parsing (spec hr-intake: tải lô, validate Excel)."""

from datetime import datetime

import pytest

from backend.exceptions import DomainError, InvalidInputError
from backend.services.intake.files import extract_text, normalize_label, parse_roster

from .builders import HEADER, docx, pdf, roster_row, xlsx

CV_TEXT = "Nguyen Van Nam\nDieu duong 5 nam tai khoa Ngoai, BV Da khoa Y\nChung chi PCCC 2025"


def test_pdf_with_a_text_layer_is_read():
    assert "Chung chi PCCC 2025" in extract_text("nam.pdf", pdf(CV_TEXT))


def test_docx_paragraphs_are_read_in_order():
    text = extract_text("nam.docx", docx("Nguyễn Văn Nam", "Điều dưỡng 5 năm tại khoa Ngoại, BV Đa khoa Y"))
    assert text.splitlines() == ["Nguyễn Văn Nam", "Điều dưỡng 5 năm tại khoa Ngoại, BV Đa khoa Y"]


def test_scanned_pdf_without_text_is_unreadable():
    assert extract_text("scan.pdf", pdf(None)) is None


def test_corrupt_file_is_unreadable_not_a_crash():
    assert extract_text("broken.pdf", b"%PDF-1.7 not really") is None
    assert extract_text("broken.docx", b"PK not a zip") is None


def test_unsupported_cv_type_is_rejected():
    with pytest.raises(DomainError) as exc:
        extract_text("virus.exe", b"MZ")
    assert exc.value.status_code == 400


def test_header_labels_are_normalized():
    assert normalize_label(" Ngày bắt đầu ") == "ngay_bat_dau"
    assert normalize_label("Email cá nhân") == "email_ca_nhan"
    assert normalize_label("Loại HĐ") == "loai_hd"


def test_valid_rows_become_hiring_decisions():
    rows = parse_roster(xlsx([roster_row(), roster_row(**{"Email cá nhân": "hoa@gmail.com", "Họ tên": "Lê Thị Hoa"})]))
    assert [r.row_number for r in rows] == [2, 3]
    employee = rows[0].employee
    assert (employee.position, employee.contract_type, employee.shift) == ("Điều dưỡng", "probation", "office")
    assert employee.start_date.isoformat() == "2026-10-01"
    assert rows[0].values["file_cv"] == "nam.pdf"


def test_vietnamese_contract_label_maps_to_code():
    [row] = parse_roster(xlsx([roster_row(**{"Loại HĐ": "Cộng tác viên"})]))
    assert row.employee.contract_type == "collaborator"


def test_excel_date_cells_and_numeric_phone_are_accepted():
    [row] = parse_roster(xlsx([roster_row(**{"Ngày bắt đầu": datetime(2026, 10, 1), "SĐT": 901000201})]))
    assert row.values["ngay_bat_dau"] == "2026-10-01"
    assert row.values["sdt"] == "901000201"


def test_missing_required_column_rejects_the_batch():
    header = [h for h in HEADER if h != "Ngày bắt đầu"]
    with pytest.raises(InvalidInputError) as exc:
        parse_roster(xlsx([], header=header))
    assert "ngay_bat_dau" in exc.value.message


def test_bad_cell_flags_only_its_row_and_names_the_column():
    rows = parse_roster(
        xlsx([roster_row(), roster_row(**{"Loại HĐ": "hợp đồng miệng", "Email cá nhân": "khong-phai-email"})])
    )
    assert rows[0].errors == {}
    assert set(rows[1].errors) == {"loai_hd", "email_ca_nhan"}
    assert rows[1].employee is None


def test_blank_rows_are_skipped():
    assert len(parse_roster(xlsx([roster_row(), [None] * len(HEADER)]))) == 1


def test_not_an_excel_file_is_rejected():
    with pytest.raises(DomainError):
        parse_roster(b"ho_ten,email\n")
