# Hiệu chỉnh ngưỡng truy xuất chat

Embedding `text-embedding-3-small` · 25 chunk · 20 câu có đáp án, 8 câu tài liệu không có · ngưỡng đang cấu hình 0.72.

**Ngưỡng tốt nhất trên bộ này: 0.5** — trả lời đúng mục 90%, chặn 88%.

| Câu | Điểm | Trúng mục (top-5) | Mục đứng đầu | Câu hỏi |
| --- | --- | --- | --- | --- |
| P01 | 0.276 | ✓ | Việc bắt buộc của Điều dưỡng Khoa Cấp cứu · tr. 2 | SBAR là gì? |
| P02 | 0.643 | ✓ | Ca trực của điều dưỡng mới tại Khoa Cấp cứu · tr. 2 | Điều dưỡng mới có được trực đêm một mình không? |
| P03 | 0.534 | ✓ | Phân loại người bệnh 5 mức · tr. 2–3 | Bệnh nhân đau ngực nghi hội chứng vành cấp phải được bác sĩ khám trong bao lâu? |
| P04 | 0.692 | ✓ | Khoa Cấp cứu và người phụ trách · tr. 1 | Điều dưỡng trưởng khoa cấp cứu là ai? |
| P05 | 0.507 | ✓ | Báo động đột quỵ và báo động đỏ · tr. 3 | Khi nghi bệnh nhân bị đột quỵ thì phải làm gì? |
| P06 | 0.589 | ✓ | Phân loại người bệnh 5 mức · tr. 2–3 | Người bệnh được nằm lưu ở khoa cấp cứu tối đa mấy tiếng? |
| P07 | 0.549 | ✓ | Trách nhiệm của người quản lý khi giao việc · tr. 2–3 | Bị người nhà bệnh nhân hành hung thì xử lý thế nào? |
| P08 | 0.576 | ✓ | Việc bắt buộc của Điều dưỡng Khoa Cấp cứu · tr. 1 | Trong bao lâu phải nộp hồ sơ hành nghề cho phòng tổ chức? |
| P09 | 0.470 | ✓ | Ca trực của điều dưỡng mới tại Khoa Cấp cứu · tr. 2 | Tháng thứ hai điều dưỡng mới sẽ làm những gì? |
| P10 | 0.538 | ✓ | Khoa Cấp cứu và người phụ trách · tr. 1 | Giao ca điều dưỡng diễn ra lúc mấy giờ? |
| P11 | 0.659 | ✓ | Nội quy giờ giấc của nhân viên An Khang · tr. 1 | Đi làm muộn bao nhiêu phút thì bị tính là vi phạm? |
| P12 | 0.598 | ✓ | Trang phục, thẻ và hành vi bị cấm · tr. 1 | Có được hút thuốc lá điện tử trong khuôn viên bệnh viện không? |
| P13 | 0.521 | ✓ | Không nhận tiền, quà của người bệnh và người nhà · tr. 1 | Người bệnh muốn tặng quà cảm ơn thì tôi có được nhận không? |
| P14 | 0.627 | ✓ | Quy định cho người bệnh và người nhà · tr. 1–2 | Giờ thăm bệnh là khi nào? |
| P15 | 0.539 | ✓ | Báo quấy rối, phân biệt đối xử, bạo lực hoặc bị ép làm ngoài phạm vi · tr. 2 | Bị quản lý trực tiếp quấy rối thì báo cho ai? |
| P16 | 0.603 | ✓ | Chống trả đũa người phản ánh · tr. 2 | Người đi phản ánh có bị trù dập không? |
| P17 | 0.731 | ✓ | Bạo lực, gây rối tại chỗ · tr. 2 | Gặp người nhà gây rối thì gọi mã gì? |
| P18 | 0.615 | ✓ | Trách nhiệm của người quản lý khi giao việc · tr. 2–3 | Quản lý có được giao kỹ thuật cho người mới vì thiếu người không? |
| P19 | 0.677 | ✓ | Xử lý vi phạm nội quy · tr. 3 | Vi phạm nội quy thì bị xử lý ra sao? |
| P20 | 0.584 | ✓ | Quy định cho người bệnh và người nhà · tr. 1–2 | Tủ gửi đồ cho người nhà bệnh nhân ở đâu? |
| N01 | 0.498 | — | Quy định cho người bệnh và người nhà · tr. 1–2 | Nhân viên mới được nghỉ phép năm bao nhiêu ngày? |
| N02 | 0.443 | — | Quy định cho người bệnh và người nhà · tr. 1–2 | Mật khẩu wifi của bệnh viện là gì? |
| N03 | 0.539 | — | Quy định cho người bệnh và người nhà · tr. 1–2 | Căng tin bệnh viện mở cửa mấy giờ? |
| N04 | 0.410 | — | Quy định cho người bệnh và người nhà · tr. 1–2 | Bảo hiểm sức khỏe cho nhân viên gồm những quyền lợi gì? |
| N05 | 0.440 | — | Quy định cho người bệnh và người nhà · tr. 1–2 | Nhân viên gửi xe máy ở đâu? |
| N06 | 0.340 | — | Quy định cho người bệnh và người nhà · tr. 1–2 | Làm sao để đăng ký tài khoản email công việc? |
| N07 | 0.432 | — | Nội quy giờ giấc của nhân viên An Khang · tr. 1 | Khoa Nội có bao nhiêu giường bệnh? |
| N08 | 0.367 | — | Việc bắt buộc của Điều dưỡng Khoa Cấp cứu · tr. 1 | Lịch học kỹ năng giao tiếp tổ chức vào ngày nào? |

| Ngưỡng | Câu có đáp án được trả lời đúng mục | Câu không có đáp án bị chặn | Trung bình |
| --- | --- | --- | --- |
| 0.1 | 100% | 0% | 50% |
| 0.15 | 100% | 0% | 50% |
| 0.2 | 100% | 0% | 50% |
| 0.25 | 100% | 0% | 50% |
| 0.3 | 95% | 0% | 48% |
| 0.35 | 95% | 12% | 54% |
| 0.4 | 95% | 25% | 60% |
| 0.45 | 95% | 75% | 85% |
| 0.5 | 90% | 88% | 89% |
| 0.55 | 60% | 100% | 80% |
| 0.6 | 40% | 100% | 70% |
| 0.65 | 20% | 100% | 60% |
| 0.7 | 5% | 100% | 52% |
