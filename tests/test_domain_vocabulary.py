"""The Python vocabulary must match the CHECK constraints in db/schema.sql.

`db/schema.sql` is the source of truth. This test reads it directly, so a status
added in SQL but not in Python (or the reverse) fails here instead of failing as
a constraint violation in production. It needs no database.
"""

import re
from pathlib import Path

import pytest

from backend import domain

SCHEMA = Path(__file__).resolve().parents[1] / "db" / "schema.sql"

CHECK_IN = re.compile(r"CHECK\s*\(\s*(\w+)\s+IN\s*\(([^)]*)\)\s*\)", re.IGNORECASE)


def schema_text() -> str:
    return SCHEMA.read_text(encoding="utf-8")


def check_lists() -> list[tuple[str, frozenset[str]]]:
    """Every `CHECK (col IN ('a','b'))` in the schema, as (column, values)."""
    found = []
    for column, raw in CHECK_IN.findall(schema_text()):
        values = frozenset(item.strip().strip("'") for item in raw.split(",") if item.strip())
        found.append((column.lower(), values))
    return found


def test_schema_file_is_readable_and_has_check_constraints():
    assert SCHEMA.exists(), f"Không tìm thấy {SCHEMA}"
    assert len(check_lists()) > 10


@pytest.mark.parametrize(
    ("enum", "expected"),
    [
        (domain.EmployeeStatus, {"preboarding", "active", "paused", "completed", "terminated"}),
        (domain.OnboardingPhase, {"preboarding", "day1", "week1", "day30", "day60", "day90"}),
        (
            domain.PlanItemStatus,
            {"pending", "in_progress", "waiting_approval", "done", "skipped", "blocked"},
        ),
        (domain.VerifyBy, {"self", "system", "approver"}),
        (domain.ActionType, {"check", "form", "upload", "evidence", "system"}),
        (domain.ApprovalStatus, {"pending", "approved", "rejected", "cancelled"}),
        (
            domain.ContractType,
            {"fulltime", "probation", "intern", "parttime", "collaborator"},
        ),
        (domain.Shift, {"office", "rotating", "night"}),
        (domain.Volatility, {"low", "high"}),
        (domain.TopicState, {"ok", "stale"}),
        (domain.PlanItemOrigin, {"requirement", "agent", "hr"}),
        (domain.IntakeBatchStatus, {"processing", "ready", "committed", "cancelled"}),
        (domain.IntakeItemStatus, {"uploaded", "extracting", "needs_review", "created", "rejected"}),
        (domain.MatchMethod, {"file_cv", "email", "phone"}),
    ],
    ids=lambda value: value.__name__ if isinstance(value, type) else "",
)
def test_enum_matches_a_check_constraint_in_the_schema(enum, expected):
    """The enum's values appear verbatim as a CHECK list in db/schema.sql."""
    assert enum.values() == expected
    assert expected in [values for _, values in check_lists()], (
        f"{enum.__name__} không khớp CHECK nào trong db/schema.sql"
    )


def test_intake_flags_match_the_array_check_on_intake_items():
    """`flags` is a text[] guarded by `flags <@ ARRAY[...]`, which CHECK_IN does not read."""
    raw = re.search(r"flags\s+<@\s+ARRAY\[([^\]]*)\]", schema_text())
    assert raw, "Không tìm thấy CHECK mảng cờ của intake_items"
    db_flags = {item.strip().strip("'") for item in raw.group(1).split(",")}
    assert domain.IntakeFlag.values() == db_flags
    assert domain.IntakeFlag.blocking() < domain.IntakeFlag.values()


def test_role_is_a_documented_subset_of_the_database_roles():
    """The API issues tokens for a subset of users.role; the gap is deliberate."""
    db_roles = next(values for column, values in check_lists() if column == "role" and "hr" in values)
    assert domain.Role.values() < db_roles
    assert db_roles - domain.Role.values() == {"manager"}


def test_pattern_accepts_every_member_and_rejects_outsiders():
    for enum in (domain.EmployeeStatus, domain.ApprovalStatus, domain.Role):
        compiled = re.compile(enum.pattern())
        for member in enum:
            assert compiled.fullmatch(member.value), f"{enum.__name__} từ chối {member.value}"
        assert not compiled.fullmatch("khong-ton-tai")


def test_allows_does_not_rely_on_python_312_enum_membership():
    """`"x" in SomeStrEnum` raises TypeError on 3.11, which CI and Docker run."""
    assert domain.Role.allows("hr") is True
    assert domain.Role.allows("admin") is False
    assert domain.Role.allows(None) is False


def test_closed_plan_item_statuses_are_the_ones_sql_excludes():
    """Repositories filter with NOT IN ('done','skipped'); keep the two in step."""
    assert set(domain.PlanItemStatus.closed()) == {"done", "skipped"}
    sql = (Path(__file__).resolve().parents[1] / "src" / "backend" / "repositories").rglob("*.py")
    excluding = [path for path in sql if "NOT IN ('done', 'skipped')" in path.read_text(encoding="utf-8")]
    assert excluding, "Không còn SQL nào lọc theo done/skipped — cập nhật lại test này"


def test_embedding_dimensions_match_the_vector_columns_in_the_schema():
    """config.embedding_dimensions feeds a length check and the pgvector literal."""
    from backend.config import Settings

    declared = {int(dim) for dim in re.findall(r"vector\((\d+)\)", schema_text())}
    assert declared, "Không tìm thấy cột vector(...) nào trong db/schema.sql"
    assert declared == {Settings().embedding_dimensions}, (
        f"schema dùng {declared}, config dùng {Settings().embedding_dimensions}"
    )


def test_no_layer_redefines_a_vocabulary_that_domain_already_owns():
    """Guards against the duplication this module was created to remove."""
    backend = Path(__file__).resolve().parents[1] / "src" / "backend"
    banned = {
        "'preboarding', 'active', 'paused'": "EmployeeStatus",
        '"preboarding", "active", "paused"': "EmployeeStatus",
        '"day30", "day60", "day90"': "OnboardingPhase",
        '("employee", "hr")': "Role",
        "^(pending|approved|rejected|cancelled)$": "ApprovalStatus",
    }
    offenders = []
    for path in backend.rglob("*.py"):
        if path.name == "domain.py":
            continue
        text = path.read_text(encoding="utf-8")
        for needle, owner in banned.items():
            if needle in text:
                offenders.append(f"{path.relative_to(backend)} lặp lại {owner}: {needle}")
    assert not offenders, "Dùng backend.domain thay vì viết lại:\n" + "\n".join(offenders)
