-- Credential contract v1. Immutable typed records keep every source separate.
CREATE TABLE credential_profiles (
    employee_id uuid PRIMARY KEY REFERENCES employees(id),
    version integer NOT NULL DEFAULT 0,
    date_of_birth date,
    identity_document_type text CHECK (identity_document_type IN ('CMND','CCCD')),
    identity_document_number text CHECK (identity_document_number ~ '^[0-9]{9,12}$'),
    identity_document_issued_on date,
    identity_document_issuer text,
    provenance text NOT NULL DEFAULT 'SELF_DECLARED' CHECK (provenance IN ('SELF_DECLARED','HR_CHECKED')),
    updated_by uuid REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE credential_documents (
    id uuid PRIMARY KEY,
    employee_id uuid NOT NULL REFERENCES employees(id),
    organization text NOT NULL,
    document_type text NOT NULL CHECK (document_type IN ('KCB_PRACTICE_LICENSE','LEGACY_KCB_CERTIFICATE','HMU_UNIVERSITY_DIPLOMA')),
    is_simulation boolean NOT NULL DEFAULT false,
    checklist_item_id uuid UNIQUE REFERENCES plan_items(id),
    revision integer NOT NULL DEFAULT 0,
    state jsonb NOT NULL DEFAULT '{}',
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX credential_documents_owner ON credential_documents(employee_id,created_at);

CREATE TABLE credential_files (
    id uuid PRIMARY KEY,
    document_id uuid NOT NULL REFERENCES credential_documents(id),
    kind text NOT NULL CHECK (kind IN ('IMAGE','EVIDENCE')),
    content_type text NOT NULL CHECK (content_type IN ('image/png','image/jpeg')),
    body bytea NOT NULL CHECK (octet_length(body) BETWEEN 1 AND 5242880),
    sha256 text NOT NULL,
    metadata jsonb NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    retention_until timestamptz NOT NULL
);

CREATE TABLE credential_records (
    id uuid PRIMARY KEY,
    document_id uuid NOT NULL REFERENCES credential_documents(id),
    kind text NOT NULL CHECK (kind IN ('VERSION','OCR','EXTRACTION','LOOKUP','COMPARISON','DECISION')),
    payload jsonb NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX credential_records_history ON credential_records(document_id,created_at,id);

CREATE TABLE credential_requests (
    actor_id uuid NOT NULL REFERENCES users(id),
    request_key uuid NOT NULL,
    request_hash text NOT NULL,
    result jsonb NOT NULL,
    PRIMARY KEY(actor_id,request_key)
);

-- Prevent ordinary application updates to historical records. Retention deletion is a separate operation.
CREATE FUNCTION credential_immutable_record() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'credential history is immutable';
END $$;
CREATE TRIGGER credential_records_no_update BEFORE UPDATE ON credential_records
    FOR EACH ROW EXECUTE FUNCTION credential_immutable_record();

-- A changed profile invalidates prior comparisons and reopens only credential-managed tasks.
CREATE FUNCTION credential_invalidate_profile() RETURNS trigger LANGUAGE plpgsql AS $$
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
END $$;
CREATE TRIGGER credential_staff_changed AFTER UPDATE OF full_name ON staff FOR EACH ROW
    WHEN (OLD.full_name IS DISTINCT FROM NEW.full_name) EXECUTE FUNCTION credential_invalidate_profile();
CREATE TRIGGER credential_employee_changed AFTER UPDATE OF position,department ON employees FOR EACH ROW
    WHEN (OLD.position IS DISTINCT FROM NEW.position OR OLD.department IS DISTINCT FROM NEW.department)
    EXECUTE FUNCTION credential_invalidate_profile();
CREATE TRIGGER credential_identity_changed AFTER UPDATE ON credential_profiles FOR EACH ROW
    EXECUTE FUNCTION credential_invalidate_profile();

-- Existing generic HR checklist APIs cannot bypass a credential review.
CREATE FUNCTION credential_guard_checklist() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE credential_row credential_documents; decision_payload jsonb;
BEGIN
    SELECT * INTO credential_row FROM credential_documents WHERE checklist_item_id=NEW.id;
    IF NOT FOUND THEN RETURN NEW; END IF;
    IF NEW.verify_by <> 'approver' THEN RAISE EXCEPTION 'credential task requires professional approver'; END IF;
    IF NEW.status IN ('done','skipped') THEN
        SELECT payload INTO decision_payload FROM credential_records
            WHERE id=(credential_row.state->>'decision_id')::uuid AND document_id=credential_row.id AND kind='DECISION';
        IF NEW.status='skipped' OR credential_row.is_simulation
            OR decision_payload IS NULL OR decision_payload->>'decision' <> 'ACCEPT_DOCUMENT'
            OR decision_payload->>'comparison_id' IS DISTINCT FROM credential_row.state->>'comparison_id' THEN
            RAISE EXCEPTION 'credential task requires current accepted review';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER credential_checklist_guard BEFORE UPDATE ON plan_items
    FOR EACH ROW EXECUTE FUNCTION credential_guard_checklist();
