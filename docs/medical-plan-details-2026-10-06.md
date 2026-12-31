# Hướng dẫn chi tiết khi sinh lộ trình nhân viên y tế — 06/10/2026

Đã bổ sung vào luồng sinh lộ trình từ Excel/CV và bộ yêu cầu đã duyệt. Không thay đổi schema DB.

Mỗi mục có: việc cần làm, các bước thực hiện, người phụ trách, hạn, bằng chứng/thao tác và điều kiện hoàn thành. Nội dung cá nhân hóa được lấy từ CV đã che thông tin và hướng dẫn/câu nguồn của yêu cầu; không tự tạo quy trình lâm sàng hoặc công nhận năng lực từ chứng chỉ tự khai.

- Yêu cầu bắt buộc, quyền xác nhận, hình thức nộp bằng chứng vẫn do server quyết định.
- Không CV hoặc LLM lỗi: vẫn có hướng dẫn theo yêu cầu chuẩn và chỉ rõ phải hỏi người phụ trách khi nguồn chưa đủ.
- Nhánh chứng chỉ có sẵn: nộp bản gốc/tài liệu đúng yêu cầu, chờ người có thẩm quyền xác nhận; không tự miễn đào tạo.
- AI có thể đề xuất mốc trước nhận việc/ngày đầu/tuần đầu/30/60/90 khi phù hợp; không tự tạo nghĩa vụ hoặc tiêu chí chuyên môn chưa được đơn vị duyệt.
- HR vẫn duyệt bản nháp; nguồn càng cụ thể thì hướng dẫn càng cụ thể.
- Web hiển thị xuống dòng và đọc toàn bộ hướng dẫn thay vì cắt ở 3 dòng.

Kiểm chứng: 60 test của luồng draft/personalize/evidence/controller/contracts pass; TypeScript pass sau khi tái tạo cache route đã lỗi thời. Thử Llama thật với hồ sơ giả lập điều dưỡng Khoa Ngoại → Khoa Nội: 3 mục bắt buộc, 0 mục bị loại; mục bàn giao vẫn phải người có thẩm quyền xác nhận. Kết quả mẫu ở `eval/results/medical-plan-2026-10-06/sample.json`; đây là fixture giả lập, không phải quy trình bệnh viện đã được phê duyệt. LangSmith báo 403 gửi trace trong lượt smoke; việc sinh lộ trình vẫn hoàn tất.

Các file chính: [personalize.py](C:/T145/P-145/src/backend/services/personalize.py), [plan_draft.py](C:/T145/P-145/src/backend/services/plan_draft.py), [plan_guidance.py](C:/T145/P-145/src/backend/services/plan_guidance.py); contract [intake.py](C:/T145/P-145/src/backend/models/intake.py); test [test_detailed_plan.py](C:/T145/P-145/tests/test_intake/test_detailed_plan.py). Các màn HR review, popup công việc và trang hướng dẫn nhân viên đã được cập nhật cách hiển thị.

Để dùng: vào HR → Nhập đợt tuyển → mở nhân viên ở bản nháp → bấm **Sinh lại**. Lộ trình đã tạo trước thay đổi không bị tự ghi đè. Các nghĩa vụ y tế còn thiếu phải được HR/khoa bổ sung vào bộ yêu cầu đã duyệt, không tự sinh thành nghĩa vụ bắt buộc từ mẫu này.

## Ví dụ đầu ra thật của Llama trong fixture

Việc cần làm: Đánh giá bàn giao ca dưới giám sát

Cách thực hiện:
1. Xem hướng dẫn đã được đơn vị duyệt; nếu chưa rõ cách thực hiện, hỏi người phụ trách.
2. Quan sát người hướng dẫn; thực hiện theo quy trình bàn giao ca được khoa duyệt; người hướng dẫn đánh giá theo mẫu của khoa.
3. Cập nhật kết quả tại mục này theo thao tác bên dưới.

Người phụ trách: Người hướng dẫn được phân công
Hạn hoàn thành: Sau ngày bắt đầu 7 ngày

Bằng chứng / thao tác: Ghi việc đã làm, thời điểm và người hướng dẫn; chỉ đính kèm tài liệu khi được yêu cầu.

Điều kiện hoàn thành: Người có thẩm quyền kiểm tra và xác nhận đạt; nếu chưa đạt, trao đổi nội dung bổ sung và lịch đánh giá lại.
