"""Build CV and roster files in memory, so tests carry no binary fixtures."""

import io
import zipfile
from datetime import date

from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

HEADER = [
    "Họ tên",
    "Email cá nhân",
    "SĐT",
    "File CV",
    "Vị trí",
    "Phòng ban",
    "Chi nhánh",
    "Loại HĐ",
    "Ngày bắt đầu",
    "Ca làm",
    "Email quản lý",
]


def pdf(text: str | None) -> bytes:
    """A one-page PDF; text=None gives a page with no text layer, like a scan."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    if text is not None:
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
        )
        lines = " ".join(f"({line}) Tj 0 -14 Td" for line in text.splitlines())
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 11 Tf 40 760 Td {lines} ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def docx(*paragraphs: str) -> bytes:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("word/document.xml", f'<w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>')
    return out.getvalue()


def roster_row(**overrides) -> list:
    row = {
        "Họ tên": "Nguyễn Văn Nam",
        "Email cá nhân": "nam@gmail.com",
        "SĐT": "0901000201",
        "File CV": "nam.pdf",
        "Vị trí": "Điều dưỡng",
        "Phòng ban": "Khoa Nội",
        "Chi nhánh": "CS1",
        "Loại HĐ": "Thử việc",
        "Ngày bắt đầu": "01/10/2026",
        "Ca làm": None,
        "Email quản lý": "sim-manager-noi@bx.example",
    }
    row.update(overrides)
    return [row[h] for h in HEADER]


def xlsx(rows: list[list], header: list[str] = HEADER) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.append(header)
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


START = date(2026, 10, 1)
