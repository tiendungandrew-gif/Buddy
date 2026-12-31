# Test nhanh luồng đối chiếu CCHN

## Chuẩn bị và chạy

```powershell
docker compose up -d db
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe scripts\seed_credential_demo.py
.venv\Scripts\python.exe scripts\serve_credentials.py
# Terminal khác
cd src\frontend
npm run dev
```

Mở <http://localhost:3001/credentials-login>. Mật khẩu chung: `Test1234!`.

## Luồng kiểm thử

1. Đăng nhập nhân viên `credential-ncv@bx.example`.
2. Tạo **Chứng chỉ hành nghề KCB cũ**, không chọn mô phỏng.
3. Upload `data/certificate_for_test/NCV-CCHN_page-0001-728x1024.jpg`.
4. Chạy OCR, kiểm tra số `008380/HCM-CCHN`, họ tên Nguyễn Công Viên và xác nhận kết quả. `09/11/2006` là ngày cấp CMND, không phải ngày cấp CCHN.
5. Đăng nhập HR `credential-hr@bx.example`, mở hồ sơ, chọn **Thử nghiệm — Medinet TP.HCM + cổng YDCT Bộ Y tế**, bấm **Tra cứu hai cổng**.
6. Mong đợi: Medinet `FOUND`, YDCT `NOT_FOUND`, kết quả tổng `FOUND`, ngày cấp nguồn `13/05/2013`, trạng thái `ACTIVE`.
7. Kiểm tra bảng đối chiếu ảnh ↔ nguồn ↔ hồ sơ nhân viên.
8. Đăng nhập `credential-approver@bx.example` để xem xét chuyên môn. HR không có quyền quyết định cuối.

## Kiểm tra tự động

```powershell
.venv\Scripts\python.exe -m pytest tests\test_credentials.py tests\test_credential_llm.py tests\test_domain_vocabulary.py tests\test_api\test_auth_and_isolation.py -q -p no:cacheprovider
cd src\frontend
npm run lint
npm run build
```

Kết quả gần nhất: backend `82 passed`; lint và build frontend đạt.
