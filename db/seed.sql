-- Dữ liệu tối thiểu để chạy dev: MỘT tài khoản HR và taxonomy chủ đề.
-- KHÔNG có nhân sự, tài liệu hay bộ yêu cầu dựng sẵn — những thứ đó vào hệ thống qua đúng
-- cửa của nó: HR tải tài liệu ở /hr/knowledge, rút trích bộ yêu cầu bằng `make requirements-extract`,
-- nhân viên sinh ra từ một lô nhập ở /hr/intake.
--
-- Chạy lại được (ON CONFLICT DO NOTHING): DB đã có tài khoản hay chủ đề thì seed không ghi đè.
-- KHÔNG chạy trên production — mật khẩu HR là cố định.
--
-- Đăng nhập HR dev: hr.demo@example.com / 12345678aA@
-- Email dùng miền .example (RFC 2606) để không trùng địa chỉ thật.

\set ON_ERROR_STOP on

-- Một người: chủ tài khoản HR, đồng thời là người phụ trách mặc định của mọi chủ đề.
-- Đổi tên và bổ sung người thật qua ứng dụng, không qua file này.
INSERT INTO staff (id, full_name, title, department, email) VALUES
  ('5eed0000-0000-0000-0000-000000000001', 'HR Onboarding', 'Chuyên viên nhân sự', 'Nhân sự', 'hr.demo@example.com')
ON CONFLICT DO NOTHING;

-- id cố định vì chế độ DEV_BYPASS_AUTH dùng đúng user_id này khi tắt đăng nhập.
INSERT INTO users (id, staff_id, email, password_hash, role) VALUES
  ('5eed0000-0000-0000-0000-0000000000a1', '5eed0000-0000-0000-0000-000000000001', 'hr.demo@example.com',
   '$2b$12$ceujMSAzHkxiDDwhLCaPx.FZRlkh1yjOc9w1oslm3MUkg50XRXwyW', 'hr')
ON CONFLICT DO NOTHING;

-- Taxonomy chủ đề: CẤU TRÚC của miền onboarding, không phải nội dung.
-- Tài liệu thuộc chủ đề nào do HR chọn lúc tải lên; tài liệu demo thì tick ô "giả lập"
-- (documents.synthetic) — nhãn nằm ở tài liệu, không nằm ở chủ đề.
--
-- volatility chỉ nhận 'low' | 'high'. 'high' = Buddy trả lời kèm người phụ trách để nhân viên
-- xác nhận lại; dùng cho thứ hay đổi (lịch, phòng, quyền truy cập).
INSERT INTO topics (key, name, volatility, owner_staff_id) VALUES
  ('tiep-nhan-ngay-dau',  'Tiếp nhận ngày đầu',               'high', '5eed0000-0000-0000-0000-000000000001'),
  ('lo-trinh-onboarding', 'Lộ trình onboarding theo vai trò', 'low',  '5eed0000-0000-0000-0000-000000000001'),
  ('dao-tao',             'Đào tạo bắt buộc',                 'high', '5eed0000-0000-0000-0000-000000000001'),
  ('xac-nhan-dao-tao',    'Xác nhận hoàn thành đào tạo',      'low',  '5eed0000-0000-0000-0000-000000000001'),
  ('tai-khoan-quyen',     'Tài khoản và quyền truy cập',      'high', '5eed0000-0000-0000-0000-000000000001'),
  ('danh-gia-thu-viec',   'Đánh giá cuối thử việc',           'low',  '5eed0000-0000-0000-0000-000000000001')
ON CONFLICT DO NOTHING;

-- Bộ yêu cầu bắt buộc KHÔNG nằm ở đây. Chúng được rút trích từ KHO TRI THỨC VẬN HÀNH
-- (documents/doc_chunks — tài liệu HR tải lên và đã phát hành), mỗi yêu cầu kèm câu trích
-- nguyên văn, rồi nạp bằng:
--     make requirements-extract  (rút trích từ kho tri thức, cần LLM, ghi db/requirements/*.json)
--     make requirements          (người duyệt xong thì nạp các file đó vào DB)
-- Xem docs/requirement-sets.md.
