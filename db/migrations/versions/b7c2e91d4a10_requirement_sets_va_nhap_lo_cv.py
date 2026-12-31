"""requirement sets thay template lo trinh; bang nhap lo Excel + CV

Revision ID: b7c2e91d4a10
Revises: 4f3ae79e3ecb
Create Date: 2026-09-30 00:00:00

Migration 1 đọc db/schema.sql lúc chạy, nên DB tạo mới đã có sẵn mọi thứ dưới đây;
DB cũ thì chưa. Vì vậy mọi bước đều idempotent (IF EXISTS / IF NOT EXISTS) và đưa cả
hai trường hợp về đúng một schema. Nguồn DDL: ARCHITECTURE.md §4.3.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b7c2e91d4a10"
down_revision: str | Sequence[str] | None = "4f3ae79e3ecb"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


UPGRADE = """
DO $$
BEGIN
    IF to_regclass('public.plan_templates') IS NOT NULL THEN
        ALTER TABLE plan_templates RENAME TO requirement_sets;
        ALTER TABLE requirement_sets RENAME CONSTRAINT plan_templates_pkey TO requirement_sets_pkey;
        ALTER TABLE requirement_sets RENAME CONSTRAINT plan_templates_position_department_contract_type_version_key
            TO requirement_sets_position_department_contract_type_version_key;

        ALTER TABLE template_items RENAME TO requirement_items;
        ALTER TABLE requirement_items RENAME COLUMN template_id TO set_id;
        ALTER TABLE requirement_items RENAME CONSTRAINT template_items_pkey TO requirement_items_pkey;
        ALTER TABLE requirement_items RENAME CONSTRAINT template_items_template_id_fkey TO requirement_items_set_id_fkey;
        ALTER TABLE requirement_items RENAME CONSTRAINT template_items_template_id_key_key TO requirement_items_set_id_key_key;
        ALTER TABLE requirement_items RENAME CONSTRAINT template_items_phase_check TO requirement_items_phase_check;
        ALTER TABLE requirement_items RENAME CONSTRAINT template_items_verify_by_check TO requirement_items_verify_by_check;
        ALTER TABLE requirement_items RENAME CONSTRAINT template_items_topic_key_fkey TO requirement_items_topic_key_fkey;
        ALTER TABLE requirement_items DROP COLUMN required;

        ALTER TABLE onboarding_plans RENAME COLUMN template_id TO requirement_set_id;
        ALTER TABLE onboarding_plans RENAME CONSTRAINT onboarding_plans_template_id_fkey
            TO onboarding_plans_requirement_set_id_fkey;
    END IF;
END $$;

ALTER TABLE requirement_items ADD COLUMN IF NOT EXISTS accepts_prior_cert boolean NOT NULL DEFAULT false;
ALTER TABLE plan_items ADD COLUMN IF NOT EXISTS origin text NOT NULL DEFAULT 'hr';
ALTER TABLE plan_items ADD COLUMN IF NOT EXISTS rationale jsonb;

-- Mục cũ sinh từ template (có source_key, bắt buộc) là mục phủ yêu cầu; còn lại coi như HR thêm.
-- Phải chạy TRƯỚC khi thêm CHECK bên dưới.
UPDATE plan_items SET origin = 'requirement'
WHERE origin = 'hr' AND source_key IS NOT NULL AND required;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'plan_items_origin_check') THEN
        ALTER TABLE plan_items ADD CONSTRAINT plan_items_origin_check
            CHECK (origin IN ('requirement','agent','hr'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'requirement_item_shape') THEN
        ALTER TABLE plan_items ADD CONSTRAINT requirement_item_shape
            CHECK (origin <> 'requirement' OR (source_key IS NOT NULL AND required));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'agent_item_optional') THEN
        ALTER TABLE plan_items ADD CONSTRAINT agent_item_optional
            CHECK (origin <> 'agent' OR (NOT required AND verify_by = 'self'));
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS intake_batches (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_by   uuid NOT NULL REFERENCES users(id),
    roster_file  text NOT NULL,
    status       text NOT NULL DEFAULT 'processing'
        CHECK (status IN ('processing','ready','committed','cancelled')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    purge_after  timestamptz NOT NULL DEFAULT now() + interval '7 days'
);

CREATE TABLE IF NOT EXISTS intake_items (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id             uuid NOT NULL REFERENCES intake_batches(id) ON DELETE CASCADE,
    row_number           int,
    roster               jsonb,
    row_errors           jsonb NOT NULL DEFAULT '{}'::jsonb,
    cv_filename          text,
    match_method         text CHECK (match_method IN ('file_cv','email','phone')),
    cv_text              text,
    profile              jsonb,
    requirement_set_id   uuid REFERENCES requirement_sets(id),
    draft_items          jsonb,
    rejected_items       jsonb NOT NULL DEFAULT '[]'::jsonb,
    flags                text[] NOT NULL DEFAULT '{}'
        CHECK (flags <@ ARRAY['missing_decision','duplicate','possible_rehire',
                              'instruction_like_content','roster_cv_mismatch',
                              'unknown_manager','fallback_requirement_set','no_cv',
                              'unreadable','not_personalized','item_rejected',
                              'requirement_backfilled']),
    instruction_acknowledged boolean NOT NULL DEFAULT false,
    processing_started_at timestamptz,
    status               text NOT NULL DEFAULT 'uploaded'
        CHECK (status IN ('uploaded','extracting','needs_review','created','rejected')),
    created_employee_id  uuid UNIQUE REFERENCES employees(id),
    UNIQUE (batch_id, row_number),
    CONSTRAINT created_has_employee CHECK (status <> 'created' OR created_employee_id IS NOT NULL),
    CONSTRAINT cv_purged_when_done CHECK (
        status NOT IN ('created','rejected') OR (cv_text IS NULL AND profile IS NULL))
);
CREATE INDEX IF NOT EXISTS intake_items_batch_idx ON intake_items (batch_id, status);
"""

# Đảo ngược đúng các bước trên, về schema của migration 1 (bản trước change này).
DOWNGRADE = """
DROP TABLE IF EXISTS intake_items;
DROP TABLE IF EXISTS intake_batches;

ALTER TABLE plan_items DROP CONSTRAINT IF EXISTS agent_item_optional;
ALTER TABLE plan_items DROP CONSTRAINT IF EXISTS requirement_item_shape;
ALTER TABLE plan_items DROP CONSTRAINT IF EXISTS plan_items_origin_check;
ALTER TABLE plan_items DROP COLUMN IF EXISTS rationale;
ALTER TABLE plan_items DROP COLUMN IF EXISTS origin;
ALTER TABLE requirement_items DROP COLUMN IF EXISTS accepts_prior_cert;
ALTER TABLE requirement_items ADD COLUMN required boolean NOT NULL DEFAULT true;

ALTER TABLE onboarding_plans RENAME CONSTRAINT onboarding_plans_requirement_set_id_fkey
    TO onboarding_plans_template_id_fkey;
ALTER TABLE onboarding_plans RENAME COLUMN requirement_set_id TO template_id;

ALTER TABLE requirement_items RENAME CONSTRAINT requirement_items_topic_key_fkey TO template_items_topic_key_fkey;
ALTER TABLE requirement_items RENAME CONSTRAINT requirement_items_verify_by_check TO template_items_verify_by_check;
ALTER TABLE requirement_items RENAME CONSTRAINT requirement_items_phase_check TO template_items_phase_check;
ALTER TABLE requirement_items RENAME CONSTRAINT requirement_items_set_id_key_key TO template_items_template_id_key_key;
ALTER TABLE requirement_items RENAME CONSTRAINT requirement_items_set_id_fkey TO template_items_template_id_fkey;
ALTER TABLE requirement_items RENAME CONSTRAINT requirement_items_pkey TO template_items_pkey;
ALTER TABLE requirement_items RENAME COLUMN set_id TO template_id;
ALTER TABLE requirement_items RENAME TO template_items;

ALTER TABLE requirement_sets RENAME CONSTRAINT requirement_sets_position_department_contract_type_version_key
    TO plan_templates_position_department_contract_type_version_key;
ALTER TABLE requirement_sets RENAME CONSTRAINT requirement_sets_pkey TO plan_templates_pkey;
ALTER TABLE requirement_sets RENAME TO plan_templates;
"""


def upgrade() -> None:
    op.get_bind().exec_driver_sql(UPGRADE)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE)
