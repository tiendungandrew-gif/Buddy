# Buddy — Trợ lý Onboarding Nhân sự Y tế

Buddy là hệ thống hỗ trợ tiếp nhận nhân sự mới (onboarding) trong môi trường y tế: HR nhập danh sách trúng tuyển (Excel) kèm CV để sinh lộ trình cá nhân hóa phủ đủ bộ yêu cầu bắt buộc, phát hành tài liệu quy trình, theo dõi minh chứng/giấy phép hành nghề và phê duyệt yêu cầu. Nhân viên mới xem checklist theo giai đoạn, hỏi đáp quy trình với trợ lý AI có trích dẫn nguồn, nộp hồ sơ và nhận nhắc việc định kỳ.

Backend xây dựng bằng **FastAPI**, **LangGraph** và **PostgreSQL + pgvector**; giao diện dùng **Next.js 16 (App Router)**.

---

## Tính năng chính

- **Phân quyền 3 vai trò (`employee`, `hr`, `approver`)**: Xác thực bằng JWT HS256 lưu trong `httpOnly` cookie (`POST /api/v1/auth/login`), ép đổi mật khẩu lần đầu và cô lập phạm vi dữ liệu theo nhân viên hoặc khoa/phòng (`staff.department`).
- **Nhập lô tuyển dụng (Excel + CV) & sinh lộ trình**: Ghép ứng viên từ bảng Excel với CV (hỗ trợ PDF/DOCX và OCR fallback), che thông tin định danh (PII) trước khi gửi LLM, đối chiếu bộ yêu cầu bắt buộc (`requirement_sets`) và bằng chứng tài liệu (`documents`/`doc_chunks`) để sinh lộ trình cho HR rà soát.
- **Kho tri thức & kiểm soát độ tươi dữ liệu**: Quản lý tài liệu theo đợt phát hành (`changesets`), gắn cờ `stale` khi cập nhật quy định và kiểm tra câu hỏi dạng chỉ thị (prompt injection).
- **Hỏi đáp RAG có trích dẫn (`LangGraph`)**: Node `analyze → gather → respond` truy xuất tài liệu đang có hiệu lực đúng phạm vi vị trí/phòng ban/chi nhánh, trả lời kèm trích dẫn hoặc chuyển HR (`escalations`) khi thiếu căn cứ; lưu checkpoint hội thoại bền trong PostgreSQL.
- **Đối chiếu bằng cấp & chứng chỉ hành nghề**: Nhân viên tải ảnh bằng/chứng chỉ và chạy OCR; HR tra cứu đối chiếu và chuyển trưởng khoa/người phụ trách chuyên môn (`approver`) quyết định.
- **Phê duyệt HITL & nhắc việc tự động**: Luồng xin cấp quyền hệ thống dừng chờ duyệt qua LangGraph `interrupt`; scheduler định kỳ tạo nhắc việc theo ca làm việc, cảnh báo trễ hạn và đẩy cập nhật qua SSE (`/api/v1/me/checklist/stream`).

---

## Tech Stack

| Lớp | Công nghệ |
|---|---|
| Backend API | FastAPI `>=0.115`, Uvicorn, Pydantic v2 |
| AI Agent | LangGraph (`PostgresSaver` checkpointer), LangChain OpenAI |
| LLM & Embeddings | OpenAI API (`MODEL_SMALL`, `MODEL_LARGE`, `text-embedding-3-small`) |
| Database | PostgreSQL 16 + `pgvector`, SQLAlchemy Async, Alembic |
| OCR & Xử lý tài liệu | Tesseract (`vie+eng`), `pypdf`, `pdfplumber`, `pypdfium2`, `openpyxl` |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4 |
| Auth | JWT HS256 (`httpOnly` cookie) + `bcrypt` |
| Lint / Test / DevOps | `ruff`, `pytest`, Docker / Docker Compose, GitHub Actions |

---

## Yêu cầu môi trường

- **Python** `>= 3.11` (CI chạy 3.11)
- **Node.js** `>= 20.9` và `npm`
- **Docker & Docker Compose** (khuyến nghị để dựng PostgreSQL 16 + `pgvector`)
- **OpenAI API key** cho tính năng sinh lộ trình, hỏi đáp RAG và embeddings
- *(Tùy chọn)* **Tesseract OCR** (`vie+eng`) và **LibreOffice** nếu chạy OCR/chuyển đổi `.doc` ở local ngoài Docker

---

## Cài đặt và chạy Local

### 1. Clone repo

```bash
git clone https://github.com/tiendungandrew-gif/Buddy.git
cd Buddy
```

### 2. Cài đặt môi trường Backend

```bash
python3.11 -m venv .venv
source .venv/bin/activate      # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

> Trên macOS/Linux/Git Bash có thể dùng `./run.sh setup` (hoặc `run.bat setup` trên Windows CMD) để tự động tạo `.venv`, cài thư viện Python và tạo `.env`. Các script này chỉ khởi chạy **backend**, vẫn cần dựng PostgreSQL và chạy frontend riêng.

### 3. Cấu hình biến môi trường Backend

```bash
cp .env.example .env
```

Mở `.env` và cấu hình các biến tối thiểu:
- `OPENAI_API_KEY`: API key OpenAI.
- `MODEL_SMALL`, `MODEL_LARGE`: Model OpenAI dùng cho định tuyến/FAQ và lập kế hoạch (mặc định trong `.env.example` là `gpt-6-luna`; có thể đổi sang `gpt-4o-mini` / `gpt-4o` tùy tài khoản).
- `JWT_SECRET`: Chuỗi bí mật JWT (bắt buộc đổi khi `APP_ENV=production`). Tạo nhanh bằng:
  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```
- `DATABASE_URL`: Mặc định `postgresql://p145:p145@localhost:5433/p145` khớp với `docker-compose.yml`.
- `APP_ENV=development`, `DEV_BYPASS_AUTH=0`: Giữ `0` để dùng đăng nhập thật cho cả luồng nhân viên, HR và người duyệt chuyên môn.

Xem đầy đủ các biến tùy chọn (SMTP email chào mừng, ngưỡng OCR, LangSmith tracing) trong [.env.example](.env.example).

### 4. Dựng Database và nạp dữ liệu khởi tạo

```bash
make setup
make seed
```

- `make setup`: Khởi động PostgreSQL 16 + `pgvector` trên cổng `5433` và chạy `alembic upgrade head`.
- `make seed`: Nạp taxonomy chủ đề và tài khoản HR dev từ [db/seed.sql](db/seed.sql):
  - **Email:** `hr.demo@example.com`
  - **Mật khẩu:** `12345678aA@`

> Bộ yêu cầu bắt buộc **không** nạp sẵn trong `seed.sql`. Với luồng dữ liệu thật, HR tải tài liệu ở `/hr/knowledge`, phát hành và vào `/hr/requirements` để rút trích, kiểm tra câu dẫn nguồn rồi bấm **Duyệt và nạp**. Xem thêm [docs/requirement-sets.md](docs/requirement-sets.md) và [docs/knowledge-ingest-contract.md](docs/knowledge-ingest-contract.md).

Nếu muốn **dùng thử toàn bộ hành trình không cần gọi LLM**, chạy kịch bản dữ liệu demo theo [docs/demo-onboarding.md](docs/demo-onboarding.md):

```bash
PYTHONPATH=src .venv/bin/python -m scripts.seed_demo_plan
```

File Excel mẫu để thử nhập lô ở `/hr/intake`: [src/frontend/public/mau-danh-sach-trung-tuyen.xlsx](src/frontend/public/mau-danh-sach-trung-tuyen.xlsx).

Khi cần xóa toàn bộ dữ liệu dev trên DB local và tạo lại DB sạch:

```bash
docker compose up -d --wait db
.venv/bin/python -m scripts.reset_db reset --yes
.venv/bin/python -m scripts.reset_db check
```

### 5. Chạy Backend và Frontend

**Terminal 1 (Backend — tại thư mục gốc):**

```bash
make run
# Hoặc chạy trực tiếp: uvicorn backend.main:app --reload --app-dir src --host 0.0.0.0 --port 8000
```

- Health check: <http://localhost:8000/health>
- Swagger UI: <http://localhost:8000/docs>

**Terminal 2 (Frontend):**

```bash
cd src/frontend
cp .env.local.example .env.local
npm ci
npm run dev
```

Mở <http://localhost:3000/login>. Next.js proxy các request `/api/*` sang `BACKEND_URL` cấu hình trong `src/frontend/.env.local` (mặc định `http://localhost:8000`, được đọc lúc build).

### 6. Chạy Scheduler nhắc việc (tùy chọn)

Sau khi đã migrate DB, có thể chạy quét nhắc việc một lần hoặc theo chu kỳ:

```bash
.venv/bin/python -m src.backend.jobs.scheduler --once
```

Scheduler cập nhật các mốc nhắc việc đến hạn, ghi tin nhắn vào chat của nhân viên và cảnh báo HR khi có nguy cơ trễ hạn. Khi nhân viên đang mở ứng dụng, giao diện nhận cập nhật qua SSE `/api/v1/me/checklist/stream`.

---

## Kiểm thử & Lint

**Backend (tại thư mục gốc):**

```bash
make lint           # ruff check src/backend tests db
make test           # pytest -v (các test chạm DB sẽ skip nếu chưa bật Postgres)
make check-schema   # kiểm chứng ràng buộc SQL từ db/schema.sql & db/check_schema.sql
```

**Frontend (tại `src/frontend/`):**

```bash
npm run lint
npm test
npx tsc --noEmit
npm run build
```

---

## Luồng tri thức & lộ trình cá nhân hóa

Kho tri thức vận hành và lộ trình onboarding dùng chung một nguồn tài liệu do HR tải lên và phát hành:

```text
HR tải tài liệu quy định (PDF/DOC/DOCX/MD/TXT hoặc ZIP)
  │  services/knowledge/ingest.py — trích text, chia đoạn, embedding, sàng lọc injection
  ▼
documents (staging) + doc_chunks + knowledge_uploads
  │  HR duyệt đợt phát hành: POST /api/v1/hr/knowledge/changesets/{id}/publish
  ▼
documents (active), bản cũ -> superseded, xóa faq_cache theo topic
  │
  ├──▶ Chat Buddy trả lời kèm trích dẫn (agents/nodes/grounding.py)
  │
  └──▶ Rút trích bộ yêu cầu bắt buộc (scripts/extract_requirements.py --source db)
         │  kèm câu trích nguyên văn; HR/người duyệt kiểm tra rồi nạp
         ▼
       requirement_sets + requirement_items
         │
         └──▶ Sinh lộ trình cá nhân hóa theo scope Excel (vị trí, phòng ban, chi nhánh, hợp đồng)
              Code kiểm tra độ phủ yêu cầu bắt buộc trước khi HR duyệt phát hành
```

Tài liệu tham khảo chi tiết:
- Thiết kế kiến trúc tổng thể: [ARCHITECTURE.md](ARCHITECTURE.md) và [docs/architecture_diagram.md](docs/architecture_diagram.md)
- Quy ước nhập tri thức: [docs/knowledge-ingest-contract.md](docs/knowledge-ingest-contract.md)
- Rút trích và duyệt bộ yêu cầu: [docs/requirement-sets.md](docs/requirement-sets.md)
- Đối chiếu chứng chỉ hành nghề: [docs/credential-verification-mvp.md](docs/credential-verification-mvp.md)
- Kho RAG nghiên cứu (tách biệt khỏi luồng vận hành): [docs/research-rag.md](docs/research-rag.md)

---

## Cấu trúc thư mục

```text
src/
  backend/
    main.py                FastAPI app (/health + /api/v1)
    auth.py, db.py, domain.py, exceptions.py, security.py
    config/                Cấu hình Pydantic theo nhóm tính năng
    agents/                LangGraph workflows (graph.py, state.py, access.py, nodes/grounding.py)
    api/                   Middleware, policies, controllers/, routes/ (auth, employee, hr, credentials, department, department_reviews)
    jobs/                  Scheduler nhắc việc & quét rủi ro (scheduler.py)
    models/                Pydantic schemas
    repositories/          Truy vấn PostgreSQL + pgvector
    services/              Nghiệp vụ (credentials/, intake/, knowledge/, notifications/, pipeline/, plans/, shared/)
  frontend/                Next.js 16 (App Router) + Tailwind CSS v4
    app/                   Routes cho nhân viên (/me/*), HR (/hr/*), trưởng khoa (/approver/*), /login
    components/            UI components theo từng phân hệ
    lib/                   API client, state helpers và unit tests (.test.mjs)
    proxy.ts               Điều hướng theo JWT role cookie trước khi render
db/
  schema.sql               DDL sinh từ ARCHITECTURE.md §4.3 (`make schema`)
  check_schema.sql         Kiểm chứng ràng buộc nghiệp vụ
  credentials.sql          DDL phân hệ xác thực chứng chỉ
  seed.sql                 Dữ liệu dev tối thiểu (1 tài khoản HR + taxonomy chủ đề)
  migrations/              Alembic migrations
  requirements/            Bộ yêu cầu bắt buộc (JSON)
tests/                     Pytest suite (unit + integration PostgreSQL)
scripts/                   Script seed, rút trích yêu cầu, OCR và đánh giá
docs/                      Tài liệu PRD, SAD, hướng dẫn demo và tài liệu tham khảo
eval/                      Bộ script và kết quả đánh giá
Dockerfile                 Multi-stage build (backend + Tesseract OCR + LibreOffice)
docker-compose.yml         PostgreSQL 16 + pgvector và backend
```

---

## Chạy bằng Docker

```bash
cp .env.example .env
# Điền OPENAI_API_KEY và JWT_SECRET trong .env
docker compose up -d --build
```

Backend sẽ chạy ở `http://localhost:8000` (tự động chạy `alembic upgrade head` khi khởi động container) và PostgreSQL ở cổng `5433`.

---

## License

[MIT](LICENSE)
