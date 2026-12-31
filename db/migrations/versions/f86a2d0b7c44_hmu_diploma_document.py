"""Accept Hanoi Medical University diplomas in the credential workflow."""

from alembic import op

revision = "f86a2d0b7c44"
down_revision = "e75f0c8b4d31"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE credential_documents DROP CONSTRAINT credential_documents_document_type_check")
    op.execute("ALTER TABLE credential_documents ADD CONSTRAINT credential_documents_document_type_check "
               "CHECK (document_type IN ('KCB_PRACTICE_LICENSE','LEGACY_KCB_CERTIFICATE','HMU_UNIVERSITY_DIPLOMA'))")
    op.execute("""CREATE OR REPLACE FUNCTION credential_invalidate_profile() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE employee_key uuid;
    BEGIN
        IF TG_TABLE_NAME = 'staff' THEN
            SELECT id INTO employee_key FROM employees WHERE staff_id=NEW.id;
        ELSIF TG_TABLE_NAME = 'employees' THEN
            employee_key := NEW.id;
        ELSE
            employee_key := NEW.employee_id;
        END IF;
        UPDATE credential_documents SET state=(state - 'comparison_id' - 'decision_id') ||
            jsonb_build_object('auto_status','PENDING','auto_reason','PROFILE_CHANGED'),
            revision=revision+1,updated_at=now() WHERE employee_id=employee_key;
        UPDATE plan_items SET status='waiting_approval',completed_at=NULL,completed_by=NULL
            WHERE id IN (SELECT checklist_item_id FROM credential_documents WHERE employee_id=employee_key);
        RETURN NEW;
    END $$""")


def downgrade():
    op.execute("""CREATE OR REPLACE FUNCTION credential_invalidate_profile() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE employee_key uuid;
    BEGIN
        IF TG_TABLE_NAME = 'staff' THEN
            SELECT id INTO employee_key FROM employees WHERE staff_id=NEW.id;
        ELSIF TG_TABLE_NAME = 'employees' THEN
            employee_key := NEW.id;
        ELSE
            employee_key := NEW.employee_id;
        END IF;
        UPDATE credential_documents SET state=state - 'comparison_id' - 'decision_id',
            revision=revision+1,updated_at=now() WHERE employee_id=employee_key;
        UPDATE plan_items SET status='waiting_approval',completed_at=NULL,completed_by=NULL
            WHERE id IN (SELECT checklist_item_id FROM credential_documents WHERE employee_id=employee_key);
        RETURN NEW;
    END $$""")
    op.execute("ALTER TABLE credential_documents DROP CONSTRAINT credential_documents_document_type_check")
    op.execute("ALTER TABLE credential_documents ADD CONSTRAINT credential_documents_document_type_check "
               "CHECK (document_type IN ('KCB_PRACTICE_LICENSE','LEGACY_KCB_CERTIFICATE'))")
