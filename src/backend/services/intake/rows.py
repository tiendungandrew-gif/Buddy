"""Pairing roster rows with CVs and flagging what HR must look at (PRD FR-2.6, FR-2.12).

Pure functions: the caller passes in what the database knows (existing logins, staff
emails), so every rule here runs in a unit test.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from backend.domain import IntakeFlag, MatchMethod
from backend.services.intake.files import RosterRow
from backend.services.intake.privacy import find_birth_date, find_contacts, normalize_phone


def login_email(roster: dict[str, Any] | None) -> str | None:
    """Use the HR-confirmed personal email, regardless of CV name or birth date.

    Email liên lạc + nhận welcome mail. KHÔNG phải tài khoản đăng nhập —
    login là email công vụ do `provision_login_email` cấp (repositories/intake).
    """
    return str((roster or {}).get("email_ca_nhan") or "").strip().lower() or None


def work_email_base(full_name: str) -> str:
    """`ten.ho` rút gọn, không dấu, chữ thường: 'Nguyễn Văn An' → 'an.nguyen'.

    Bỏ tên đệm để ngắn và ổn định; tên không latin được thì dùng 'user'.
    """
    ascii_text = unicodedata.normalize("NFD", (full_name or "").replace("đ", "d").replace("Đ", "D"))
    ascii_text = "".join(ch for ch in ascii_text if unicodedata.category(ch) != "Mn").lower()
    parts = [re.sub(r"[^a-z0-9]", "", word) for word in ascii_text.split()]
    parts = [part for part in parts if part]
    if not parts:
        return "user"
    if len(parts) == 1:
        return parts[0]
    return f"{parts[-1]}.{parts[0]}"


def work_email_domain(buddy_web_url: str | None) -> str | None:
    """Domain mail công vụ lấy từ host của BUDDY_WEB_URL.

    Host không có dấu chấm (localhost khi dev) không làm domain mail được — `ten@localhost`
    trượt EMAIL_PATTERN của form đăng nhập — nên coi như chưa cấu hình.
    """
    try:
        host = (urlsplit(buddy_web_url or "").hostname or "").lower()
    except ValueError:
        return None
    return host if "." in host else None


def work_email_candidates(full_name: str, domain: str):
    """an.nguyen@…, an.nguyen2@…, … — thử tới khi hết trùng trong bảng users."""
    base = work_email_base(full_name)
    yield f"{base}@{domain}"
    suffix = 2
    while True:
        yield f"{base}{suffix}@{domain}"
        suffix += 1


@dataclass
class CvFile:
    filename: str
    text: str | None  # None = unreadable
    emails: set[str] = field(default_factory=set)
    phones: set[str] = field(default_factory=set)
    birth_date: str | None = None  # ddmmyy; never used to generate a login

    @classmethod
    def from_text(cls, filename: str, text: str | None) -> "CvFile":
        emails, phones = find_contacts(text) if text else (set(), set())
        return cls(
            filename=filename,
            text=text,
            emails=emails,
            phones=phones,
            birth_date=find_birth_date(text) if text else None,
        )


@dataclass
class IntakeRow:
    row_number: int | None  # None = a CV with no roster row
    roster: dict[str, Any] | None
    row_errors: dict[str, str] = field(default_factory=dict)
    cv: CvFile | None = None
    match_method: MatchMethod | None = None
    flags: set[str] = field(default_factory=set)

    @property
    def email(self) -> str | None:
        return ((self.roster or {}).get("email_ca_nhan") or "").lower() or None

    @property
    def phone(self) -> str | None:
        return normalize_phone((self.roster or {}).get("sdt"))

    @property
    def login_email(self) -> str | None:
        return login_email(self.roster)


def match(rows: list[RosterRow], cvs: list[CvFile]) -> list[IntakeRow]:
    """Pair each roster row with at most one CV: file_cv, then email, then phone — never by name.

    Each key is tried across ALL rows before the next, so an email match cannot take a CV
    that another row names explicitly in `file_cv`.
    """
    result = [IntakeRow(row_number=r.row_number, roster=r.values, row_errors=dict(r.errors)) for r in rows]
    free = {cv.filename.lower(): cv for cv in cvs}

    def claim(item: IntakeRow, cv: CvFile, method: MatchMethod) -> None:
        item.cv, item.match_method = cv, method
        del free[cv.filename.lower()]

    for item in result:
        wanted = ((item.roster or {}).get("file_cv") or "").lower()
        if wanted in free:
            claim(item, free[wanted], MatchMethod.FILE_CV)
    for method, key in ((MatchMethod.EMAIL, "email"), (MatchMethod.PHONE, "phone")):
        for item in result:
            value = getattr(item, key)
            if item.cv is None and value:
                found = next((cv for _, cv in sorted(free.items()) if value in getattr(cv, key + "s")), None)
                if found:
                    claim(item, found, method)

    for item in result:
        if item.row_errors:
            item.flags.add(IntakeFlag.MISSING_DECISION)
        if item.cv is None:
            item.flags.add(IntakeFlag.NO_CV)
        elif item.cv.text is None:
            item.flags.add(IntakeFlag.UNREADABLE)
        elif _contact_mismatch(item):
            item.flags.add(IntakeFlag.ROSTER_CV_MISMATCH)

    orphans = [
        IntakeRow(row_number=None, roster=None, cv=cv, flags={IntakeFlag.MISSING_DECISION})
        for _, cv in sorted(free.items())
    ]
    for orphan in orphans:
        if orphan.cv.text is None:
            orphan.flags.add(IntakeFlag.UNREADABLE)
    return result + orphans


def _contact_mismatch(item: IntakeRow) -> bool:
    """The CV names a different email or phone than the roster. Excel wins either way."""
    cv = item.cv
    email_differs = bool(cv.emails) and item.email not in cv.emails
    phone_differs = bool(cv.phones) and item.phone is not None and item.phone not in cv.phones
    return email_differs or phone_differs


def flag_batch(items: list[IntakeRow], *, existing_logins: set[str], staff_emails: set[str]) -> None:
    """Batch-level flags: duplicates within the batch, people already in the system, unknown managers."""
    for key in ("email", "phone", "login_email"):
        seen: dict[str, list[IntakeRow]] = {}
        for item in items:
            if value := getattr(item, key):
                seen.setdefault(value, []).append(item)
        for group in seen.values():
            if len(group) > 1:
                for item in group:
                    item.flags.add(IntakeFlag.DUPLICATE)

    logins = {e.lower() for e in existing_logins}
    staff = {e.lower() for e in staff_emails}
    for item in items:
        # Check the confirmed personal email against existing accounts.
        if (item.email and item.email in logins) or (item.login_email and item.login_email in logins):
            item.flags.add(IntakeFlag.POSSIBLE_REHIRE)
        manager = ((item.roster or {}).get("email_quan_ly") or "").lower()
        if manager and manager not in staff:
            item.flags.add(IntakeFlag.UNKNOWN_MANAGER)
