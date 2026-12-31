# Review: LLM chọn bằng chứng từ OCR — v1, 02/10/2026

## Trạng thái bàn giao

Đã triển khai service, API, giao diện, script so sánh baseline và kiểm thử. **Chưa chạy thành công model bên ngoài trên 5 chứng chỉ thật.** Lần gọi trong sandbox trả `LLM_NETWORK_ERROR`; lần xin chạy có mạng bị automatic approval review từ chối do dữ liệu cá nhân chưa được người dùng phê duyệt cho đích OpenCode/DeepSeek cụ thể. Không có kết quả để kết luận LLM cải thiện độ chính xác.

Đã chuẩn bị 5 payload để xem trước ở `data/credential-evaluation/2026-10-02-llm-prepared/01-prepared-input.json` … `05-prepared-input.json`. Báo cáo `report.html` ghi **NOT_RUN**, không coi dữ liệu chưa chạy là kết quả model. Ảnh và OCR gốc/baseline được giữ nguyên. Thư mục `data/` bị Git ignore.

## Đã làm gì, vì sao

Thay vì agent tự do, thêm **một lần gọi LLM trả lựa chọn đoạn trích**. Model chọn `line_id`, `quote` nguyên văn và operation; Python dựng giá trị COPY/JOIN_SPACE/JOIN_COMPACT/DATE_DMY. Model không được trả một giá trị đã tự sửa dấu hoặc đoán ký tự để gán vào hồ sơ.

- Trích đủ 8 trường schema; trường không rõ dùng MISSING + evidence rỗng.
- Backend kiểm tra line ID, quote tồn tại chính xác, field length, ngày hợp lệ/thứ tự ngày, không ghép qua trang.
- Chặn lấy ngày ở khối CMND/CCCD/công an/văn bản pháp luật làm ngày cấp chứng chỉ; chặn đồng nhất văn bằng với chức danh.
- Giá trị có bằng chứng OCR vẫn có thể sai ngữ nghĩa hoặc OCR sai: luôn `requires_confirmation=true`, không có điểm xác thực giấy tờ.
- Một nút riêng sau OCR cho phép người dùng tạo gợi ý LLM. Kết quả tạo bản OCR mới chứa raw lines cũ + `rule_draft_fields` + `llm` + `previous_ocr_id`. Không UPDATE bản lịch sử.
- Gọi lại LLM làm bản xác nhận/lookup/comparison/decision cũ hết hiện hành và mở lại checklist. Lỗi model hiển thị riêng với lỗi OCR, fallback về rule có nhãn; không giả vờ LLM thành công.
- Không có tool web, agent loop, RAG, ảnh upload, hồ sơ nhân viên hoặc kết quả cơ quan cấp trong input LLM.

## Dữ liệu gửi và giới hạn bảo vệ

Input gồm text OCR, ID dòng, page, bbox, OCR confidence và kích thước trang. Lọc theo rule các dòng CMND/CCCD và khối địa chỉ tới phần văn bằng/chức danh/phạm vi. Trên bộ này số dòng che lần lượt 4, 5, 5, 4, 4. Bộ lọc là heuristic, **không phải ẩn danh hoàn toàn**; input vẫn có thể chứa tên, ngày sinh, số chứng chỉ và thông tin cá nhân bị OCR sai nhãn nên không nhận ra.

Không gửi ảnh, file gốc, filename, staff/employee database hay lookup. HTTP gọi trực tiếp, không dùng callback LangChain/LangSmith để ghi prompt vào hệ thống tracing hiện có. Không in request/response chứa PII hoặc secret lên console. Không theo redirect; timeout tổng tối đa theo cấu hình, một lần gọi, không tự retry. Khi đổi sang endpoint riêng, không chuyển API key của nhà cung cấp cũ sang đích mới.

Model hiện cấu hình trong môi trường là `deepseek-v4-pro`, host `opencode.ai`; chưa nhận là model nhỏ/nhanh/phù hợp production. [Tài liệu OpenCode Go](https://opencode.ai/docs/go/) công bố endpoint tương thích chat/completions và chính sách DeepSeek không dùng dữ liệu huấn luyện, thời hạn ZDR hiện nêu tới 31/10/2026 (kiểm tra 02/10/2026). Đây là thông tin nhà cung cấp, không thay việc chủ dữ liệu phê duyệt xử lý hồ sơ cá nhân. Go chủ yếu phục vụ coding agents; cần xác nhận gói phù hợp trước khi vận hành ứng dụng HR lâu dài.

## Contract và tích hợp

- Service: `src/backend/services/credential_llm.py`, `PROMPT_VERSION=credential-evidence-selector-1`.
- API mới: `POST /api/v1/credentials/documents/{id}/llm-extraction`, JSON `{ "expected_revision": 3 }`, header `Idempotency-Key: <UUID>`.
- Quyền giống OCR: chủ hồ sơ hoặc HR; OCR phải SUCCEEDED, ảnh hiện hành còn hạn. Dùng lại transaction, revision, audit và idempotency của module.
- `GET /credentials/session` thêm `credential_llm_enabled`; UI chỉ hiện nút khi được bật.
- Response mutation giữ `{id, revision}`. Đọc detail lấy `OCR.payload.llm.technical_status/error_code/model/provider_host/prompt_version/input_hash/usage` và draft fields.
- `SUCCEEDED` nghĩa model trả JSON hợp schema và đã chạy kiểm tra từng trường; trường bị chặn giữ null + `validation_warnings`. Không có nghĩa tất cả trường đúng hoặc đầy đủ.

Ví dụ hư cấu về đầu ra model:

```json
{
  "operation": "JOIN_COMPACT",
  "evidence": [
    {"line_id": "p1-l5", "quote": "MOCK-0042"},
    {"line_id": "p1-l6", "quote": "/HCM-CCHN"}
  ]
}
```

Python ghép giá trị `MOCK-0042/HCM-CCHN` chỉ khi từng đoạn tồn tại nguyên văn. Nếu OCR thiếu chữ M, model không được tạo M để sửa hậu tố. Chưa tự đánh giá một số giấy phép có đúng cấu trúc pháp lý cho mọi cơ quan.

## Cách chạy

Mặc định tắt, không tự dùng secret OpenAI khác làm fallback. Có thể dùng endpoint local tương thích chat/completions hoặc provider đã được duyệt.

```powershell
# Chỉ chuẩn bị input và báo cáo, KHÔNG gọi provider:
$env:PYTHONUTF8='1'
.venv/Scripts/python.exe scripts/evaluate_credential_llm.py --output data/credential-evaluation/2026-10-02-llm-prepared

# Chỉ chạy SAU KHI đã có phê duyệt provider/dữ liệu:
.venv/Scripts/python.exe scripts/evaluate_credential_llm.py --run --output data/credential-evaluation/2026-10-02-llm-approved

# Bật nút LLM trong ứng dụng khi đã cho phép provider:
.venv/Scripts/python.exe scripts/serve_credentials.py --enable-credential-llm
```

Settings: `CREDENTIAL_LLM_ENABLED=false`; timeout 120s; tùy chọn `CREDENTIAL_LLM_BASE_URL`, `CREDENTIAL_LLM_MODEL`, `CREDENTIAL_LLM_API_KEY`; nếu không đặt endpoint/model riêng thì dùng endpoint/model đã cấu hình cho dự án. Không có model/provider hợp lệ trả LLM_NOT_CONFIGURED. CLI evaluate mặc định chỉ chuẩn bị; `--run` mới có egress.

Không ghi key vào tài liệu hoặc source. Nếu dùng model local, phải cấu hình endpoint/model và kiểm tra thực tế; máy hiện chưa có Ollama/llama_cpp được xác nhận sẵn, chưa chạy thử model local.

## Kiểm thử thực tế

- **70 passed**: bộ credentials + 14 test mới LLM + PostgreSQL lifecycle + layering/auth, có chạy lại OCR CPU. Không gọi provider thật trong các test LLM; HTTP response được mô phỏng bằng httpx.MockTransport và ghi rõ model giả.
- Sau khi bổ sung lọc cả khối địa chỉ/CMND, chạy lại 14 test LLM: pass.
- Test gồm quote bịa/ID không tồn tại, sửa dấu không có bằng chứng, ghép số, DOB, nhầm ngày CMND, nhầm văn bằng/chức danh, ngày sai/thứ tự sai, JSON hỏng/thiếu trường, output bị cắt, timeout/429, disabled và không rò key qua endpoint khác.
- Integration kiểm tra draft mới giữ OCR cũ, mất hiệu lực review cũ, mở checklist và lỗi LLM không làm OCR bị gắn nhãn thất bại.
- Ruff, ESLint và TypeScript pass; Next production build pass (24 trang).
- Chưa kiểm tra UI trực quan bằng browser, chưa có so sánh độ chính xác/thời gian model thật trên 5 ảnh.

## Công việc bên nhận

**Duy:** phê duyệt provider/mục đích gửi dữ liệu; xác nhận phạm vi thử nghiệm. **Data:** sau khi được phép, chạy script --run, rà bằng chứng từng trường và so với baseline; chưa đưa tỷ lệ tổng quát từ 5 ảnh. **Full-stack:** đọc contract/version này trước khi nối thêm nút hay tự động hóa; không chuyển bản nháp thành hồ sơ đã xác minh. **QA:** kiểm tra trực quan lỗi/timeout, xác nhận OCR sau LLM, stale/retry và hồ sơ khác nhân viên. Người làm trình bày lại kết quả/thất bại thực tế cho cả nhóm trước khi chọn model và bật production.
