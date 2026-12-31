"""Reading the files HR drops into an intake batch: CV text and the hiring roster (Excel).

Both are untrusted input. Nothing here calls an LLM or touches the database, so every
rule is testable with bytes built in the test itself.
"""

import io
import logging
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from xml.etree import ElementTree

from openpyxl import load_workbook
from pydantic import ValidationError
from pypdf import PdfReader

from backend.domain import ContractType, Shift
from backend.exceptions import DomainError, InvalidInputError
from backend.models.api import EmployeeCreate
from backend.models.intake import ROSTER_TO_EMPLOYEE, employee_fields
from backend.services.intake.reader import read_cv

logger = logging.getLogger(__name__)

CV_SUFFIXES = frozenset({"pdf", "docx", "png", "jpg", "jpeg", "webp", "tif", "tiff"})
MIN_TEXT_CHARS = 50  # below this a PDF is a scan (no text layer) → `unreadable`
MAX_DOCX_XML_BYTES = 20 * 1024 * 1024  # guards against zip bombs in document.xml
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def cv_suffix(filename: str) -> str:
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix not in CV_SUFFIXES:
        raise DomainError(f"File CV '{filename}' phải là PDF, DOCX hoặc ảnh PNG/JPG/WEBP/TIFF")
    return suffix


def extract_text(filename: str, data: bytes) -> str | None:
    """Compatibility API: native text with per-page OCR fallback, or None."""
    return read_cv(cv_suffix(filename), data).text


def _pdf_text(data: bytes) -> str:
    return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)


def docx_text(data: bytes) -> str:
    """Public DOCX reader — cross-package callers must not import a private name."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.getinfo("word/document.xml").file_size > MAX_DOCX_XML_BYTES:
            raise ValueError("document.xml quá lớn")
        root = ElementTree.fromstring(archive.read("word/document.xml"))
    return "\n".join("".join(node.text or "" for node in para.iter(f"{_W}t")) for para in root.iter(f"{_W}p"))


_docx_text = docx_text  # compat alias for older imports


# ---- Roster (danh sách trúng tuyển) ----

REQUIRED_COLUMNS = ("ho_ten", "email_ca_nhan", "vi_tri", "phong_ban", "chi_nhanh", "loai_hd", "ngay_bat_dau")
OPTIONAL_COLUMNS = ("sdt", "file_cv", "ca_lam", "email_quan_ly")

_COLUMN_OF = {f: c for c, f in ROSTER_TO_EMPLOYEE.items()}

_CONTRACT_LABELS = {
    "chinh thuc": ContractType.FULLTIME,
    "thu viec": ContractType.PROBATION,
    "thuc tap": ContractType.INTERN,
    "thuc tap sinh": ContractType.INTERN,
    "ban thoi gian": ContractType.PARTTIME,
    "part time": ContractType.PARTTIME,
    "cong tac vien": ContractType.COLLABORATOR,
} | {c.value: c for c in ContractType}
_SHIFT_LABELS = {
    "hanh chinh": Shift.OFFICE,
    "xoay ca": Shift.ROTATING,
    "ca dem": Shift.NIGHT,
    "truc dem": Shift.NIGHT,
} | {s.value: s for s in Shift}


def normalize_label(value: str) -> str:
    """'Ngày bắt đầu ' → 'ngay_bat_dau'. Strips accents so HR's own spelling still matches."""
    ascii_text = unicodedata.normalize("NFD", value.replace("đ", "d").replace("Đ", "D"))
    ascii_text = "".join(ch for ch in ascii_text if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")


@dataclass
class RosterRow:
    row_number: int  # Excel row number, as HR sees it
    values: dict[str, Any]  # normalized, JSON-safe; stored as intake_items.roster
    errors: dict[str, str] = field(default_factory=dict)  # column → message

    @property
    def employee(self) -> EmployeeCreate | None:
        """The validated hiring decision, or None while any cell is wrong."""
        return None if self.errors else EmployeeCreate.model_validate(employee_fields(self.values))


def parse_roster(data: bytes) -> list[RosterRow]:
    """Rows of the hiring roster. A missing required column rejects the whole batch;
    a bad cell only flags its row."""
    try:
        sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
    except Exception as exc:
        raise DomainError("File danh sách trúng tuyển không phải Excel (.xlsx) hợp lệ") from exc

    rows = sheet.iter_rows(values_only=True)
    header = [normalize_label(str(cell)) if cell is not None else "" for cell in next(rows, ())]
    missing = [column for column in REQUIRED_COLUMNS if column not in header]
    if missing:
        raise InvalidInputError("Excel thiếu cột bắt buộc: " + ", ".join(missing))

    index = {name: header.index(name) for name in REQUIRED_COLUMNS + OPTIONAL_COLUMNS if name in header}
    parsed = []
    for row_number, cells in enumerate(rows, start=2):
        raw = {name: cells[i] if i < len(cells) else None for name, i in index.items()}
        if all(value in (None, "") for value in raw.values()):
            continue
        parsed.append(parse_row(row_number, raw))
    return parsed


def parse_row(row_number: int, raw: dict[str, Any]) -> RosterRow:
    values: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for name, cell in raw.items():
        if isinstance(cell, float) and cell.is_integer():
            cell = int(cell)  # Excel stores 0901000201 as the number 901000201.0
        if name != "ngay_bat_dau":
            cell = str(cell).strip() if cell not in (None, "") else None
        values[name] = cell

    values["loai_hd"] = _lookup(values.get("loai_hd"), _CONTRACT_LABELS, "loai_hd", errors)
    values["ca_lam"] = _lookup(values.get("ca_lam") or Shift.OFFICE.value, _SHIFT_LABELS, "ca_lam", errors)
    values["ngay_bat_dau"] = _parse_date(values.get("ngay_bat_dau"), errors)
    for name in OPTIONAL_COLUMNS:
        values.setdefault(name, None)

    try:  # always validate, so a bad email is reported even when the date is also wrong
        EmployeeCreate.model_validate(employee_fields(values))
    except ValidationError as exc:
        for error in exc.errors():
            errors.setdefault(_COLUMN_OF.get(str(error["loc"][0]), str(error["loc"][0])), error["msg"])
    return RosterRow(row_number=row_number, values=values, errors=errors)


def _lookup(value: Any, labels: dict[str, Any], column: str, errors: dict[str, str]) -> str | None:
    if value in (None, ""):
        errors[column] = "Thiếu giá trị"
        return None
    found = labels.get(normalize_label(str(value)).replace("_", " "))
    if found is None:
        errors[column] = f"Giá trị không hợp lệ: {value}"
        return str(value)
    return found.value


def _parse_date(value: Any, errors: dict[str, str]) -> str | None:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if value in (None, ""):
        errors["ngay_bat_dau"] = "Thiếu giá trị"
        return None
    text = str(value).strip()
    try:
        return date.fromisoformat(text).isoformat()  # already stored (HR edits a parsed row)
    except ValueError:
        pass
    try:
        return datetime.strptime(text, "%d/%m/%Y").date().isoformat()
    except ValueError:
        errors["ngay_bat_dau"] = f"Ngày phải theo dd/mm/yyyy: {value}"
        return None
