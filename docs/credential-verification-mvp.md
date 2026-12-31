# Module đối chiếu giấy phép hành nghề — MVP và bàn giao v1

## Cập nhật 03/10/2026: luồng tự động Hà Nội

Luồng mới nhận hai loại: bằng đại học do Đại học Y Hà Nội cấp (`HMU_UNIVERSITY_DIPLOMA`) và giấy phép hành nghề do Sở Y tế Hà Nội cấp (`KCB_PRACTICE_LICENSE`). Mỗi hồ sơ thật tạo một mục checklist bắt buộc khi có lộ trình đang chạy. Nộp ảnh kích hoạt OCR và tra cứu [HMU](https://portal.hmu.edu.vn/students/certificate) hoặc [Sở Y tế Hà Nội](https://soyte.hanoi.gov.vn/giay-phep-hanh-nghe) theo loại giấy. Bản ghi duy nhất khớp số, họ tên, cơ quan cấp và, với giấy phép, ngày sinh thì hệ thống ghi quyết định tự động và hoàn thành checklist. Không tìm thấy, sai lệch, OCR lỗi hoặc nguồn đổi cấu trúc đều chuyển `PENDING` để HR/người phụ trách xử lý. Chứng chỉ cũ vẫn cần xác minh thủ công.

Đây là tích hợp qua giao diện/endpoint của hai cổng công khai, chưa phải API chính thức được cấp riêng. Chưa có mẫu tra cứu dương tính được phép dùng để nghiệm thu hai nguồn thật; các phép thử parser và điều kiện tự duyệt dùng phản hồi giả. Trước khi sử dụng với hồ sơ thật, cần chạy mẫu dương tính của cả hai cổng và xác nhận hợp đồng phản hồi, quyền tích hợp, độ mới/trạng thái giấy phép. Những phần bên dưới ghi lại thiết kế MVP gốc và có thể không phản ánh luồng tự động này.

Ngày triển khai/kiểm tra: **02/10/2026**. Mốc demo: **03/10/2026**. Tài liệu này mô tả code đã có, các giới hạn thực tế và công việc nhóm cần tiếp nhận. Contract: `credential-rules-1`; migration: `91c2f083ab14`.

**Cập nhật tùy chọn:** đã thêm LLM chọn bằng chứng sau OCR, mặc định tắt. Xem [review LLM v1](reviews/credential-llm-extraction-v1.md) cho API/cấu hình/test và trạng thái chờ phê duyệt gửi dữ liệu. Những mô tả “không LLM” bên dưới áp dụng luồng MVP gốc khi chưa bật tính năng này.

## 1. Kết luận và phạm vi đã triển khai

Đã nối Next.js → FastAPI → PostgreSQL cho một luồng: nhân viên đăng nhập, nộp ảnh giấy phép/chứng chỉ KCB, OCR CPU, xác nhận/sửa trường, HR ghi nguồn và bằng chứng, so sánh ba nguồn, HR quyết định, cập nhật checklist. Không suy đoán lại vị trí tuyển dụng.

**Rủi ro lớn nhất là nguồn xác minh và quyền sử dụng dữ liệu, tiếp theo là chất lượng OCR.** Không có adapter API chính thức đang bật. Luồng vận hành dùng văn bản xác nhận được phép lưu; luồng mô phỏng dùng fixture độc lập có nhãn MOCK. Không vượt CAPTCHA, gọi request nội bộ website, đọc QR tự động hoặc đưa ảnh vào RAG/LLM.

Chấp nhận hồ sơ là quyết định tiếp nhận của HR, không phải chứng nhận giấy thật hay cho phép hành nghề. Giấy có số tồn tại vẫn có thể sao chép từ người khác. Database nhân viên có thể tự khai. Người phụ trách chuyên môn vẫn phải kiểm tra danh tính, hiệu lực và phạm vi.

MVP hỗ trợ **KCB_PRACTICE_LICENSE** và **LEGACY_KCB_CERTIFICATE**, ảnh PNG/JPEG, tối đa 4 trang/mặt, 5 MiB/ảnh, 20 triệu pixel/ảnh. Không nhận PDF, giấy phép dược, bằng cấp, chữ ký số hoặc mọi loại giấy tờ khác trong cùng form. Thêm loại mới cần bộ trường và rule riêng.

## 2. Danh mục giấy tờ và nguồn chính thức

Danh sách dưới đây định hướng BA, không phải một checklist bắt buộc toàn quốc. Các quy định và thẩm quyền phải được chủ nghiệp vụ rà lại khi triển khai cho một bệnh viện cụ thể. Căn cứ KCB tham khảo: [văn bản hợp nhất 26/VBHN-VPQH](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/3/26-vbhn-vpqh.pdf). Không dùng bộ hồ sơ **xin cấp phép** làm mặc định cho bộ hồ sơ **nhận việc**.

| Loại giấy tờ | Đối tượng áp dụng | Căn cứ/phạm vi quyết định | Trường cần đọc | Nguồn đối chiếu | Giới hạn |
|---|---|---|---|---|---|
| Giấy phép hành nghề KCB | Người làm chức danh chuyên môn thuộc diện cấp phép | Luật KCB; vị trí/phạm vi dự kiến | Số, cơ quan cấp, tên, DOB nếu có, ngày cấp/hết hạn, chức danh, phạm vi | Cơ quan có thẩm quyền cấp/quản lý | Có bản ghi chưa chứng minh người nộp là chủ hoặc bản ảnh là thật |
| Chứng chỉ hành nghề KCB cũ | Người được cấp theo quy định trước đây | Điều khoản chuyển tiếp; hồ sơ đổi/cấp lại nếu có | Giữ nguyên tên loại giấy, số, cơ quan và phạm vi | Cơ quan quản lý, văn bản chuyển đổi | Không lấy ngày cấp cộng 5 năm; không coi thiếu ngày hết hạn là hết hạn hoặc vĩnh viễn |
| Văn bằng chuyên môn | Bác sĩ, điều dưỡng, kỹ thuật viên, dược… theo vị trí | Yêu cầu trình độ của vị trí; quy định tuyển dụng và chuyên ngành | Trường, ngành, họ tên, số hiệu/số vào sổ, năm cấp | Đơn vị đào tạo | Văn bằng không thay giấy phép hành nghề; cổng trường không bao phủ toàn quốc |
| Hồ sơ thực hành/xác nhận hoàn thành thực hành | Người đang thực hành, người xin cấp phép theo diện áp dụng | Chương trình, người hướng dẫn, cơ sở thực hành và hồ sơ cấp phép | Thời gian, nội dung, cơ sở, người hướng dẫn | Cơ sở thực hành/cơ quan tiếp nhận | Đang thực hành không đồng nghĩa được hành nghề độc lập |
| Chứng chỉ hành nghề dược | Vai trò dược thuộc diện phải có chứng chỉ | Pháp luật dược và vị trí được phân công | Số, người được cấp, phạm vi, cơ quan | Cơ quan quản lý dược | Khác chế độ giấy phép KCB; chưa triển khai trong module này |
| CCCD/thông tin định danh; hồ sơ nhân sự, sức khỏe, hợp đồng | Theo quan hệ tuyển dụng và yêu cầu có căn cứ | HR xác định mục đích, căn cứ và danh mục phù hợp | Chỉ thu thông tin cần thiết | Đối chiếu bản gốc/kênh được phép | Không có API định danh mặc định; MVP không thu số CCCD |
| Đào tạo bổ sung, phân công chuyên môn, chứng nhận theo vị trí | Theo kỹ thuật, vị trí, cơ sở và thời kỳ | Quy định chuyên ngành và quy chế bệnh viện | Nội dung, đơn vị, thời gian, phạm vi | Đơn vị ban hành | Không áp dụng đồng loạt cho nhân viên hành chính, bác sĩ và điều dưỡng |

Chọn **giấy phép hành nghề KCB** trước vì có số/cơ quan cấp, liên quan trực tiếp tới nghiệp vụ và ít trường đủ dựng luồng. Hỗ trợ tên loại chứng chỉ cũ để không loại nhầm nhân viên lâu năm; chưa mã hóa tự động toàn bộ quy tắc chuyển tiếp. Quy định của một bệnh viện không được coi là yêu cầu cả nước.

## 3. Nguồn tra cứu và mức xác nhận

Nhật ký nghiên cứu ngày 02/10/2026; chưa dùng hồ sơ cá nhân bất kỳ trên mạng để thử truy vấn.

| Nguồn | Đơn vị/phạm vi | Mức kiểm tra | Điều chưa xác nhận và cấu hình MVP |
|---|---|---|---|
| [thongtin.medinet.org.vn](https://thongtin.medinet.org.vn/) | Cổng thông tin y tế TP.HCM | Đã mở trang và thấy biểu mẫu số/họ tên | Chưa hoàn tất truy vấn; chưa xác nhận bao phủ, độ mới, trạng thái thu hồi hay quyền API. Adapter bị tắt |
| [tracuu.medinet.org.vn](https://tracuu.medinet.org.vn/) | Tra cứu hành nghề y dược TP.HCM | Đã mở trang; đã xem [điều khoản](https://tracuu.medinet.org.vn/dieu-khoan-su-dung) | Có hạn chế khai thác thương mại; chưa xác nhận quyền tích hợp/lưu dữ liệu. Adapter bị tắt |
| [UMP tra cứu văn bằng](https://sv.ump.edu.vn/tra-cuu-van-bang.html) | Trường ĐH Y Dược TP.HCM; văn bằng trường | Có kết quả lập chỉ mục; khi mở gặp 502 | Nội dung được lập chỉ mục có CAPTCHA, họ tên/ngày sinh hoặc số văn bằng. Không nhận là đã tra thành công; không có adapter |
| [CTUMP tra cứu văn bằng](https://htql.ctump.edu.vn/ctump/vanbang/tracuu.php) | Trường ĐH Y Dược Cần Thơ; văn bằng trường | Có chỉ mục; khi mở gặp 502 | Không kiểm chứng được truy vấn/trường trả về/quyền API; không có adapter |
| Văn bản xác nhận của cơ quan có thẩm quyền | Theo từng văn bản | Luồng thủ công đã lập trình và test bằng dữ liệu giả | HR phải xác định xuất xứ, căn cứ được phép lưu và phạm vi. Nhập người ghi, thời điểm, số văn bản, ảnh bằng chứng |
| `mock-v1` | Dữ liệu hư cấu | Fixture độc lập đã kiểm thử | Không phải cơ quan cấp. Chỉ số MOCK-0042; không bật production; không được chấp nhận hồ sơ/checklist thật |

**Số API có tài liệu và quyền tích hợp đã xác nhận: 0. Số truy vấn giấy phép thật hoàn tất trong nghiên cứu: 0.** Việc trang mở được không chứng minh nguồn đầy đủ. Không tìm thấy là `NOT_FOUND`, không phải “giấy giả”. Nguồn lỗi là `UNAVAILABLE`; không biết hiệu lực là `UNKNOWN`. Không dùng mã hồ sơ dịch vụ công làm số giấy phép.

## 4. Pipeline và ví dụ xuyên suốt

Ví dụ hư cấu: Nguyễn Minh An, số **MOCK-0042**, cơ quan **Cơ quan cấp giả lập**, DOB 21/04/1993. Ảnh có dòng “MÔ PHỎNG”, không có chữ ký/con dấu. Tạo bằng `scripts/credential_fixture.py`.

| Bước | Đầu vào → đầu ra | Xử lý/công nghệ | Lỗi và điều kiện chuyển bước | Người thực hiện |
|---|---|---|---|---|
| Upload | Phiên đăng nhập + ảnh → VERSION và file riêng | FastAPI multipart; SHA-256; bytea PostgreSQL | Sai định dạng/kích thước trả 422; A không truy cập B | Nhân viên, HR được hỗ trợ nộp lại |
| Kiểm tra ảnh | Byte thực → MIME, kích thước, cảnh báo | Pillow verify, EXIF transpose; OpenCV Laplacian | Mờ/thiếu góc/trang cần chụp lại; không khẳng định tự phát hiện đủ góc | Máy cảnh báo, người xác nhận |
| OCR | Ảnh hiện hành → dòng/bbox/điểm đọc | PaddleOCR CPU subprocess, giới hạn 1 tác vụ mỗi process | FAILED với mã cấu hình/bận/timeout/engine; cho phép nhập thủ công có nhãn | Máy |
| Trích trường | Dòng OCR → ứng viên nullable | Nhãn + ngày tháng; chỉ chuẩn hóa nhãn mất dấu | Nhiều số/ứng viên giữ null; không nhận số quyết định làm số phép | Máy đề xuất |
| Xác nhận | Ảnh + ứng viên → EXTRACTION bất biến | Số, cơ quan, họ tên bắt buộc; còn lại có thể null | Phải xác nhận đủ trang/mặt; ghi lý do sửa; không tự đổi 0/O, 1/I | Nhân viên/HR |
| Chọn nguồn | EXTRACTION → LOOKUP mới | Registry cố định; mode/permission/coverage có phiên bản | Cơ quan đổi tên hoặc không rõ: ghi nguyên văn, dùng xác nhận phù hợp; không tự chọn website | HR |
| Tra cứu | Số + cơ quan → FOUND/NOT_FOUND/… | Manual adapter hoặc MOCK; không HTTP tới website | Chờ nhập thủ công chưa được so sánh; mất mạng không đổi thành không tìm thấy | HR hoặc fixture |
| Lưu bằng chứng | Ảnh xác nhận + dữ liệu nhập → LOOKUP mới | Actor lấy từ phiên; SHA, observed_at, source_updated_at nullable, reference/note | Bằng chứng phải thuộc hồ sơ, còn hạn, được phép lưu; trạng thái khác UNKNOWN cần trích nội dung | HR |
| So sánh | EXTRACTION + LOOKUP + snapshot nhân viên → COMPARISON | So từng cặp từng trường; lưu hash hồ sơ và version IDs | Thiếu dữ liệu giữ MISSING; tên gần giống chỉ gợi ý; không có điểm “giấy thật” | Máy |
| Review | COMPARISON hiện hành → DECISION | ACCEPT / REQUEST_MORE_INFO / ESCALATE / REJECT | Chấp nhận cần căn cứ danh tính, phạm vi, hiệu lực; chặn MOCK, mâu thuẫn, không tìm thấy, trạng thái bất lợi, ngày hết hạn đã qua, bằng chứng hết hạn | HR |
| Checklist | Quyết định → status/evidence của plan_item | Cùng transaction; trigger chặn đường cập nhật khác bỏ qua review | Sửa ảnh, xác nhận, nguồn, tên/DOB/vị trí/phòng ban làm đối chiếu cũ hết áp dụng; mở lại nhiệm vụ | Máy sau quyết định HR |

OCR CPU thực tế trên fixture: **6,29 giây** cho một trang trong lần đo, gồm khởi động process/model. Đọc đúng số MOCK-0042 và hai ngày; họ tên thành “Nguyén Minh An”, cơ quan bị lỗi dấu, chức danh chưa trích được. Đây là smoke test một ảnh, **không phải tỷ lệ chính xác hay SLA**. Tất cả trường phải được kiểm tra bằng mắt. Ảnh thiếu ngày hết hạn giữ null.

Ảnh trùng với key khác vẫn tạo phiên bản mới có chủ ý; retry cùng Idempotency-Key và nội dung trả lại kết quả cũ. Key trùng nhưng payload khác hoặc revision cũ trả 409. Mỗi thao tác dùng khóa transaction và revision; không ghi đè lịch sử.

## 5. Stack, cài đặt và chạy

| Thành phần | Đã chọn cho MVP | Lý do/giới hạn |
|---|---|---|
| UI/API/DB | Next.js + FastAPI + PostgreSQL hiện có | Không thêm service mới |
| OCR | PaddleOCR **3.3.2**, PaddlePaddle **3.2.2**, PP-OCRv3 mobile detector + Latin recognizer hỗ trợ vi | Đã chạy CPU; cần Python 3.11 riêng vì backend hiện dùng Python 3.14 |
| Ảnh | Pillow + OpenCV headless | Kiểm tra nội dung, EXIF, cảnh báo chất lượng; chưa tự sửa phối cảnh/deskew |
| Trích/so sánh | Python, Pydantic, rule nhãn và chuẩn hóa Unicode | Không LLM, agent hay pgvector trong luồng giấy tờ |
| Lưu trữ | bytea private trong PostgreSQL | Đơn giản, transactional; tăng DB/backup, chỉ hợp MVP ít hồ sơ |
| Xử lý | `asyncio.to_thread` + subprocess CPU, semaphore mỗi process | Không Redis/Celery; mỗi trang nạp model lại; timeout mặc định 60s/trang; khóa hồ sơ giữ trong OCR |
| Nguồn | Protocol adapter; manual + mock | Chưa cần HTTP client. Khi có quyền OFFICIAL_API mới thêm httpx timeout/retry theo hợp đồng nguồn |
| Phân quyền/audit | JWT HttpOnly hiện có + kiểm tra users active; audit DB | Module không dùng DEV_BYPASS_AUTH. Deployment một tổ chức; chưa có tenant membership cho nhiều bệnh viện |

Tài liệu kỹ thuật chính thức: [PaddleOCR](https://www.paddleocr.ai/), [mã nguồn PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR). Cài đặt model là bước có mạng riêng; inference dùng thư mục model local và tắt kiểm tra host. Không truyền ảnh cá nhân ra nhà cung cấp model. Chi phí cài đặt gồm một Python environment, thư viện Paddle và model; không coi đây là package nhẹ.

Chạy từ root repository trên Windows/PowerShell:

```powershell
$env:PYTHONUTF8='1'
.venv/Scripts/python.exe -m pip install -r requirements.txt
py -3.11 -m venv .venv/credential-ocr
.venv/credential-ocr/Scripts/python.exe -m pip install -r requirements-ocr.txt
.venv/credential-ocr/Scripts/python.exe scripts/setup_credential_models.py
.venv/Scripts/python.exe -m alembic upgrade head
.venv/Scripts/python.exe scripts/credential_fixture.py
.venv/Scripts/python.exe scripts/serve_credentials.py
```

Terminal khác:

```powershell
cd src/frontend
npm install
npm run dev
```

Mở **http://localhost:3000/credentials-login** bằng tài khoản HR/nhân viên đã được cấp trong DB. Trang `/login` cũ có link vào đăng nhập này. Trang mới dùng cookie thật; lựa chọn tài khoản demo trong giao diện cũ không phải xác thực. Không tạo tài khoản/mật khẩu mẫu vào DB vận hành trong đợt triển khai này.

- Nhân viên: `/me/credentials`; HR: `/hr/credentials`.
- Launcher riêng dùng Selector event loop trên Windows để tương thích psycopg; khóa bypass auth; tự chọn Python OCR local. Nếu chạy bằng launcher khác, cấu hình `CREDENTIAL_OCR_PYTHON` bằng đường dẫn tuyệt đối và `DEV_BYPASS_AUTH=0`.
- `CREDENTIAL_OCR_MODELS` có thể chỉ thư mục chứa hai model; mặc định `.venv/credential-ocr/models/official_models`.
- Nên chạy một process cho demo. Nếu nhiều worker, semaphore chỉ giới hạn mỗi worker. Chưa có queue bền vững, rate limit, benchmark tải hay OCR đa mẫu.
- Reverse proxy triển khai cần giới hạn request body khoảng 24 MiB và timeout phù hợp; API kiểm tra số file, từng file và pixel sau khi nhận multipart.

## 6. Schema, API, adapter và rule

DDL đầy đủ: [`db/credentials.sql`](../db/credentials.sql). Request models: [`models/credentials.py`](../src/backend/models/credentials.py). Router/OpenAPI: `/docs`, prefix `/api/v1/credentials`. Ví dụ payload máy đọc được: [`credential-contract-examples.json`](credential-contract-examples.json), toàn bộ hư cấu.

| Bảng | Nội dung/chủ sở hữu |
|---|---|
| credential_documents | Loại giấy, employee_id, organization, simulation, revision, các pointer hiện hành, checklist_item_id |
| credential_files | IMAGE/EVIDENCE, bytea, MIME thực, SHA-256, quality flags, actor, retention_until |
| credential_records | VERSION/OCR/EXTRACTION/LOOKUP/COMPARISON/DECISION; JSONB riêng theo loại; không UPDATE, chỉ thêm bản mới |
| credential_profiles | DOB bổ sung, phiên bản, SELF_DECLARED/HR_CHECKED, actor; tên/vị trí lấy từ staff/employees |
| credential_requests | Khóa idempotency theo actor, request hash, response để replay |
| audit_log có sẵn | Upload/xem file/trích/sửa/tra cứu/so sánh/quyết định/purge; actor và ID, không log toàn ảnh |

Mỗi COMPARISON giữ version_id, extraction_id, lookup_id, employee_snapshot, profile_hash và ruleset_version. Sửa hồ sơ không sửa snapshot cũ. `is_current` phân biệt hiện hành/lịch sử. Bản OCR và dữ liệu nguồn không ghi vào hồ sơ nhân viên. Không tự suy DOB khi hồ sơ thiếu.

| API | Vai trò | Payload chính |
|---|---|---|
| GET session; POST logout | Phiên đăng nhập / xóa cookie | Quyền từ server; không lấy role từ form |
| GET sources, documents, documents/{id} | Employee chỉ của mình; HR cùng deployment | Sources, state, records, files, profile |
| POST documents | Employee | document_type, is_simulation; không nhận employee_id từ client |
| POST documents/{id}/versions | Employee chủ hồ sơ / HR | Multipart files + expected_revision |
| POST …/ocr | Chủ hồ sơ / HR | expected_revision |
| POST …/extractions | Chủ hồ sơ / HR | fields, pages_complete=true, reason |
| POST …/lookups | HR | source_id |
| POST …/evidence | HR | Multipart ảnh bằng chứng |
| POST …/manual-result | HR | lookup_id, outcome, fields, license_status, reference, observed_at, evidence_ids, note, permitted_use_confirmed=true |
| POST …/comparisons | HR | expected_revision |
| POST …/decisions | HR | comparison_id, decision, reason; ba căn cứ review nếu chấp nhận |
| GET …/files/{file_id} | Chủ hồ sơ / HR | Kiểm tra quyền từng lần, no-store, không URL public |
| GET/PUT profile/{employee_id} | GET chủ hồ sơ/HR; PUT HR | expected_version, DOB, provenance, reason |

Tất cả POST/PUT nghiệp vụ có `Idempotency-Key: <UUID>`; cập nhật hồ sơ giấy tờ có `expected_revision`; logout là ngoại lệ không tạo bản ghi nghiệp vụ. 401 thiếu/hết phiên, 403 sai quyền/nguồn bị khóa, 404 không có quyền thấy hồ sơ/file, 409 stale/vi phạm điều kiện luồng, 422 payload/ảnh không hợp lệ. Response mutation trả `{id, revision}`; đọc lại detail để lấy pointer mới. Lỗi OCR là bản ghi `technical_status=FAILED`, HTTP 200 nghĩa **đã lưu kết quả xử lý**, không có nghĩa đọc thành công.

```python
class LookupAdapter(Protocol):
    mode: Literal['OFFICIAL_API', 'MANUAL_LOOKUP', 'MOCK']
    def lookup(self, fields: dict) -> dict: ...
```

`OFFICIAL_API` chỉ là khả năng của contract, chưa có implementation. Manual ban đầu trả `PENDING_MANUAL`; sau nhập lưu `capture_method=HR_TRANSCRIPTION`, recorded_by, evidence và source. MOCK trả fixture cố định, không echo họ tên vừa nhập như thể cơ quan cấp xác nhận.

Rule: số giấy phép **cùng cơ quan cấp**; tên chuẩn Unicode NFC/whitespace/casefold; bỏ dấu và gần giống chỉ POSSIBLE_MATCH; ngày ISO so chính xác; missing khác mismatch; không gộp cơ quan đổi tên theo suy đoán. Các trường trả EXACT_MATCH/NORMALIZED_MATCH/POSSIBLE_MATCH/CONFLICT/MISSING theo ba cặp. Không suy phạm vi từ chức danh/vị trí; HR ghi căn cứ chuyên môn. Không thu số định danh ở MVP.

Ba trục riêng biệt: `technical_status` của OCR/lookup, `outcome`/kết quả so sánh, `decision` của HR. Chỉ bản ghi FOUND và không có sai lệch trong trường có dữ liệu mới có thể xét chấp nhận; UNKNOWN hiệu lực vẫn cần HR ghi căn cứ, không tự chuyển thành ACTIVE.

Bảo vệ dữ liệu: session được xác minh lại với users active; SQL lọc chủ hồ sơ; ảnh và bằng chứng không vào RAG chung; không xuất dữ liệu qua LLM; URL nguồn chỉ lưu allowlist HTTPS, không fetch, không đọc QR. DB/backup phải được hạn chế quyền và mã hóa theo môi trường triển khai. Chưa có đánh giá triển khai đa tenant hoặc xác minh chữ ký số.

Retention: mặc định 30 ngày là **chính sách demo**, không phải thời hạn pháp luật. API chặn tải/chấp nhận bằng chứng hết hạn. `scripts/purge_credentials.py` mặc định dry-run; `--apply` xóa file hết hạn và toàn bộ snapshot dẫn xuất của hồ sơ bị ảnh hưởng, bỏ kết quả hiện hành và mở lại checklist. File chưa hết hạn vẫn giữ đến hạn riêng. Cần lập lịch theo chính sách đã duyệt; chưa cài scheduler. DOB trong credential_profiles và audit theo chính sách hồ sơ HR riêng; việc purge module không tự xóa hồ sơ nhân viên, nhật ký hay backup.

Nếu chưa có active onboarding plan lúc tạo hồ sơ thì chưa gắn checklist; MVP chưa có chức năng gắn lại khi plan được tạo sau. Khi có plan và hồ sơ không simulation, tạo một mục HR review **optional**, không biến thành yêu cầu pháp luật áp dụng cho mọi nhân viên. Tiêu chí bắt buộc theo vị trí do Duy/HR quyết định trong phase tiếp theo.

## 7. Checklist bàn giao bốn người

| Task | Mục tiêu | Đầu vào | Đầu ra | Phụ thuộc | Người nhận | Hoàn thành khi |
|---|---|---|---|---|---|---|
| 1. Chốt nguồn/phạm vi | Một cơ quan, một loại giấy, quyền dùng dữ liệu | Nhật ký nguồn mục 3, vị trí tuyển dụng | Source registry được duyệt; rule chuyển tiếp/retention | HR/cơ quan xác nhận | Duy | Không tuyên bố có API khi chưa có tài liệu/quyền |
| 2. Ảnh → JSON | OCR CPU có bằng chứng thực tế | Fixture/ảnh được phép, setup model | OCR lines/bbox + candidates + báo cáo lỗi | Contract v1 | Data–RAG/AI | Chạy script và test CPU; báo lỗi dấu, không đưa tỷ lệ thiếu tập test |
| 3. So sánh fixture | Chứng minh ba nguồn độc lập | Fixture MOCK-0042, hồ sơ test | Test mismatch/missing/NOT_FOUND | Task 2, rule v1 | Data–RAG/AI + QA | Đổi tên đầu vào tạo sai lệch, không echo; MOCK không đóng checklist |
| 4. Manual evidence | Hoạt động khi không có API | Xác nhận có xuất xứ và quyền lưu | Actor/time/hash/reference/fields | Task 1 | Full-stack + Data–RAG/AI | Không ghi thủ công dưới nhãn OFFICIAL_API; nguồn chưa được phép vẫn tắt |
| 5. UI/review/checklist | Dùng được bằng tài khoản thật | API/schema đã có | Login, upload, 3 cột, quyết định, lịch sử | Task 2–4 | Full-stack | Không truy cập chéo A/B; thay đổi ảnh/hồ sơ mở lại review |
| 6. Nghiệm thu | Demo được và không kết luận quá mức | Script test, role accounts, test DB | Test report + lỗi/retest | Task 5 | QA; Duy chốt | Test toàn luồng, kiểm tra trực quan desktop/mobile, ghi rõ giới hạn |

Các task kỹ thuật đã có code và test như báo cáo bên dưới; task xác nhận nguồn/chính sách là trách nhiệm nghiệp vụ chưa được thay thế bằng code. Sau mỗi task tạo `docs/reviews/credential-<task>-<version>.md`: đã làm gì; vì sao; cách chạy; kết quả thực tế; giới hạn; API/file và phiên bản bên nhận phải đọc. Người làm trình bày lại cho nhóm; người hoặc agent nhận việc đọc đúng commit/contract trước khi sửa. Không giao sửa tích hợp dựa vào mô tả miệng đã cũ.

## 8. Kiểm thử và tiêu chí nghiệm thu

Đã chạy **54 tests passed** gồm module mới, integration PostgreSQL, API layering và auth/isolation hiện có. Bộ test module gồm kiểm tra ảnh/URL/rule, quyền, idempotency, version, immutable history, ngày hết hạn, nguồn lỗi/thu hồi, MOCK, purge và CPU OCR → manual → HR → checklist. Integration dùng database test riêng và rollback mỗi test. Có 2 cảnh báo deprecation của event loop policy trên Windows, không có lỗi test.

```powershell
$env:PYTHONUTF8='1'
# Dùng DB test đã migrate; không trỏ vào DB vận hành.
$env:CREDENTIAL_TEST_DATABASE_URL='postgresql://p145:p145@localhost:5433/p145_credentials_test_20261002'
$env:CREDENTIAL_TEST_OCR_PYTHON='D:/VinAI/git/P-145/.venv/credential-ocr/Scripts/python.exe'
.venv/Scripts/python.exe -m pytest tests/test_credentials.py tests/test_credentials_postgres.py tests/test_api/test_layering.py tests/test_api/test_auth_and_isolation.py -q -p no:cacheprovider
```

Không đặt TEST_DATABASE_URL thì integration skip; không đặt TEST_OCR_PYTHON thì riêng CPU test skip. Phải báo số skip khi bàn giao. Không dùng các skip để nhận đã chạy OCR/PostgreSQL.

- [x] OCR chạy thật offline với fixture hư cấu; extraction đòi xác nhận.
- [x] Manual có người ghi và bằng chứng, không phải API cơ quan cấp.
- [x] Ba nguồn riêng biệt; version/hash và lý do sửa được lưu.
- [x] Phân quyền/401/403/404; file private/no-store; user đã khóa không còn truy cập.
- [x] Stale/retry không ghi đè; generic checklist update không bỏ qua HR review.
- [x] MOCK/mâu thuẫn/NOT_FOUND/UNAVAILABLE/REVOKED/expired không được ACCEPT_DOCUMENT.
- [x] PostgreSQL migration chạy trên DB test mới và DB phát triển hiện có.
- [x] Ruff, ESLint phần module, TypeScript và production build cuối cùng (24 trang) đã qua, gồm `/credentials-login`.
- [ ] QA kiểm tra trực quan bằng trình duyệt, mobile và thao tác bàn phím: chưa có kết quả kiểm tra UI trực quan trong môi trường agent.
- [ ] Kiểm thử ảnh thực nhiều thời kỳ, mờ/nghiêng/thiếu trang; chưa có bộ dữ liệu hợp pháp để đánh giá độ chính xác.
- [ ] Tải đồng thời nhiều người, rate limiting/proxy, backup/khôi phục và chính sách retention production.

Ba bộ test frontend hiện có cũng chạy qua khi gọi Node trực tiếp với `--experimental-strip-types`. Lệnh `npm test` hiện có dùng thêm `--experimental-default-type=module`, bị Node 24.14.0 từ chối; chưa sửa package script ngoài phạm vi module. Những test này không thay thế kiểm tra trực quan các màn hình giấy phép mới.

## 9. Ba việc cần làm ngay

1. **Duy chốt một đơn vị cấp/mẫu giấy, đầu mối chuyên môn và chính sách dùng/lưu bằng chứng.** Không chờ API chưa có; demo bằng MOCK rõ nhãn, vận hành bằng xác nhận thủ công có căn cứ.
2. **Full-stack + Data chạy `/credentials-login` và fixture trên máy nhóm.** Nhân viên nộp ảnh; HR chọn MOCK chỉ cho hồ sơ simulation hoặc nhập xác nhận; trình bày sai dấu OCR thực tế và cách sửa. Kiểm tra môi trường Python OCR riêng trước demo.
3. **QA kiểm thử bằng hai tài khoản nhân viên và một HR**, đặc biệt đổi ảnh sau đối chiếu, đổi DOB sau duyệt, số đúng/tên sai, nguồn không tìm thấy, bằng chứng hết hạn, và kiểm tra UI trực quan. Duy chỉ nhận MVP khi không có đường đánh dấu giấy thật/cho phép hành nghề tự động.
