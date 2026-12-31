# Nhập tài liệu nội bộ từ màn HR

Màn `/hr/knowledge` đọc danh sách từ API thật. HR chọn một PDF có lớp chữ, DOC, DOCX,
MD, TXT hoặc một ZIP; nhập chủ đề, phiên bản, ngày hiệu lực và URL nguồn nếu có.
Tài liệu đơn lẻ có tên bắt buộc; với ZIP, hệ thống lấy tên và đường dẫn thư mục
của từng tệp làm tiêu đề riêng. ZIP được đọc trong bộ nhớ, không bung đường dẫn
ra ổ đĩa; giới hạn 50 tệp, 5 MB mỗi tệp và 40 MB tổng dung lượng sau giải nén.
ZIP lồng nhau, tệp mã hóa, đường dẫn bất thường và tệp nén bất thường bị từ chối.
ZIP nhận PDF có lớp chữ, DOC, DOCX, MD và TXT; các định dạng khác được bỏ qua
và liệt kê cho HR. DOC cần LibreOffice trên máy chủ Windows/Linux. Các tệp được gắn cùng chủ đề đã chọn;
nếu ZIP gồm nhiều nhóm nghiệp vụ, HR nên tách thành các ZIP riêng. Đường dẫn thư
mục được giữ trong tiêu đề để dễ đối chiếu.

Server trích văn bản thành Markdown trung gian (PDF: mỗi trang mở bằng marker nguồn ghi số trang,
cách đọc `parser`/`ocr`/`hybrid` và cảnh báo; tiêu đề và bảng giữ nguyên; trang có chữ vá bằng OCR được
LLM soát dấu), rồi chunk theo cấu trúc CHÍNH bản đó: không vắt qua hai mục, bảng cắt theo hàng, tối đa
400 token, không overlap; mỗi đoạn mang mục và trang ở `doc_chunks.heading`, chat trích dẫn đúng chuỗi
này. Embedding theo `OPERATIONAL_EMBEDDING_MODEL` (mặc định dùng `RESEARCH_EMBEDDING_MODEL`, rồi
`EMBEDDING_MODEL`); tài liệu ở `documents.status = staging`, đoạn/vector ở `doc_chunks`. Tệp gốc,
SHA-256 và Markdown trung gian nằm trong `knowledge_uploads`: tab **Toàn văn** hiện Markdown này để HR
đối chiếu với tệp gốc; so sánh phiên bản, trích bộ yêu cầu và trích dẫn cho nhân viên đọc toàn văn
dựng từ nó. Mỗi tệp trong ZIP thành một tài liệu riêng trong cùng changeset; HR
kiểm tra từng tài liệu, chủ đề và tệp gốc rồi mới bấm **Phát hành**. Khi đó
`documents.status` thành `active`, Agent mới truy xuất được. Truy vấn lọc theo
tổ chức, chủ đề, ngày hiệu lực và phạm vi nhân viên trước khi xếp hạng vector;
citation đưa người dùng về tệp gốc.

Cần chạy `alembic upgrade head` để tạo bảng giữ tệp gốc và hỗ trợ nhiều số
chiều vector. Embedding dùng OpenAI `text-embedding-3-small` (1536 chiều, đặt ở
`EMBEDDING_MODEL`), cần `OPENAI_API_KEY`; model embedding cục bộ đã gỡ.
Khóa chat OpenCode Go không thay thế khóa embedding.
`OPERATIONAL_ORGANIZATION` là ranh giới của bản triển khai đơn tổ chức; tên
tổ chức nguồn của tài liệu tải lên phải khớp cấu hình này. Bản nhiều tổ chức
cần tenant_id ở dữ liệu và kiểm tra quyền xuyên suốt trước khi sử dụng thật.

PDF scan cần OCR trước; XLS cũ chưa được hỗ trợ. Không suy đoán
ngày hiệu lực từ ngày đăng bài; HR phải xác nhận trên văn bản gốc. Các tài liệu
công khai của tổ chức khác chỉ dùng để nghiên cứu, không phát hành như chính
sách nội bộ của tổ chức đang triển khai.

Nguồn ví dụ: trang [Tổ chức cán bộ của Bệnh viện Từ Dũ](https://www.tudu.com.vn/vn/gioi-thieu/van-ban-cua-benh-vien/to-chuc-can-bo/4/).
Tệp tải ngày 01/10/2026 ở `data/sources/tudu-to-chuc-can-bo-page4/` cùng
`manifest.json`, và một ZIP ở `data/sources/tudu-to-chuc-can-bo-page4.zip`.
Trang này có 17 tệp đính kèm dạng DOC/XLS cũ, không có PDF; dữ liệu này chưa
được nhập vào `documents` hoặc `doc_chunks`.

Nhập ZIP dùng một transaction cho toàn bộ lô: lỗi ở bất kỳ tệp được hỗ trợ nào
sẽ rollback tài liệu, đoạn/vector, tệp gốc, chủ đề, cờ cập nhật và nhật ký của
lần nhập đó. Chỉ commit khi tất cả tệp và nhật ký bỏ qua đã được ghi thành công.

Phát hành ghi nhận quan hệ thay thế bằng `superseded`, nhưng truy xuất và mở
tệp nguồn chọn phiên bản đã phát hành mới nhất có ngày hiệu lực không sau ngày
tra cứu. Bản mới có hiệu lực trong tương lai không che bản đang áp dụng; bản nháp
không tham gia lựa chọn. Các bản cùng danh tính được xếp theo ngày hiệu lực,
thời điểm tạo và ID để chọn một phiên bản nhất quán. Model embedding tạo vector;
luồng nhập không gọi model chat để sinh nội dung.
