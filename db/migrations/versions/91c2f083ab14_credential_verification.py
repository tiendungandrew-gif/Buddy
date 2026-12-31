"""Credential verification MVP: private files, immutable records and HR review."""

from pathlib import Path

from alembic import op

revision = "91c2f083ab14"
down_revision = "a93d5e7c21f8"
branch_labels = None
depends_on = None


def upgrade():
    op.get_bind().exec_driver_sql((Path(__file__).resolve().parents[2] / "credentials.sql").read_text(encoding="utf-8"))


def downgrade():
    for table, trigger in (("plan_items", "credential_checklist_guard"), ("staff", "credential_staff_changed"),
                           ("employees", "credential_employee_changed"), ("credential_profiles", "credential_identity_changed")):
        op.execute(f"DROP TRIGGER {trigger} ON {table}")
    for name in ("credential_guard_checklist", "credential_invalidate_profile"):
        op.execute(f"DROP FUNCTION {name}()")
    for name in ("credential_requests", "credential_records", "credential_files", "credential_documents", "credential_profiles"):
        op.execute(f"DROP TABLE {name}")
    op.execute("DROP FUNCTION credential_immutable_record()")
