## Thay đổi gì

<!-- Mô tả ngắn gọn thay đổi và bối cảnh -->

## Loại thay đổi

- [ ] `fix` — sửa lỗi
- [ ] `feat` — tính năng mới
- [ ] `docs` — cập nhật tài liệu
- [ ] `chore` / `refactor` / `test`

## Checklist

- [ ] `ruff check src/backend tests db` sạch
- [ ] `pytest` xanh
- [ ] Nếu sửa frontend: `npm run lint`, `npm test`, `npx tsc --noEmit` đạt
- [ ] **Không có API key / token / credential / PII** trong diff (kể cả `.env.example`)
