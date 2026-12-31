# Nền tảng chung: tiếp nhận, hành nghề, dữ liệu và quyền người bệnh

**Loại nội dung:** kiến thức tham chiếu có diễn giải; chưa phải quy chế của một cơ sở. **Đối tượng:** bệnh viện và phòng khám tại Việt Nam. **Nguồn:** [L01–L04 trong danh mục](01-nguon-goc.md). Rà soát 08/10/2026.

## 1. Hồ sơ vai trò và phạm vi trước khi giao việc

Một hồ sơ nhân sự cần phân biệt: vị trí tuyển dụng; chức danh nghề nghiệp; đơn vị và địa điểm làm việc; giấy phép hành nghề (nếu vai trò cần); phạm vi hành nghề cá nhân; kỹ thuật/dịch vụ được phép tại cơ sở; năng lực đã được đánh giá tại chỗ; và quyền truy cập hệ thống. Các trường này phục vụ các quyết định khác nhau. Có bằng cấp hoặc đã từng làm kỹ thuật ở nơi khác không tự chứng minh được quyền thực hiện kỹ thuật tại cơ sở mới. Đối chiếu [Luật KCB và bản hợp nhất 2026](https://vanban.chinhphu.vn/?classid=0&docid=217083&pageid=27160), [Nghị định 96/2023](https://vanban.chinhphu.vn/?classid=1&docid=209491&pageid=27160), [Thông tư 32/2023 và sửa đổi 2026](https://vanban.chinhphu.vn/?docid=218704&pageid=27160).

**Dữ liệu cần lưu để cá nhân hóa:** `loai_co_so`, `co_so/chi_nhanh`, `khoa_phong`, `vi_tri`, `nhom_hanh_nghe`, `giay_phep_hanh_nghe`, `pham_vi_hanh_nghe`, `danh_muc_ky_thuat_co_so`, `nguoi_huong_dan`, `bang_chung_nang_luc`, `quyen_he_thong`. Giá trị chưa kiểm chứng phải là `chưa xác minh`, không tự điền “đạt”.

**Câu hỏi kiểm duyệt:** Ai xác minh giấy phép và phạm vi? Ai phê duyệt kỹ thuật được giao? Bằng chứng là bản sao/tra cứu nào? Quyết định có giới hạn theo chi nhánh hoặc thời gian không? Người đang thực hành dưới hướng dẫn có được đánh dấu khác người hành nghề độc lập không?

## 2. Quyền và an toàn của người bệnh

Nhân sự trực tiếp chăm sóc cần được hướng dẫn về quyền người bệnh, giao tiếp tôn trọng, bảo mật, giải thích và ghi nhận sự đồng ý theo phạm vi công việc, xử lý từ chối, chuyển giao ca và báo cáo khi có nguy cơ. Bộ tri thức này chỉ xác định **chủ đề phải được cơ sở đào tạo và kiểm tra**, không viết thay quy trình đồng ý điều trị, chỉ định, cấp cứu hoặc chuyển viện. Nguồn nền là [Luật KCB](https://vanban.chinhphu.vn/?docid=207396&pageid=27160) và [bản hợp nhất 2026](https://vanban.chinhphu.vn/?classid=0&docid=217083&pageid=27160).

Nhân sự tiếp đón cũng cần hiểu cách xác minh đúng người, hướng dẫn đúng tuyến dịch vụ, chuyển câu hỏi chuyên môn cho người được phép trả lời và bảo vệ thông tin tại quầy. Đây là **thiết kế đào tạo dựa trên quyền người bệnh và an toàn**, không phải danh sách điều khoản luật áp trực tiếp cho từng lễ tân.

## 3. Hồ sơ và trao đổi thông tin

Đào tạo theo vai trò cần bao gồm: tạo/truy cập/sửa hồ sơ đúng thẩm quyền; ghi nhận ai đã làm gì và khi nào; kiểm tra dữ liệu trước khi lưu/chuyển; bàn giao qua kênh được cơ sở cho phép; xử lý yêu cầu sao chép/chia sẻ hồ sơ; và báo cáo nhầm người, mất tài liệu hoặc lộ thông tin. Không đưa dữ liệu người bệnh thật vào tài liệu huấn luyện hay kho tri thức chung. Nguồn cần đối chiếu là [Luật KCB](https://vanban.chinhphu.vn/?classid=0&docid=217083&pageid=27160), [Luật Bảo vệ dữ liệu cá nhân](https://vanban.chinhphu.vn/?classid=1&docid=214590&pageid=27160&typegroupid=3) và [Nghị định 356/2025](https://vanban.chinhphu.vn/?classid=1&docid=216387&pageid=27160).

**Nhóm dữ liệu và quyền cần xác minh tại cơ sở:** dữ liệu hành chính; thông tin sức khỏe; ảnh/tệp; dữ liệu tài chính; dữ liệu nhân viên; nhật ký truy cập; dữ liệu nghiên cứu; bản in. Cấp quyền theo nhiệm vụ thực tế, có người duyệt và ghi dấu vết. Phân biệt môi trường học tập/sandbox với hồ sơ thật. Quy trình giữ, xóa, thông báo sự cố và xử lý yêu cầu chủ thể dữ liệu phải được pháp chế và bảo mật của cơ sở thiết lập theo luật hiện hành.

## 4. Phân nhóm nhân sự để tránh giao sai nội dung

| Nhóm | Nội dung nền | Kiểm tra trước khi làm việc |
|---|---|---|
| Người hành nghề KCB | Quyền người bệnh, phạm vi hành nghề, hồ sơ, an toàn, sự cố, IPC | Giấy phép/phạm vi, kỹ thuật được cơ sở phê duyệt, năng lực tại chỗ và người giám sát. |
| Nhân sự hỗ trợ lâm sàng | IPC, luồng chuyển giao, quyền riêng tư, xử lý bất thường | Ranh giới nhiệm vụ, thiết bị được sử dụng, nhiệm vụ cần giám sát. |
| Tiếp đón, chăm sóc khách hàng | Xác minh thông tin, điều hướng, quyền riêng tư, chuyển vấn đề chuyên môn | Quyền xem/sửa dữ liệu, kịch bản chuyển tuyến và đầu mối hỗ trợ. |
| HR, tài chính, quản trị | Dữ liệu nhân sự/người bệnh theo quyền, quy trình phê duyệt và lưu vết | Vai trò duyệt, truy cập tối thiểu, hồ sơ chứng minh. |
| IT, quản trị hệ thống | Phân quyền, sao lưu, nhật ký, xử lý sự cố, thay đổi tài khoản | Phê duyệt quyền đặc biệt, tách môi trường và kiểm soát truy cập. |
| Vệ sinh, vận chuyển, bảo vệ | IPC, chất thải/phơi nhiễm theo công việc, bảo mật tại hiện trường | Vùng được vào, thiết bị bảo hộ và tuyến báo cáo. |

## 5. Những câu trả lời kho tri thức phải tránh

- “Mọi nhân viên phải có giấy phép hành nghề”: sai phạm vi; nhiều vai trò ngoài lâm sàng không thuộc nhóm hành nghề KCB.
- “Đã có giấy phép thì được làm mọi kỹ thuật”: bỏ qua phạm vi cá nhân, danh mục kỹ thuật của cơ sở và đánh giá năng lực.
- “Đào tạo xong là tự được cấp quyền”: quyền cần phê duyệt, cấu hình và kiểm tra riêng.
- “Một nguồn công khai là quy trình nội bộ”: nguồn công khai chỉ là nền; SOP của cơ sở quyết định cách làm tại nơi triển khai.
- “Không thấy hạn nên mặc định 7 ngày”: hạn trong bộ lộ trình là quyết định thiết kế/duyệt của cơ sở, không phải thông tin suy ra từ luật.
