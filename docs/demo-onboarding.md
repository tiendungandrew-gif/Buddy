# Lộ trình demo onboarding không cần LLM

Chạy một lần ở môi trường development:

```bash
PYTHONPATH=src .venv/bin/python -m scripts.seed_demo_plan
```

Script tạo một nhân viên giả, một HR giả, 20 công việc trong 6 giai đoạn (gồm 4 việc của luồng đào tạo), người quản lý, mentor, một phiếu chờ duyệt, một câu hỏi chuyển HR, một thông báo và một ghi nhớ. Chạy lại sẽ thêm các mục còn thiếu mà không ghi đè tiến độ đã thao tác. Dữ liệu nằm riêng trong `Phòng Demo`; không dùng thông tin cá nhân thật.

| Vai trò | Email | Mật khẩu ban đầu |
| --- | --- | --- |
| Nhân viên | `onboarding.demo@example.com` | `Buddy-Demo-2026!` |
| HR | `onboarding.hr.demo@example.com` | `Buddy-Demo-2026!` |
| Trưởng khoa (Phòng Demo) | `manager.demo@example.com` | `12345678aA@` |
| Người hướng dẫn (Phòng Demo) | `mentor.demo@example.com` | `12345678aA@` |

Hai tài khoản khoa mang role `approver`. Phạm vi của họ **không** nằm ở cột quyền nào: server đọc
`staff.department` của chính tài khoản đó (`api/policies.scoped_department`) rồi nhét vào `WHERE`
của mọi truy vấn, nên hồ sơ khoa khác trả 404 chứ không phải bị ẩn ở giao diện. Console của họ ở
`/approver`, chỉ gồm những trang `/approver/*` có endpoint — không có nhập đợt tuyển, không có
phát hành tài liệu, không vô hiệu hoá được tài khoản.

Hồ sơ nhân viên: `/hr/employees/aaa3536d-20c7-5f91-b1a9-d7a5ed4fa630`.

## Kịch bản test theo thứ tự

1. **Nhân viên, `/me`:** bấm “Đồng ý và bắt đầu onboarding” ở lần đăng nhập đầu. Sau đó xem thông báo `[DEMO]`, tiến độ, việc hôm nay và đủ 6 chặng từ trước ngày đầu đến ngày 90. Mục giấy tờ trước ngày đầu cố ý quá hạn để thử cảnh báo.
2. **`/me/checklist`:** lọc theo giai đoạn; xem đủ 5 thao tác `check`, `form`, `upload`, `evidence`, `system` và các trạng thái chưa làm, đang làm, chờ duyệt, hoàn thành, bỏ qua, đang vướng.
3. **Tự xác nhận:** mở “Gặp người hướng dẫn và tham quan nơi làm việc”, đi qua các bước rồi bấm xác nhận. Tiến độ ở `/me` tăng.
4. **Nộp bằng tốt nghiệp đại học:** mở mục cùng tên ở giai đoạn trước ngày đầu. Ngay trên màn Thực hiện, chọn ảnh PNG/JPEG bằng mẫu rồi bấm “Nộp ảnh và quét OCR”. Sau khi OCR điền gợi ý, kiểm tra với ảnh và lưu bản xác nhận. HR thấy hồ sơ tại `/hr/credentials` để đối chiếu nguồn cấp.
5. **Nộp chứng chỉ hành nghề:** mở mục cùng tên. Ngay trên màn Thực hiện, chọn ảnh PNG/JPEG chứng chỉ KCB cũ rồi bấm “Nộp ảnh và quét OCR”. Kiểm tra/sửa thông tin OCR và lưu bản xác nhận; HR mở `/hr/credentials` để tra cứu nguồn và chuyển người phụ trách chuyên môn khi cần. Ảnh mô phỏng riêng vẫn có thể nộp qua `/me/credentials` với tùy chọn “Hồ sơ mô phỏng”; hồ sơ đó không hoàn thành checklist thật.
6. **Nộp tệp và minh chứng khác:** mở “Nộp giấy tờ nhân sự mẫu” hoặc “Nộp ghi chú thực hành tuần đầu”; tải ảnh/PDF giả lập hoặc chỉ nhập ghi chú. HR mở hồ sơ nhân viên để kiểm tra và xác nhận.
7. **Phiếu cấp quyền:** ở “Gửi phiếu xin quyền hệ thống DEMO”, điền và gửi. Đăng nhập HR, vào `/hr/approvals` để duyệt hoặc từ chối. Phiếu “Theo dõi phiếu cấp quyền đã gửi” đã chờ sẵn để có thể thử HR ngay.
8. **Việc do hệ thống xác nhận:** xem “Hoàn thành đào tạo an toàn trên hệ thống”; nhân viên không thể tự tích. Trong demo, HR mở hồ sơ nhân viên, ghi căn cứ và xác nhận.
9. **Các trạng thái khác:** xem mục mentor đã chờ xác nhận, mục ngày 30 đang làm, mục ngày 60 đang vướng và mục tự chọn đã bỏ qua. HR có thể yêu cầu bổ sung hoặc bỏ qua mục tự chọn còn mở.
10. **Đào tạo và quy trình:** nhân viên mở `/me/training` — luồng học tách khỏi `/me/procedures`. Đầu trang có hai thước đo riêng: đã học xong bao nhiêu phần và trả lời đúng bao nhiêu câu ôn tập, cùng mức hội nhập. Mục “Tìm hiểu quy trình tiếp nhận người bệnh” đã hết lượt tự ôn nên nằm ở khối “Cần người kèm”. Mục “Hoàn thành tập huấn phòng ngừa nhiễm khuẩn” là việc nộp biên bản nhưng thuộc luồng đào tạo, nên nó không còn hiện ở trang Thủ tục. HR xem cùng các số đó ở khối “Đào tạo và hội nhập” trong hồ sơ nhân viên.
11. **Hỗ trợ:** nhân viên mở `/me/contacts` để xem quản lý, mentor, HR; tạo câu hỏi chuyển HR. HR mở `/hr/inbox` để trả lời câu hỏi mẫu `[DEMO]`.
12. **Chốt hành trình:** sau khi mọi mục được hoàn thành hoặc bỏ qua đúng quyền, HR bấm “Chốt hoàn tất onboarding” trong hồ sơ nhân viên. Hệ thống từ chối nếu còn việc hoặc phiếu chờ duyệt.

Việc tạo lộ trình này không gọi Groq. Chat `/me/chat`, rút trích bộ yêu cầu và nhập lô CV vẫn dùng các dịch vụ AI đã cấu hình. Luồng chứng chỉ cần ảnh mẫu và bước đối chiếu chuyên môn để hoàn thành; hồ sơ mô phỏng trong màn hình giấy phép chỉ dùng để thử giao diện và không được tính hoàn thành checklist thật.

Ảnh chứng chỉ đã nộp nhầm vào mục bằng đại học trong buổi demo được giữ ở hồ sơ mô phỏng `0e430f10-e968-4d56-b5b1-4bb39576ba7b`. Một bản của chính ảnh đó đã được nộp qua màn Thực hiện chứng chỉ, tạo hồ sơ gắn với công việc `011c7ba2-a6c7-465a-8fef-06f64a40e16e`; OCR đã điền gợi ý và đang chờ người dùng kiểm tra. Mục bằng đại học vẫn chưa nộp.
