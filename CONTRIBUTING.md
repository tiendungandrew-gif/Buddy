# Đóng góp cho Buddy

Cảm ơn bạn đã quan tâm và đóng góp cho dự án.

## Quy trình

1. Fork repo hoặc tạo nhánh mới từ `main`: `git checkout -b feat/ten-tinh-nang`
2. Đặt commit theo quy ước [Conventional Commits](https://www.conventionalcommits.org/):
   `feat:`, `fix:`, `docs:`, `chore:`, `test:`, `refactor:`
3. Chạy kiểm tra trước khi push:
   ```bash
   ruff check src/backend tests db
   pytest -v
   ```
   Nếu thay đổi frontend trong `src/frontend/`, chạy thêm:
   ```bash
   npm run lint
   npm test
   npx tsc --noEmit
   ```
4. Mở Pull Request vào `main` và đảm bảo CI (`.github/workflows/ci.yml`) đạt.

## Không commit thông tin bí mật hoặc PII

- Tuyệt đối không commit API key, token, mật khẩu hay file `.env` / `.env.local` / `.env.production`.
- `.env.example` và `src/frontend/.env.local.example` chỉ chứa giá trị mẫu/placeholder.
- Không commit dữ liệu cá nhân thật (CV thật, ảnh giấy tờ tùy thân/chứng chỉ thật, số định danh cá nhân) vào thư mục được Git theo dõi. Các dữ liệu kiểm thử cục bộ chứa PII phải đặt trong `data/` (đã nằm trong `.gitignore`).
- Nếu lỡ commit thông tin bí mật, xem [SECURITY.md](SECURITY.md) để xoay (rotate) key ngay lập tức.

## Quy tắc ứng xử

Tham gia đóng góp đồng nghĩa với việc bạn đồng ý tuân thủ [Quy tắc ứng xử](CODE_OF_CONDUCT.md).
