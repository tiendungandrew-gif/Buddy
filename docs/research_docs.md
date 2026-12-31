# Tài liệu tham khảo

## Nguồn mới: Sở Y tế Thành phố Hà Nội

Cổng [Văn bản tài liệu](https://soyte.hanoi.gov.vn/van-ban-tai-lieu) có các mục văn bản quy phạm
pháp luật, chỉ đạo điều hành và hướng dẫn. Collector lưu bản gốc cùng hash, trích PDF theo trang
và ghi `source_organization=Sở Y tế Thành phố Hà Nội`, `source_id=so-y-te-ha-noi`. Bản chụp mới
nhất được lưu ở `data/sources/so-y-te-ha-noi/`; dữ liệu đã trích tạo thành `research_candidates.jsonl`
để chunk và thử truy xuất theo namespace `research`. Không phát hành các tài liệu này thành chính
sách vận hành của Bệnh viện Từ Dũ hay của tổ chức khác. Cách thu thập và nạp xem tại
[`research-rag.md`](research-rag.md).

- [Nguồn Checklist Cambridge University Hospital](https://careers.cuh.nhs.uk/documents/1288/Local_Induction_Checklist_July-2020-pdfux-metadata.pdf?utm_source=chatgpt.com): Nguồn này đã có từ 2020 nên có check Covid, cần loại ra. Có thể dùng để cá nhân hóa checklist theo role.
- [Mẫu đánh giá sau 3 tháng](https://careers.cuh.nhs.uk/new-starters/working-with-us/induction/your-team-and-local-induction/?utm_source=chatgpt.com).
- [University of Washington — New Employee Onboarding](https://hr.uw.edu/talent/onboarding-and-training/new-employee-onboarding/?utm_source=chatgpt.com): Trang cung cấp toolkit có checklist và hướng dẫn dành cho quản lý, cùng các hoạt động giới thiệu tổ chức, phúc lợi và đào tạo. Cập nhật ngày 10/08/2026.
- [Sổ tay nhân viên Bệnh viện Trưng Vương](https://bvtrungvuong.vn/tin-tuc-hoat-dong/van-ban-moi/so-tay-nhan-vien?utm_source=chatgpt.com) (vãi bệnh viện này viết sổ tay nhân viên bằng GPT à)
- [Sổ tay nhân viên bệnh viền Từ Dũ](https://tudu.com.vn/attachment.aspx?id=12253&utm_source=chatgpt.com) (48 trang khá chi tiết, anh nghĩ nên dùng)
- [Bộ Y tế — Tài liệu đào tạo Phòng và kiểm soát nhiễm khuẩn](https://asttmoh.vn/wp-content/uploads/2015/06/e2.-TAI-LIEU-KIEM-SOAT-NHIEM-KHUAN.pdf?utm_source=chatgpt.com) (150 trang): Nội dung gồm phòng ngừa chuẩn, vệ sinh tay, phương tiện phòng hộ cá nhân, khử khuẩn–tiệt khuẩn, xử trí phơi nhiễm nghề nghiệp và quản lý chất thải y tế. Cách dùng: bổ sung nguồn học tập cho các nhiệm vụ đào tạo. (nhưng đã từ 2012)
- [Bệnh viện Đa khoa Tâm Anh — Quy trình ứng tuyển và tiếp nhận](https://tamanhhospital.vn/quy-trinh-ung-tuyen/?utm_source=chatgpt.com)

Phần nghiên cứu vẫn còn thiếu là tài liệu tại nơi triển khai: checklist theo từng vị trí; quy định thực tập và luân khoa của sinh viên; tiêu chí xác nhận năng lực; quy trình xin–duyệt–cấp–thu hồi quyền phần mềm; và số liệu thực tế về thời gian hướng dẫn, chờ đợi, bỏ sót nhiệm vụ. Các nguồn vừa kiểm tra chưa đủ để xác nhận những nội dung này.

Từ các nguồn này, mình rút ra những yêu cầu thiết kế sau cho hệ thống — đây là đề xuất cho P-145, cần xác nhận với đơn vị triển khai:
- **Checklist có điều kiện:** chọn việc theo vị trí, khoa/phòng và loại người dùng; cho phép “không áp dụng” có lý do.
- **Nhiều người cùng có nhiệm vụ:** nhân viên mới, quản lý, mentor, nhân sự, đào tạo và IT có phần việc riêng.
- **Phân biệt làm xong và được xác nhận:** đọc tài liệu, tham gia buổi học và đạt đánh giá chuyên môn là các kết quả khác nhau.
- **Theo dõi cả quá trình:** có việc trước ngày đầu, trong tuần đầu, gặp định kỳ và đánh giá cuối đợt; mốc thời gian phải cấu hình được.
- **Kho hỏi đáp có phạm vi và phiên bản:** mỗi tài liệu gắn đơn vị, đối tượng áp dụng, phiên bản và trạng thái phê duyệt.
- **Lưu nhu cầu hỗ trợ:** đánh giá phải ghi được việc còn thiếu, người hỗ trợ và hạn xử lý tiếp.

## Bảng tổng hợp nguồn và cách dùng

| Nguồn | Nội dung đã kiểm tra | Cách dùng cho P-145 |
|-------|----------------------|----------------------|
| **Cambridge — checklist** | Có phân biệt nhân viên lâm sàng/ngoài lâm sàng, thời hạn hoàn thành, mục không áp dụng, người hướng dẫn, tài khoản, đào tạo theo vai trò và xác nhận của nhân viên lẫn quản lý. | Nguồn chính để thiết kế checklist: mỗi việc có điều kiện áp dụng, hạn, người thực hiện và người xác nhận. Các mốc, hệ thống và quy định riêng của Cambridge chỉ dùng làm ví dụ. [PDF gốc](https://media.cuh.nhs.uk/documents/Local_Induction_Checklist_July-2020-pdfux-metadata.pdf) |
| **Cambridge — đánh giá 3 tháng** | Ghi nhận trải nghiệm, khó khăn, nhu cầu đào tạo, nhận xét hai bên và mục tiêu tiếp theo có thời hạn, cách đo. | Thiết kế bước kết thúc onboarding: tổng hợp tiến độ, phản hồi, nhu cầu hỗ trợ và đánh giá của quản lý. Không thể chỉ dùng “đã tick hết checklist” để kết luận hoàn thành. [Biểu mẫu gốc](https://careers.cuh.nhs.uk/documents/1289/Three-Month-Review-Discussion-form-2.docx) |
| **University of Washington** | Toolkit có checklist riêng cho nhân viên, mentor và quản lý; chuẩn bị trước ngày đầu, gặp định kỳ, hồ sơ kỳ vọng 30–60–90 ngày. | Thiết kế phân công và lộ trình: hệ thống phải giao việc cho cả người hỗ trợ, không chỉ người mới. Bản toolkit đọc được là bản lưu trên website UW Tacoma, chưa xác nhận là mới nhất. [Toolkit](https://www.tacoma.uw.edu/sites/default/files/2020-09/employee_onboarding_doc.pdf) |
| **Trưng Vương** | Sổ tay có cơ cấu khoa/phòng, giờ làm và trực, trang phục, bảo mật, chấm công, luân chuyển, đào tạo, chế độ và ứng xử. Trang đăng ngày 30/10/2025. | Ưu tiên làm nguồn mẫu cho kho hỏi đáp tiếng Việt, chia theo chủ đề và lưu nguồn/trang. Nội dung về chế độ cần xác nhận hiệu lực trước khi dùng thực tế. Không có căn cứ kết luận tài liệu “viết bằng GPT”. [Trang nguồn](https://bvtrungvuong.vn/tin-tuc-hoat-dong/van-ban-moi/so-tay-nhan-vien) |
| **Từ Dũ** | Có nội quy, chính sách, quy trình xét tuyển, trách nhiệm đánh giá, đào tạo và liên lạc nội bộ. Bản công bố năm 2014, dẫn các quy định từ giai đoạn 2010–2013. | Giữ để nghiên cứu cấu trúc nghiệp vụ và trách nhiệm các bên. Không đưa nguyên các chế độ, thời hạn và đầu mối cũ vào câu trả lời hiện hành. [Sổ tay gốc](https://tudu.com.vn/attachment.aspx?id=12253) |
| **Bộ Y tế — kiểm soát nhiễm khuẩn** | Đúng là bản 2012, 150 trang, gồm mục tiêu học tập và các bài về phòng ngừa, vệ sinh tay, bảo hộ, khử khuẩn, phơi nhiễm, môi trường và chất thải. | Nguồn tham khảo để tổ chức nội dung đào tạo. Việc quy định ai phải học, tiêu chí đạt và ai xác nhận cần đơn vị chuyên môn quyết định; phải rà soát nội dung trước khi sử dụng thực tế. [PDF gốc](https://asttmoh.vn/wp-content/uploads/2015/06/e2.-TAI-LIEU-KIEM-SOAT-NHIEM-KHUAN.pdf) |
| **Tâm Anh** | Trang có sáu bước từ ứng tuyển đến hoàn thiện hồ sơ sau trúng tuyển; thể hiện vai trò HCNS và trưởng khoa/phòng trong tuyển chọn. | Chỉ dùng cho phần bàn giao sang tiếp nhận nhân viên. Trang này chưa cung cấp lộ trình đào tạo, checklist tại khoa hoặc đánh giá sau onboarding. [Quy trình gốc](https://tamanhhospital.vn/quy-trinh-ung-tuyen/) |
