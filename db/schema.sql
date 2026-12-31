-- Sinh tự động từ ARCHITECTURE.md §4.3 bằng `make schema`. Không sửa tay.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS citext;

-- =====================================================================
-- P0 — Con người
-- =====================================================================

-- Danh bạ toàn tổ chức: HR, mentor, quản lý, IT. Nguồn của tool lookup_contact.
CREATE TABLE staff (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name   text        NOT NULL,
    title       text,
    department  text,
    email       citext UNIQUE,
    phone       text,
    manager_id  uuid REFERENCES staff(id),
    is_active   boolean     NOT NULL DEFAULT true,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX staff_dept_idx ON staff (department) WHERE is_active;

-- Tài khoản đăng nhập. HR có users+staff; nhân viên mới có users+staff+employees;
-- mentor chỉ cần staff (xuất hiện trong danh bạ, không cần login).
CREATE TABLE users (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    staff_id      uuid   NOT NULL UNIQUE REFERENCES staff(id),
    email         citext NOT NULL UNIQUE,
    password_hash text   NOT NULL,
    role          text   NOT NULL CHECK (role IN ('employee','hr','approver','manager')),
    is_active     boolean NOT NULL DEFAULT true,
    must_change_password boolean NOT NULL DEFAULT false,
    last_login_at timestamptz
);

CREATE TABLE employees (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    staff_id             uuid NOT NULL UNIQUE REFERENCES staff(id),
    position             text NOT NULL,
    department           text NOT NULL,
    branch               text NOT NULL,
    contract_type        text NOT NULL
        CHECK (contract_type IN ('fulltime','probation','intern','parttime','collaborator')),
    level                text,
    start_date           date NOT NULL,
    shift                text NOT NULL DEFAULT 'office'
        CHECK (shift IN ('office','rotating','night')),
    manager_staff_id     uuid REFERENCES staff(id),
    mentor_staff_id      uuid REFERENCES staff(id),
    previous_employee_id uuid REFERENCES employees(id),   -- rehire
    status               text NOT NULL DEFAULT 'preboarding'
        CHECK (status IN ('preboarding','active','paused','completed','terminated')),
    locale               text NOT NULL DEFAULT 'vi',
    consent_at           timestamptz,                     -- NĐ 13/2023/NĐ-CP
    photo                bytea,
    created_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX employees_start_idx  ON employees (start_date);
CREATE INDEX employees_status_idx ON employees (status, department);

-- =====================================================================
-- P0 — Chủ đề tri thức
-- =====================================================================

-- volatility='high' → agent trả lời kèm owner_staff_id để nhân viên xác nhận lại.
CREATE TABLE topics (
    key            text PRIMARY KEY,          -- 'leave-policy', 'day1-schedule'
    name           text NOT NULL,
    volatility     text NOT NULL DEFAULT 'low' CHECK (volatility IN ('low','high')),
    owner_staff_id uuid REFERENCES staff(id)
);

-- =====================================================================
-- P0 — Lộ trình và checklist
-- =====================================================================

-- Bộ yêu cầu bắt buộc theo phạm vi: những gì quy chế / pháp luật bắt MỌI người ở phạm vi
-- đó phải làm. Không phải template lộ trình — phần còn lại agent sinh riêng từng người.
CREATE TABLE requirement_sets (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name          text NOT NULL,
    position      text,            -- NULL = mọi vị trí
    department    text,            -- NULL = mọi phòng ban
    contract_type text,            -- NULL = mọi loại hợp đồng
    version       int  NOT NULL DEFAULT 1,
    is_active     boolean NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (position, department, contract_type, version)
);

-- Mỗi dòng là một yêu cầu; mọi dòng đều bắt buộc nên không có cột `required`.
CREATE TABLE requirement_items (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    set_id      uuid NOT NULL REFERENCES requirement_sets(id) ON DELETE CASCADE,
    key         text NOT NULL,     -- slug ổn định = plan_items.source_key của mục phủ yêu cầu
    title       text NOT NULL,     -- tiêu đề chuẩn; mục phủ yêu cầu luôn dùng tiêu đề này
    description text,              -- mô tả chuẩn, dùng khi chèn bù
    phase       text NOT NULL
        CHECK (phase IN ('preboarding','day1','week1','day30','day60','day90')),
    offset_days int,                              -- hạn tương đối; NULL khi hạn theo sự kiện
    deadline_event text,                          -- cụm hạn nguyên văn đã kiểm trong câu trích
    verify_by   text NOT NULL DEFAULT 'self'
        CHECK (verify_by IN ('self','system','approver')),
    weight      int  NOT NULL DEFAULT 1,
    owner_role  text,                             -- 'hr' | 'it' | 'mentor' | 'manager'
    -- Được phủ bằng "nộp bản gốc chứng chỉ để xác minh" khi CV khai có (PRD FR-2.2b).
    accepts_prior_cert boolean NOT NULL DEFAULT false,
    topic_key   text REFERENCES topics(key),
    sort_order  int  NOT NULL DEFAULT 0,
    -- Xuất xứ: yêu cầu được rút trích từ tài liệu nào, bằng câu nào. NULL = do người thêm tay.
    -- Câu trích phải có thật trong tài liệu (scripts/extract_requirements.py kiểm trước khi nạp).
    -- `source_document_id` là mã corpus (VD 'BX-START') hoặc uuid của documents, tuỳ nguồn rút
    -- trích, nên luôn kèm tiêu đề để hiện cho người đọc mà không phải join hai kho khác nhau.
    source_document_id text,
    source_document_title text,
    source_quote       text,
    UNIQUE (set_id, key),
    CONSTRAINT requirement_deadline CHECK ((offset_days IS NULL) <> (deadline_event IS NULL)),
    CONSTRAINT requirement_provenance CHECK ((source_document_id IS NULL) = (source_quote IS NULL))
);

CREATE TABLE onboarding_plans (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id  uuid NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    requirement_set_id uuid REFERENCES requirement_sets(id),
    revision     int  NOT NULL DEFAULT 1,
    status       text NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft','active','archived')),
    generated_by text NOT NULL DEFAULT 'agent',
    generated_at timestamptz NOT NULL DEFAULT now()
);
-- Mỗi nhân viên chỉ có đúng một lộ trình đang chạy.
CREATE UNIQUE INDEX plans_one_active_idx ON onboarding_plans (employee_id)
    WHERE status = 'active';

CREATE TABLE plan_items (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    plan_id        uuid NOT NULL REFERENCES onboarding_plans(id) ON DELETE CASCADE,
    source_key     text,                          -- = requirement_items.key nếu mục phủ yêu cầu
    origin         text NOT NULL DEFAULT 'hr'
        CHECK (origin IN ('requirement','agent','hr')),
    title          text NOT NULL,
    description    text,
    phase          text NOT NULL,
    due_at         timestamptz,
    owner_staff_id uuid REFERENCES staff(id),
    verify_by      text NOT NULL DEFAULT 'self'
        CHECK (verify_by IN ('self','system','approver')),
    -- Thao tác người mới phải làm để đóng mục; FE map thẳng sang widget (tích / phiếu / kéo thả ảnh).
    action_type    text NOT NULL DEFAULT 'check'
        CHECK (action_type IN ('check','form','upload','evidence','system')),
    required       boolean NOT NULL DEFAULT true,
    weight         int  NOT NULL DEFAULT 1,
    status         text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','in_progress','waiting_approval','done','skipped','blocked')),
    completed_at   timestamptz,
    completed_by   uuid REFERENCES users(id),
    evidence       jsonb,
    topic_key      text REFERENCES topics(key),
    -- {reason, cv_quote?, mode?} — lý do agent đưa mục này vào lộ trình của người này.
    rationale      jsonb,
    CONSTRAINT done_needs_timestamp CHECK (status <> 'done' OR completed_at IS NOT NULL),
    -- Mục phủ yêu cầu phải mang key yêu cầu và luôn bắt buộc; agent không tạo được mục bắt buộc.
    -- HR nâng một mục của agent thành bắt buộc → mục đó chuyển origin = 'hr' (HR chịu trách nhiệm).
    CONSTRAINT requirement_item_shape CHECK (origin <> 'requirement' OR (source_key IS NOT NULL AND required)),
    CONSTRAINT agent_item_optional   CHECK (origin <> 'agent' OR (NOT required AND verify_by = 'self'))
);
CREATE UNIQUE INDEX plan_items_source_idx ON plan_items (plan_id, source_key)
    WHERE source_key IS NOT NULL;
CREATE INDEX plan_items_status_idx ON plan_items (plan_id, status);
-- Quét quá hạn cho cron và dashboard.
CREATE INDEX plan_items_due_idx ON plan_items (due_at)
    WHERE status NOT IN ('done','skipped');

CREATE TABLE plan_evidence_files (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    item_id      uuid NOT NULL REFERENCES plan_items(id) ON DELETE CASCADE,
    filename     text NOT NULL,
    content_type text NOT NULL,
    body         bytea NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX plan_evidence_files_item_idx ON plan_evidence_files(item_id);

-- =====================================================================
-- P0 — Nhập lô: Excel trúng tuyển + CV → lộ trình nháp cá nhân hoá
-- =====================================================================

-- Một lượt HR thả Excel + N CV. File gốc không lưu; văn bản CV bị xoá khi xong (NĐ 13).
CREATE TABLE intake_batches (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_by   uuid NOT NULL REFERENCES users(id),
    roster_file  text NOT NULL,                   -- tên file Excel, để HR nhận ra lô
    status       text NOT NULL DEFAULT 'processing'
        CHECK (status IN ('processing','ready','committed','cancelled')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    purge_after  timestamptz NOT NULL DEFAULT now() + interval '7 days'
);

-- Một dòng = một người. roster (Excel) quyết định; CV chỉ để cá nhân hoá.
-- Lộ trình nháp nằm ở draft_items vì employee chưa tồn tại cho tới khi HR bấm "Tạo".
CREATE TABLE intake_items (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),  -- idempotency key khi "Tạo"
    batch_id             uuid NOT NULL REFERENCES intake_batches(id) ON DELETE CASCADE,
    row_number           int,                     -- NULL = CV không có dòng Excel
    roster               jsonb,                   -- các cột Excel đã validate
    row_errors           jsonb NOT NULL DEFAULT '{}'::jsonb,  -- {cột: lỗi} của ô sai giá trị
    cv_filename          text,
    photo                bytea,
    photo_source         text CHECK (photo_source = 'cv'),
    match_method         text CHECK (match_method IN ('file_cv','email','phone')),
    cv_text              text,                    -- đã che PII, đã cắt đoạn giống chỉ thị
    profile              jsonb,                   -- hồ sơ năng lực LLM trích, mỗi trường kèm cv_quote
    requirement_set_id   uuid REFERENCES requirement_sets(id),
    draft_items          jsonb,                   -- lộ trình riêng đã qua kiểm độ phủ, cùng dạng plan_items
    rejected_items       jsonb NOT NULL DEFAULT '[]'::jsonb,
    flags                text[] NOT NULL DEFAULT '{}'
        CHECK (flags <@ ARRAY['missing_decision','duplicate','possible_rehire',
                              'instruction_like_content','roster_cv_mismatch',
                              'unknown_manager','fallback_requirement_set','no_cv','has_photo','no_photo',
                              'unreadable','not_personalized','item_rejected',
                              'requirement_backfilled','cv_ocr_used','cv_ocr_low_confidence','cv_ocr_reviewed',
                              'cv_blank_page','cv_read_timeout','cv_read_failed','cv_page_limit','cv_image_limit',
                              'cv_ocr_disabled','cv_ocr_unavailable','cv_ocr_failed','cv_ocr_unreadable',
                              'cv_docx_converter_unavailable']),
    -- HR đã xem đoạn giống chỉ thị: cờ vẫn hiện, nhưng không còn chặn "Tạo".
    instruction_acknowledged boolean NOT NULL DEFAULT false,
    processing_started_at timestamptz,             -- phát hiện dòng kẹt ở 'extracting'
    status               text NOT NULL DEFAULT 'uploaded'
        CHECK (status IN ('uploaded','extracting','needs_review','created','rejected')),
    created_employee_id  uuid UNIQUE REFERENCES employees(id),
    UNIQUE (batch_id, row_number),
    CONSTRAINT created_has_employee CHECK (status <> 'created' OR created_employee_id IS NOT NULL),
    -- NĐ 13: xong việc thì không còn văn bản CV hay hồ sơ năng lực trong DB.
    CONSTRAINT cv_purged_when_done CHECK (
        status NOT IN ('created','rejected') OR (cv_text IS NULL AND profile IS NULL))
);
CREATE INDEX intake_items_batch_idx ON intake_items (batch_id, status);

-- =====================================================================
-- P0 — Kho RAG nghiên cứu / mô phỏng (tách khỏi documents/doc_chunks vận hành)
-- =====================================================================

-- Một collection = một snapshot đầy đủ của một corpus; nạp lại thay thế toàn bộ.
-- 'research' = nguồn thật đã diễn giải (chỉ tra cứu); 'simulation' = thế giới giả lập BX.
-- Không bảng nào ở đây là chính sách vận hành hay quyền hành động.
CREATE TABLE research_rag_collections (
    namespace       text NOT NULL CHECK (namespace IN ('research','simulation')),
    collection      text NOT NULL,
    fingerprint     text NOT NULL,                -- băm của snapshot + model; trùng → 'unchanged'
    embedding_model text NOT NULL,
    updated_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (namespace, collection)
);

-- vector không cố định số chiều: mỗi collection một model (MiniLM 384, OpenAI 1536…).
-- Corpus nhỏ → cosine chính xác sau khi lọc metadata; cố ý chưa dùng HNSW.
CREATE TABLE research_rag_chunks (
    namespace       text NOT NULL,
    collection      text NOT NULL,
    chunk_id        text NOT NULL,                -- băm ổn định (namespace, bản ghi, thứ tự, nội dung)
    record_id       text NOT NULL,
    content         text NOT NULL,
    metadata        jsonb NOT NULL,               -- organization, audience, scope, topic_key, hiệu lực, synthetic…
    embedding_model text NOT NULL,
    embedding       vector NOT NULL,
    search_text     text NOT NULL,                -- chuẩn hoá bỏ dấu cho full-text 'simple'
    search_vector   tsvector GENERATED ALWAYS AS (to_tsvector('simple', search_text)) STORED,
    PRIMARY KEY (namespace, collection, chunk_id),
    FOREIGN KEY (namespace, collection) REFERENCES research_rag_collections(namespace, collection)
);
CREATE INDEX research_rag_lexical_idx ON research_rag_chunks USING gin (search_vector);
CREATE INDEX research_rag_metadata_idx ON research_rag_chunks USING gin (metadata);

-- =====================================================================
-- P0 — Tài liệu và vector
-- =====================================================================

CREATE TABLE documents (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    changeset_id   uuid,                          -- FK thêm ở P2
    title          text NOT NULL,
    topic_key      text NOT NULL REFERENCES topics(key),
    -- Tổ chức ban hành. Khác tổ chức của hệ thống thì không được nhận vào kho vận hành.
    source_organization text NOT NULL DEFAULT 'BX',
    -- {} = áp dụng tất cả. Khoá: position, department, branch, contract_type, level.
    -- Khoá không có nghĩa là mọi giá trị. VD: {"position":["Điều dưỡng"],"department":["Khoa Nội"]}
    scope          jsonb NOT NULL DEFAULT '{}'::jsonb,
    version        text NOT NULL DEFAULT '1',
    status         text NOT NULL DEFAULT 'staging'
        CHECK (status IN ('staging','active','superseded','failed')),
    effective_from date NOT NULL,
    effective_to   date,
    source_uri     text,
    -- true = dữ liệu giả lập để demo. Giao diện PHẢI gắn nhãn "không phải quy định thật".
    synthetic      boolean NOT NULL DEFAULT false,
    uploaded_by    uuid REFERENCES users(id),
    superseded_by  uuid REFERENCES documents(id),
    created_at     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT effective_range CHECK (effective_to IS NULL OR effective_to >= effective_from)
);
CREATE INDEX documents_topic_idx ON documents (topic_key, status);
CREATE INDEX documents_scope_idx ON documents USING gin (scope);
CREATE INDEX documents_organization_idx ON documents (source_organization, status, effective_from);

CREATE TABLE doc_chunks (
    id          bigserial PRIMARY KEY,
    document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ord         int  NOT NULL,
    heading     text,
    content     text NOT NULL,
    -- Không cố định số chiều: đổi model embedding không cần migration. Đổi lại là không có ANN,
    -- nên truy xuất quét toàn bộ tập đã lọc (giống research_rag_chunks).
    embedding   vector NOT NULL,
    embedding_model text NOT NULL DEFAULT 'text-embedding-3-small',
    UNIQUE (document_id, ord)
);
CREATE INDEX doc_chunks_model_idx ON doc_chunks (embedding_model);

-- Bản gốc HR tải lên được giữ lại để người duyệt đối chiếu đoạn với nguồn.
CREATE TABLE knowledge_uploads (
    document_id uuid PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
    filename text NOT NULL,
    content_type text NOT NULL,
    sha256 text NOT NULL,
    body bytea NOT NULL,
    -- Markdown trung gian (PDF: trang, tiêu đề, bảng) mà chunker đã đọc. NULL = tải lên trước khi có cột này.
    markdown text
);

-- =====================================================================
-- P0 — Hội thoại
-- =====================================================================

CREATE TABLE threads (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),  -- = LangGraph thread_id
    employee_id      uuid NOT NULL UNIQUE REFERENCES employees(id) ON DELETE CASCADE,
    summary          text NOT NULL DEFAULT '',
    summary_upto_msg bigint,
    last_message_at  timestamptz
);

CREATE TABLE messages (
    id           bigserial PRIMARY KEY,
    thread_id    uuid NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
    role         text NOT NULL CHECK (role IN ('user','assistant','hr','system')),
    content      text NOT NULL,
    citations    jsonb NOT NULL DEFAULT '[]'::jsonb,
    status       text,                                -- quyết định của agent: answered, general_knowledge, insufficient_evidence...
    warning      text,                                -- cảnh báo kèm câu trả lời, giữ lại khi tải lại lịch sử
    contact_hr   boolean NOT NULL DEFAULT false,      -- lượt này có mời chuyển câu hỏi cho HR hay không
    intent       text,
    model        text,
    model_tier   text CHECK (model_tier IN ('small','large')),
    tokens_in    int,
    tokens_out   int,
    cost_usd     numeric(10,6),
    pii_redacted boolean NOT NULL DEFAULT false,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX messages_thread_idx ON messages (thread_id, created_at DESC);

-- =====================================================================
-- P1 — Hành động, duyệt, nhắc việc
-- =====================================================================

CREATE TABLE approvals (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id       uuid NOT NULL REFERENCES employees(id),
    kind              text NOT NULL
        CHECK (kind IN ('system_access','access_revoke','policy_exception','plan_change')),
    payload           jsonb NOT NULL,
    thread_id         uuid REFERENCES threads(id),   -- graph đang interrupt ở đây
    checkpoint_id     text,                          -- điểm resume
    requested_at      timestamptz NOT NULL DEFAULT now(),
    sla_due_at        timestamptz NOT NULL,
    status            text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','approved','rejected','cancelled')),
    approver_staff_id uuid REFERENCES staff(id),
    decided_at        timestamptz,
    reason            text,
    CONSTRAINT decision_needs_reason
        CHECK (status <> 'rejected' OR reason IS NOT NULL)
);
CREATE INDEX approvals_sla_idx ON approvals (sla_due_at) WHERE status = 'pending';

-- Mọi lần gọi ra ngoài đi qua bảng này: idempotency + retry + không bao giờ
-- báo "đã tạo" khi chưa xác nhận được.
CREATE TABLE tool_calls (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id     uuid REFERENCES employees(id),
    approval_id     uuid REFERENCES approvals(id),
    tool_name       text NOT NULL,
    idempotency_key text NOT NULL UNIQUE,
    request         jsonb NOT NULL,
    response        jsonb,
    status          text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','succeeded','failed')),
    attempts        int  NOT NULL DEFAULT 0,
    last_error      text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz
);

CREATE TABLE reminders (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id  uuid NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    plan_item_id uuid REFERENCES plan_items(id) ON DELETE CASCADE,
    kind         text NOT NULL,      -- 'welcome' | 'due_soon' | 'overdue' | 'checkin'
    template_key text NOT NULL,      -- nội dung soạn LÚC GỬI, không lưu sẵn
    refs         jsonb NOT NULL DEFAULT '[]'::jsonb,   -- topic_key mà tin này phụ thuộc
    scheduled_at timestamptz NOT NULL,
    attempt      int  NOT NULL DEFAULT 1 CHECK (attempt BETWEEN 1 AND 3),
    status       text NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled','held','sent','cancelled','failed')),
    held_reason  text,
    channel      text NOT NULL DEFAULT 'in_app',
    sent_at      timestamptz
);
CREATE INDEX reminders_due_idx ON reminders (scheduled_at)
    WHERE status IN ('scheduled','held');

-- =====================================================================
-- P1 — Memory, escalation, audit
-- =====================================================================

-- Namespace theo employee_id. Không bao giờ lưu nội dung phản ánh nhạy cảm ở đây.
CREATE TABLE memory_notes (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id uuid NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    kind        text NOT NULL CHECK (kind IN ('preference','event','blocker','checkin')),
    content     text NOT NULL,
    embedding   vector(1536),
    created_at  timestamptz NOT NULL DEFAULT now(),
    expires_at  timestamptz
);
CREATE INDEX memory_notes_emp_idx ON memory_notes (employee_id);
CREATE INDEX memory_notes_vec_idx ON memory_notes USING hnsw (embedding vector_cosine_ops);

CREATE TABLE escalations (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id       uuid NOT NULL REFERENCES employees(id),
    thread_id         uuid REFERENCES threads(id),
    question          text NOT NULL,
    topic_key         text REFERENCES topics(key),
    sensitivity       text NOT NULL DEFAULT 'normal' CHECK (sensitivity IN ('normal','high')),
    exclude_staff_id  uuid REFERENCES staff(id),   -- không được chuyển cho người này
    status            text NOT NULL DEFAULT 'open'
        CHECK (status IN ('open','assigned','answered','closed')),
    assigned_staff_id uuid REFERENCES staff(id),
    answer            text,
    added_to_kb       boolean NOT NULL DEFAULT false,
    created_at        timestamptz NOT NULL DEFAULT now(),
    answered_at       timestamptz,
    CONSTRAINT no_self_assign
        CHECK (assigned_staff_id IS NULL OR assigned_staff_id <> exclude_staff_id)
);
CREATE INDEX escalations_open_idx ON escalations (status, created_at);

CREATE TABLE audit_log (
    id            bigserial PRIMARY KEY,
    actor_user_id uuid REFERENCES users(id),
    actor_kind    text NOT NULL DEFAULT 'user' CHECK (actor_kind IN ('user','agent','system')),
    action        text NOT NULL,
    target_type   text NOT NULL,
    target_id     text,
    payload       jsonb NOT NULL DEFAULT '{}'::jsonb,
    at            timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_target_idx ON audit_log (target_type, target_id, at DESC);
REVOKE UPDATE, DELETE ON audit_log FROM PUBLIC;

-- Thông báo nhanh: thay đổi đã xảy ra ngoài đời nhưng chưa có văn bản chính thức.
-- confirmed_at IS NULL = bản nháp agent dựng, chưa có hiệu lực.
CREATE TABLE notices (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    title           text NOT NULL,
    body            text NOT NULL,
    priority        text NOT NULL DEFAULT 'normal'
        CHECK (priority IN ('normal','attention','urgent')),
    topic_key       text REFERENCES topics(key),
    scope           jsonb NOT NULL DEFAULT '{}'::jsonb,
    author_staff_id uuid NOT NULL REFERENCES staff(id),
    authority       text NOT NULL,                 -- 'Trưởng phòng HR'
    source_kind     text NOT NULL DEFAULT 'text'
        CHECK (source_kind IN ('text','voice','image')),
    raw_uri         text,
    effective_from  timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL,
    confirmed_at    timestamptz,
    replaced_by_document_id uuid REFERENCES documents(id),
    CONSTRAINT notice_window CHECK (expires_at > effective_from)
);
CREATE INDEX notices_live_idx ON notices (topic_key) WHERE confirmed_at IS NOT NULL;

-- =====================================================================
-- P2 — Changeset, cờ stale, tín hiệu thực tế, cache
-- =====================================================================

CREATE TABLE changesets (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    title        text NOT NULL,
    created_by   uuid NOT NULL REFERENCES users(id),
    status       text NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft','processing','active','failed')),
    priority     int  NOT NULL DEFAULT 0,   -- = số nhân viên bắt đầu hôm nay bị ảnh hưởng
    created_at   timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz
);
ALTER TABLE documents
    ADD CONSTRAINT documents_changeset_fk
    FOREIGN KEY (changeset_id) REFERENCES changesets(id);

CREATE TABLE topic_flags (
    topic_key    text PRIMARY KEY REFERENCES topics(key),
    state        text NOT NULL CHECK (state IN ('ok','stale')),
    changeset_id uuid REFERENCES changesets(id),
    note         text,
    set_at       timestamptz NOT NULL DEFAULT now()
);

-- Nhân viên mới là cảm biến: họ ở văn phòng và nghe được thực tế trước hệ thống.
CREATE TABLE discrepancy_reports (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    topic_key           text NOT NULL REFERENCES topics(key),
    claim               text NOT NULL,
    reported_by         uuid NOT NULL REFERENCES employees(id),
    source_staff_id     uuid REFERENCES staff(id),   -- ai đã nói điều đó ngoài đời
    status              text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','confirmed','rejected')),
    confirmed_by        uuid REFERENCES staff(id),
    resulting_notice_id uuid REFERENCES notices(id),
    created_at          timestamptz NOT NULL DEFAULT now()
);

-- scope_hash: cùng câu hỏi nhưng khác hồ sơ (thực tập sinh vs chính thức) phải
-- là hai entry khác nhau, nếu không cache sẽ trả lời sai người.
CREATE TABLE faq_cache (
    id         bigserial PRIMARY KEY,
    topic_key  text REFERENCES topics(key),
    question   text NOT NULL,
    embedding  vector(1536) NOT NULL,
    answer     text NOT NULL,
    citations  jsonb NOT NULL DEFAULT '[]'::jsonb,
    scope_hash text NOT NULL,
    hits       int  NOT NULL DEFAULT 0,
    expires_at timestamptz NOT NULL
);
CREATE INDEX faq_cache_vec_idx ON faq_cache USING hnsw (embedding vector_cosine_ops);
CREATE INDEX faq_cache_topic_idx ON faq_cache (topic_key);
