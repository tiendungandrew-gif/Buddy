# Ma trận học tập và xác nhận theo vai trò

**Loại nội dung:** thiết kế chương trình dựa trên nguồn tham chiếu; chưa phải chuẩn năng lực pháp lý hay quyết định giao kỹ thuật của một cơ sở. Mỗi vai trò chỉ nhận các mô-đun khớp nhiệm vụ thực tế. Rà soát 08/10/2026.

## Cách áp dụng ma trận

`B` = bệnh viện; `P` = phòng khám; `C` = bắt buộc xem xét cho mọi người; `R` = chỉ khi có nhiệm vụ/rủi ro tương ứng. “Xác nhận” dưới đây là **bằng chứng đề xuất**; người ký và ngưỡng đạt do cơ sở định. Cùng chức danh có thể có lộ trình khác nhau theo khoa, chi nhánh, giấy phép, kinh nghiệm và danh mục dịch vụ.

| Vai trò | Cơ sở | Chủ đề nền | Chủ đề theo nhiệm vụ | Bằng chứng cần xác minh |
|---|---|---|---|---|
| Bác sĩ | B/P | Phạm vi hành nghề, quyền người bệnh, hồ sơ, IPC, sự cố | Chuyên khoa, chỉ định, thủ thuật, bàn giao, cấp cứu/chuyển tuyến theo cơ sở | Giấy phép/phạm vi; danh mục kỹ thuật; quan sát hoặc đánh giá hồ sơ theo SOP. |
| Điều dưỡng | B/P | Chăm sóc an toàn, giao tiếp, hồ sơ, IPC, sự cố | Thuốc, thiết bị, thủ thuật, bàn giao ca theo vị trí | Năng lực từng kỹ thuật; xác nhận của điều dưỡng trưởng/người được giao. |
| Hộ sinh | B/P nếu có dịch vụ | Phạm vi hành nghề, chăm sóc mẹ và trẻ, hồ sơ, IPC | Sản khoa/sơ sinh, chuyển tuyến, cấp cứu theo dịch vụ được phép | Giấy phép/phạm vi; bảng năng lực và người hướng dẫn. |
| Dược sĩ/nhân viên dược | B/P nếu có dược | Quy trình thuốc, bảo quản, dữ liệu thuốc, sự cố | Mua sắm, cấp phát, kiểm soát đặc biệt, tư vấn theo phân công | Chức trách; SOP dược; kiểm tra quy trình và phân quyền hệ thống. |
| Kỹ thuật viên xét nghiệm | B/P nếu có xét nghiệm | An toàn mẫu, nhận diện, chất lượng, IPC, dữ liệu | Thiết bị, nội/ngoại kiểm, trả kết quả, xử lý sai lệch theo phòng xét nghiệm | Phạm vi kỹ thuật; đánh giá thao tác, kiểm soát chất lượng, quyền duyệt kết quả. |
| Kỹ thuật viên chẩn đoán hình ảnh | B/P nếu có dịch vụ | Nhận diện người bệnh, chỉ định, hồ sơ, an toàn thiết bị | Bức xạ/siêu âm/MRI theo kỹ thuật và SOP đã phê duyệt | Quyền vận hành, đào tạo thiết bị, năng lực và đầu mối an toàn. |
| Kỹ thuật viên phục hồi chức năng | B/P nếu có dịch vụ | Phạm vi hành nghề, đánh giá/chuyển giao, an toàn người bệnh | Can thiệp và thiết bị theo danh mục dịch vụ | Giấy phép/phạm vi, kỹ thuật được phân công, giám sát. |
| KSNK/môi trường/vệ sinh | B/P theo quy mô | IPC, chất thải, an toàn hiện trường | Giám sát, xử lý dụng cụ, làm sạch, ứng phó sự cố | Quan sát thực hành ở khu vực được phân công. |
| Lễ tân/chăm sóc khách hàng | B/P | Quyền riêng tư, xác minh thông tin, điều hướng, ứng xử | Đặt lịch, tiếp nhận, thanh toán, xử lý khiếu nại theo vai trò | Kịch bản chuyển câu hỏi chuyên môn; quyền xem/sửa dữ liệu. |
| HR/đào tạo | B/P | Dữ liệu nhân sự, hồ sơ, đào tạo, duyệt lộ trình | Xác minh chứng chỉ, người hướng dẫn, lịch học, kết thúc hội nhập | Nhật ký phê duyệt và hồ sơ năng lực. |
| IT/quản trị dữ liệu | B/P | Bảo vệ dữ liệu, truy cập tối thiểu, sự cố, nhật ký | Cấp/thu hồi quyền, sao lưu, thay đổi hệ thống, hỗ trợ hồ sơ điện tử | Phiếu duyệt, kiểm tra quyền, nhật ký và bàn giao. |
| Quản lý khoa/chi nhánh | B/P | An toàn, chất lượng, nhân lực, đào tạo | Phân công người giám sát, xác nhận năng lực, xử lý thiếu hụt | Quyết định giao việc, kết quả đánh giá và kế hoạch bổ sung. |

## Các mô-đun chi tiết để tạo lộ trình

### M01 — Hành nghề và giao việc (bác sĩ, điều dưỡng, hộ sinh, kỹ thuật viên)

Xác minh giấy phép và phạm vi cá nhân; đối chiếu loại hình/địa điểm, dịch vụ và kỹ thuật cơ sở được phép; ghi người giám sát; tách quyền khám/chỉ định/thực hiện kỹ thuật/duyệt kết quả trong hệ thống. Khi thiếu bằng chứng, trạng thái là “chờ xác minh” và không giao việc độc lập. Nguồn: [Luật KCB hợp nhất 2026](https://vanban.chinhphu.vn/?classid=0&docid=217083&pageid=27160), [Nghị định 96/2023](https://vanban.chinhphu.vn/?classid=1&docid=209491&pageid=27160), [sửa đổi Thông tư 32 năm 2026](https://vanban.chinhphu.vn/?docid=218704&pageid=27160).

### M02 — Quyền người bệnh, giao tiếp và hồ sơ (mọi người tiếp xúc người bệnh/dữ liệu)

Học cách xác minh đúng người, bảo vệ riêng tư, chuyển nội dung chuyên môn cho người có thẩm quyền, ghi hoặc tra cứu hồ sơ theo quyền, xử lý nhầm hồ sơ. Với nhân viên lâm sàng, thêm ghi nhận chăm sóc/điều trị, bàn giao và quy trình đồng ý theo SOP; với lễ tân, thêm đặt lịch và chuyển khiếu nại. Nguồn: [Luật KCB](https://vanban.chinhphu.vn/?classid=0&docid=217083&pageid=27160), [Luật Bảo vệ dữ liệu cá nhân](https://vanban.chinhphu.vn/?classid=1&docid=214590&pageid=27160&typegroupid=3).

### M03 — IPC, môi trường và phơi nhiễm (mọi người theo mức rủi ro)

Chọn học liệu theo nơi làm việc, sau đó quan sát thực hành vệ sinh tay, bảo hộ và quy trình xử lý phơi nhiễm/chất thải đúng SOP. Nhân viên có thủ thuật, làm sạch dụng cụ hoặc vận chuyển chất thải cần thêm đánh giá tại vị trí. Nguồn: [TT16/2018](https://vbpl.vn/TW/Pages/vbpq-vanbanlienquan.aspx?ItemID=132194), [TT20/2021](https://vanban.chinhphu.vn/?docid=204797&pageid=27160), [WHO IPC curriculum](https://www.who.int/publications/i/item/9789240094123).

### M04 — An toàn người bệnh và sự cố (mọi người có thể nhận diện rủi ro)

Phân biệt nguy cơ, gần xảy ra sự cố, sự cố đã xảy ra; biết bảo vệ người bệnh tức thời trong phạm vi vai trò, gọi đúng đầu mối, ghi nhận và học từ sự cố. Bài thực hành nên dựa trên tình huống do cơ sở duyệt, không dùng ca bệnh thật chưa khử định danh. Nguồn: [TT43/2018](https://vbpl.vn/boyte/Pages/vbpq-toanvan.aspx?ItemID=137205), [WHO patient safety](https://www.who.int/publications/b/57613).

### M05 — Thuốc và dược (dược sĩ, bác sĩ, điều dưỡng theo phân công)

Phân vai rõ kê đơn/chỉ định, thẩm định, bảo quản, cấp phát, sử dụng, ghi nhận và báo cáo sai lệch. Thuốc kiểm soát đặc biệt, thuốc nguy cơ cao, tương tác và truy xuất lô cần SOP riêng. Không áp lộ trình dược cho người không tham gia chu trình thuốc; không suy đoán ngưỡng hoặc quy tắc dùng thuốc cụ thể từ ma trận này. Nguồn: [Luật Dược sửa đổi 44/2024](https://vanban.chinhphu.vn/?classid=1&docid=212466&pageid=27160&typegroupid=3), [Luật KCB](https://vanban.chinhphu.vn/?classid=0&docid=217083&pageid=27160).

### M06 — Xét nghiệm (người làm xét nghiệm và người duyệt kết quả)

Xác định mẫu, người bệnh, chỉ định, điều kiện nhận mẫu, an toàn sinh học, chất lượng thiết bị, nội/ngoại kiểm, xử lý sai lệch, thông báo kết quả theo SOP. Quyền chạy máy, xác nhận và phát hành kết quả phải tách theo vai trò. Nguồn: [TT01/2013](https://vanban.chinhphu.vn/default.aspx?docid=166147&pageid=27160), [TT25/2026 sửa đổi](https://vanban.chinhphu.vn/?docid=218704&pageid=27160).

### M07 — Điều dưỡng trong bệnh viện (điều dưỡng và quản lý điều dưỡng bệnh viện)

Gắn nhận định, kế hoạch, thực hiện và đánh giá chăm sóc với hồ sơ và bàn giao; xác định khi nào phải báo bác sĩ hoặc điều dưỡng trưởng theo quy trình tại khoa. Với phòng khám, cơ sở phải tự xác định quy trình tương ứng; [TT31/2021](https://vbpl.vn/TW/Pages/vbpq-toanvan.aspx?ItemID=152956) có phạm vi nêu rõ hoạt động điều dưỡng **trong bệnh viện**.

### M08 — Thiết bị và chẩn đoán hình ảnh (người được giao thiết bị)

Lưu loại máy, số máy/khu vực, người hướng dẫn, đào tạo hãng nếu cần, kiểm tra trước dùng, báo hỏng, bảo trì và giới hạn quyền vận hành. Với thiết bị phát bức xạ, MRI hoặc thủ thuật xâm lấn, cơ sở phải bổ sung văn bản chuyên ngành và SOP đã phê duyệt trước khi mở nhiệm vụ thực hành. Ma trận này không tự xác nhận an toàn bức xạ hay năng lực vận hành.

### M09 — Dữ liệu và hệ thống (mọi tài khoản, tăng cường cho IT)

Ghi vai trò truy cập, người duyệt, lý do nghiệp vụ, phạm vi chi nhánh, thời điểm kích hoạt/thu hồi, người kiểm tra sau cấp quyền. Tập huấn bảo mật theo dữ liệu mà vị trí thực sự thấy; thêm kịch bản nhầm người nhận, mất thiết bị và tài khoản bị lộ. Nguồn: [Luật Bảo vệ dữ liệu cá nhân](https://vanban.chinhphu.vn/?classid=1&docid=214590&pageid=27160&typegroupid=3), [Nghị định 356/2025](https://vanban.chinhphu.vn/?classid=1&docid=216387&pageid=27160).

### M10 — Quản lý, phản hồi và kết thúc hội nhập (quản lý, mentor, HR)

Tách “đã đọc”, “đã thực hành có giám sát”, “đã đạt năng lực”, “được giao độc lập”. Mỗi điểm đánh giá cần người xác nhận, ngày, bằng chứng và kế hoạch xử lý thiếu hụt. Với bệnh viện, gắn học từ sự cố và cải tiến chất lượng với hệ thống quản lý chất lượng; phòng khám dùng cơ chế tương xứng quy mô. Nguồn tham chiếu: [TT19/2013](https://vbpl.vn/TW/Pages/vbpq-toanvan.aspx?ItemID=46963), [WHO patient safety](https://www.who.int/publications/b/57613). Mốc đánh giá do cơ sở quyết định.

## Trường dữ liệu tối thiểu để hệ thống tự sinh lộ trình

| Nhóm đầu vào | Cần ghi cụ thể | Cách dùng an toàn |
|---|---|---|
| Nơi làm việc | Bệnh viện/phòng khám, chi nhánh, khoa/phòng, khu vực, dịch vụ đang hoạt động | Chỉ chọn SOP và học liệu áp dụng tại đúng địa điểm; không suy từ một cơ sở sang cơ sở khác. |
| Vai trò và nhiệm vụ | Chức danh, người quản lý, nhiệm vụ thực tế, ca làm và mức tự chủ | Chọn mô-đun theo việc được giao, không chỉ theo tên chức danh. |
| Điều kiện hành nghề | Giấy phép, phạm vi cá nhân, giám sát, danh mục kỹ thuật của cơ sở | Khi chưa xác minh, chỉ giao bước kiểm tra; không gợi ý làm kỹ thuật độc lập. |
| Tiếp xúc rủi ro | Tiếp xúc người bệnh, mẫu, thuốc, thiết bị, hóa chất, chất thải và khu nguy cơ | Thêm IPC, an toàn, dược, xét nghiệm hoặc thiết bị theo rủi ro có thật. |
| Dữ liệu và hệ thống | Loại dữ liệu cần dùng, phần mềm, quyền đọc/sửa/duyệt, chi nhánh | Tạo yêu cầu cấp quyền riêng, có người duyệt; không suy quyền từ kết quả học. |
| Năng lực đã có | Văn bằng, chứng nhận, kinh nghiệm, đánh giá trước đây, bằng chứng được công nhận | Chỉ cân nhắc miễn phần lý thuyết tương đương sau khi người phụ trách xác nhận; vẫn đánh giá SOP tại chỗ. |
| Kết quả đang diễn ra | Đã học, đã thực hành, đã đạt, còn thiếu, người xác nhận, ngày và bằng chứng | Sinh bước tiếp theo từ trạng thái thực tế; không tự đánh dấu hoàn thành hoặc đạt. |

Không có nguồn nào trong bộ này định nghĩa một lịch 7/30/60/90 ngày cho mọi cơ sở. Hệ thống cần để người có thẩm quyền của đơn vị đặt mốc theo quy trình đã duyệt; nếu chưa có, hiển thị “cần xác nhận thời hạn” thay vì tự gán hạn. Nền đối chiếu về phạm vi hành nghề và dữ liệu: [Luật KCB hợp nhất 2026](https://vanban.chinhphu.vn/?classid=0&docid=217083&pageid=27160), [Luật Bảo vệ dữ liệu cá nhân](https://vanban.chinhphu.vn/?classid=1&docid=214590&pageid=27160&typegroupid=3).
