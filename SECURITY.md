# Chính sách bảo mật

## Báo cáo lỗ hổng

**Không** mở public issue cho lỗ hổng bảo mật. Hãy sử dụng tính năng **Private vulnerability reporting / GitHub Security Advisories** trên repository hoặc liên hệ trực tiếp với maintainer của repo để báo cáo riêng tư kèm mô tả file/dòng liên quan, các bước tái hiện và tác động đánh giá.

## Nếu lỡ commit API key hoặc thông tin nhạy cảm

Xóa key khỏi file rồi commit tiếp là **chưa đủ** — giá trị cũ vẫn tồn tại trong lịch sử Git. Cần xử lý theo thứ tự:

1. **Xoay key ngay (rotate).** Đây là bước duy nhất vô hiệu hóa hoàn toàn key đã lộ.
2. Thay giá trị thật bằng placeholder và commit lại.
3. Nếu cần xóa khỏi lịch sử Git, dùng [git-filter-repo](https://github.com/newren/git-filter-repo) rồi force-push trước khi chia sẻ repo.

## Nguyên tắc bảo mật khi phát triển

- **Không bao giờ** đặt key thật vào `.env.example` hoặc `src/frontend/.env.local.example`. Key thật chỉ đặt trong `.env` / `.env.local` (đã nằm trong `.gitignore`).
- **Không commit PII** (ảnh giấy tờ cá nhân, CV thật, dữ liệu nhân sự thật) vào repo.
- Trước khi push, có thể rà nhanh staged diff:
  ```bash
  git diff --cached | grep -iE "api[_-]?key|secret|token|password"
  ```
