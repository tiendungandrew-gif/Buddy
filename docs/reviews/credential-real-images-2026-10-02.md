# Kiểm thử 5 ảnh do người dùng cung cấp — 02/10/2026

## Kết luận

**OCR chạy được trên cả 5 ảnh; pipeline trích trường hiện tại chưa đủ dùng cho các mẫu này.** 4 ảnh trả tất cả trường null. 1 ảnh chỉ điền full_name, nhưng chữ OCR mất dấu. Không ảnh nào có đủ bộ số chứng chỉ + cơ quan cấp + họ tên để đi tiếp bằng kết quả tự động; cần nhập/xác nhận thủ công.

Đã xem trực tiếp cả 5 ảnh đầu vào và chạy đúng `inspect_image → recognize → extract_fields` của module. Không tải giấy tờ lên dịch vụ OCR, không gọi cổng tra cứu cơ quan cấp, không nhập dữ liệu vào DB vận hành hay RAG. Chưa có nhãn chuẩn được HR duyệt nên không công bố tỷ lệ chính xác. “Trường được điền” là độ phủ đầu ra, không phải số trường đúng; một số trường schema không có trên ảnh.

## Kết quả từng ảnh

| File | Kích thước | Thời gian gồm nạp model | Số dòng OCR | Trường được điền | Ghi nhận |
|---|---:|---:|---:|---|---|
| BS-HIEN-1-01-696x1024.png | 696×1024 | 6,37 s | 34 | Không có | Cảnh báo độ phân giải thấp; có vùng chói. Số chứng chỉ bị tách thành các dòng, phần hậu tố đọc sai |
| BS-Nguyên-CCHN.jpg | 1423×2000 | 6,31 s | 42 | full_name | Họ tên OCR mất dấu; DOB có trong chữ OCR nhưng nhãn có dấu phẩy nên extractor không nhận |
| chung-chi-1.jpg | 2448×3264 | 8,81 s | 28 | Không có | Cảnh báo có thể mờ; số ở đầu trang không xuất hiện trong các dòng OCR của lần chạy |
| NCV-CCHN_page-0001-728x1024.jpg | 728×1024 | 5,43 s | 33 | Không có | Độ phân giải thấp; số và hậu tố chứng chỉ nằm ở các dòng OCR riêng |
| Scan2023-10-24_204112_page-0001-722x1024.jpg | 722×1024 | 4,98 s | 34 | Không có | Độ phân giải thấp; vùng số ở đầu trang không thu được nội dung hữu ích |

Tổng thời gian 31,90 giây; trung bình 6,38 giây/ảnh trong đúng lần chạy tuần tự này. Đây không phải benchmark tải hoặc SLA. Engine PaddleOCR 3.3.2, PP-OCRv3 mobile detector + Latin recognizer, CPU; `credential-rules-1`. Không thay engine hoặc tinh chỉnh rule trước khi đo.

## Vấn đề đã tìm thấy

1. **Rule hiện tại quá phụ thuộc nhãn của fixture.** Giấy thật có “Số:” nhưng rule chỉ nhận “Số giấy phép”/“Số chứng chỉ”. OCR tách nhãn, chữ số màu đỏ và hậu tố thành nhiều bbox. Chỉ nới regex “Số” toàn trang sẽ có nguy cơ bắt nhầm số CMND, số văn bản hoặc quyết định.
2. **Thiếu cấu trúc header.** Cơ quan cấp thể hiện qua “UBND … / SỞ Y TẾ”, không phải nhãn “Cơ quan cấp:”. Cần template/layout cho vùng đầu trang và giới hạn cơ quan có căn cứ.
3. **OCR làm mất dấu, khoảng trắng và dấu hai chấm.** Nhãn DOB có “Ngày, tháng, năm sinh”, hoặc dính chữ. Ngày đọc được trong raw OCR nhưng chưa thành JSON. Tên mất dấu vẫn cần người xác nhận; không tự sửa danh tính dựa vào suy đoán.
4. **Bẫy ngày cấp CMND.** Cả bộ ảnh có ngày cấp trong khối giấy tờ tùy thân; ngày cấp chứng chỉ nằm cuối trang và có chữ viết tay. Không được lấy “Ngày cấp:” bất kỳ làm ngày cấp giấy phép. Lần chạy này `issued_on` đều null; việc mở rộng parser sau này phải có test chống nhầm.
5. **Văn bằng chuyên môn khác chức danh; phạm vi nằm nhiều dòng.** Không tự đồng nhất “Văn bằng chuyên môn” với “chức danh chuyên môn”. Nhãn “Phạm vi hoạt động chuyên môn” và phần tiếp dòng chưa được extractor xử lý.
6. **Bộ ảnh này là các mẫu chứng chỉ KCB cũ**, không đại diện cho giấy phép mới, mặt sau, PDF ký số hoặc các loại giấy tờ chuyên môn khác. Không thấy trường ngày hết hạn rõ ràng; không suy ra thời hạn.

## Đầu ra và cách chạy lại

Báo cáo có ảnh gốc đối chiếu, raw OCR, điểm đọc, JSON trường và bbox nằm ở:

- `data/credential-evaluation/2026-10-02-baseline/report.html`
- `data/credential-evaluation/2026-10-02-baseline/manifest.json`
- `data/credential-evaluation/2026-10-02-baseline/01.json` … `05.json`

Các file này chứa dữ liệu cá nhân, nằm trong `data/` đã được Git ignore. Báo cáo Markdown này chỉ ghi kết quả tổng hợp, không chép số định danh/địa chỉ/ngày sinh. Không sửa ảnh gốc.

```powershell
$env:PYTHONUTF8='1'
.venv/Scripts/python.exe scripts/evaluate_credential_ocr.py --input data/certificate_for_test
```

Script mặc định tạo thư mục kết quả mới theo timestamp. Dùng `--output <đường-dẫn>` nếu muốn chỉ định. Có thể dựng lại HTML từ kết quả cũ bằng `--render-only --output data/credential-evaluation/2026-10-02-baseline` mà không chạy OCR lần nữa.

## Thứ tự xử lý tiếp theo cho nhóm

1. Data/BA lập nhãn tham chiếu có người kiểm tra cho bộ mẫu này; tách rõ ngày cấp CMND và ngày cấp chứng chỉ, phần không đọc chắc giữ chưa xác nhận.
2. Thêm template legacy dựa trên vị trí/bbox: ghép số + hậu tố ở header, nhận nhãn DOB biến thể, ghép các dòng phạm vi. Bảo toàn raw OCR và yêu cầu xác nhận; không tự bổ sung ký tự số bị mất.
3. QA đánh giá trên ảnh khác ngoài 5 ảnh đã dùng điều chỉnh, gồm số nhiều nơi, vùng chói, xoay nghiêng và viết tay. So sánh baseline với bản sau theo từng trường; không nhận OCR SUCCEEDED là hồ sơ hợp lệ.

Lần này chỉ thêm script đánh giá và báo cáo; không đổi rule sản phẩm để làm đẹp kết quả kiểm thử.
