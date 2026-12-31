"""Matching CVs to roster rows and batch flags (spec hr-intake: ghép CV, cờ theo dòng)."""

import pytest

from backend.domain import IntakeFlag, MatchMethod
from backend.services.intake.files import parse_roster
from backend.services.intake.privacy import find_contacts, normalize_phone
from backend.services.intake.rows import (
    CvFile,
    flag_batch,
    match,
    work_email_base,
    work_email_candidates,
    work_email_domain,
)

from .builders import roster_row, xlsx


def rows(*overrides):
    return parse_roster(xlsx([roster_row(**o) for o in overrides]))


def cv(name, text="Kinh nghiem dieu duong nam nam tai benh vien, co chung chi hanh nghe day du."):
    return CvFile.from_text(name, text)


def test_phone_formats_compare_equal():
    assert normalize_phone("0901 000 201") == normalize_phone("+84 901.000.201") == normalize_phone("901000201")


def test_contacts_are_found_in_cv_text():
    emails, phones = find_contacts("Email: Nam@Gmail.com | ĐT: 0901-000-201")
    assert emails == {"nam@gmail.com"} and phones == {"901000201"}


def test_file_cv_column_wins():
    [item] = match(rows({}), [cv("nam.pdf")])
    assert item.match_method == MatchMethod.FILE_CV and item.cv.filename == "nam.pdf"


def test_email_is_used_when_file_cv_is_empty():
    [item] = match(
        rows({"File CV": None}), [cv("cv-01.pdf", "Nguyen Van Nam, nam@gmail.com, dieu duong nhieu nam kinh nghiem")]
    )
    assert item.match_method == MatchMethod.EMAIL


def test_phone_is_the_last_key():
    [item] = match(
        rows({"File CV": None}), [cv("cv-02.docx", "Lien he 0901 000 201 - dieu duong nhieu nam kinh nghiem lam viec")]
    )
    assert item.match_method == MatchMethod.PHONE


def test_name_alone_never_matches():
    items = match(
        rows({"File CV": None}),
        [cv("nguyen-van-nam.pdf", "Nguyen Van Nam - dieu duong nhieu nam kinh nghiem tai khoa Ngoai")],
    )
    roster_item, orphan = items
    assert roster_item.cv is None and IntakeFlag.NO_CV in roster_item.flags
    assert orphan.row_number is None and orphan.flags == {IntakeFlag.MISSING_DECISION}


def test_email_match_cannot_steal_a_cv_named_by_another_row():
    """Row 2 names hoa.pdf explicitly; row 1's email also appears in it but must not take it."""
    batch = rows(
        {"File CV": None},
        {"Họ tên": "Lê Thị Hoa", "Email cá nhân": "hoa@gmail.com", "SĐT": "0902000000", "File CV": "hoa.pdf"},
    )
    nam, hoa = match(batch, [cv("hoa.pdf", "Le Thi Hoa hoa@gmail.com, tung lam viec cung nam@gmail.com o khoa Noi")])
    assert hoa.cv is not None and nam.cv is None


def test_contact_mismatch_is_flagged_and_excel_is_kept():
    [item] = match(rows({}), [cv("nam.pdf", "Nguyen Van Nam, nam.nguyen@yahoo.com, dieu duong nhieu nam kinh nghiem")])
    assert IntakeFlag.ROSTER_CV_MISMATCH in item.flags
    assert item.roster["email_ca_nhan"] == "nam@gmail.com"


def test_unreadable_cv_is_flagged():
    [item] = match(rows({}), [CvFile.from_text("nam.pdf", None)])
    assert IntakeFlag.UNREADABLE in item.flags and IntakeFlag.NO_CV not in item.flags


def test_bad_cell_means_missing_decision():
    [item] = match(rows({"Loại HĐ": "hợp đồng miệng"}), [])
    assert IntakeFlag.MISSING_DECISION in item.flags and item.row_errors


def test_duplicate_email_flags_both_rows():
    items = match(rows({"File CV": None}, {"File CV": None, "SĐT": "0911111111"}), [])
    flag_batch(items, existing_logins=set(), staff_emails={"sim-manager-noi@bx.example"})
    assert all(IntakeFlag.DUPLICATE in i.flags for i in items)


def test_existing_login_is_a_possible_rehire():
    items = match(rows({}), [])
    flag_batch(items, existing_logins={"NAM@gmail.com"}, staff_emails={"sim-manager-noi@bx.example"})
    assert IntakeFlag.POSSIBLE_REHIRE in items[0].flags


def test_unknown_manager_warns_but_does_not_block():
    items = match(rows({"Email quản lý": "ai-do@bx.example"}), [cv("nam.pdf")])
    flag_batch(items, existing_logins=set(), staff_emails={"sim-manager-noi@bx.example"})
    assert IntakeFlag.UNKNOWN_MANAGER in items[0].flags
    assert not IntakeFlag.blocks(items[0].flags, instruction_acknowledged=False)


def test_blocking_flags_and_acknowledgement():
    assert IntakeFlag.blocks({IntakeFlag.DUPLICATE}, instruction_acknowledged=True)
    assert IntakeFlag.blocks({IntakeFlag.INSTRUCTION_LIKE_CONTENT}, instruction_acknowledged=False)
    assert not IntakeFlag.blocks({IntakeFlag.INSTRUCTION_LIKE_CONTENT, IntakeFlag.NO_CV}, instruction_acknowledged=True)


def test_login_uses_personal_email_even_with_cv_birth_date():
    [item] = match(rows({}), [cv("nam.pdf", "Nguyen Van Nam\nNgày sinh: 12/03/2001\nDieu duong nam nam kinh nghiem")])
    assert item.cv.birth_date == "120301"
    assert item.login_email == "nam@gmail.com"
    item.roster["ngay_sinh"] = "120301"  # Previously uploaded batches retain this field.
    assert item.login_email == "nam@gmail.com"


def test_no_birth_date_leaves_the_personal_email_as_the_login():
    [item] = match(rows({}), [cv("nam.pdf")])
    assert item.login_email == "nam@gmail.com"


def test_work_email_base_drops_middle_names_and_marks():
    assert work_email_base("Nguyễn Văn An") == "an.nguyen"
    assert work_email_base("Trần Thị Mai") == "mai.tran"
    assert work_email_base("Lê An") == "an.le"
    assert work_email_base("  ") == "user"


def test_work_email_domain_comes_from_buddy_url():
    assert work_email_domain("https://buddy.example.org/login") == "buddy.example.org"
    assert work_email_domain("") is None
    assert work_email_domain(None) is None
    assert work_email_domain("http://localhost:3000") is None  # an.nguyen@localhost không đăng nhập được


def test_work_email_candidates_number_duplicates():
    gen = work_email_candidates("Nguyễn Văn An", "buddy.example.org")
    assert [next(gen) for _ in range(3)] == [
        "an.nguyen@buddy.example.org", "an.nguyen2@buddy.example.org", "an.nguyen3@buddy.example.org",
    ]


@pytest.mark.asyncio
async def test_provision_login_email_skips_taken_and_falls_back_without_domain(monkeypatch):
    from backend.repositories import intake as intake_repo

    taken = {"an.nguyen@buddy.example.org"}

    class Result:
        def __init__(self, value):
            self.value = value

        def scalar_one_or_none(self):
            return self.value

    class Session:
        def __init__(self):
            self.checked = []

        async def execute(self, query, params):
            self.checked.append(params["email"])
            return Result("1" if params["email"] in taken else None)

    monkeypatch.setattr(intake_repo.get_settings(), "buddy_web_url", "https://buddy.example.org")
    email = await intake_repo.provision_login_email(Session(), full_name="Nguyễn Văn An", personal_email="an@gmail.com")
    assert email == "an.nguyen2@buddy.example.org"

    monkeypatch.setattr(intake_repo.get_settings(), "buddy_web_url", "")
    assert await intake_repo.provision_login_email(Session(), full_name="Nguyễn Văn An", personal_email="an@gmail.com") == "an@gmail.com"


def test_same_name_and_birth_date_with_distinct_emails_is_not_a_duplicate():
    batch = rows(
        {"File CV": "nam.pdf"},
        {"Email cá nhân": "nam2@gmail.com", "SĐT": "0911111111", "File CV": "nam2.pdf"},
    )
    cvs = [cv(f, "Nguyen Van Nam\nNgày sinh: 12/03/2001\nDieu duong nam nam") for f in ("nam.pdf", "nam2.pdf")]
    items = match(batch, cvs)
    flag_batch(items, existing_logins=set(), staff_emails={"sim-manager-noi@bx.example"})
    assert all(IntakeFlag.DUPLICATE not in i.flags for i in items)
