# Email chào mừng nhân viên mới

Khi HR duyệt lô Excel và CV rồi bấm **Tạo người đã đủ**, hệ thống tạo hồ sơ và tài khoản trước, sau đó gửi riêng một email cho từng nhân viên mới. Email đến địa chỉ `email_ca_nhan` đã được HR kiểm tra trong danh sách; nội dung gồm vị trí trúng tuyển, tài khoản đăng nhập, mật khẩu ban đầu và URL Buddy. CV không được đính kèm vào thư.

Điền các biến `BUDDY_WEB_URL`, `WELCOME_SMTP_HOST`, `WELCOME_SMTP_PORT`, `WELCOME_SMTP_USERNAME`, `WELCOME_SMTP_PASSWORD`, `WELCOME_SMTP_FROM` và `WELCOME_SMTP_SECURITY` trong `.env`. URL triển khai phải dùng HTTPS; `http://localhost` chỉ dùng được ở môi trường development. SMTP hỗ trợ `starttls` (thường cổng 587) hoặc `ssl` (thường cổng 465). Khi thiếu cấu hình, tài khoản vẫn được tạo và màn HR báo chưa gửi thư.

Màn kết quả cho biết trạng thái từng email. HR có thể bấm **Gửi lại email** khi cấu hình hoặc SMTP gặp lỗi; dòng đã ghi nhận gửi sẽ không gửi lần hai (trả `already_sent`). Gửi lại khi chưa từng gửi thành công sẽ sinh mật khẩu mới, cập nhật hash + bắt đổi mật khẩu rồi gửi — nên màn HR nhận thêm `initial_password` mới để khớp với DB. Sau khi đóng màn kết quả, nút **Gửi email chào mừng** trên dòng nhân viên đã tạo vẫn cho phép kiểm tra/gửi. Không có thư nào được gửi khi chỉ tải Excel và CV lên để xem trước.

Mỗi tài khoản có một mật khẩu ngẫu nhiên riêng (`generate_initial_password`, 16 ký tự) sinh lúc commit; server chỉ lưu bcrypt hash và bắt đổi ngay (`must_change_password=true`). Gửi lỗi thì transaction rollback nên mật khẩu cũ trong DB vẫn còn hiệu lực.
