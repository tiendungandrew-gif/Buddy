# Bằng chứng quy trình trong lộ trình — kết quả chạy thật

Change `bx-simulation-rag-for-plans`, tasks 7.1 và 7.2. Lần chạy ghi ở đây dùng MiniLM;
**`plan_evidence.json` hiện là số liệu của lần chạy lại sau khi đổi model** — xem mục cuối.

- Embedding: `local:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 chiều)
- LLM: OpenCode Go `deepseek-v4-pro`
- DB: Postgres cục bộ, DB tạm `p145_bx` đã `alembic upgrade head`, seed BX và nạp `onboarding-v1` (16 đoạn)
- Toàn bộ corpus là **giả lập** (Bệnh viện X), không phải quy định thật.

## 7.1 Mỗi yêu cầu điều dưỡng có tài liệu đỡ

Truy vấn là tiêu đề của từng yêu cầu, với vai trò `nurse`, hồ sơ `{department:[NOI]}` và danh sách
trắng 6 chủ đề. Lấy top 3.

| Yêu cầu | Tài liệu mong đợi | Top 3 | Đỡ? |
|---|---|---|---|
| read-rules | BX-VERIFY | BX-VERIFY | ✓ |
| meet-mentor | BX-START | BX-VERIFY, BX-START, BX-PLAN | ✓ |
| safety-course | BX-TRAINING / BX-VERIFY | BX-TRAINING, BX-VERIFY, BX-PLAN | ✓ |
| practice-account | BX-ACCESS | BX-PLAN, BX-ACCESS, BX-VERIFY | ✓ |
| practice-signoff | BX-VERIFY | BX-VERIFY, BX-PLAN, BX-TRAINING | ✓ |
| final-review | BX-REVIEW | BX-REVIEW | ✓ |

**6/6.** Có 2 truy vấn mà tài liệu đúng chỉ đứng thứ 2. Điều này không ảnh hưởng tới lộ trình, vì
`gather` gộp top 3 của mọi truy vấn.

## 7.2 Lô 3 dòng với LLM thật

| Dòng | Vị trí / HĐ | Tắt cờ: số mục | Bật cờ: số mục | Mục có trích dẫn | `evidence_not_found` | Ngoài danh sách trắng |
|---|---|---|---|---|---|---|
| Trần Thị Mai (có CV) | Điều dưỡng / probation | 10 | 10 | **10** | 0 | 0 |
| Lê Văn Tập (không CV) | Điều dưỡng / intern | 9 | 11 | **11** | 0 | 0 |
| Đỗ Bác Sĩ (không CV) | Bác sĩ / probation (bộ mặc định) | 11 | 20 | **0** | 0 | 0 |

- Bác sĩ có 0 trích dẫn, đúng thiết kế: vị trí này không ánh xạ ra vai trò nên không truy xuất.
- Hợp đồng intern vẫn được coi là `nurse` và vẫn nhận bằng chứng.
- Mọi trích dẫn đều có `synthetic=true`.
- Không có log `plan_evidence_unavailable` hay lỗi tokenizer. Lần chạy trước bị lỗi "Already
  borrowed" khi các dòng chạy song song; đã sửa bằng `_MODEL_LOCK` trong `local_embeddings.py`.
- Số mục của Bác sĩ nhảy từ 11 lên 20 dù không có bằng chứng. Đây là dao động của LLM giữa hai lần
  sinh, không phải do cờ, nhưng cho thấy độ dài lộ trình chưa ổn định.

**Thời gian** (cả lô, 3 dòng chạy song song, chỉ 1 lần đo): tắt cờ **81.9 s**, bật cờ **137.0 s**
(+55 s). Phần tăng thêm gồm lần nạp MiniLM đầu tiên trong tiến trình, khoảng 7 truy vấn embedding
mỗi dòng (chạy tuần tự vì có lock), và prompt dài hơn do có `bang_chung`. Một lần đo chưa đủ để tách
riêng từng phần.

## Chấm tay 10 trích dẫn

Mỗi mục được so với nguyên văn của tài liệu mà nó trích.
Đúng = mọi ý trong mô tả đều có trong tài liệu hoặc suy ra được từ CV/Excel.
Một phần = đúng tài liệu nhưng thêm hoặc áp sai một ý.

| # | Người · mục | Tài liệu | Kết quả | Ghi chú |
|---|---|---|---|---|
| 1 | Mai · Đọc nội quy | BX-VERIFY | Một phần | "Tự xác nhận đã đọc" là đúng. Nhưng câu "gửi minh chứng để chuyển sang chờ xác nhận" là quy tắc chung, áp vào đây làm thừa một bước |
| 2 | Mai · Gặp người hướng dẫn | BX-START | Đúng | Bàn A, 08:00, SIM-HR, mã tiếp nhận, trình tự phân công |
| 3 | Mai · Khóa đào tạo an toàn | BX-VERIFY | Đúng | Kết quả lấy từ hệ thống học tập; không tự công nhận qua trắc nghiệm |
| 4 | Mai · Nhận tài khoản thực hành | BX-ACCESS | Một phần | Các trường, người duyệt và SIM-IT đều đúng. Nhưng câu "xác nhận trước khi trợ lý gửi yêu cầu thật" là quy tắc dành cho trợ lý, bị chép vào việc của nhân viên |
| 5 | Mai · Hướng dẫn sử dụng HIS-SANDBOX | BX-PLAN | Đúng | BX-PLAN có "hướng dẫn tài khoản thực hành". Mục này được thêm vì CV ghi "chưa dùng HIS" |
| 6 | Mai · Xác nhận thực hành | BX-VERIFY | Đúng | |
| 7 | Mai · Đánh giá cuối đợt | BX-REVIEW | Đúng | Mốc 90 ngày, các nội dung cần ghi nhận, người xác nhận |
| 8 | Tập · Chuẩn bị hồ sơ ngày đầu | BX-START | Một phần | "Trước ngày bắt đầu 2 ngày" không có trong tài liệu; phần còn lại đúng |
| 9 | Tập · Xem trước danh mục an toàn | BX-TRAINING | Đúng | Bốn chủ đề; tài liệu Bộ Y tế 2012 chỉ dùng làm nguồn nghiên cứu |
| 10 | Tập · Nhận tài khoản thực hành | BX-ACCESS | Đúng | Có phân biệt approved và fulfilled |

**7 đúng, 3 một phần, 0 sai tài liệu.** Không có trích dẫn nào trỏ tới tài liệu không liên quan.

Lỗi hay gặp:
- **Chép quy tắc dành cho trợ lý** (BX-ACCESS, BX-TRAINING có câu "trợ lý …") vào mô tả việc của
  nhân viên. Cách sửa rẻ: thêm vào quy tắc 6 câu "bỏ các câu nói về trợ lý".
- **Áp quy tắc chung vào mọi mục cùng tài liệu**, ví dụ "gửi minh chứng" được áp cả vào việc đọc nội
  quy.
- **Tự thêm mốc thời gian** không có trong tài liệu. Hạn thật vẫn do `build_draft` tính theo bộ yêu
  cầu, nên con số này chỉ nằm trong văn mô tả.

Giới hạn: chỉ 1 lần chạy và 2 người có bằng chứng. Người chấm cũng chính là người viết pipeline.

---

## Chạy lại sau khi đổi sang Vietnamese_Embedding_v2 (01/10/2026)

- Embedding: `local:AITeamVN/Vietnamese_Embedding_v2` (1024 chiều, cửa sổ 2048 token)
- DB tạm `p145_manual`, cùng corpus 16 đoạn, cùng LLM `deepseek-v4-pro`

**7.1 — vẫn 6/6 yêu cầu có tài liệu đỡ**, và lần này tài liệu đúng đứng **hạng 1 ở cả 6 truy vấn**
(trước đó 2 truy vấn chỉ xếp hạng 2):

| Yêu cầu | Top 3 |
|---|---|
| read-rules | **BX-VERIFY**, BX-PLAN, BX-TRAINING |
| meet-mentor | **BX-START**, BX-TRAINING, BX-PLAN |
| safety-course | **BX-TRAINING**, BX-VERIFY, BX-REVIEW |
| practice-account | BX-PLAN, **BX-ACCESS**, BX-VERIFY |
| practice-signoff | **BX-VERIFY**, BX-PLAN, BX-TRAINING |
| final-review | **BX-REVIEW**, BX-VERIFY, BX-PLAN |

**7.2 — lô 3 dòng:** Trần Thị Mai (có CV) 11 mục, **11 mục có trích dẫn**, 0 `evidence_not_found`,
0 đoạn ngoài danh sách trắng. Thời gian cả lô: tắt cờ 140,3 s, bật cờ 130,9 s (chênh lệch nằm
trong dao động của LLM, không còn thấy chi phí của RAG).

Hai dòng không có CV (Lê Văn Tập, Đỗ Bác Sĩ) có **0 mục trích dẫn** trong lần này, khác lần trước.
Nguyên nhân **không phải** đổi model: `personalize.plan_for_item` đã được sửa để **không gọi agent
khi không có CV** (cờ `not_personalized`), nên hai dòng đó chỉ còn các yêu cầu bắt buộc và không có
mục nào do agent sinh để trích dẫn. Hệ quả: hiện chỉ dòng **có CV** mới nhận được bằng chứng.

**Ngưỡng cosine:** lần chạy đầu với model mới bị recall@3 tụt còn 16/17 vì ngưỡng cứng 0.35;
bge-m3 cho điểm thấp hơn MiniLM (đáp án đúng ở 0.296–0.512). Ngưỡng đã chuyển thành thuộc tính của
model (`similarity_floor`: local 0.2, OpenAI 0.35) và recall@3 trở lại **17/17**.

Chưa chấm tay lại 10 trích dẫn cho lần chạy này.
