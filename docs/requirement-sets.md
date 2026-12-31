# Bộ yêu cầu bắt buộc lấy từ tài liệu gốc

Bộ yêu cầu bắt buộc là **sàn** mà `plan_draft` dùng để kiểm tra agent sinh lộ trình: mọi yêu cầu
phải được phủ, thiếu thì chèn bù, mục bịa thì loại. Bộ này được rút trích từ **tài liệu
quy trình đã phát hành** trong DB, mỗi yêu cầu kèm câu trích nguyên văn.

## Luồng

```
 tài liệu HR đã phát hành (documents/doc_chunks)
        |
        v  extract — gọi LLM, KHÔNG ghi DB
 [1] lọc tài liệu active, khớp vị trí/phòng ban và chủ đề,
     còn hiệu lực tại --as-of
        |
        v
 [2] LLM đề xuất: title, key, offset_days, verify_by, owner_role,
     + source_document_id và source_quote
        |
        v
 [3] validate() — hàm thuần, không LLM:
       câu trích không có thật trong tài liệu đó       -> loại (quote_not_found)
       trích tài liệu không được đưa                   -> loại (unknown_document)
       tiêu đề là điều cấm ("không…", "cấm…")          -> loại (prohibition_not_a_task)
       phase do CODE suy từ offset_days, không lấy từ LLM
       topic_key do CODE lấy từ tài liệu, không lấy từ LLM
       key bị slug hoá và cắt ngắn; trùng key/tiêu đề  -> loại
       verify_by / owner_role ngoài từ vựng            -> loại
       quá 12 yêu cầu                                  -> loại
        |
        v
 db/requirements/<vai-trò>.json   <- NGƯỜI ĐỌC LẠI, sửa, điền reviewed_by
        |
        v  load — KHÔNG gọi LLM
 requirement_sets (phiên bản mới) + requirement_items
 bản cũ cùng phạm vi -> is_active = false, không xoá
```

**Vì sao có cửa duyệt của người:** bảng này là thứ dùng để *kiểm tra* agent. Nếu agent ghi thẳng
vào đây thì nó tự ra đề tự chấm: bịa thêm một yêu cầu là ép người mới làm nghĩa vụ không tồn tại,
bỏ sót một yêu cầu là mất nghĩa vụ thật mà không gì phát hiện được. Trích dẫn thì máy kiểm được
bằng `chunk_id`; còn "mục này là bắt buộc" thì không.

## Lệnh

Luồng API mới có thể rút trích bằng AI từ tài liệu `active` và `staging` vào bộ đề xuất
`is_active=false` qua `POST /hr/requirement-sets/refresh-common-draft`. Bộ nháp có dữ liệu
trong hai bảng nhưng không được chọn khi nhập ứng viên. Sau khi HR phát hành tài liệu,
`POST /hr/requirement-sets/refresh-common` đọc lại chỉ tài liệu `active` và tạo bản nháp mới.
Đặt `AUTO_EXTRACT_REQUIREMENTS_ENABLED=true` để bước phát hành tự chạy tác vụ này; chỉ bật sau
khi tổ chức cho phép gửi nội dung tài liệu đến dịch vụ LLM đang cấu hình. HR cần đối chiếu và
duyệt trước khi nạp bộ bắt buộc có hiệu lực. Lúc nhập danh sách và CV, luồng intake hiện có lấy
bộ bắt buộc đang có hiệu lực, rồi sinh phần cá nhân từ CV.

Tải tài liệu lên kho chỉ tạo bản `staging`; phát hành chuyển tài liệu sang `active`.
Với CLI bên dưới, rút trích chỉ tạo **đề xuất**; hai bảng `requirement_sets` và
`requirement_items` được ghi khi người duyệt nạp ít nhất một yêu cầu có câu dẫn nguồn hợp lệ. Nếu file
`db/requirements/*.json` có `items: []`, `make requirements` sẽ báo `status: empty` và không
ghi DB. Khi tài liệu đã phát hành không nêu việc onboarding bắt buộc cho mọi người, cần thêm
tài liệu nguồn phù hợp trước khi duyệt bộ thật.

```bash
# Rút trích lại cả ba bộ từ tài liệu (cần LLM). Ghi đè db/requirements/*.json
make requirements-extract

# Nạp các file đã có vào DB (không cần LLM)
make requirements
```

Một bộ riêng:

```bash
python -m scripts.extract_requirements extract --source db \
  --name "Điều dưỡng · Khoa Nội" --audience nurse \
  --position "Điều dưỡng" --department "Khoa Nội" --as-of 2026-10-01

python -m scripts.extract_requirements load --input db/requirements/nurse.json
```

- `--source db` đọc kho tri thức vận hành (tài liệu HR đã phát hành), cũng là mặc định của
  CLI và `make requirements-extract`. `--source file --input <corpus>.jsonl --organization <tên>`
  chỉ dùng khi có corpus rời do người chạy cung cấp.
- `--audience` nhiều vai trò cách nhau bằng dấu phẩy thì **chỉ lấy tài liệu áp dụng cho tất cả** —
  đây là cách dựng bộ "Mặc định chung" (`--audience nurse,admin,manager`, không có position).
- `--position` / `--department` là giá trị khớp với cột trong Excel tuyển dụng; để trống = mọi giá trị.
- `load` **chạy lại toàn bộ `validate()`** trên đúng các tài liệu nguồn ghi trong `source`, vì file
  được thiết kế để người sửa tay. Mục nào sai bị trả về kèm lý do và **không mục nào được ghi vào
  DB**. `description` do người duyệt viết thì được giữ, các trường còn lại tính lại.
- `extract` **từ chối ghi đè** file đã có `reviewed_by` (dùng `--output` khác hoặc `--force`).
- `load` **từ chối** file có `reviewed_by` rỗng. `make requirements` dùng `--force` để nạp
  file thử nghiệm; bộ dùng thật thì phải điền tên người duyệt và dùng lệnh `load` trực tiếp.
- `load` luôn tạo **phiên bản mới**, không sửa tại chỗ: lộ trình đã lập giữ nguyên bộ nó đã dùng.

## Hai nguồn tài liệu

`extract` đọc được từ hai nơi, cùng cho ra `Document(document_id, title, content, topic_key)`:

| `--source` | Đọc từ | Dùng khi |
|---|---|---|
| `db` (mặc định) | `documents` + `doc_chunks`, status `active`, còn hiệu lực, khớp `scope` theo `position` và `department` | tài liệu HR đã phát hành |
| `file` | JSONL bên ngoài, lọc bằng `corpus.prepare` | kiểm thử corpus rời có chỉ rõ `--input` và `--organization` |

```bash
python -m scripts.extract_requirements extract --source db \
  --name "Điều dưỡng · Khoa Nội" --audience nurse \
  --position "Điều dưỡng" --department "Khoa Nội" --as-of 2026-10-01
```

Với `--source db`, phạm vi khớp theo `--position` và `--department` (khoá `scope.position` và
`scope.department`) — hai khoá mà Excel tuyển dụng mang theo. `--organization` và `--audience`
không lọc nữa, vì bảng `documents` không có hai trường đó; `--audience` chỉ còn dùng để đặt tên file.

Điều kiện mà luồng nhập tài liệu phải thoả: xem
[docs/knowledge-ingest-contract.md](knowledge-ingest-contract.md).

## Đổi dữ liệu đầu vào

HR tải tài liệu mới ở `/hr/knowledge`, chọn chủ đề rồi phát hành. Sau đó chạy
`make requirements-extract` và duyệt đề xuất. Chủ đề phải tồn tại trong bảng `topics`
trước khi tải tài liệu; thêm chủ đề mới qua ứng dụng hoặc seed dành cho dev.

## Giới hạn đã biết

- **`accepts_prior_cert` phải có căn cứ**: chỉ bật được khi chính câu trích nói tới chứng chỉ,
  chứng nhận, công nhận hay miễn. Đây là trường duy nhất bỏ qua được một khoá bắt buộc.
- **LLM bỏ sót.** Prompt ưu tiên "thà thiếu còn hơn bịa", nên nghĩa vụ diễn đạt theo kiểu điều kiện
  có thể bị bỏ. Người duyệt cần đối chiếu với tài liệu nguồn.
- **`owner_role` có thể rỗng** khi tài liệu nêu tên bộ phận mà không nêu vai trò cụ thể.
- **`weight` luôn 1**: không tài liệu nào nói mục nào quan trọng hơn mục nào. Tiến độ vì vậy tính
  đều nhau cho tới khi người duyệt sửa.
- **Không phát hiện mâu thuẫn** giữa hai tài liệu cùng nói về một nghĩa vụ; bản nào được LLM chọn
  thì vào bộ.
