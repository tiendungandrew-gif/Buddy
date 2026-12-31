# Giao diện Buddy

Giao diện Next.js 16 cho backend FastAPI. Cần Node.js 20.9 trở lên. Làm theo
[hướng dẫn setup ở README gốc](../../README.md) để dựng PostgreSQL, migrate,
seed và chạy backend. Sau đó, từ `src/frontend/`:

```bash
test -f .env.local || cp .env.local.example .env.local
npm ci
npm run dev
```

Mở <http://localhost:3000/login> và đăng nhập bằng tài khoản do HR tạo khi nhập
đợt tuyển hoặc tài khoản dev đã seed. `BACKEND_URL` trong `.env.local` mặc định là
`http://localhost:8000`; frontend proxy `/api/v1/*` cùng origin để dùng cookie
HTTP-only. Đặt `BACKEND_URL` trước `npm run build` vì Next.js chốt rewrite lúc build.

## Luồng đã kết nối

1. HR phát hành tài liệu nguồn và duyệt bộ yêu cầu phù hợp với vị trí, khoa của người mới.
2. HR nhập Excel ở `/hr/intake`, rà từng bản nháp rồi tạo hồ sơ. Nhân viên nhận tài khoản và lộ trình được lưu trong DB.
3. Nhân viên đăng nhập, xác nhận bắt đầu, xem `/me`, `/me/checklist` và thực hiện công việc theo loại xác nhận.
4. Việc tự xác nhận được đóng ngay. Phiếu cấp quyền vào `/hr/approvals`; minh chứng chờ HR duyệt. HR có thể yêu cầu bổ sung. Nhân viên nộp giấy tờ và xem OCR ngay trong công việc checklist; HR và người duyệt đối chiếu tại `/hr/credentials`, `/approver/credentials`.
5. Nhân viên chuyển câu hỏi cho HR từ chat Buddy; HR phản hồi trong hộp thư. HR chỉ chốt onboarding ở `/hr/employees/[id]` khi mọi việc bắt buộc và phiếu chờ duyệt đã đóng.

Tour và hoạt ảnh chào mừng chỉ là phần giao diện. Hồ sơ, checklist, minh chứng, phê duyệt, chat, thông báo, câu hỏi chuyển HR và giấy phép đều lấy từ backend. Hệ thống chưa nối cấp tài khoản HIS/EMR, kết quả LMS hay API xác thực giấy phép chính thức; người có thẩm quyền ghi nhận kết quả kiểm tra thủ công trong ứng dụng.

Kiểm tra frontend bằng `npm run lint && npm test && npx tsc --noEmit`. Bài test luồng DB ở `tests/test_onboarding_journey_postgres.py`; đặt `CREDENTIAL_TEST_DATABASE_URL` trỏ tới PostgreSQL thử nghiệm đã migrate và có thể xóa.
