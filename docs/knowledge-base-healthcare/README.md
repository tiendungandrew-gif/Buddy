# Bộ tri thức tiếp nhận nhân sự cho bệnh viện và phòng khám Việt Nam

**Phiên bản biên soạn:** 0.6 — 08/10/2026. **Chủ sở hữu:** bộ tri thức do dự án P-145 biên soạn. **Trạng thái:** bản nền cần cơ sở rà soát, điền thông tin và phê duyệt trước khi phát cho nhân viên.

## Mục đích và ranh giới

Bộ này phục vụ hỏi đáp và cung cấp ngữ cảnh để **hệ thống tự sinh lộ trình** từ hồ sơ từng người. Nó bao phủ bệnh viện và phòng khám, cả vai trò lâm sàng và ngoài lâm sàng. Sổ tay là nội dung biên soạn thống nhất của dự án; cơ sở tiếp nhận cần phê duyệt quy chế, mức chi và SOP trước khi dùng trong vận hành. Nội dung không thay thế giấy phép hành nghề, phạm vi kỹ thuật được phê duyệt, hướng dẫn điều trị hoặc tư vấn pháp lý. Bộ này **không chứa lịch mẫu, thời hạn mẫu hay checklist bắt buộc tự đặt**.

**Tài liệu chính:** [Sổ tay nhân sự y tế](so-tay-nhan-su-y-te.md), bản đọc [PDF](../../output/pdf/so-tay-nhan-su-y-te.pdf). Sổ tay viết cho nhân viên, có lời mở đầu, mục lục theo trang, 17 chương và tình huống thực tế. Chương 17 tập hợp quy chế làm việc, chế độ và ba SOP thực hành theo một giọng viết thống nhất, không gắn tên cơ sở tham khảo trong bản phát hành. Các mục “Cần điền tại cơ sở” là thông tin phải được đơn vị thực tế hoàn thiện và phê duyệt.

**Danh mục đi kèm:** [Yêu cầu bắt buộc theo vai trò](danh-muc-yeu-cau-bat-buoc.md), bản đọc [PDF](../../output/pdf/danh-muc-yeu-cau-bat-buoc.pdf) và [dữ liệu JSON](danh-muc-yeu-cau-bat-buoc.json). Danh mục có 30 điều kiện trước khi giao việc/cấp quyền và 5 quy tắc thường xuyên để AI tra cứu. Các mục điều kiện hành nghề bao gồm đối chiếu văn bằng và giấy phép hành nghề cho đúng chức danh; chúng không áp dụng cho mọi nhân viên. Mỗi điều kiện ghi mã, vai trò, điều kiện kích hoạt, mốc theo sự kiện, việc cần kiểm tra, bằng chứng, người xác nhận và chương sổ tay liên quan. JSON là nguồn để tái xuất bản đọc/PDF; bản Markdown và PDF cùng nội dung, không nạp trùng.

`01-nguon-goc.md` và thư mục `nguon-pdf-goc/` là hồ sơ đối chiếu nội bộ, **không thuộc bộ tệp nạp cho nhân viên**. `10-nen-tang-chung.md`, `20-an-toan-van-hanh.md`, `30-theo-vai-tro.md` là ghi chú nghiên cứu ngắn để kiểm tra và cập nhật nội dung; sổ tay là bản đọc chính.

## Cách cá nhân hóa

Chọn theo `loại cơ sở` (bệnh viện/phòng khám), `vị trí`, `khoa/phòng`, `tác vụ thực tế`, `giấy phép/phạm vi hành nghề`, `mức tiếp xúc người bệnh`, `mức tiếp xúc dữ liệu`, `thiết bị/thuốc/hóa chất` và `kinh nghiệm đã được xác minh`. Người đã có chứng nhận chỉ được miễn một mô-đun khi người phụ trách đào tạo xác nhận tương đương; **không mặc định bỏ qua kiểm tra phạm vi hành nghề hoặc quy trình riêng của cơ sở**. Không giao kỹ thuật cho người chưa đủ thẩm quyền hoặc chưa được đánh giá năng lực tại nơi làm việc.

## Danh mục và cách nạp

| Tệp | Mục đích | Chủ đề gợi ý khi tải lên |
|---|---|---|
| [so-tay-nhan-su-y-te.md](so-tay-nhan-su-y-te.md) | Sổ tay nhân sự chính, văn xuôi và tình huống | `so-tay-nhan-su-y-te` |
| [danh-muc-yeu-cau-bat-buoc.md](danh-muc-yeu-cau-bat-buoc.md) | Điều kiện theo vai trò để người duyệt chọn và xác nhận | `yeu-cau-theo-vai-tro` sau khi cơ sở phê duyệt |
| [danh-muc-yeu-cau-bat-buoc.json](danh-muc-yeu-cau-bat-buoc.json) | Dữ liệu cấu trúc cùng danh mục, có trạng thái chờ duyệt | Không tải như một bộ `requirement_sets` đang hoạt động |
| [01-nguon-goc.md](01-nguon-goc.md) | Hồ sơ nguồn, ngày và phạm vi | Không nạp như yêu cầu nhân viên |
| [10-nen-tang-chung.md](10-nen-tang-chung.md) | Nền tảng pháp lý và dữ liệu | `phap-ly-y-te`, `du-lieu-bao-mat` |
| [20-an-toan-van-hanh.md](20-an-toan-van-hanh.md) | An toàn người bệnh, IPC, sự cố, chất thải | `an-toan-nguoi-benh`, `kiem-soat-nhiem-khuan` |
| [30-theo-vai-tro.md](30-theo-vai-tro.md) | Ma trận vai trò và năng lực cần xác minh | `dao-tao-theo-vai-tro` |

PDF sổ tay để đọc và phát hành sau khi cơ sở duyệt; bản Markdown thuận tiện để nhập và cập nhật. Chạy `scripts/render_healthcare_handbook.py` bằng Python của workspace để tái xuất PDF sau khi sửa nội dung. Không nạp đồng thời bản Markdown và PDF của cùng một sổ tay vì hệ thống sẽ thấy các đoạn trùng nhau. Không nạp hồ sơ đối chiếu, PDF nguồn hay ghi chú nghiên cứu như chính sách nhân sự. Các mức tiền, hạn nội bộ và thẩm quyền phê duyệt chỉ được thêm vào kho vận hành khi chính cơ sở sử dụng đã ban hành.

Khi cơ sở chấp nhận bộ này làm tri thức riêng, điền tên cơ sở thật vào `source_organization` và cấu hình `OPERATIONAL_ORGANIZATION` khớp. `version` là phiên bản được cơ sở duyệt; `effective_from` là **ngày cơ sở cho áp dụng**. Với bản chưa duyệt, giữ ở staging. **Không dùng sổ tay một mình để rút trích bộ yêu cầu bắt buộc:** danh mục riêng mới phân biệt điều kiện pháp lý với bước cần SOP nội bộ.

### Duyệt và dùng danh mục yêu cầu

1. Đối chiếu từng `YC-...` với vị trí, địa điểm, nhiệm vụ, giấy phép, ngoại lệ pháp luật và phiên bản SOP đang áp dụng. Mục `legal_prerequisite` hoặc `legal_derived_gate` cần xác minh điều kiện thực tế; mục `local_policy_gate` chỉ trở thành bắt buộc sau khi cơ sở ban hành và duyệt quy chế/SOP tương ứng.
2. Điền người duyệt, ngày hiệu lực và hạn theo quy trình cơ sở. Bản này dùng mốc **trước sự kiện**; `deadline.offset_days` để `null` vì không có căn cứ cho một số ngày chung tính từ ngày vào làm.
3. Hệ thống lưu được hạn theo sự kiện dưới `deadline_event` và giới hạn 12 mục cho một bộ rút trích. Bộ trích xuất kiểm lại cụm hạn trong câu trích, không tự đổi “trước khi giao kỹ thuật” thành số ngày. JSON đi kèm **chưa phải định dạng nhập trực tiếp** của `scripts/extract_requirements.py`. Trích xuất theo đúng vị trí và khoa/phòng, kiểm từng câu trích rồi duyệt bộ yêu cầu phù hợp. Không gộp cả 30 mục cho một người.
4. Các `QT-...` là quy tắc công việc liên tục để hỏi đáp và nhắc tại điểm làm việc; không đưa chúng thành nhiệm vụ một lần có hạn hoàn thành.

Chạy `scripts/render_healthcare_requirements.py` bằng Python của workspace sau khi sửa JSON để tái tạo Markdown và PDF đồng bộ.

## Kiểm duyệt trước khi phát hành

- **Pháp chế:** xác minh hiệu lực, sửa đổi và phạm vi áp dụng của từng văn bản ở [danh mục nguồn](01-nguon-goc.md).
- **Chuyên môn/kiểm soát nhiễm khuẩn/dược/xét nghiệm:** ghép nội dung với quy trình và danh mục kỹ thuật đã phê duyệt tại cơ sở; ký xác nhận năng lực theo vai trò.
- **HR/IT:** điền tên khoa, người hướng dẫn, hệ thống, quyền truy cập, hạn thực tế và bằng chứng hoàn thành; duyệt các mốc đề xuất.
- **Quản trị tri thức:** phát hành bản mới khi nguồn pháp lý hoặc quy trình cơ sở đổi; lưu lịch sử và ngày rà soát.

**Khoảng trống cố ý để trống:** tên đơn vị, số quyết định nội bộ, người phê duyệt, thời hạn thử việc theo hợp đồng, kỹ thuật được phép, tuyến chuyển viện, lịch đào tạo, ngưỡng đạt và quyền phần mềm. Các giá trị này không thể suy ra từ nguồn công khai chung.
