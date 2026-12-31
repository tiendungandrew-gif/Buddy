"""Allow CV reading diagnostics and explicit HR review of uncertain OCR."""

from alembic import op

revision = "d93a4e1f8b20"
down_revision = "c842f1e90a31"
branch_labels = None
depends_on = None

BASE = [
    "missing_decision",
    "duplicate",
    "possible_rehire",
    "instruction_like_content",
    "roster_cv_mismatch",
    "unknown_manager",
    "fallback_requirement_set",
    "no_cv",
    "has_photo",
    "no_photo",
    "unreadable",
    "not_personalized",
    "item_rejected",
    "requirement_backfilled",
]
OCR = [
    "cv_ocr_used",
    "cv_ocr_low_confidence",
    "cv_ocr_reviewed",
    "cv_blank_page",
    "cv_read_timeout",
    "cv_read_failed",
    "cv_page_limit",
    "cv_image_limit",
    "cv_ocr_disabled",
    "cv_ocr_unavailable",
    "cv_ocr_failed",
    "cv_ocr_unreadable",
    "cv_docx_converter_unavailable",
]


def constraint(flags):
    op.execute("ALTER TABLE intake_items DROP CONSTRAINT IF EXISTS intake_items_flags_check")
    values = ",".join("'" + flag + "'" for flag in flags)
    op.execute(f"ALTER TABLE intake_items ADD CONSTRAINT intake_items_flags_check CHECK (flags <@ ARRAY[{values}])")


def upgrade():
    constraint(BASE + OCR)


def downgrade():
    for flag in OCR:
        op.execute(f"UPDATE intake_items SET flags = array_remove(flags, '{flag}')")
    constraint(BASE)
