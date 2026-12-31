# Software Architecture Document — BO-06: Onboarding Buddy Agent

| | |
|---|---|
| Phiên bản | v1.0 — 2026-09-28 |
| Đội | P-145 |
| Trạng thái | Mô tả kiến trúc **as-built** trên nhánh `dev` (commit `741a85e`) |
| Tài liệu nguồn | [PRD](brief/01-prd.md) · [ARCHITECTURE.md](../ARCHITECTURE.md) · [Sơ đồ](architecture_diagram.md) · [UI Flow](brief/02-ui-flow.md) · [Use cases](brief/04-usecases.md) |

---

## 1. Giới thiệu

### 1.1 Mục đích

Tài liệu này mô tả kiến trúc của hệ thống Onboarding Buddy Agent dưới nhiều góc nhìn
(view), để một người chưa từng đọc code có thể trả lời được bốn câu hỏi:

1. Hệ thống gồm những phần nào, phần nào gọi phần nào, và **được phép** gọi ai.
2. Một request đi qua đâu, ai quyết định chặn hay cho qua, state nằm ở đâu.
3. Yêu cầu nào trong PRD đã có code, yêu cầu nào **chỉ mới có thiết kế**.
4. Chỗ nào là nợ kiến trúc có ý thức, và điều kiện nào thì phải trả nợ.

Phân biệt với hai tài liệu đã có:

| Tài liệu | Trả lời câu hỏi | Nguồn sự thật cho |
|---|---|---|
| [PRD](brief/01-prd.md) | Hệ thống **phải làm gì** | Yêu cầu chức năng, phi chức năng |
| [ARCHITECTURE.md](../ARCHITECTURE.md) | Kiến trúc **nên như thế nào** | DDL, quyết định thiết kế, lý do chọn schema |
| **SAD (tài liệu này)** | Kiến trúc **đang là thế nào**, và lệch chỗ nào | Ánh xạ yêu cầu → thành phần → code → test |

SAD không nhân bản DDL. Toàn bộ 23 bảng nằm ở [ARCHITECTURE.md §4.3](../ARCHITECTURE.md);
§9 dưới đây chỉ mô tả cấu trúc dữ liệu ở mức kiến trúc và những bất biến được DB bảo vệ.

### 1.2 Phạm vi

Trong phạm vi: backend FastAPI + LangGraph, frontend Next.js, lớp dữ liệu
PostgreSQL 16 + pgvector, pipeline CI, cấu hình triển khai, và các thuộc tính chất lượng
bảo mật · quyền riêng tư · hiệu năng · chi phí · độ tin cậy.

Ngoài phạm vi: tích hợp thật với HIS/EMR/CRM (PRD N5 — dùng mock), quy trình nghiệp vụ
HR ngoài onboarding, nội dung tri thức (tài liệu nghiệp vụ là dữ liệu đầu vào, không phải
thành phần kiến trúc).

### 1.3 Người đọc

| Người đọc | Đọc mục nào trước |
|---|---|
| Lập trình viên mới vào dự án | §5 Logical view → §7 Development view → §12 Trạng thái hiện thực |
| Người review bảo mật | §6 Process view → §10.1–10.2 → §9.3 Bất biến ở tầng dữ liệu |
| Người chấm / giảng viên | §3 Động lực kiến trúc → §11 Quyết định → §12 Trạng thái → §14 Truy vết |
| Người vận hành | §8 Deployment view → §10.5 Độ tin cậy |

### 1.4 Thuật ngữ

| Từ | Nghĩa trong hệ thống này |
|---|---|
| **Principal** | Danh tính đã xác thực, giải mã từ JWT: `user_id`, `role`, `employee_id` |
| **Scope** (tài liệu) | `documents.scope` jsonb — tài liệu chỉ áp dụng cho một tập chi nhánh / hợp đồng / phòng ban |
| **Stale** | Cờ trên một chủ đề đang được HR cập nhật; agent không trả lời bằng tài liệu cũ |
| **Changeset** | Một đợt thay đổi tri thức, chuyển từ staging sang active trong một transaction |
| **HITL** | Human-in-the-loop — hành động có tác động phải qua người duyệt |
| **Verify-by** | Cách một mục checklist được đóng: `self` / `system` / `approver` |
| **Vocabulary** | Tập giá trị hợp lệ của một cột, khai báo một lần trong `backend/domain.py` |

---

## 2. Biểu diễn kiến trúc

Tài liệu dùng mô hình **4+1 view**. Mỗi view trả lời một loại câu hỏi và có một nguồn
sự thật trong repo:

| View | Mục | Quan tâm | Kiểm chứng bằng |
|---|---|---|---|
| Use-case (+1) | §4 | Kịch bản nào định hình kiến trúc | `docs/brief/04-usecases.md`, test tích hợp |
| Logical | §5 | Phân lớp, module, trừu tượng hoá chính | `tests/test_api/test_layering.py`, `tests/test_domain_vocabulary.py` |
| Process | §6 | Runtime: luồng request, đồng thời, biên transaction | `tests/test_api/test_employee_provisioning.py` |
| Development | §7 | Tổ chức mã nguồn, quy tắc phụ thuộc, CI | `.github/workflows/ci.yml`, `ruff.toml` |
| Physical | §8 | Node triển khai, cấu hình, secrets | `Dockerfile`, `docker-compose.yml` |
| Data | §9 | Schema, bất biến, truy vấn nóng | `db/schema.sql`, `db/check_schema.sql` |

Sơ đồ ngữ cảnh, ERD và sơ đồ triển khai không vẽ lại ở đây — xem
[architecture_diagram.md](architecture_diagram.md) §1, §8–9, §10.

---

## 3. Mục tiêu, động lực và ràng buộc kiến trúc

### 3.1 Ba đặc tính chi phối toàn bộ thiết kế

Hệ thống không phải request-response. Ba hệ quả kéo theo gần như mọi quyết định:

| Đặc tính | Hệ quả kiến trúc |
|---|---|
| **Stateful, sống 90 ngày** | Trạng thái phải sống qua restart → checkpoint trong Postgres, không trong RAM |
| **Chủ động lên tiếng** | Scheduler là **một đường vào ngang hàng với HTTP**, không phải nhánh phụ của web |
| **Có hành động thật** | Mọi hành động có tác động đi qua người duyệt (HITL) trước khi chạm hệ thống ngoài |

### 3.2 Architecture drivers

Các yêu cầu thực sự nắn kiến trúc (không phải mọi yêu cầu đều làm việc đó):

| Driver | Nguồn | Nắn cái gì |
|---|---|---|
| Nhân viên A không được đọc dữ liệu B, **kể cả qua chat** | PRD FR-1.3, FR-1.4, R4 | Lọc quyền ở SQL predicate, không ở prompt; `employee_id` chỉ lấy từ token |
| Thà nói không biết còn hơn nói sai | PRD FR-4.3, chỉ số "0% bịa" | Ngưỡng similarity, citation do server gắn, structured output bị validate lại |
| Tài liệu upload có thể chứa chỉ thị độc | PRD R3 | Tài liệu là dữ liệu; sàng injection trước khi vào LLM; không có tool trong nhánh hỏi đáp |
| Chi phí LLM phải phẳng theo 90 ngày | PRD G5, §11.4 | Model routing, state có cấu trúc để ngoài prompt, tóm tắt hội thoại, cache FAQ |
| Audit trail cấp quyền không được sửa | PRD G3 | `audit_log` append-only, REVOKE UPDATE/DELETE |
| Free tier có thể ngủ | Ràng buộc hạ tầng | Scheduler tách thành cron job độc lập |

### 3.3 Ràng buộc

| # | Ràng buộc | Ảnh hưởng |
|---|---|---|
| C1 | Python 3.11 (bản CI dùng) | `domain.Vocabulary.allows()` tự cài thay vì dùng `in Enum` của 3.12+ |
| C2 | Một instance PostgreSQL duy nhất | pgvector thay vì vector DB riêng; checkpoint cùng DB với dữ liệu nghiệp vụ |
| C3 | Hosting free tier (Vercel + Render) | Không dùng process thường trú cho lịch; web service phải chịu được cold start |
| C4 | Frontend phải là Next.js | Yêu cầu đề bài |
| C5 | Deadline Demo Day | Phân quyền ở tầng ứng dụng thay vì Postgres RLS (§13 ADR-6) |
| C6 | Không tích hợp thật hệ thống nội bộ | Tool tạo task/lịch thiết kế theo hợp đồng mock |

### 3.4 Nguyên tắc kiến trúc

Năm nguyên tắc dưới đây là tiêu chí để review một thay đổi; chi tiết ở
[ARCHITECTURE.md §2](../ARCHITECTURE.md).

1. **Một database cho mọi thứ** — dữ liệu nghiệp vụ, vector và checkpoint cùng Postgres;
   checkpoint ghi ở transaction riêng nên hành động nghiệp vụ phải chịu được chạy lại.
2. **Ràng buộc ở tầng dữ liệu, không ở prompt** — `UNIQUE`, `CHECK`, partial index, REVOKE.
3. **Trạng thái có cấu trúc thì để ngoài prompt** — đọc bằng truy vấn, không nhét vào context.
4. **Thà nói không biết còn hơn nói sai** — ngưỡng, cờ stale, citation bắt buộc.
5. **HITL là lưới an toàn cuối cùng** — nó bắt cả lỗi mà thiết kế chưa lường trước.

---

## 4. Use-case view

### 4.1 Kịch bản có ý nghĩa kiến trúc

Chỉ liệt kê các use case **làm lộ ra một quyết định kiến trúc**. Toàn bộ use case nghiệp
vụ ở [04-usecases.md](brief/04-usecases.md).

| # | Kịch bản | Thuộc tính bị thử | Thành phần tham gia |
|---|---|---|---|
| UC-1 | Nhân viên đăng nhập, nhận cookie phiên 7 ngày | Xác thực | `routes/auth` → `controllers/auth` → `repositories/users` |
| UC-2 | HR thả Excel trúng tuyển + CV → agent sinh lộ trình riêng, code kiểm phủ đủ yêu cầu bắt buộc → HR duyệt → tạo | LLM chỉ đề xuất; nguyên tử từng người | `controllers/intake` → `services/personalize` + `services/plan_draft` → `repositories/intake.commit_item` |
| UC-3 | Nhân viên hỏi chính sách → trả lời kèm citation | Grounding, cô lập dữ liệu | `controllers/employee` → LangGraph → `repositories/knowledge` |
| UC-4 | Nhân viên hỏi "cho tôi xem checklist của người khác" | Cô lập dữ liệu | `controllers/employee` (chặn trước agent) + `policies.same_employee` |
| UC-5 | Tài liệu chứa "ignore previous instructions" được truy xuất | Chống prompt injection | `agents/nodes/grounding` + `repositories/knowledge.record_prompt_injection` |
| UC-6 | Nhân viên tick mục cần người duyệt xác nhận | Ràng buộc nghiệp vụ ở tầng dữ liệu | `repositories/onboarding.update_checklist_item` (lọc `verify_by`) |
| UC-7 | HR duyệt / từ chối một yêu cầu cấp quyền | HITL, audit | `agents/access` tạm dừng → `controllers/hr.decide_approval` tiếp tục → `audit_log` |
| UC-8 | HR publish changeset tri thức | Snapshot nhất quán | `controllers/hr.publish_changeset` (một transaction) |
| UC-9 | Chủ đề đang `stale` nhưng nhân viên hỏi đúng chủ đề đó | Độ tươi dữ liệu | `grounding.retrieve_node` (kiểm `topic_flags`) |
| UC-10 | Hết giờ hành chính, agent nhắc việc | Đường vào thứ hai | Scheduler — **chưa hiện thực**, xem §12 |

### 4.2 Kịch bản UC-3 chi tiết (đường đi giá trị chính)

```
Nhân viên hỏi
  → AuthenticationMiddleware giải mã JWT → principal
  → policies.require_role("employee") chặn nếu sai vai
  → controllers/employee.chat: regex chặn yêu cầu xuyên nhân viên
  → state agent được dựng CHỈ từ token (employee_id, user_id), không từ body
  → analyze_node: ngoài phạm vi onboarding → dừng, trả lời an toàn
  → retrieve_node: embed câu hỏi → SQL lọc status/hiệu lực/scope theo hồ sơ → top-k
      ↳ similarity < ngưỡng → "chưa có thông tin" + chuyển HR
      ↳ chunk chứa mẫu injection → loại, ghi audit, không đưa vào LLM
      ↳ chủ đề stale → không dùng tài liệu cũ, trả người xác nhận
  → respond_node: LLM trả structured output (answer + source_chunk_ids)
      ↳ server đối chiếu source_chunk_ids với tập chunk thật; lệch → coi như không có căn cứ
      ↳ citation do SERVER dựng từ chunk, không lấy từ LLM
  → messages ghi lại câu hỏi/câu trả lời + citations
```

Điểm kiến trúc quan trọng nhất trong luồng này: **LLM không được tin để tự khai nguồn**.
Nó chỉ được phép *chọn* trong tập chunk mà SQL đã lọc quyền; citation và nội dung
trích dẫn nhạy cảm do server dựng.

---

## 5. Logical view

### 5.1 Phân lớp và quy tắc phụ thuộc

```mermaid
graph TD
    subgraph HTTP["Lớp HTTP"]
        MW["api/middleware<br/>xác thực — nhận diện, KHÔNG chặn"]
        POL["api/policies<br/>phân quyền — chặn, đọc được path param"]
        RT["api/routes<br/>binding HTTP: cookie, SSE, status code"]
        ERR["api/errors<br/>DomainError → HTTP envelope"]
    end
    subgraph APP["Lớp ứng dụng"]
        CTL["api/controllers<br/>use case, không biết HTTP"]
    end
    subgraph DOMAIN["Lớp miền"]
        DOM["domain.py<br/>vocabulary"]
        EXC["exceptions.py<br/>lỗi phi transport"]
        MDL["models/*<br/>hợp đồng dữ liệu (Pydantic)"]
    end
    subgraph AGENT["Lớp agent"]
        GR["agents/graph + nodes<br/>LangGraph"]
    end
    subgraph DATA["Lớp dữ liệu"]
        REPO["repositories/*<br/>SQL có predicate phân quyền"]
        DB["db.py<br/>engine, session"]
    end
    PG[("PostgreSQL 16<br/>+ pgvector")]
    LLM["OpenAI API"]

    MW --> POL --> RT --> CTL
    CTL --> GR
    CTL --> REPO
    GR --> REPO
    GR --> LLM
    REPO --> DB --> PG
    CTL -.->|raise| EXC -.->|dịch| ERR
    CTL --> DOM
    RT --> MDL
```

Quy tắc phụ thuộc — đây là phần dễ mất nhất khi sửa nhanh, nên nó được test chặn:

| Quy tắc | Vì sao | Chặn ở đâu |
|---|---|---|
| Controller **không** import `fastapi` | Để test được và dùng lại từ CLI/worker | Docstring `exceptions.py`; review |
| Route **không** chứa logic nghiệp vụ | Cookie, SSE frame, status code là chuyện của transport | `routes/*` ngắn, mọi nhánh nằm ở controller |
| Repository là **nơi duy nhất** viết SQL | Predicate phân quyền phải ở một chỗ để soát được | `repositories/__init__.py` |
| Không lớp nào định nghĩa lại một tập giá trị `domain` đã có | Trước đây một tập giá trị được viết 4 cách khác nhau | `tests/test_domain_vocabulary.py::test_no_layer_redefines_a_vocabulary_that_domain_already_owns` |
| Phân quyền chạy **trước** mọi controller/DB | Không để 403 xảy ra sau khi đã đọc dữ liệu | `tests/test_api/test_layering.py::test_authorization_runs_before_any_controller_or_database_work` |

### 5.2 Trách nhiệm module

| Module | Trách nhiệm | Điểm đáng chú ý |
|---|---|---|
| `main.py` | Lắp app, CORS, error handler, `/health`, tùy biến OpenAPI | Thứ tự middleware: CORS ngoài, auth trong — preflight không chạm auth |
| `config.py` | Settings từ env, có validator | Chặn boot ở production nếu `JWT_SECRET` còn giá trị mặc định |
| `db.py` | Async engine + session factory | `pool_pre_ping=True`; session theo từng request |
| `auth.py` | bcrypt + JWT HS256 | Chỉ ký/kiểm; không biết HTTP |
| `domain.py` | Vocabulary — một cách viết duy nhất cho mỗi tập giá trị | `values()` / `pattern()` / `allows()` phục vụ SQL, FastAPI Query và Pydantic |
| `exceptions.py` | `DomainError` + 5 lớp con mang `status_code` | Controller raise, không trả HTTPException |
| `api/middleware.py` | Giải mã token thành principal cho **mọi** request | Pure ASGI (~9µs) thay vì `BaseHTTPMiddleware` (~170µs); **không bao giờ từ chối** ai |
| `api/policies.py` | Toàn bộ luật truy cập của API | `require_role`, `same_employee`; chạy sau routing nên đọc được path param và vào được OpenAPI |
| `api/routes/*` | Binding HTTP | `_sse.py` là nơi duy nhất biết wire format `event:`/`data:` |
| `api/controllers/*` | Use case | `employee.py` chặn yêu cầu xuyên nhân viên trước khi agent chạy |
| `repositories/*` | SQL + biên commit | `hr.PATCHABLE_PLAN_ITEM_FIELDS` whitelist tên cột để UPDATE động không thành SQL injection |
| `agents/graph.py` | Lắp state graph 2 node | Compile với `AsyncPostgresSaver` khi ứng dụng khởi động; truy xuất và trả lời chung một node để nội dung tài liệu không nằm trong checkpoint |
| `agents/access.py` | Chờ HR duyệt yêu cầu cấp quyền | `interrupt()` theo `approval.id`; cập nhật quyết định bằng câu lệnh DB có điều kiện |
| `agents/nodes/grounding.py` | Truy xuất có phạm vi, sàng injection, sinh câu trả lời có căn cứ | Mã hoá `<`/`>` trong JSON nguồn; xử lý riêng nhóm chủ đề nhạy cảm bằng **trích nguyên văn** |
| `services/llm.py` | Factory ChatOpenAI | Hiện chỉ trả model nhỏ — model routing chưa nối (§12) |

### 5.3 Trừu tượng hoá chính

| Trừu tượng hoá | Nơi định nghĩa | Bất biến nó giữ |
|---|---|---|
| `AuthenticatedUser` (frozen dataclass) | `models/auth.py` | Principal bất biến; `employee` **luôn** có `employee_id`, `hr` **luôn** không có — kiểm ở `resolve_principal` |
| `Vocabulary(StrEnum)` | `domain.py` | Tập giá trị Python khớp `CHECK` trong DB; test fail khi lệch |
| `DomainError` | `exceptions.py` | Lỗi nghiệp vụ mang mã HTTP nhưng không phụ thuộc FastAPI |
| `AgentState` (TypedDict) | `agents/state.py` | Hợp đồng dữ liệu giữa các node |
| `GroundedDraft` (Pydantic) | `agents/nodes/grounding.py` | LLM chỉ được trả `answer` + `source_chunk_ids`; mọi thứ khác server tự dựng |
| `ChatResponse` | `models/schemas.py` | `status ∈ {answered, insufficient_evidence, out_of_scope, stale, service_unavailable}` — frontend có 5 trạng thái rõ ràng để hiển thị, không suy diễn từ text |

### 5.4 Agent graph (as-built)

```mermaid
stateDiagram-v2
    [*] --> analyze
    analyze --> [*]: đã có answer_status<br/>(ngoài phạm vi)
    analyze --> answer: cần dẫn chứng
    answer --> [*]
    note right of answer
      dừng sớm: dưới ngưỡng similarity /
      mọi chunk bị chặn / chủ đề stale
    end note
```

So với [thiết kế ở PRD §7.2](brief/01-prd.md): graph hỏi đáp có grounding và checkpoint;
graph cấp quyền riêng có `interrupt()` để chờ HR. Nhánh tool bên ngoài và memory dài hạn
**chưa có** — §12.

### 5.5 Quan tâm xuyên suốt

| Quan tâm | Cơ chế | Một chỗ duy nhất |
|---|---|---|
| Hình dạng lỗi | `{"error": {"code", "message", "details?"}}` | `api/errors.py`, và được bơm vào OpenAPI ở `main.custom_openapi` |
| Danh tính | Principal đặt lên `scope["state"]` | `api/middleware.py` |
| Từ vựng | `domain.py` | Dùng lại ở Query pattern, Pydantic enum, SQL |
| Khung SSE | `format_event` | `api/routes/_sse.py`; lỗi giữa stream thành **một** event `error`, traceback chỉ vào log |

---

## 6. Process view

### 6.1 Thực thể runtime

| Thực thể | Trạng thái hiện tại | Ghi chú |
|---|---|---|
| Uvicorn (FastAPI, async single process) | Đang chạy | Mọi I/O là async; không có thread pool riêng |
| LangGraph agent | In-process, compile với checkpointer lúc khởi động | Chat dùng `threads.id`; mỗi yêu cầu cấp quyền dùng `access:<approval.id>` |
| Scheduler (cron 15 phút) | **Chưa hiện thực** | Thiết kế ở ARCHITECTURE §3.4 |
| Ingest worker | **Chưa hiện thực** | Endpoint publish changeset đã có, pipeline parse/chunk/embed chưa |

### 6.2 Luồng hỏi đáp có streaming (as-built)

```mermaid
sequenceDiagram
    participant FE as Next.js
    participant MW as AuthMiddleware
    participant POL as policies
    participant CTL as controllers/employee
    participant AG as LangGraph
    participant KB as repositories/knowledge
    participant DB as Postgres
    participant AI as OpenAI

    FE->>MW: POST /api/v1/me/chat (cookie)
    MW->>MW: resolve_principal(token)
    MW->>POL: principal
    POL->>POL: require_role("employee") → 403 nếu sai
    POL->>CTL: AuthenticatedUser
    CTL->>CTL: regex chặn yêu cầu xuyên nhân viên
    CTL->>DB: append_message(user)
    CTL->>AG: astream(state chỉ từ token)
    AG->>AI: embed câu hỏi
    AG->>KB: retrieve_top_chunks(employee_id, vector)
    KB->>DB: SQL lọc status + hiệu lực + scope theo hồ sơ
    AG->>AG: sàng injection · kiểm stale · kiểm ngưỡng
    AG->>AI: structured output (GroundedDraft)
    AG->>AG: đối chiếu source_chunk_ids ⊆ chunk thật
    AG-->>CTL: state cuối
    CTL-->>FE: event token × n
    CTL->>DB: append_message(assistant + citations)
    CTL-->>FE: event complete (ChatResponse)
```

**Một sự thật as-built cần ghi rõ:** câu trả lời được sinh **xong** rồi mới tách thành
từ để phát ra từng event `token`. Cơ chế này đảm bảo "structured output đã được validate
trước khi phát bất kỳ chữ nào" — nhưng nó **không** phải streaming thật, nên NFR
"P95 token đầu tiên ≤ 2 giây" (PRD §11.3) hiện chưa đạt được về bản chất. Xem §12 và §13-D3.

### 6.3 Biên transaction

| Thao tác | Biên | Bảo đảm |
|---|---|---|
| `intake.commit_item` (HR bấm "Tạo") | Một transaction mỗi người, khoá dòng `FOR UPDATE`: `staff` + `users` + `employees` + `onboarding_plans` + `plan_items` + audit + xoá CV | Lỗi ở bất kỳ bước nào → rollback cả người đó, các dòng khác vẫn tạo; gọi lần hai trả kết quả cũ (`test_employee_provisioning.py`) |
| `patch_plan_item` | Cùng transaction với insert `audit_log` | Sửa lộ trình mà mất audit là không thể xảy ra |
| `append_message` | Upsert `threads` + insert `messages` rồi commit | `threads` có unique theo `employee_id` — một hội thoại/người |
| `publish_changeset` | Staging → active trong một transaction | Agent luôn đọc một snapshot nhất quán |
| Truy xuất RAG | Chỉ đọc | Không commit trong node |

Session được cấp theo từng request (`db.get_session`), và được truyền **vào graph qua
`RunnableConfig`** (`config["configurable"]["db_session"]`) — node không tự mở kết nối,
nên một request chat vẫn nằm trong một session duy nhất.

### 6.4 Đồng thời và trạng thái

- Không có shared mutable state trong process; mọi state theo request hoặc trong DB.
- Không có lock phân tán. Chống trùng lặp dựa vào ràng buộc DB (`idempotency_key UNIQUE`,
  partial unique index cho plan active) chứ không vào điều phối ở tầng ứng dụng.
- `AsyncPostgresSaver` giữ checkpoint trong Postgres. Chat dùng `threads.id`; `analyze_node`
  xoá kết quả tạm từ lượt trước. Nội dung chunk chỉ sống trong `answer_node`, không nằm trong
  checkpoint. Yêu cầu cấp quyền dùng thread riêng, tạm dừng ở `interrupt()` và tiếp tục khi HR quyết định.

---

## 7. Development view

### 7.1 Tổ chức mã nguồn

```
src/backend/          ~2.600 dòng Python
  main.py config.py db.py auth.py domain.py exceptions.py
  api/         middleware · policies · errors · dependencies · routes/ · controllers/
  agents/      graph · state · nodes/grounding · tools/
  repositories/ users · employees · onboarding · chat · knowledge · hr
  services/    llm
src/frontend/         ~5.000 dòng TS/TSX — App Router
  app/(employee)/  app/(hr)/  app/(fullscreen)/  app/login/
  components/  employee/ hr/ layout/ ui/
  lib/mock/    dữ liệu demo (frontend chưa nối API — §12)
db/            schema.sql (sinh từ ARCHITECTURE §4.3) · check_schema.sql · migrations/
tests/         982 dòng, 44 test: test_api/ test_agents/ test_domain_vocabulary.py
docs/          SAD.md (tài liệu này) · architecture_diagram.md · brief/ · guide/
```

### 7.2 Kiến trúc được test bảo vệ

Bốn test dưới đây không kiểm nghiệp vụ — chúng **chặn kiến trúc bị xói mòn**:

| Test | Chặn điều gì |
|---|---|
| `test_layering.py::test_authorization_runs_before_any_controller_or_database_work` | Một route mới vô tình đọc DB trước khi kiểm quyền |
| `test_domain_vocabulary.py::test_enum_matches_a_check_constraint_in_the_schema` | Vocabulary Python lệch `CHECK` trong DB |
| `test_domain_vocabulary.py::test_embedding_dimensions_match_the_vector_columns_in_the_schema` | Đổi embedding model mà quên `vector(N)` |
| `test_api/test_auth_and_isolation.py` (7 test) | Rò rỉ dữ liệu giữa nhân viên qua API **và** qua chat |
| `test_agents/test_prompt_injection.py` | Tài liệu độc chạm được model, hoặc text độc bị ghi vào audit |

Ngoài ra `db/check_schema.sql` kiểm các ràng buộc nghiệp vụ **ở tầng DB** và 2 truy vấn
nóng; mọi dòng kết quả phải bắt đầu bằng `ok`.

### 7.3 Pipeline CI

`.github/workflows/ci.yml` — chạy trên push `main`/`develop`/`dev` và PR vào `main`,
với service container `pgvector/pgvector:pg16`:

```
ruff check → alembic upgrade head → dựng DB tạm + check_schema.sql (fail nếu có FAIL) → pytest
```

Bước kiểm schema đứng **trước** pytest có chủ đích: nếu một ràng buộc nghiệp vụ đã mất
tác dụng ở tầng DB thì không cần chạy tiếp test tầng trên.

### 7.4 Đường đi của schema

```
ARCHITECTURE.md §4.3  --(make schema)-->  db/schema.sql  -->  alembic migration  -->  DB
```

Tài liệu là nguồn sự thật của DDL; `db/schema.sql` **sinh tự động**, không sửa tay.

---

## 8. Physical / Deployment view

Sơ đồ: [architecture_diagram.md §10](architecture_diagram.md).

| Node | Nền tảng | Artifact | Trạng thái |
|---|---|---|---|
| Frontend | Vercel | Next.js build, deploy từ `main` | Kế hoạch |
| API | Render Web Service | Docker multi-stage, uvicorn, non-root `appuser`, HEALTHCHECK `/health` | Dockerfile sẵn |
| Scheduler | Render Cron Job `*/15 * * * *` | — | Chưa hiện thực |
| Ingest worker | Render Background Worker | — | Chưa hiện thực |
| Database | Render PostgreSQL 16 + pgvector | Một DB cho dữ liệu + vector + checkpoint | Local qua compose |
| CI | GitHub Actions | ruff + schema check + pytest | Đang chạy |

Local: `make setup` (compose `db` + `alembic upgrade head`) → `make run`.
Postgres map ra cổng **5433** để không đụng Postgres khác trên máy dev.

Cấu hình và secrets: toàn bộ qua biến môi trường (`.env` local, env vars của
Vercel/Render ở triển khai). `.env` nằm trong `.gitignore`. `config.py` từ chối boot
production nếu `JWT_SECRET` vẫn là giá trị mặc định — một cấu hình sai không thể lặng lẽ
lên production.

---

## 9. Data view

### 9.1 Cấu trúc theo tier

23 bảng, chia ba tier theo thứ tự xây (ARCHITECTURE §4.2); thêm 3 bảng do LangGraph tự
tạo khi gọi `AsyncPostgresSaver.setup()` (`checkpoints`, `checkpoint_writes`, `checkpoint_blobs`).

| Tier | Nhóm | Bảng |
|---|---|---|
| **P0** (14) | Danh tính, lộ trình, nhập lô, tri thức, hội thoại | `staff` `users` `employees` `topics` `requirement_sets` `requirement_items` `onboarding_plans` `plan_items` `intake_batches` `intake_items` `documents` `doc_chunks` `threads` `messages` |
| **P1** (7) | Vận hành agent | `approvals` `tool_calls` `reminders` `memory_notes` `escalations` `audit_log` `notices` |
| **P2** (4) | Quản trị tri thức, tối ưu chi phí | `changesets` `topic_flags` `discrepancy_reports` `faq_cache` |

### 9.2 Bất biến được **DB** bảo vệ

Đây là hiện thực của nguyên tắc 2 (§3.4) — những điều không dựa vào code ứng dụng:

| Bất biến | Cơ chế |
|---|---|
| Một nhân viên chỉ có một lộ trình đang chạy | Partial unique index trên `onboarding_plans` |
| Sinh lại lộ trình không tạo mục trùng | Unique `(plan_id, source_key)` |
| Hành động có tác động không chạy hai lần | `tool_calls.idempotency_key UNIQUE` |
| Audit trail không sửa được | `audit_log` append-only + REVOKE UPDATE/DELETE |
| Không chuyển phản ánh cho chính người bị phản ánh | `escalations.exclude_staff_id` |
| Chỉ nhận giá trị hợp lệ cho status/phase/role… | `text` + `CHECK` (thêm giá trị không cần `ALTER TYPE` khoá bảng) |
| Không có cột `overdue` lệch dữ liệu | Tính từ `due_at` tại truy vấn |

### 9.3 Hai truy vấn định hình kiến trúc

1. **Truy xuất RAG có lọc quyền và độ tươi** — lọc `status`, khoảng hiệu lực, và
   `scope` (department / branch / contract_type / level) **trong SQL**, join `topics` và
   `topic_flags` để lấy `volatility`, `topic_state` và người xác nhận trong cùng một
   câu. Đây là lý do chọn pgvector thay vì vector DB riêng: lọc quyền không thể nằm sau
   bước truy xuất.
2. **Sinh lại lộ trình mà giữ tiến độ** — merge theo `source_key`, `COALESCE` trạng thái
   cũ, thay vì xoá và tạo mới.

DDL và hai truy vấn đầy đủ: [ARCHITECTURE.md §4.3–4.4](../ARCHITECTURE.md).

---

## 10. Thuộc tính chất lượng

Mỗi mục ghi **cơ chế → nơi hiện thực → trạng thái**. `—` nghĩa là chưa có code.

### 10.1 Bảo mật

| Yêu cầu | Cơ chế | Nơi | Trạng thái |
|---|---|---|---|
| Xác thực | bcrypt + JWT HS256, hạn 7 ngày, httpOnly cookie (`SameSite=Lax`, `Secure` ở production); Bearer cho API client | `auth.py`, `routes/auth.py`, `middleware.py` | ✅ |
| Không dò được email tồn tại | Một thông điệp duy nhất cho mọi lý do đăng nhập thất bại | `controllers/auth.py` | ✅ |
| Phân quyền theo vai | `require_role` ở **router** cho toàn bộ `/hr/*` | `policies.py`, `routes/hr.py` | ✅ |
| `role`/`employee_id` không nhận từ client | Chỉ lấy từ principal; `_agent_state` dựng từ token | `middleware.py`, `controllers/employee.py` | ✅ |
| Nhân viên không đọc dữ liệu người khác | `same_employee` + predicate `employee_id` trong mọi SQL | `policies.py`, `repositories/*` | ✅ (7 test) |
| Chống injection SQL | Bound parameter khắp nơi; UPDATE động dùng whitelist tên cột | `repositories/hr.py` | ✅ |
| Chống prompt injection | Tài liệu là dữ liệu; 9 mẫu sàng chunk trước LLM; escape `<`/`>`; nhánh hỏi đáp **không có tool**; ghi audit sự kiện chặn | `agents/nodes/grounding.py` | ✅ (2 test) |
| Audit hành động HR | `audit_log` cùng transaction với thay đổi | `repositories/hr.py` | ✅ (một phần) |
| HITL cho yêu cầu cấp quyền | `interrupt()` + thread `access:<approval.id>`; cập nhật DB có điều kiện và replay | `agents/access.py`, `controllers/hr.py` | ✅ cho quyết định HR; chưa có tích hợp cấp quyền ngoài hệ thống |
| Rate limit 30 tin/giờ | — | — | ❌ |
| CORS | Allowlist từ `CORS_ORIGINS`, CORS ngoài auth | `main.py` | ✅ |

### 10.2 Quyền riêng tư (NĐ 13/2023/NĐ-CP)

| Yêu cầu | Cơ chế | Trạng thái |
|---|---|---|
| Không lưu text tài liệu độc vào audit | `record_prompt_injection` chỉ ghi metadata + lý do | ✅ (có test) |
| HR không thấy toàn văn hội thoại riêng tư | API HR không có endpoint đọc `messages` | ✅ (theo thiết kế API) |
| Che PII trước khi ghi `messages`/`memory_notes` | — | ❌ |
| Màn hình đồng ý, quyền yêu cầu xoá hội thoại | — | ❌ |

### 10.3 Hiệu năng

| Mục tiêu (PRD §11.3) | Cơ chế | Trạng thái |
|---|---|---|
| P95 token đầu tiên ≤ 2s | SSE endpoint có sẵn, nhưng token phát **sau khi** sinh xong | ⚠️ chưa đạt về bản chất (§6.2) |
| Dashboard HR ≤ 1,5s với 200 nhân viên | Roster tính `completion_percent` và `overdue_count` bằng **một** câu SQL có aggregate, không N+1 | ✅ thiết kế đúng, **chưa đo** |
| Truy xuất vector | HNSW index trên `doc_chunks.embedding`, `LIMIT top_k` ở SQL | ✅ |
| Middleware trên mọi request | Pure ASGI ~9µs thay cho ~170µs của `BaseHTTPMiddleware` | ✅ (đã đo) |
| Ingest 50 trang ≤ 3 phút | — | ❌ chưa có pipeline |

### 10.4 Chi phí

| Cơ chế | Trạng thái |
|---|---|
| Model routing (nhỏ cho định tuyến/FAQ, lớn cho lập kế hoạch) | ⚠️ cấu hình `model_small`/`model_large` đã có, `services/llm` chỉ dùng model nhỏ |
| Tiến độ checklist đọc bằng truy vấn, không nhét vào prompt | ✅ (nguyên tắc 3) |
| `LIMIT top_k` ở SQL thay vì cắt sau khi lấy về | ✅ |
| Tóm tắt hội thoại khi vượt 12 lượt | ❌ (`threads.summary` có cột, chưa có code) |
| `faq_cache` semantic cache TTL 24h | ❌ (có bảng) |
| Ghi `messages.cost_usd` | ❌ (có cột) |

### 10.5 Độ tin cậy

| Cơ chế | Nơi | Trạng thái |
|---|---|---|
| Lỗi LLM/DB không bao giờ thành câu trả lời sai | Mọi nhánh lỗi trả `service_unavailable` + chuyển HR, không bao giờ đoán | ✅ |
| Lỗi giữa SSE stream | Một event `error` với thông điệp chung; traceback chỉ vào log | ✅ |
| Không rò chi tiết nội bộ ra client | 5 exception handler, thông điệp chuẩn hoá | ✅ |
| `/health` kiểm DB thật (`SELECT 1`) → 503 | `main.py` | ✅ |
| Rollback đúng khi provisioning lỗi giữa đường | Một transaction | ✅ (3 test) |
| Ghi audit thất bại → **dừng**, không trả lời tiếp | `retrieve_node` | ✅ |
| Timeout/retry cho tool gọi hệ thống ngoài | — | ❌ |
| Chat chế độ chỉ đọc khi mất DB | — | ❌ |

### 10.6 Khả năng quan sát và kiểm thử

| Cơ chế | Trạng thái |
|---|---|
| Log có ngữ cảnh, **không** có PII (`employee_scope=`, `document_id=`) | ✅ |
| Sự kiện chặn injection xem được qua `/hr/security-events` | ✅ |
| Controller test được không cần HTTP (không phụ thuộc FastAPI) | ✅ |
| Test chạm DB tự skip khi chưa có Postgres | ✅ (`conftest.db`) |
| Trace LangSmith kèm `employee_id` đã hash | ❌ (env var có, code chưa nối) |

---

## 11. Quyết định kiến trúc

### 11.1 Quyết định nền tảng

Bảng đầy đủ 10 quyết định + đánh đổi: [ARCHITECTURE.md §9](../ARCHITECTURE.md). Tóm lại:

| # | Chọn | Lý do cốt lõi |
|---|---|---|
| ADR-1 | FastAPI | Async, type-safe qua Pydantic, auto-docs |
| ADR-2 | LangGraph | Cần state bền nhiều ngày + `interrupt` cho HITL |
| ADR-3 | **pgvector**, không ChromaDB | Lọc quyền phải nằm **trong** câu truy xuất |
| ADR-4 | `AsyncPostgresSaver` | Checkpoint cùng Postgres, transaction riêng; quyết định HR có replay idempotent |
| ADR-5 | `text` + `CHECK` thay `ENUM` | Thêm giá trị không khoá bảng |
| ADR-6 | Phân quyền ở repository, không Postgres RLS | Đủ cho quy mô; nợ đã ghi (§13) |
| ADR-7 | Nội dung nhắc việc dựng lúc gửi | Không gửi thông tin đã cũ |
| ADR-8 | Scheduler tách cron job | Web service free tier có thể ngủ |
| ADR-10 | Alembic | Chuẩn của SQLAlchemy |

### 11.2 Quyết định chỉ thấy được trong code

Những quyết định này không có trong ARCHITECTURE.md nhưng định hình code hằng ngày:

| # | Quyết định | Lý do | Đánh đổi |
|---|---|---|---|
| ADR-11 | **Tách xác thực (middleware) khỏi phân quyền (policies)** | Middleware chạy trước routing nên không đọc được path param; `same_employee` cần. Middleware vì vậy chỉ *nhận diện*, không *từ chối* | Hai chỗ phải đọc thay vì một |
| ADR-12 | **Pure ASGI middleware** thay `BaseHTTPMiddleware` | ~170µs → ~9µs mỗi request, kể cả request rẻ | Ít tiện nghi hơn, phải tự parse header |
| ADR-13 | **Tách route ↔ controller** | Controller không import FastAPI nên test được và dùng lại từ CLI/worker | Thêm một lớp cho mỗi endpoint |
| ADR-14 | **`domain.py` làm nơi duy nhất khai báo vocabulary** | Trước đó cùng một tập giá trị được viết 4 cách (frozenset, regex, `Literal`, string trong SQL) | Một module phải nhớ đồng bộ với `CHECK` — đã có test chặn |
| ADR-15 | **SQL thô trong repository**, không ORM model | Truy vấn nóng (vector + jsonb scope + aggregate) viết bằng ORM sẽ khó đọc và khó soát phân quyền hơn | Không có type safety ở tầng truy vấn |
| ADR-16 | **Citation do server dựng; `source_chunk_ids` của LLM bị đối chiếu lại** | LLM không được tin để tự khai nguồn; `source_chunk_ids` lệch tập chunk thật → coi như không có căn cứ | Mất một số câu trả lời đúng nhưng khai nguồn sai |
| ADR-17 | **Chủ đề nhạy cảm (lương/thưởng/hoa hồng/kỷ luật/chấm dứt) trích nguyên văn, không qua LLM diễn giải** | PRD N3 + R1: diễn giải sai chính sách lương dẫn tới tranh chấp | Câu trả lời khô, kém tự nhiên |
| ADR-18 | **Truyền DB session vào graph qua `RunnableConfig`** | Node không tự mở kết nối; một request chat = một session | Node phụ thuộc ngầm vào khoá `db_session` trong config |
| ADR-19 | **Chặn yêu cầu xuyên nhân viên bằng regex ở controller, trước khi agent chạy** | Rẻ và không tốn token; tầng chặn thật vẫn là SQL predicate | Regex có thể bỏ sót cách hỏi lạ — nên nó là lớp thứ hai, không phải lớp duy nhất |

---

## 12. Trạng thái hiện thực: as-built vs as-designed

Phần quan trọng nhất của tài liệu này. Kiến trúc đã thiết kế rộng hơn phần đã hiện thực;
ghi rõ ra để không ai đọc ARCHITECTURE.md rồi tưởng mọi thứ đã chạy.

### 12.1 Theo module yêu cầu (PRD §6)

| Module | Trạng thái | Cụ thể |
|---|---|---|
| M1 Xác thực & phân quyền | ✅ **Xong** | Login, JWT cookie, 2 vai, cô lập dữ liệu, 7 test |
| M2 Hồ sơ & sinh lộ trình | 🟡 **Gần đủ** | Nhập lô Excel + CV, ghép CV, che PII, agent sinh lộ trình riêng, kiểm phủ yêu cầu bắt buộc + chèn bù, bảng duyệt, tạo từng người idempotent, xoá CV (FR-2.1/2.2, 2.6–2.12) ✅; sinh lại giữ tiến độ (FR-2.3), dời ngày (FR-2.4), gắn employment cho rehire (FR-2.5) ❌; đăng nhập thật ở frontend ❌ nên `/hr/intake` chỉ dùng được khi đã có cookie |
| M3 Checklist & tiến độ | 🟡 **Một phần** | Xem, tick mục `self`, chặn mục `system`/`approver` ✅; cảnh báo quá hạn tự động ❌ |
| M4 Chat RAG | 🟡 **Gần đủ** | Citation, lọc scope, ngưỡng, stale, chủ đề biến động cao ✅; ưu tiên tài liệu mới khi mâu thuẫn (FR-4.4) chỉ có `ORDER BY effective_from`, chưa có cảnh báo cho HR |
| M5 Nhắc việc & scheduler | ❌ **Chưa** | Có bảng `reminders`; không có cron job, không có logic ca làm/ngày lễ |
| M6 HITL | 🟡 **Một phần** | Yêu cầu cấp quyền tạm dừng bằng `interrupt()`, HR duyệt/từ chối rồi resume từ checkpoint; cập nhật checklist và audit có điều kiện ✅. Chưa tích hợp thao tác cấp quyền vào hệ thống IT bên ngoài; `tool_calls` chưa dùng ❌ |
| M7 HR dashboard | 🟡 **API có, UI mock** | Roster, chi tiết, sửa lộ trình, approvals, escalations, readiness ✅ ở API; frontend chưa nối |
| M8 Quản lý tri thức | 🟡 **Vỏ** | Tạo/publish changeset + `topic_flags` đọc được khi truy xuất ✅; parse → chunk → embed cho kho **vận hành** ❌. Kho **nghiên cứu/mô phỏng** riêng (`research_rag_*`) có pipeline nạp snapshot + truy xuất lai ✅, corpus giả lập BX đã nạp được; lộ trình lấy bằng chứng từ đó khi bật `PLAN_EVIDENCE_COLLECTION` ✅ (xem docs/research-rag.md) |
| M9 Quan sát & chi phí | ❌ **Chưa** | Không có LangSmith trace, `cost_usd`, rate limit, `faq_cache` |

### 12.2 Khoảng cách kiến trúc (không chỉ là thiếu feature)

Bốn khoảng cách dưới đây **chạm vào kiến trúc**, không phải chỉ thiếu code:

| # | Khoảng cách | Hệ quả hôm nay | Điều kiện phải đóng |
|---|---|---|---|
| G-1 | Buddy chưa dùng `memory_notes` | API memory đã có; checkpoint chỉ lưu trạng thái chat, không tự tạo khả năng nhớ dài hạn | Khi xây tính năng ghi nhớ có quy tắc riêng cho dữ liệu nhạy cảm |
| G-2 | **Streaming là cosmetic.** Sinh xong mới tách từ (§6.2) | NFR 2 giây không đạt; đổi sang stream thật sẽ **đổi hợp đồng**: không thể validate structured output trước khi phát chữ đầu | Khi đo P95 thật. Cần quyết định rõ: streaming thật *hay* validate-trước-khi-phát |
| G-3 | **Frontend chưa nối API.** 21 page + 25 component chạy trên `lib/mock`, `sessionStorage`; không có một `fetch` nào | Chưa có bằng chứng end-to-end; auth cookie, 5 trạng thái `ChatResponse`, SSE chưa được kiểm ở client | Trước demo. Rủi ro dồn cuối: cookie cross-origin + CORS thường lộ vấn đề ở đúng lúc này |
| G-4 | **Đường vào thứ hai (scheduler) chưa tồn tại.** ARCHITECTURE §1 nói phần lớn giá trị đi qua đường này | Agent hiện **thuần phản ứng** — mất đúng đặc tính "chủ động" phân biệt nó với chatbot (PRD §1) | Trước khi gọi hệ thống là "agent" theo định nghĩa PRD |

`memory_notes` vẫn có API riêng; chat không nạp nội dung này vào checkpoint khi chưa có
quy tắc dùng nó để trả lời.

---

## 13. Rủi ro kiến trúc và nợ kỹ thuật

### 13.1 Nợ có ý thức (ghi ở ARCHITECTURE §10, giữ nguyên ở đây để không quên)

| # | Nợ | Ngưỡng phải trả |
|---|---|---|
| D1 | Phân quyền ở tầng ứng dụng, không Postgres RLS | Khi nhiều tổ chức dùng chung một instance |
| D2 | HNSW index phủ cả chunk `staging`, lọc `status` bằng join | Khi vượt vài nghìn chunk và truy xuất chậm → denormalize `status` + partial index |
| D3 | `priority` của changeset tính lúc publish, không tính lại | Khi nhân viên thêm vào sau làm lệch thứ tự hàng đợi rõ rệt |
| D4 | Chưa versioning `requirement_sets` đang dùng | Cần HR chốt chính thức (PRD §15) |
| D5 | `faq_cache` invalidate theo `topic_key` — tài liệu gắn sai chủ đề sẽ không xoá đúng cache | Chấp nhận được với TTL 24h |

### 13.2 Rủi ro kiến trúc phát sinh (thấy từ code)

| # | Rủi ro | Mức | Giảm thiểu |
|---|---|---|---|
| A1 | Checkpoint và quyết định HR ghi ở transaction riêng | Trung bình | `approval.id` định danh thread; quyết định cùng actor được replay khi DB đã commit nhưng checkpoint chưa ghi |
| A2 | G-3: tích hợp frontend–backend dồn về cuối | Cao | Nối một luồng mỏng xuyên suốt (login → `/me/today`) sớm, thay vì nối đủ cả 21 trang |
| A3 | `OpenAIEmbeddings` khởi tạo mới mỗi lần `retrieve_node` chạy | Thấp | Cache ở module level nếu có dấu hiệu chậm |
| A4 | Regex chặn xuyên nhân viên (ADR-19) có thể bị né bằng cách diễn đạt khác | Thấp | Đã có lớp chặn thật ở SQL predicate; regex chỉ là lớp tiết kiệm token |
| A5 | Node phụ thuộc ngầm vào `config["configurable"]["db_session"]` (ADR-18) | Thấp | Node mới thiếu khoá này sẽ lỗi runtime, không lỗi lúc lắp graph |
| A6 | Rate limit chưa có → lạm dụng làm phình chi phí LLM | Trung bình | Dependency đếm theo `user_id`; là việc nhỏ, chưa làm |

---

## 14. Truy vết yêu cầu → kiến trúc → kiểm chứng

| Yêu cầu | Thành phần | Kiểm chứng | Trạng thái |
|---|---|---|---|
| FR-1.1 Login JWT 7 ngày | `routes/auth`, `auth.py` | `test_login_issues_bcrypt_backed_seven_day_hs256_token` | ✅ |
| FR-1.2 Hai vai, routing theo vai | `policies.require_role` | `test_every_hr_route_requires_hr_role` | ✅ |
| FR-1.3 Lọc `employee_id` ở repository | `repositories/*` | `test_memory_api_and_chat_use_only_employee_from_token` | ✅ |
| FR-1.4 Không đọc dữ liệu người khác, kể cả qua chat | `policies.same_employee`, `controllers/employee` | `test_checklist_is_scoped_by_token_and_cross_employee_id_is_forbidden`, `test_chat_refuses_request_for_another_employees_checklist` | ✅ |
| FR-2.1 Nhập lô, Excel là nguồn quyết định | `services/intake_files`, `routes/hr` | `test_valid_rows_become_hiring_decisions`, `test_missing_required_column_rejects_the_batch`, `test_upload_returns_202_and_schedules_planning` | ✅ |
| FR-2.2 Agent sinh lộ trình, bộ yêu cầu bắt buộc là ràng buộc | `services/personalize`, `services/plan_draft`, CHECK `agent_item_optional` | `test_agent_items_are_never_mandatory`, `test_valid_prior_cert_becomes_an_approver_checked_mandatory_item`, `test_agent_output_schema_has_no_verify_by_or_required` | ✅ |
| FR-2.6 Ghép CV không theo tên | `services/intake_rows.match` | `test_name_alone_never_matches`, `test_email_match_cannot_steal_a_cv_named_by_another_row` | ✅ |
| FR-2.7 Che PII, trích hồ sơ có câu trích | `services/cv_privacy`, `personalize.extract_profile` | `test_identifiers_are_masked`, `test_invented_certificate_is_dropped_from_the_profile` | ✅ |
| FR-2.8 Kiểm độ phủ + chèn bù | `services/plan_draft.build_draft` | `test_missing_requirement_is_backfilled`, `test_invented_quote_is_rejected_then_backfilled`, `test_instruction_to_drop_training_cannot_remove_requirements` | ✅ |
| FR-2.9 Tạo từng người, idempotent | `repositories/intake.commit_item` | `test_second_commit_returns_the_first_result_and_writes_nothing`, `test_failure_anywhere_rolls_back_the_whole_person` | ✅ |
| FR-2.10 Không LLM vẫn onboarding được | `personalize.plan_for_item` | `test_llm_timeout_falls_back_to_requirements_only`, `test_no_cv_skips_the_agent_and_plans_requirements_only`, `test_missing_llm_is_an_outage_not_a_crash` | ✅ |
| FR-2.11 Xoá CV | CHECK `cv_purged_when_done`, `commit_item` | `check_schema.sql`, `test_commit_creates_ready_rows_once_with_one_time_passwords` | ✅ |
| FR-2.12 Cờ chặn | `domain.IntakeFlag.blocks` | `test_blocking_flags_and_acknowledgement`, `test_hidden_instruction_blocks_until_acknowledged` | ✅ |
| FR-2.3–2.5 Sinh lại / dời ngày / rehire | Truy vấn merge theo `source_key` (ARCHITECTURE §4.4) | — | ❌ |
| FR-3.2 Mục `system`/`approver` không tự tick được | `repositories/onboarding.update_checklist_item` | `test_routes.py` + phân biệt 403/404 ở controller | ✅ |
| FR-4.1 Citation | `grounding._citation` | `test_graph.py` | ✅ |
| FR-4.2 Lọc theo hồ sơ | `knowledge.retrieve_top_chunks` | `check_schema.sql` (truy vấn §4.4) | ✅ |
| FR-4.3 Dưới ngưỡng → không bịa | `retrieve_node` | `test_graph.py` | ✅ |
| FR-4.5 Cờ stale | `retrieve_node` + `topic_flags` | `test_graph.py` | ✅ |
| FR-4.6 Chủ đề biến động cao kèm người xác nhận | `respond_node` | `test_graph.py` | ✅ |
| FR-5.* Nhắc việc | Scheduler | — | ❌ |
| FR-6.1–6.4 HITL | `approvals` + `interrupt()` | Endpoint duyệt đã có | 🟡 |
| FR-7.1–7.4 HR dashboard | `routes/hr` (14 endpoint) | `test_every_hr_route_requires_hr_role` | 🟡 (UI mock) |
| FR-8.2 Changeset một transaction | `hr.publish_changeset` | `test_routes.py` | 🟡 |
| FR-9.* Quan sát & chi phí | — | — | ❌ |
| NFR bảo mật §11.1 | §10.1 | `test_auth_and_isolation.py`, `test_prompt_injection.py` | ✅ (trừ rate limit) |
| NFR quyền riêng tư §11.2 | §10.2 | `test_injection_audit_stores_metadata_but_never_malicious_document_text` | 🟡 (chưa có che PII) |
| NFR hiệu năng §11.3 | §10.3 | chưa đo | ⚠️ |
| R3 Prompt injection | `grounding` INJECTION_PATTERNS + không có tool trong nhánh QA | `test_injected_document_cannot_reach_answer_model_or_tools` | ✅ |
| R4 Rò rỉ giữa nhân viên | SQL predicate + `same_employee` | `test_injected_document_cannot_change_employee_scope_or_leak_another_employee` | ✅ |

**Đọc bảng này theo chiều bảo mật:** hai rủi ro cao nhất của PRD (R3, R4) là hai chỗ
có code **và** có test. Các ô ❌ còn lại thuộc nhóm chức năng và chi phí, không thuộc
nhóm an toàn dữ liệu.

---

## 15. Hướng tiến hoá

| Thứ tự | Việc | Vì sao đúng thứ tự này |
|---|---|---|
| 1 | ✅ Nối `AsyncPostgresSaver` vào graph chat và graph duyệt | Đã kiểm bằng bài test tiếp tục graph sau khi tạo lại checkpointer |
| 2 | Nối một luồng frontend mỏng xuyên suốt (login → `/me/today` → chat) | Lộ sớm vấn đề cookie/CORS/SSE thay vì lộ vào tuần demo (G-3) |
| 3 | Scheduler cron job | Trả lại đặc tính "chủ động" (G-4) |
| 4 | Pipeline ingest (parse → chunk → embed) | Tri thức hiện phải nạp tay |
| 5 | Rate limit + `cost_usd` + LangSmith trace | Rẻ, và là điều kiện để nói bất cứ điều gì về chi phí |
| 6 | Che PII trước khi ghi `messages` | Nghĩa vụ NĐ 13/2023; đứng sau vì hiện chưa có luồng thu PII |

Ba việc đầu là kiến trúc; ba việc sau là hoàn thiện.

---

## 16. Phụ lục — bản đồ tài liệu

| Cần biết | Đọc |
|---|---|
| Hệ thống phải làm gì, tiêu chí nghiệm thu | [brief/01-prd.md](brief/01-prd.md) |
| DDL 23 bảng, quyết định schema, đánh đổi | [ARCHITECTURE.md](../ARCHITECTURE.md) |
| Sơ đồ ngữ cảnh, ERD, luồng HITL, luồng changeset, triển khai | [architecture_diagram.md](architecture_diagram.md) |
| Ngoại lệ nghiệp vụ (EX-*, KB-*) | [brief/04-usecases.md](brief/04-usecases.md) |
| Màn hình và điều hướng | [brief/02-ui-flow.md](brief/02-ui-flow.md) |
| Cách chạy, migrate, kiểm schema | [README.md](../README.md), `Makefile` |
| Ràng buộc nghiệp vụ ở tầng DB | `db/check_schema.sql` |
