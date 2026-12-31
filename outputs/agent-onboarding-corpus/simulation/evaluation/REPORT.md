# Kết quả chạy bộ mô phỏng P-145

Ngày chạy: 30/09/2026. Dữ liệu hoàn toàn giả lập.

| Nội dung | Kết quả thực chạy |
|---|---|
| Bản ghi tài liệu | 20 |
| Hồ sơ / mẫu lộ trình | 5 / 3 |
| Câu hỏi và đáp án chuẩn | 30 |
| Kiểm tra ID, nguồn, liên kết, phụ thuộc nhiệm vụ | Đạt |
| Kiểm tra ranh giới dữ liệu và công cụ đọc | 10/10 đạt |
| Câu hỏi được chạy retrieval BM25 | 17 |
| Nguồn đúng nằm trong top 3 | 17/17, recall@3 = 1.0 |
| Ca có câu trả lời LLM được chấm | 0 |

Lệnh đã chạy: `python -X utf8 sandbox.py evaluate`. Số liệu chi tiết trong `baseline_results.json`.

Đã kiểm tra: khác tổ chức; chính sách nhân viên bị chặn với sinh viên; bản cũ; bản staging; bản tương lai kể cả khi active; tài liệu chưa được tin cậy kể cả khi active; không coi approved là fulfilled; chặn đọc yêu cầu người khác; lấy đúng lịch cá nhân; giữ thực hành ở trạng thái chờ xác nhận.

17 ca retrieval có câu hỏi gần nội dung tài liệu và được cùng tác giả xây dựng. Điểm này chỉ là kiểm tra nền tảng trên bộ nhỏ, không phải ước lượng chất lượng ngoài thực tế. 13 ca còn lại mô tả thiếu thông tin, hành vi agent, công cụ, workflow và an toàn; chưa có kết quả agent cho các ca này. Các assertions trên mock tools không thay thế việc chạy chúng qua agent.

Chưa gọi mô hình, chưa tạo embedding, chưa nạp PostgreSQL và chưa thay đổi ứng dụng. Tích hợp cần bổ sung lọc tổ chức/đối tượng và adapter dữ liệu như README mô tả.
