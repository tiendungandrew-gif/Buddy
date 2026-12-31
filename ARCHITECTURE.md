# Architecture — BO-06: Onboarding Buddy Agent

| | |
|---|---|
| Phiên bản | v0.3 — 2026-09-30 |
| Đội | P-145 |
| Sơ đồ | [docs/architecture_diagram.md](docs/architecture_diagram.md) |
| Liên quan | [Brief](docs/brief/README.md) · [PRD](docs/brief/01-prd.md) · [UI Flow](docs/brief/02-ui-flow.md) · [Use cases](docs/brief/04-usecases.md) |

---

## 1. System Overview

Agent đồng hành cùng nhân viên mới từ trước ngày đi làm đến hết thử việc: sinh lộ
trình riêng từng người từ CV, luôn phủ đủ bộ yêu cầu bắt buộc của vị trí (HR thả Excel
trúng tuyển + CV, duyệt trước khi kích hoạt), giao và theo dõi checklist, trả lời thắc mắc có trích dẫn nguồn,
và chủ động nhắc việc. HR giám sát qua dashboard và duyệt mọi hành động có tác động.

Kiến trúc ba lớp: **Next.js trên Vercel** → **FastAPI + LangGraph trên Render** →
**PostgreSQL + pgvector**. Một database duy nhất giữ dữ liệu nghiệp vụ, vector, và
checkpoint của LangGraph. Một cron job riêng chạy lịch nhắc việc.

Đây là hệ thống **stateful, chạy dài ngày**, không phải request-response. Ba hệ quả
chi phối toàn bộ thiết kế:

1. Trạng thái phải sống sót qua restart và qua nhiều tuần → checkpointer trong Postgres.
2. Agent phải tự lên tiếng → scheduler là một đường vào ngang hàng với HTTP request.
3. Agent có hành động thật → mọi hành động có tác động đi qua người duyệt.

## 2. Nguyên tắc kiến trúc

| # | Nguyên tắc | Hệ quả cụ thể |
|---|---|---|
| 1 | **Một database cho mọi thứ** | pgvector thay vì ChromaDB riêng; checkpoint và dữ liệu nghiệp vụ cùng Postgres, ghi ở các transaction riêng và khôi phục bằng thao tác idempotent |
| 2 | **Ràng buộc ở tầng dữ liệu, không ở prompt** | `verify_by`, `idempotency_key UNIQUE`, `exclude_staff_id`, partial unique index |
| 3 | **Trạng thái có cấu trúc thì để ngoài prompt** | Tiến độ checklist đọc bằng tool, không nhét vào context |
| 4 | **Thà nói không biết còn hơn nói sai** | Ngưỡng similarity, cờ stale, citation bắt buộc |
| 5 | **HITL là lưới an toàn cuối cùng** | Nó bắt cả lỗi do dữ liệu cũ mà thiết kế chưa lường trước |

## 3. Components

### 3.1 Frontend — Next.js (Vercel)
- App Router, hai nhóm route: `/me/*` (mobile-first) và `/hr/*` (desktop-first).
- Chat dùng SSE để stream token.
- State: React Query cho server state, không thêm store toàn cục.
- Xác thực: JWT trong httpOnly cookie; middleware chặn theo `role` trước khi render.

### 3.2 Backend — FastAPI (Render Web Service)
- Routes ở `src/backend/api/`, tách `/me/*` và `/hr/*`.
- `role` và `employee_id` lấy **từ token trong dependency**, không nhận từ body — đây
  là điểm chặn rò rỉ dữ liệu giữa các nhân viên.
- Pydantic validate toàn bộ input; lỗi trả về theo một schema thống nhất.

### 3.3 Agent — LangGraph
- State, node, tool: xem [PRD §7](docs/brief/01-prd.md) và [sơ đồ §3](docs/architecture_diagram.md).
- `AsyncPostgresSaver` làm checkpointer. Chat dùng `thread_id` = `threads.id`; mỗi yêu cầu
  cấp quyền dùng `thread_id` = `access:<approval.id>` để không chặn hội thoại.
- HITL dùng `interrupt()`: graph dừng, state nằm trong checkpointer và HR resume bằng
  `approval.id`. Cập nhật `approvals` có điều kiện; chạy lại cùng quyết định không ghi trùng.

### 3.4 Scheduler — Render Cron Job
Chạy mỗi 15 phút, làm bốn việc:
1. Quét `reminders` đến hạn → kiểm tra ca làm việc → kiểm tra cờ stale → gửi.
2. Quét `plan_items` quá hạn → sinh cảnh báo cho HR.
3. Quét `approvals` quá SLA → nhắc người duyệt, quá 2× SLA → báo cấp trên.
4. Cuối ngày: gửi HR bản đối soát (câu hỏi không trả lời được, điểm lệch, thông báo nhanh sắp hết hạn).

Tách khỏi web service vì Render free tier cho web service có thể ngủ.

### 3.5 Worker — ingest tài liệu và nhập lô CV
Xử lý changeset: parse → chunk → embed → ghi vào staging → chuyển active trong một
transaction. Hàng đợi **ưu tiên theo số nhân viên bắt đầu hôm nay bị ảnh hưởng**, không
FIFO.

Xử lý lô CV ([PRD §7.5](docs/brief/01-prd.md)): mỗi dòng một job, song song có giới hạn —
ghép CV → che PII → trích hồ sơ năng lực → agent sinh lộ trình riêng → kiểm độ phủ yêu
cầu bắt buộc (thiếu thì chèn bù) → `intake_items.draft_items`. LLM lỗi thì lộ trình chỉ
gồm mục chuẩn của bộ yêu cầu, không retry vô hạn.

### 3.6 Data layer — PostgreSQL 16 + pgvector
Xem §4.

## 4. Data Model

### 4.1 Vì sao schema này

| Quyết định | Lý do | Ngoại lệ được xử lý |
|---|---|---|
| `requirement_items.key` + `plan_items.source_key` | Định danh ổn định của **yêu cầu bắt buộc**: mục nào phủ yêu cầu nào, và khi sinh lại lộ trình thì yêu cầu đã có mục `done` phủ được coi là xong | EX-B1 đổi vị trí giữa chừng, EX-B8 rehire |
| Không có "template lộ trình", chỉ có `requirement_sets` | Phần dùng chung theo vị trí chỉ là những gì quy chế bắt buộc; phần còn lại agent sinh riêng từng người. Tách hai thứ để cá nhân hoá không phải trả giá bằng an toàn | EX-B5, EX-G2, EX-G4 |
| `verify_by` là cột, không phải quy ước UI | Mục đào tạo bắt buộc không thể tự tick — chặn ở API, không chỉ ẩn nút | EX-B5 báo xong nhưng chưa xong |
| `reminders.template_key` + `refs`, **không lưu nội dung** | Nội dung dựng lúc gửi từ dữ liệu hiện hành; `refs` cho biết tin này phụ thuộc chủ đề nào để giữ lại khi chủ đề đang cập nhật | KB-01 tin nhắn đóng gói sẵn |
| `topics` là bảng riêng, `volatility` là dữ liệu | "Chủ đề biến động cao thì trả lời kèm người xác nhận" trở thành một phép join, không phải một câu dặn trong prompt | KB-02, EX-A6 |
| `tool_calls.idempotency_key UNIQUE` | Idempotency ép ở tầng DB — graph chạy lại từ checkpoint không tạo task trùng | EX-C2 |
| `scope jsonb` + GIN thay vì cột cứng | Chính sách khác nhau theo chi nhánh / hợp đồng / cấp bậc; thêm chiều mới không cần migration | EX-A4 |
| `text` + `CHECK` thay vì `ENUM` | Thêm giá trị chỉ cần sửa constraint, không `ALTER TYPE` khoá bảng | Vận hành |
| `requirement_items.accepts_prior_cert` | Yêu cầu nào được phủ bằng chứng chỉ ngoài là **dữ liệu của bộ yêu cầu**, không phải phán đoán của LLM | EX-G2 chứng chỉ tự khai |
| Lộ trình nháp ở `intake_items.draft_items` (jsonb) | Employee chưa tồn tại trước khi HR bấm "Tạo"; nháp không cần ràng buộc của `plan_items` | EX-G5, EX-G7 |
| `plan_items.origin` + `rationale` | Mục đến từ đâu (yêu cầu / agent / HR), vì sao, trích câu nào — HR và nhân viên đều truy lại được | EX-G4 |
| CHECK `cv_purged_when_done` | Xoá CV là ràng buộc DB, không phải "nhớ gọi hàm dọn" | EX-G6, NĐ 13 |
| Partial unique index cho plan active | Một người chỉ có một lộ trình đang chạy — DB đảm bảo, không phải code | EX-B1 |
| `escalations.exclude_staff_id` | "Không chuyển phản ánh cho chính người bị phản ánh" là ràng buộc dữ liệu | EX-E2 |
| Không lưu cột `overdue` | Tính từ `due_at` — một sự thật, một chỗ | Tránh dữ liệu lệch |
| `audit_log` append-only, REVOKE UPDATE/DELETE | Audit trail cho cấp quyền chạm dữ liệu bệnh nhân phải không sửa được | G3, miền y tế |

### 4.2 Thứ tự xây

| Tier | Bảng | Khi nào |
|---|---|---|
| **P0** (14) | `staff` `users` `employees` `topics` `requirement_sets` `requirement_items` `onboarding_plans` `plan_items` `intake_batches` `intake_items` `documents` `doc_chunks` `threads` `messages` | Tuần 1–2, đủ cho phần Cơ bản |
| **P1** (7) | `approvals` `tool_calls` `reminders` `memory_notes` `escalations` `audit_log` `notices` | Tuần 3, phần Nâng cao |
| **P2** (4) | `changesets` `topic_flags` `discrepancy_reports` `faq_cache` | Tuần 4, KB-01/KB-02 và tối ưu chi phí |

LangGraph tự tạo `checkpoints`, `checkpoint_writes`, `checkpoint_blobs` khi gọi
`AsyncPostgresSaver.setup()`. Không tự viết ba bảng này.

### 4.3 DDL

DDL dưới đây là nguồn duy nhất của schema; đưa nguyên văn vào migration Alembic đầu
tiên, không chép tay lại.

```sql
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
```

### 4.4 Hai truy vấn đáng chú ý

**Truy xuất RAG có lọc quyền và độ tươi** — lọc ở SQL, không ở prompt:

```sql
SELECT c.content, d.title, d.version, d.effective_from, t.volatility, t.owner_staff_id
FROM doc_chunks c
JOIN documents d ON d.id = c.document_id
JOIN topics    t ON t.key = d.topic_key
WHERE d.status = 'active'
  AND d.effective_from <= current_date
  AND (d.effective_to IS NULL OR d.effective_to >= current_date)
  AND (NOT d.scope ? 'department'    OR d.scope->'department'    ? :department)
  AND (NOT d.scope ? 'contract_type' OR d.scope->'contract_type' ? :contract_type)
  AND (NOT d.scope ? 'branch'        OR d.scope->'branch'        ? :branch)
ORDER BY c.embedding <=> :query_embedding
LIMIT 20;
```

**Sinh lại lộ trình mà giữ tiến độ** — mang sang mục đã xong, rồi chỉ sinh cho yêu cầu
chưa được phủ:

```sql
-- 1. Mọi mục đã xong của lộ trình cũ đi sang lộ trình mới, nguyên trạng.
INSERT INTO plan_items (plan_id, source_key, origin, title, description, phase, due_at,
                        verify_by, action_type, required, weight, status, completed_at, completed_by,
                        evidence, topic_key, rationale)
SELECT :new_plan_id, source_key, origin, title, description, phase, due_at,
       verify_by, action_type, required, weight, status, completed_at, completed_by,
       evidence, topic_key, rationale
FROM plan_items
WHERE plan_id = :old_plan_id AND status = 'done';

-- 2. Yêu cầu của bộ mới chưa có mục đã xong nào phủ → đưa cho agent (hoặc chèn mục chuẩn).
SELECT ri.*
FROM requirement_items ri
WHERE ri.set_id = :new_set_id
  AND NOT EXISTS (SELECT 1 FROM plan_items p
                  WHERE p.plan_id = :new_plan_id AND p.source_key = ri.key);
```

### 4.5 Kiểm chứng schema

DDL ở §4.3 đã chạy sạch trên PostgreSQL 16 + pgvector, và [db/check_schema.sql](db/check_schema.sql)
kiểm tra các ràng buộc nghiệp vụ (lộ trình, nguồn gốc mục, nhập lô CV…) cùng hai truy vấn ở §4.4 có thật sự chặn/trả về đúng
như mô tả. Chạy lại sau mỗi lần sửa schema — nhanh nhất là `make check-schema` (dùng luôn Postgres
của `docker compose`), hoặc dựng container riêng:

```bash
docker run -d --name p145pg -e POSTGRES_PASSWORD=x pgvector/pgvector:pg16
```

```bash
python3 -c "import re,pathlib;print(re.findall(r'\x60\x60\x60sql\n(.*?)\x60\x60\x60',pathlib.Path('ARCHITECTURE.md').read_text(),re.S)[0])" > /tmp/schema.sql
```

```bash
docker exec p145pg psql -U postgres -c "CREATE DATABASE p145;" && docker cp /tmp/schema.sql p145pg:/tmp/ && docker cp db/check_schema.sql p145pg:/tmp/ && docker exec p145pg psql -U postgres -d p145 -q -v ON_ERROR_STOP=1 -f /tmp/schema.sql && docker exec p145pg psql -U postgres -d p145 -tA -f /tmp/check_schema.sql
```

Mọi dòng kết quả phải bắt đầu bằng `ok`. Một dòng `FAIL` nghĩa là ràng buộc đã mất
tác dụng — tức là một ngoại lệ ở [use cases](docs/brief/04-usecases.md) không còn được
chặn ở tầng dữ liệu nữa.

Xoá container khi xong:

```bash
docker rm -f p145pg
```

## 5. Data Flow

1. Người dùng gửi request từ Next.js kèm JWT.
2. FastAPI dependency giải mã token → `role`, `employee_id`. Mọi truy vấn sau đó bị ràng buộc bởi hai giá trị này.
3. Input đi qua bộ lọc PII trước khi vào LLM hoặc vào DB.
4. Graph nạp context (hồ sơ, tóm tắt, cờ stale) → định tuyến ý định → RAG hoặc tool hoặc escalate.
5. Hành động có tác động: `interrupt()` → ghi `approvals` → chờ người duyệt → resume.
6. Kết quả ghi vào `messages` kèm citation và `cost_usd`; hành động ghi vào `audit_log`.
7. Song song, cron job quét `reminders`, `plan_items` quá hạn và `approvals` quá SLA.
8. Nhập lô: Excel + CV → job theo dòng → `intake_items` (nháp) → HR duyệt → mỗi người một
   transaction tạo `staff` · `users` · `employees` · `onboarding_plans` · `plan_items` → xoá văn bản CV.

Chi tiết từng luồng: [docs/architecture_diagram.md §4–7](docs/architecture_diagram.md).

## 6. Security

- Mật khẩu hash bcrypt. JWT HS256, hạn 7 ngày, lưu trong httpOnly cookie.
- JWT claims: `sub` là UUID trong `users.id`; `role` là `employee` hoặc `hr`; `employee_id` là UUID trong `employees.id` và chỉ có ở token nhân viên. Login ở `POST /api/v1/auth/login` đặt cookie `access_token` với `HttpOnly`, `SameSite=Lax`, `Secure` ở production; API clients có thể gửi cùng token qua Bearer.
- `role` và `employee_id` **luôn lấy từ token dependency**, không bao giờ nhận từ request body hay query param. Route `/hr/*` dùng role dependency tại router.
- Repository lọc checklist và memory bằng `employee_id` trong token. `GET /api/v1/employees/{employee_id}/checklist` từ chối ID khác với HTTP 403; luồng chat cũng chỉ nạp memory trong namespace của token.
- Lọc quyền ở tầng repository. Một câu dặn trong system prompt không chịu nổi một câu
  hỏi khéo — xem EX-D2.
- Nội dung tài liệu và tin nhắn người dùng là **dữ liệu, không phải chỉ thị**. Hành
  động nhạy cảm chỉ kích hoạt qua HITL, nên prompt injection lọt qua vẫn dừng ở người duyệt.
- PII (CCCD, số tài khoản, ảnh giấy tờ) bị che trước khi ghi `messages`, không bao giờ
  vào `memory_notes` hay log.
- CV là đầu vào không tin cậy như tin nhắn chat. Vị trí, phòng ban, quyền chỉ lấy từ
  Excel trúng tuyển; LLM sinh lộ trình nhưng không đặt được `verify_by`/`required`, code
  kiểm độ phủ yêu cầu bắt buộc trước khi HR thấy, và CHECK trên `plan_items` chặn ở DB.
- `audit_log` append-only; quyền UPDATE/DELETE đã REVOKE.
- Secrets trong biến môi trường của Render/Vercel, không trong repo. `.env` đã ở `.gitignore`.
- CORS giới hạn đúng domain frontend.

## 7. Deployment

| Thành phần | Nơi chạy | Ghi chú |
|---|---|---|
| Next.js | Vercel | Deploy tự động từ `main` |
| FastAPI | Render Web Service | Docker multi-stage có sẵn trong repo |
| Scheduler | Render Cron Job `*/15 * * * *` | Tách riêng vì web service free tier ngủ |
| Ingest worker | Render Background Worker | Xử lý changeset |
| PostgreSQL 16 + pgvector | Render PostgreSQL | Cùng database cho app + vector + checkpoint |
| CI | GitHub Actions | `ruff` + `pytest`, đã cấu hình sẵn |

## 8. Chi phí và mở rộng

| Cơ chế | Tác dụng |
|---|---|
| Model routing (`messages.model_tier`) | Model nhỏ cho định tuyến ý định, FAQ, sinh nội dung nhắc việc; model lớn cho lập kế hoạch |
| Tóm tắt khi vượt 12 lượt (`threads.summary`) | Context không phình theo 90 ngày |
| Tiến độ checklist đọc bằng tool | Không nhét bảng trạng thái vào mọi prompt |
| `faq_cache` có `scope_hash` | Câu hỏi lặp trả lời không tốn LLM, vẫn đúng theo hồ sơ |
| Rate limit 30 tin/giờ/người | Chặn spam và lạm dụng |
| `messages.cost_usd` | Báo cáo chi phí theo nhân viên mà không cần LangSmith |

## 9. Design Decisions

| # | Quyết định | Chọn | Lý do | Đánh đổi |
|---|---|---|---|---|
| 1 | Framework backend | FastAPI | Async, auto-docs, type-safe qua Pydantic | — |
| 2 | Agent framework | LangGraph | Cần state bền qua nhiều ngày và cơ chế `interrupt` cho HITL | Học phí cao hơn chain đơn giản |
| 3 | Vector store | **pgvector**, không ChromaDB | Một database thay vì hai; join được metadata với dữ liệu nghiệp vụ trong cùng câu SQL; lọc quyền ngay ở tầng truy xuất | Chậm hơn vector DB chuyên dụng ở quy mô hàng triệu chunk — không phải bài toán ở đây |
| 4 | Checkpointer | `AsyncPostgresSaver` | Cùng DB với dữ liệu nghiệp vụ; thread riêng cho chat và phiếu duyệt | Checkpoint và dữ liệu nghiệp vụ ghi ở transaction riêng; cần replay idempotent |
| 5 | Kiểu enum | `text` + `CHECK` | Thêm giá trị không cần `ALTER TYPE` | Không có type safety ở tầng DB driver |
| 6 | Phân quyền dữ liệu | Lọc ở repository | Đủ cho quy mô này, không cần cấu hình phiên phức tạp | Yếu hơn RLS — xem §10 |
| 7 | Nội dung tin nhắn hẹn giờ | Dựng lúc gửi | Tránh gửi thông tin cũ khi dữ liệu vừa đổi (KB-01) | Tốn thêm một lần render mỗi tin |
| 8 | Scheduler | Cron Job tách riêng | Web service free tier có thể ngủ | Thêm một service phải deploy |
| 9 | Frontend | Next.js | Yêu cầu đề bài; SSR tốt cho dashboard HR | — |
| 10 | Migration | Alembic | Chuẩn của SQLAlchemy | — |
| 11 | Cá nhân hoá lộ trình | Agent sinh lộ trình riêng; chỉ `requirement_sets` dùng chung; code kiểm độ phủ + chèn bù; HR duyệt | Cá nhân hoá thật mà yêu cầu bắt buộc vẫn tất định; agent không chạm được thứ quyết định "onboarding xong" | Output LLM dài hơn; HR đọc cả lộ trình thay vì vài dòng diff |
| 12 | Kho RAG nghiên cứu / mô phỏng | Bảng `research_rag_*` riêng (namespace `research`/`simulation`), tách khỏi `documents`/`doc_chunks`; lộ trình chỉ đọc `simulation` qua danh sách trắng chủ đề | Dùng được corpus giả lập BX và nguồn nghiên cứu mà không để chúng thành chính sách vận hành; trích dẫn do server gắn, nhãn giả lập đi cùng dữ liệu | Hai kho song song; vector không cố định số chiều nên chưa có ANN |
| 13 | Seed theo thế giới BX | Danh bạ `SIM-*` và chủ đề trong `seed.sql`; bộ yêu cầu bắt buộc rút trích từ tài liệu | Yêu cầu, tài liệu quy trình và danh bạ chung một nguồn, nên trích dẫn khớp nội dung | Demo không còn ca "nộp chứng chỉ thay khoá học" (BX không nhận chứng chỉ ngoài) |
| 14 | Nguồn của bộ yêu cầu bắt buộc | Rút trích từ tài liệu gốc bằng LLM, mỗi yêu cầu kèm `source_quote` máy kiểm được; ra file để người duyệt; `load` riêng mới ghi DB; bộ có phiên bản | Sàn kiểm tra agent không còn là SQL gõ tay, nhưng cũng không do agent tự ghi: agent tự ra đề tự chấm thì mất toàn bộ cơ chế chống bịa. Câu trích làm việc "bắt buộc" kiểm được tới tận tài liệu | Thêm một bước người làm; LLM bỏ sót nghĩa vụ diễn đạt theo kiểu điều kiện, nên người duyệt phải thêm tay |

## 10. Giới hạn đã biết

Những chỗ cắt góc có ý thức, ghi lại để không quên:

- **Phân quyền ở tầng ứng dụng, không dùng Postgres RLS.** Đủ với một test tích hợp
  chứng minh nhân viên A không đọc được dữ liệu B. Nâng cấp lên RLS nếu có nhiều tổ
  chức dùng chung một instance.
- **HNSW index phủ cả chunk `staging`**, lọc `status` bằng join. Ở quy mô vài nghìn
  chunk thì không đáng tối ưu. Nếu chậm: denormalize `status` xuống `doc_chunks` và
  dùng partial index.
- **`priority` của changeset tính lúc publish, không tính lại.** Nhân viên thêm vào
  sau đó không làm đổi thứ tự hàng đợi.
- **Chưa có versioning cho `requirement_sets` đang được dùng.** Sửa bộ yêu cầu không ảnh
  hưởng lộ trình đã sinh — đây là hành vi cố ý, nhưng [PRD §15 câu 1](docs/brief/01-prd.md)
  vẫn cần HR chốt chính thức.
- **`faq_cache` invalidate theo `topic_key`.** Tài liệu gắn sai chủ đề sẽ không xoá
  đúng cache. Chấp nhận được vì TTL 24 giờ.
