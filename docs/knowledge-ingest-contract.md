# Hợp đồng: luồng nhập tài liệu vào kho tri thức

Dành cho người đang làm phần **xử lý dữ liệu khi đưa tài liệu vào kho tri thức**. Tài liệu này mô
tả đúng những gì luồng đó phải ghi, để hai phần ghép được mà không phải sửa nhau.

Phía đọc đã làm xong và có test: `repositories/knowledge.list_active_documents` và
`scripts/extract_requirements.py --source db`.

## Ranh giới

```
  BẠN LÀM                                        ĐÃ CÓ
  ---------------------------------              -------------------------------------
  HR upload PDF/DOC/DOCX/MD               |
    + metadata (chủ đề, phạm vi,           |
      hiệu lực, phiên bản)                 |
         |                                 |
         v                                 |
  trích text -> chia đoạn -> embedding      |
         |                                 |
         v                                 |
  INSERT documents (status='staging')       |
  INSERT doc_chunks                         |
         |                                 |
         v  HR duyệt                        |
  UPDATE documents SET status='active'      |
  bản cũ cùng chủ đề -> 'superseded'        |
         |                                 |
         +---------------------------------> list_active_documents()
                                            |     |
                                            |     +-> extract_requirements --source db
                                            |     |     -> bộ yêu cầu bắt buộc (có câu trích)
                                            |     |
                                            |     +-> (sẵn) chat Buddy: retrieve_top_chunks()
```

Phía đọc **không** ghi gì vào `documents` / `doc_chunks`. Bạn sở hữu toàn bộ đường ghi.

## Những gì phía đọc dựa vào

`list_active_documents(session, topic_keys=..., scope=..., as_of=...)` lọc như sau. Mọi điều kiện
dưới đây là **hợp đồng**, phá là mất tài liệu một cách âm thầm:

| Điều kiện | Ý nghĩa với bạn |
|---|---|
| `documents.status = 'active'` | Tài liệu `staging` không bao giờ được đọc. Chỉ đổi sang `active` **sau khi** mọi `doc_chunks` của nó đã ghi xong, trong cùng một transaction nếu được |
| `effective_from <= as_of` và (`effective_to` NULL hoặc `>= as_of`) | `effective_from` là `NOT NULL`, phải điền thật, không đặt `now()` cho văn bản có hiệu lực từ trước |
| `topic_key` có trong bảng `topics` | FK. Chủ đề mới phải `INSERT INTO topics` trước |
| `scope` khớp hồ sơ | Xem mục dưới |
| Có **ít nhất một** `doc_chunks` | `JOIN`, nên tài liệu không có đoạn nào sẽ **không xuất hiện**. Tài liệu trích text thất bại nên để `status='failed'`, đừng để `active` mà rỗng |
| Text ghép từ `doc_chunks.content` theo `ord` | `ord` phải phản ánh thứ tự đọc của tài liệu. Dùng `ord` tăng dần, không trùng (đã có UNIQUE (document_id, ord)) |

### `scope` — quy ước khớp

`scope` là `jsonb`, mặc định `{}`. Khoá nào **không có** trong `scope` thì coi như áp dụng cho mọi
giá trị của khoá đó.

```jsonc
{}                                         // áp dụng cho tất cả
{"department": ["Khoa Nội"]}               // chỉ Khoa Nội
{"department": ["Khoa Nội", "Khoa Ngoại"]} // hai khoa
{"department": ["Khoa Nội"], "contract_type": ["intern"]}  // phải khớp CẢ HAI
```

- Giá trị phải là **mảng chuỗi**, kể cả khi chỉ có một phần tử. `{"department": "Khoa Nội"}` sẽ
  không khớp gì.
- Giá trị phải **trùng từng ký tự** với cột tương ứng của `employees` / Excel tuyển dụng:
  `"Khoa Nội"` khác `"khoa nội"` khác `"Khoa noi"`. Hiện chưa có lớp chuẩn hoá, nên đây là chỗ dễ
  mất tài liệu nhất. Nếu bạn cho HR gõ tự do thì nên cho chọn từ danh sách.
- Các khoá mà `retrieve_top_chunks` (chat) đang dùng: `department`, `branch`, `contract_type`,
  `level`. Nên dùng đúng bốn khoá này.

## Số chiều vector — đọc trước khi code

`doc_chunks.embedding` đang là **`vector(1536)`**, đúng cho OpenAI `text-embedding-3-small`.

Toàn hệ thống chỉ dùng OpenAI **`text-embedding-3-small`** (đặt ở `EMBEDDING_MODEL`); model local
`AITeamVN/Vietnamese_Embedding_v2` đã gỡ (cấu hình `local:…` bị từ chối ngay ở `pipeline/embed.py`).

- **Toàn văn tài liệu được gửi sang OpenAI** khi embed — cần chấp thuận của chủ dữ liệu.
- Phía ghi (`ingest`) và phía đọc (`retrieve_top_chunks`, `grounding.py`) **dùng cùng model**; mỗi
  dòng `doc_chunks` lưu `embedding_model` và truy xuất lọc theo nó, nên đoạn embed bằng model cũ không
  bị trộn — nhưng cũng không còn được tìm thấy cho tới khi nhập lại.

## Những cột phía đọc chưa dùng nhưng nên điền

- `uploaded_by` → `users(id)` của HR đã tải lên. Cần cho audit.
- `source_uri` → đường dẫn file gốc, để HR mở lại bản PDF.
- `superseded_by` → trỏ tới bản mới khi chuyển `superseded`. Đừng xoá bản cũ: lộ trình đã lập có
  thể còn trích dẫn nó.
- `changeset_id` → để trống ở bản đầu (changeset là P2).

## Đã bổ sung sau khi ghép (02/10/2026)

- `scope` nhận thêm khoá **`position`**: `{"position":["Điều dưỡng"],"department":["Khoa Nội"]}`.
  Nhờ vậy tài liệu riêng của một vị trí không lọt vào bộ yêu cầu của vị trí khác. Cả chat và phần
  rút trích đều khớp khoá này.
- `documents.synthetic` (mặc định `false`): tài liệu giả lập phải đặt `true` để giao diện gắn nhãn.
- Sàng prompt injection **ngay lúc nhập**: đoạn giống chỉ thị làm cả tài liệu bị từ chối.
- `topic_flags`: chủ đề chuyển `stale` khi nhập, về `ok` khi phát hành đợt.
- `audit_log.actor_kind` phải là `'user' | 'agent' | 'system'` — `'hr'` vi phạm CHECK.

## Chưa có, cần quyết

1. ~~Không có cột `synthetic`~~ — đã thêm. Kho mô phỏng có cờ này và giao diện duyệt lộ trình hiện nhãn
   *"Giả lập — không phải quy định thật"* dựa vào nó. Tài liệu thật HR tải lên không giả lập, nên
   nếu sau này bộ yêu cầu lấy từ kho thật thì cần thêm `documents.synthetic boolean NOT NULL
   DEFAULT false` để nhãn không hiện sai. Mình chưa thêm vì chưa biết bạn có đưa dữ liệu giả lập vào
   kho thật hay không.
2. **Cờ `stale`** (PRD FR-8.3): bảng `topic_flags` đã có sẵn, chưa ai ghi. Khi bắt đầu xử lý một
   chủ đề thì nên `INSERT ... ON CONFLICT` đặt `state='stale'`, xong thì về `'ok'`.
3. **Sàng prompt injection.** `security.injection_reason()` đã có và `grounding.py` đã dùng lúc
   đọc. Nên sàng ngay **lúc nhập** và ghi `audit_log` qua
   `repositories/knowledge.record_prompt_injection`, để đoạn xấu không vào kho ngay từ đầu.

## Kiểm tra bạn đã ghép đúng

```bash
# 1. Test hợp đồng (chạy trên DB tạm, tự dọn)
P145_TEST_DATABASE_URL=postgresql://p145:p145@localhost:5433/<db-tạm> \
  pytest tests/test_knowledge_documents_postgres.py -q

# 2. Rút trích bộ yêu cầu từ kho bạn vừa nhập — không cần file JSONL nào
python -m scripts.extract_requirements extract --source db \
  --name "Điều dưỡng · Khoa Nội" --audience nurse \
  --position "Điều dưỡng" --department "Khoa Nội" --as-of 2026-10-01

# 3. Đọc lại db/requirements/nurse.json, điền reviewed_by, rồi nạp
python -m scripts.extract_requirements load --input db/requirements/nurse.json
```

Bước 2 trả `{"status": "no_documents"}` nghĩa là bộ lọc ở trên không khớp gì: kiểm `status`,
`effective_from`, `topic_key`, `scope`, và tài liệu có đoạn nào chưa.

Xem thêm [docs/requirement-sets.md](requirement-sets.md) cho phần sau của luồng, và
[docs/research-rag.md](research-rag.md) cho kho mô phỏng (tách riêng, không liên quan đường ghi này).
