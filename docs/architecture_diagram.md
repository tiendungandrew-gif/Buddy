# Architecture Diagram — BO-06: Onboarding Buddy Agent

> Tài liệu này chỉ chứa **sơ đồ**. Phần giải thích, quyết định kiến trúc và DDL đầy đủ
> nằm ở [ARCHITECTURE.md](../ARCHITECTURE.md).
> Liên quan: [Brief](brief/README.md) · [PRD](brief/01-prd.md) · [UI Flow](brief/02-ui-flow.md) · [Use cases](brief/04-usecases.md)

---

## 1. Bối cảnh hệ thống

```mermaid
graph TB
    NV(["Nhân viên mới<br/>điện thoại"])
    HR(["HR / IT<br/>desktop"])

    subgraph SYS["Onboarding Buddy"]
        WEB["Next.js<br/>Vercel"]
        API["FastAPI + LangGraph<br/>Render"]
        CRON["Scheduler<br/>Render Cron"]
        PG[("PostgreSQL + pgvector<br/>Render")]
    end

    LLM["OpenAI API"]
    TASK["Hệ thống task / lịch<br/>mock API"]
    LS["LangSmith"]

    NV --> WEB
    HR --> WEB
    WEB -->|"REST + SSE"| API
    API --> PG
    CRON --> PG
    CRON -->|"gửi nhắc việc"| API
    API --> LLM
    API --> TASK
    API -.->|"trace"| LS
```

Một điểm cần nhìn rõ ngay từ sơ đồ này: **`CRON` là một đường vào riêng**, không phải
nhánh phụ của `WEB`. Agent phải tự lên tiếng đúng lúc, nên phần lớn giá trị đi qua
đường đó chứ không qua request của người dùng.

## 2. Thành phần bên trong backend

```mermaid
graph TB
    subgraph API["FastAPI"]
        R1["/me/*<br/>routes nhân viên"]
        R2["/hr/*<br/>routes HR"]
        DEP["Auth dependency<br/>JWT → role, employee_id"]
    end

    subgraph AGENT["LangGraph"]
        G["State graph"]
        CP["PostgresSaver<br/>checkpointer"]
    end

    subgraph SVC["Services"]
        RAG["Retrieval<br/>lọc scope + status"]
        MEM["Memory<br/>namespace employee_id"]
        TOOL["Tool runner<br/>idempotent + retry"]
        PII["PII redactor"]
        COST["Cost tracker"]
    end

    PG[("PostgreSQL<br/>+ pgvector")]

    R1 --> DEP
    R2 --> DEP
    DEP --> G
    G <--> CP
    G --> RAG
    G --> MEM
    G --> TOOL
    R1 --> PII
    G --> COST
    CP --> PG
    RAG --> PG
    MEM --> PG
    TOOL --> PG
    COST --> PG
```

## 3. Sơ đồ agent (LangGraph)

```mermaid
graph TD
    START(["START"]) --> LOAD["load_context<br/>hồ sơ · tóm tắt · cờ stale"]
    LOAD --> ROUTER{"route_intent<br/>model nhỏ"}

    ROUTER -->|faq| STALE{"chủ đề<br/>đang stale?"}
    STALE -->|"có"| HOLD["answer_stale<br/>chỉ dẫn người liên hệ"]
    STALE -->|"không"| RAG["retrieve + answer<br/>kèm citation"]
    RAG --> CONF{"đủ tự tin?"}
    CONF -->|"không"| ESC["escalate_to_hr"]
    CONF -->|"có"| OUT

    ROUTER -->|checklist| CHK["checklist_tool<br/>đọc / cập nhật"]
    CHK --> OUT

    ROUTER -->|action| CONFIRM["confirm_intent<br/>hành động thật hay chỉ hỏi cách?"]
    CONFIRM --> HITL[["interrupt — chờ người duyệt"]]
    HITL -->|approved| TOOL["execute_tool<br/>idempotent + retry"]
    HITL -->|rejected| NOTIFY["thông báo lý do"]
    TOOL --> OUT
    NOTIFY --> OUT

    ROUTER -->|escalate| ESC
    ESC --> OUT
    HOLD --> OUT
    OUT["persist + summarize nếu dài"] --> FIN(["END"])
```

## 4. Luồng hỏi đáp — có kiểm tra độ tươi của dữ liệu

```mermaid
sequenceDiagram
    autonumber
    participant NV as Nhân viên
    participant API as FastAPI
    participant AG as Graph
    participant PG as PostgreSQL
    participant LLM as OpenAI

    NV->>API: POST /me/chat "Em xin nghỉ phép thế nào?"
    API->>API: redact PII
    API->>AG: invoke(thread_id, employee_id)
    AG->>PG: load hồ sơ + tóm tắt + topic_flags
    AG->>LLM: route_intent (model nhỏ)
    LLM-->>AG: intent = faq, topic = leave-policy

    alt topic_flags.state = 'stale'
        AG-->>NV: "Chủ đề đang cập nhật, liên hệ {owner} {sđt}"
    else bình thường
        AG->>PG: faq_cache lookup (embedding + scope_hash)
        alt cache hit
            PG-->>AG: câu trả lời đã lưu
        else cache miss
            AG->>PG: vector search doc_chunks<br/>JOIN documents WHERE status='active' AND scope khớp
            PG-->>AG: top-5 chunk + metadata
            AG->>LLM: answer with citations (model lớn)
            LLM-->>AG: câu trả lời
            AG->>PG: ghi faq_cache
        end
        alt điểm tương đồng < ngưỡng
            AG->>PG: INSERT escalations
            AG-->>NV: "Mình chưa có thông tin này, đã chuyển HR"
        else
            AG->>PG: INSERT messages (citations, cost_usd)
            AG-->>NV: stream câu trả lời + nguồn + ngày hiệu lực
        end
    end
```

## 5. Luồng HITL — cấp quyền hệ thống

```mermaid
sequenceDiagram
    autonumber
    participant NV as Nhân viên
    participant AG as Graph
    participant PG as PostgreSQL
    participant HR as HR / IT
    participant EXT as Hệ thống đích

    NV->>AG: "Em cần quyền vào HIS"
    AG-->>NV: "Tạo yêu cầu THẬT hay chỉ hướng dẫn CÁCH LÀM?"
    NV->>AG: "Tạo yêu cầu"
    AG->>PG: INSERT approvals (kind='system_access', thread_id, checkpoint_id)
    AG->>AG: interrupt() — graph dừng, state nằm trong checkpointer
    Note over PG,HR: Cron quét approvals WHERE status='pending'<br/>quá sla_due_at → nhắc<br/>quá 2× SLA → báo cấp trên
    HR->>PG: POST /hr/approvals/{id}/decide
    PG->>AG: resume(thread_id, checkpoint_id)
    alt approved
        AG->>EXT: tool_calls (idempotency_key)
        EXT-->>AG: ok
        AG->>PG: plan_items.status = 'done'
    else rejected
        AG->>PG: ghi lý do
    end
    AG->>PG: INSERT audit_log
    AG-->>NV: kết quả + bước tiếp theo
```

## 6. Changeset — cập nhật tri thức nguyên khối

```mermaid
stateDiagram-v2
    [*] --> draft: HR tạo đợt
    draft --> draft: thêm tài liệu
    draft --> processing: publish
    note right of processing
        Cờ stale bật NGAY lúc upload,
        không đợi xử lý xong.
        Worker ưu tiên theo số nhân viên
        bắt đầu hôm nay bị ảnh hưởng.
    end note
    processing --> active: xong hết, chuyển trong 1 transaction
    processing --> failed: lỗi parse / embed
    failed --> processing: HR sửa rồi chạy lại
    active --> [*]: gỡ cờ · xoá faq_cache theo topic
```

Agent luôn đọc một ảnh chụp nhất quán: hoặc toàn bộ tài liệu cũ, hoặc toàn bộ tài liệu
mới. Không bao giờ ghép lịch mới với người liên hệ cũ — xem
[KB-01](brief/04-usecases.md).

## 7. Nhắc việc — soạn nội dung tại thời điểm gửi

```mermaid
graph TD
    CRON["Cron 15 phút<br/>Render Cron Job"] --> SCAN["SELECT reminders<br/>WHERE status IN ('scheduled','held')<br/>AND scheduled_at <= now()"]
    SCAN --> SHIFT{"trong ca làm việc<br/>của nhân viên?"}
    SHIFT -->|"không"| DEFER["dời sang đầu ca kế tiếp"]
    SHIFT -->|"có"| REFS{"refs chạm<br/>topic đang stale?"}
    REFS -->|"có"| HELD["status='held'<br/>held_reason<br/>thử lại sau"]
    HELD --> LIMIT{"quá ngưỡng<br/>T-10 phút?"}
    LIMIT -->|"có"| ASK["báo HR quyết định:<br/>gửi kèm cảnh báo / tự nhắn"]
    REFS -->|"không"| RENDER["render template_key<br/>từ dữ liệu HIỆN HÀNH"]
    RENDER --> SEND["gửi + status='sent'"]
    SEND --> ESCAL{"attempt = 3?"}
    ESCAL -->|"có"| HRCC["cc HR / quản lý<br/>không nhắc lần 4"]
```

Nội dung tin nhắn **không bao giờ được lưu sẵn**. Bảng `reminders` chỉ giữ
`template_key` và danh sách `refs`; nội dung dựng lúc gửi từ dữ liệu hiện hành.

## 8. ERD — lõi (P0)

```mermaid
erDiagram
    STAFF ||--o| USERS : "tài khoản của"
    STAFF ||--o| EMPLOYEES : "là người mới"
    STAFF ||--o{ STAFF : "quản lý"
    EMPLOYEES ||--o{ ONBOARDING_PLANS : "có"
    PLAN_TEMPLATES ||--o{ TEMPLATE_ITEMS : "gồm"
    PLAN_TEMPLATES ||--o{ ONBOARDING_PLANS : "sinh ra"
    ONBOARDING_PLANS ||--o{ PLAN_ITEMS : "gồm"
    EMPLOYEES ||--|| THREADS : "hội thoại"
    THREADS ||--o{ MESSAGES : "chứa"
    TOPICS ||--o{ DOCUMENTS : "phân loại"
    TOPICS ||--o{ PLAN_ITEMS : "gắn với"
    DOCUMENTS ||--o{ DOC_CHUNKS : "chia thành"

    STAFF {
        uuid id PK
        text full_name
        text department
        text phone
        uuid manager_id FK
        boolean is_active
    }
    USERS {
        uuid id PK
        uuid staff_id FK
        citext email
        text password_hash
        text role
    }
    EMPLOYEES {
        uuid id PK
        uuid staff_id FK
        text position
        text contract_type
        date start_date
        text shift
        uuid mentor_staff_id FK
        text status
        timestamptz consent_at
    }
    PLAN_TEMPLATES {
        uuid id PK
        text position
        text department
        text contract_type
        int version
    }
    TEMPLATE_ITEMS {
        uuid id PK
        uuid template_id FK
        text key "slug ổn định"
        text phase
        int offset_days
        text verify_by
        boolean required
    }
    ONBOARDING_PLANS {
        uuid id PK
        uuid employee_id FK
        int revision
        text status "1 active / người"
    }
    PLAN_ITEMS {
        uuid id PK
        uuid plan_id FK
        text source_key "merge khi sinh lại"
        timestamptz due_at
        text verify_by
        text status
        timestamptz completed_at
    }
    THREADS {
        uuid id PK "= LangGraph thread_id"
        uuid employee_id FK
        text summary
    }
    MESSAGES {
        bigint id PK
        uuid thread_id FK
        text role
        jsonb citations
        numeric cost_usd
        boolean pii_redacted
    }
    TOPICS {
        text key PK
        text volatility "low | high"
        uuid owner_staff_id FK
    }
    DOCUMENTS {
        uuid id PK
        text topic_key FK
        jsonb scope
        text status
        date effective_from
    }
    DOC_CHUNKS {
        bigint id PK
        uuid document_id FK
        text content
        vector embedding
    }
```

## 9. ERD — vận hành (P1/P2)

```mermaid
erDiagram
    EMPLOYEES ||--o{ APPROVALS : "yêu cầu"
    EMPLOYEES ||--o{ REMINDERS : "được nhắc"
    EMPLOYEES ||--o{ MEMORY_NOTES : "ghi nhớ"
    EMPLOYEES ||--o{ ESCALATIONS : "chuyển HR"
    EMPLOYEES ||--o{ DISCREPANCY_REPORTS : "báo lệch"
    PLAN_ITEMS ||--o{ REMINDERS : "nhắc về"
    APPROVALS ||--o{ TOOL_CALLS : "kích hoạt"
    CHANGESETS ||--o{ DOCUMENTS : "phát hành"
    TOPICS ||--o| TOPIC_FLAGS : "cờ stale"
    TOPICS ||--o{ NOTICES : "thông báo nhanh"
    TOPICS ||--o{ FAQ_CACHE : "cache theo"
    DISCREPANCY_REPORTS ||--o| NOTICES : "trở thành"

    APPROVALS {
        uuid id PK
        text kind
        jsonb payload
        uuid thread_id "điểm interrupt"
        text checkpoint_id
        timestamptz sla_due_at
        text status
        text reason
    }
    TOOL_CALLS {
        uuid id PK
        text tool_name
        text idempotency_key UK
        text status
        int attempts
        text last_error
    }
    REMINDERS {
        uuid id PK
        text template_key "soạn lúc gửi"
        jsonb refs "topic phụ thuộc"
        timestamptz scheduled_at
        int attempt "tối đa 3"
        text status
        text held_reason
    }
    MEMORY_NOTES {
        uuid id PK
        uuid employee_id FK "namespace"
        text kind
        vector embedding
    }
    ESCALATIONS {
        uuid id PK
        text sensitivity
        uuid exclude_staff_id FK "không chuyển cho người này"
        text status
        boolean added_to_kb
    }
    DISCREPANCY_REPORTS {
        uuid id PK
        text claim
        uuid source_staff_id FK
        text status
    }
    CHANGESETS {
        uuid id PK
        text status
        timestamptz published_at
    }
    TOPIC_FLAGS {
        text topic_key PK
        text state "ok | stale"
        timestamptz set_at
    }
    NOTICES {
        uuid id PK
        text body
        text authority
        text source_kind "text | voice | image"
        timestamptz expires_at
        timestamptz confirmed_at
    }
    FAQ_CACHE {
        bigint id PK
        vector embedding
        text scope_hash "khác hồ sơ = khác cache"
        timestamptz expires_at
    }
    AUDIT_LOG {
        bigint id PK
        text action
        text target_type
        jsonb payload
        timestamptz at
    }
```

## 10. Triển khai

```mermaid
graph TB
    subgraph VERCEL["Vercel"]
        FE["Next.js<br/>SSR + static"]
    end
    subgraph RENDER["Render"]
        BE["Web Service<br/>FastAPI + Uvicorn"]
        CJ["Cron Job<br/>*/15 * * * *"]
        WK["Background Worker<br/>ingest tài liệu"]
        DB[("PostgreSQL 16<br/>+ pgvector")]
    end
    subgraph EXT["Bên ngoài"]
        OAI["OpenAI"]
        LSM["LangSmith"]
    end

    FE -->|HTTPS| BE
    BE --> DB
    CJ --> DB
    CJ --> BE
    WK --> DB
    BE --> OAI
    WK --> OAI
    BE -.-> LSM

    GH["GitHub Actions<br/>ruff + pytest"] -->|"deploy on main"| BE
    GH -->|"deploy on main"| FE
```

Render free tier cho web service **có thể ngủ**. Vì vậy lịch nhắc việc chạy ở Cron Job
riêng chứ không dựa vào một process thường trú trong web service.
