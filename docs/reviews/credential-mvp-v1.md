# Review triển khai module giấy phép — v1, 02/10/2026

Phiên bản bàn giao: working tree, contract `credential-rules-1`, migration `91c2f083ab14`. Chưa tạo commit. Người nhận đọc tài liệu này cùng [thiết kế và hướng dẫn chạy](../credential-verification-mvp.md) trước khi sửa tích hợp.

## Đã làm và lý do

1. **Nguồn:** registry phân biệt MANUAL_LOOKUP/MOCK/OFFICIAL_API; Medinet bị tắt vì chưa xác nhận quyền tích hợp. Không giả định request website là API được phép.
2. **OCR:** môi trường Python 3.11 riêng, PaddleOCR 3.3.2/PaddlePaddle 3.2.2 CPU; download model riêng, inference local. Backend Python 3.14 không phải môi trường cài Paddle. Có kiểm tra ảnh và fallback nhập tay ghi rõ provenance.
3. **Contract/rule:** dữ liệu ảnh, OCR, nguồn và nhân viên riêng; ba cặp so sánh từng trường; mẫu hư cấu độc lập. OCR nhầm dấu vẫn được hiển thị để người xác nhận, không sửa thầm tên/số.
4. **Full-stack:** cookie login thật, private upload/download, revision + idempotency + bất biến lịch sử, HR review, checklist transaction/trigger, profile invalidation và purge. Tận dụng PostgreSQL bytea cho MVP, không thêm queue/object storage/agent.
5. **QA tự động:** unit, PostgreSQL, CPU OCR trọn luồng, test quyền và đường cập nhật checklist khác. Không sửa file hiện có ngoài các điểm tích hợp cần thiết; các file người dùng đang làm không thuộc module được giữ nguyên.

## Cách chạy và tích hợp

- Backend: `.venv/Scripts/python.exe scripts/serve_credentials.py`; cần DB migrate và OCR model theo hướng dẫn.
- Frontend: `npm run dev` tại `src/frontend`; vào `/credentials-login` bằng tài khoản đã được cấp.
- API `/api/v1/credentials`, OpenAPI `/docs`; mutation có UUID Idempotency-Key, expected_revision. Detail trả pointer hiện hành và lịch sử; không lưu lại fields vào employee tự động.
- Adapter nằm ở `services/credential_sources.py`; cần hồ sơ quyền sử dụng và test hợp đồng trước khi triển khai OFFICIAL_API. Manual phải ghi actor/evidence; không đổi nhãn thành API.
- Mỗi thay đổi API, rule hoặc nguồn phải tăng phiên bản tương ứng và cập nhật fixtures/tests/docs. Người thực hiện trình bày lại luồng và giới hạn cho Duy, Full-stack, Data và QA.

## Kết quả thực tế

| Kiểm tra | Kết quả |
|---|---|
| Backend module + PostgreSQL + layering + auth/isolation | **54 passed**, không skip ở lần chạy có cấu hình DB và OCR; 2 cảnh báo event loop deprecated |
| OCR CPU một ảnh hư cấu | **SUCCEEDED**, một lần đo **6,29 giây**; tên và cơ quan sai dấu, chức danh chưa trích được; không suy tỷ lệ chính xác |
| OCR → xác nhận → manual evidence → compare → HR → checklist | Test tích hợp thật qua PostgreSQL, pass; nguồn và nhân vật đều là dữ liệu kiểm thử |
| Ruff; ESLint module; TypeScript | Pass |
| Production build Next | Pass, 24 trang; build cần quyền tải phông Google và tạo process trong môi trường này |
| 3 bộ test frontend có sẵn | Pass khi gọi Node trực tiếp; `npm test` script cũ không tương thích cờ Node 24 |
| Migration | Pass trên DB test mới và DB phát triển, head `91c2f083ab14` |
| Retention | Test xóa snapshot/file hết hạn và mở checklist pass; DB phát triển chỉ dry-run, 0 hồ sơ cần purge |
| Query/API cơ quan cấp | Chưa có truy vấn thật thành công hoặc API được phép; không nhận đã xác minh giấy thật |
| Kiểm tra trình duyệt trực quan | Chưa thực hiện; QA tiếp nhận |

## Giới hạn cần nhóm hiểu

MVP một deployment/một tổ chức, chưa phân quyền đa bệnh viện. Chưa tích hợp mọi mẫu ảnh, PDF/chữ ký số, dược hoặc văn bằng. Không tự đánh giá đủ điều kiện hành nghề, danh tính hay phạm vi. Checklist mới chỉ tự gắn nếu đã có active plan lúc tạo tài liệu. OCR giữ transaction và nạp model theo trang, chưa phù hợp tải lớn. Thời hạn 30 ngày chỉ là cấu hình demo; lịch purge, backup, audit/DOB retention và chính sách triển khai do chủ dữ liệu duyệt. UI còn nằm trong app shell demo; phiên tài khoản máy chủ được hiển thị riêng trên trang module.

## Tiếp nhận công việc

- **Duy:** chốt nguồn/loại giấy/quy tắc áp dụng, người duyệt chuyên môn và chính sách lưu; giữ khác biệt “nhận hồ sơ” với “đủ điều kiện hành nghề”.
- **Full-stack:** chạy bằng phiên đăng nhập thật, kiểm tra trực quan desktop/mobile và trạng thái hết phiên; không dùng tài khoản demo localStorage làm quyền API.
- **Data–RAG/AI:** thêm corpus ảnh được phép và template extraction; báo lỗi theo trường/mẫu, không chỉ điểm OCR; dữ liệu giấy tờ không vào RAG chung.
- **QA:** dùng 2 nhân viên + 1 HR, ảnh mờ/thiếu mặt, số đúng/tên sai, nguồn lỗi, thay ảnh/sửa DOB sau duyệt, retry và nguồn MOCK. Bổ sung review Markdown theo task/version sau khi retest.
