# Evaluation evidence — kiểm thử thủ công ngày 04/10/2026

## Phạm vi

- Mã nguồn: `main` tại commit `4d8654e`; chạy khoảng 17:14–17:22 (Asia/Ho_Chi_Minh).
- Kiểm thử thủ công bằng `curl` với FastAPI; đối chiếu mã HTTP và JSON thực nhận. Đây là kiểm thử API, chưa phải kiểm thử giao diện.
- Case 01–09 dùng PostgreSQL riêng `p145_eval_manual_20261004`, đã chạy `alembic upgrade head`, `db/seed.sql` và `python -m scripts.seed_demo_plan`; backend tại `127.0.0.1:8001`. Seed tạo 1 nhân viên, 1 HR và 17 việc trong 6 giai đoạn, không gọi LLM.
- Case 10 chỉ đọc DB phát triển `p145` qua backend `127.0.0.1:8000`. Không thay đổi dữ liệu ở đó.
- Output danh sách được rút gọn theo trường cần kiểm. Cookie phiên không ghi vào báo cáo.
- Sau khi ghi kết quả, đã dừng hai backend tạm, xóa DB eval và cookie thử nghiệm.

## Kết quả: 10/10 case đạt kỳ vọng

| Case | Kỳ vọng | Output thực tế | Kết quả |
|---|---|---|---|
| 01 · Chưa đăng nhập: `GET /api/v1/auth/session` | 401 | `401 {"error":{"code":"UNAUTHENTICATED","message":"Phiên đăng nhập không hợp lệ hoặc đã hết hạn"}}` | Đạt |
| 02 · Sai mật khẩu: `POST /api/v1/auth/login` | 401 | `401 {"error":{"code":"UNAUTHENTICATED","message":"Email hoặc mật khẩu không đúng"}}` | Đạt |
| 03 · Đăng nhập nhân viên và xem phiên | Đúng vai trò, đúng nhân viên | Login: `200 {"authenticated":true,"expires_in":604799,"role":"employee","first_login":true}`. Session: `200 {"email":"onboarding.demo@example.com","role":"employee","employee_id":"aaa3536d-20c7-5f91-b1a9-d7a5ed4fa630",…}` | Đạt |
| 04 · `GET /api/v1/me/checklist` | Có 17 việc và hai hồ sơ chuyên môn | `200`; 17 mục, 6 giai đoạn (`preboarding`, `day1`, `week1`, `day30`, `day60`, `day90`); `done=1`, `pending=11`, `waiting_approval=2`, `skipped=1`, `in_progress=1`, `blocked=1`. Có “Nộp bằng tốt nghiệp đại học” (`HMU_UNIVERSITY_DIPLOMA`) và “Nộp chứng chỉ hành nghề” (`LEGACY_KCB_CERTIFICATE`). | Đạt |
| 05 · `GET /api/v1/me/today` | Trả việc đến hạn/chưa xong | `200`; 6 việc, gồm “Nộp bằng tốt nghiệp đại học”, “Nộp chứng chỉ hành nghề”, “Theo dõi phiếu cấp quyền đã gửi” (`waiting_approval`). Mục hạn `2026-10-04T00:00:00+00:00` có `overdue:true`; lúc thử đã sau hạn 07:00 giờ Việt Nam. | Đạt |
| 06 · Nhân viên gọi `GET /api/v1/hr/requirement-sets` | 403 | `403 {"error":{"code":"FORBIDDEN","message":"Bạn không có quyền truy cập"}}` | Đạt |
| 07 · HR gọi `GET /api/v1/hr/approvals?status=pending` | Có yêu cầu chờ | HR login: `200 {"authenticated":true,"role":"hr","first_login":true,…}`. Approvals: `200`, 1 bản ghi `{"kind":"system_access","status":"pending","employee_id":"aaa3536d-20c7-5f91-b1a9-d7a5ed4fa630"}`. | Đạt |
| 08 · `GET /api/v1/hr/employees` | Có nhân viên demo | `200`; 1 bản ghi `{"full_name":"Nhân viên Demo","status":"preboarding","department":"Phòng Demo"}`. | Đạt |
| 09 · HR gọi `GET /api/v1/me/today` | 403 | `403 {"error":{"code":"FORBIDDEN","message":"Bạn không có quyền truy cập"}}` | Đạt |
| 10 · HR gọi `GET /api/v1/hr/requirement-sets` trên DB phát triển | Bộ hiện hành có bằng và giấy phép | `200`; tổng 6 phiên bản, phiên bản `6` có `is_active:true`, 7 mục; gồm `nop-minh-chung-bang-tot-nghiep` và `nop-minh-chung-giay-phep-hanh-nghe`, đều có `source_document_status:"active"`. | Đạt |

Ví dụ tái hiện sau khi chuẩn bị DB eval và khởi động backend:

```bash
curl -sS -c /tmp/buddy-eval.cookies -H 'Content-Type: application/json' \
  -d '{"email":"onboarding.demo@example.com","password":"Buddy-Demo-2026!"}' \
  http://127.0.0.1:8001/api/v1/auth/login
curl -sS -b /tmp/buddy-eval.cookies http://127.0.0.1:8001/api/v1/me/checklist
```

Lần seed thực tế in ra `Plan: 17 tasks across 6 phases; no LLM calls`. Để dựng lại môi trường, tạo DB riêng, chạy migration rồi nạp `db/seed.sql` và `scripts.seed_demo_plan`; không chạy các bước này trên DB `p145` đang sử dụng.

Điểm nối mã nguồn: xác thực tại `src/backend/api/routes/auth.py`, checklist và việc hôm nay tại `src/backend/api/routes/employee.py`, danh sách nhân viên/phê duyệt/bộ yêu cầu tại `src/backend/api/routes/hr.py`; kiểm tra vai trò tại `src/backend/api/policies.py`.

## Đối chiếu với đánh giá AI đã có

- [CV intake dùng LLM thật](cv_intake.md): 17 CV tổng hợp, có kết quả riêng cho yêu cầu bắt buộc, chặn chỉ thị và PII.
- [Trích dẫn lộ trình từ tài liệu](plan_evidence.md): chấm tay 10 trích dẫn, 7 đúng, 3 đúng một phần, 0 sai tài liệu; báo cáo gốc ghi rõ dữ liệu mô phỏng và giới hạn mẫu.
- [Truy xuất RAG](research_rag_retrieval.json): output máy đọc được của lần chạy nghiên cứu riêng.

**Giới hạn:** 10/10 là tỷ lệ đạt của các case API thủ công ở trên, không phải độ chính xác AI hay coverage toàn hệ thống. Lần này chưa đo latency, chạy pytest/coverage, kiểm tra OCR, đánh giá câu trả lời LLM hoặc lấy phản hồi người dùng thật. Không suy ra các chỉ số đó từ dữ liệu demo.
