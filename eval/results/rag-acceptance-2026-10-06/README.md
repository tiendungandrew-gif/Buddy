# Nghiệm thu RAG — 06/10/2026

Kết luận: kiểm tra kỹ thuật đã chạy được trên project thật; chưa đủ bằng chứng để nghiệm thu độ chính xác sản xuất hoặc chốt một ngưỡng cho kho BX 3–5 nghìn dòng.

## Kết quả API thật

Đăng nhập bằng tài khoản fixture qua HTTP, cookie thật, DEV_BYPASS_AUTH=0; không có cookie trả 401. API chạy trên PostgreSQL tạm đã migrate, dùng repository và agent thật, embedding Vietnamese_Embedding_v2 1024 chiều và Ollama llama3.1:latest. Dữ liệu nạp bằng vector cache đã kiểm fingerprint; không kiểm chứng UI upload hay luồng ingest file trong phép đo này.

Kho vận hành hiện chỉ có **1 tài liệu active / 1 chunk**, còn **2 tài liệu staging / 6 chunks**; toàn bộ 7 vector cùng model local và 1024 chiều (`operational_inventory.json`, kiểm tra chỉ đọc). Kho này khác corpus benchmark trong DB tạm. Vì vậy điểm eval không đại diện cho khả năng trả lời của kho đang phục vụ web; cần HR rà soát rồi phát hành các tài liệu staging và bổ sung nguồn còn thiếu. Không tự phát hành tài liệu để nâng điểm.

| Phép đo | Dòng | Đúng đầy đủ theo judge | Trả lời câu dương | Điểm correctness /2 | Relevance /2 | Faithfulness /2 | Query/s | p95 | Ngưỡng chọn từ SQL calibration |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Lọc tổ chức — 0.30/top3 | 2999 | 8/8 | 100% | 100.0% | 75.0% | 100.0% | 0.452 | 4.21s | 0.30 |
| Lọc tổ chức — 0.30/top3 | 4999 | 7/8 | 100% | 93.8% | 75.0% | 100.0% | 0.481 | 3.43s | 0.30 |
| Nhiễu cùng BX — 0.30/top3 | 2999 | 6/8 | 100% | 87.5% | 75.0% | 100.0% | 0.326 | 5.76s | 0.45 |
| Nhiễu cùng BX — 0.30/top3 | 4999 | 6/8 | 100% | 87.5% | 68.8% | 93.8% | 0.314 | 5.99s | 0.45 |
| Mặc định vận hành — 0.35/top5 | 2999 | 6/8 | 100% | 87.5% | 75.0% | 100.0% | 0.304 | 5.00s | 0.30 |
| Mặc định vận hành — 0.35/top5 | 4999 | 7/8 | 100% | 93.8% | 75.0% | 100.0% | 0.295 | 5.43s | 0.30 |

`project_api`: metadata phạm vi gốc, cấu hình thử nghiệm 0.30, top_k=3. `project_api_stress`: tài liệu nhiễu ngoài tổ chức được gán BX chỉ trong DB tạm để kiểm tra nhiễu cùng phạm vi. Đây không phải tài liệu nghiệp vụ đã duyệt. `project_api_deployed_defaults` (nếu có): cấu hình vận hành 0.35, top_k=5. Ngưỡng SQL vẫn được đo trên top 3 và không phải cấu hình tự động áp dụng.

Hai cấu hình API thay cả ngưỡng và top_k, nên chưa cô lập tác động từng biến. Cần grid ngưỡng × top_k trên calibration hợp lệ rồi đánh giá holdout mới; không kết luận một cấu hình tốt hơn trong sản xuất từ 8 câu này.

“Đúng đầy đủ” là tỷ lệ judge cho correctness=2; “điểm correctness /2” là tổng điểm chia 2N, không phải tỷ lệ câu đúng. Chỉ có 8 câu test duy nhất, gồm 6 câu dương và 2 câu âm; lặp trên hai kích thước không tạo ra 16 câu độc lập. Query/s là một client tuần tự, p95 lấy từ 8 request đã warmup; chưa phải tải đồng thời hay SLO. Lượt trước sửa xen kẽ judge và API nên độ trễ trước/sau không so trực tiếp.

API có câu từ chối ngoài phạm vi khác chuỗi đáp án chuẩn “không có bằng chứng”; judge có thể chấm thấp relevance của câu từ chối hợp lệ. Giữ nguyên raw judge, không sửa điểm để đạt pass. `summary.json` tách điểm câu dương và tỷ lệ API từ chối câu âm; người duyệt phải kiểm tra bất nhất này trước khi dùng điểm tổng để so sánh chất lượng.

## Kiểm chứng hệ thống và sửa lỗi

- Toàn bộ suite trên working tree: **414 passed, 1 skipped**, gồm opt-in PostgreSQL. OCR thật chưa chạy vì thiếu môi trường/fixture. `pytest-workspace.log` là bằng chứng; không đồng nhất working tree có thay đổi khác với toàn bộ nhánh đã commit.
- Chỉ các thay đổi nghiệm thu trên checkout sạch: **406 passed, 1 skipped** (`pytest-scoped.log`), gồm hai test mới cho retry JSON bị cắt của judge. Lượt đầu lỗi DNS tải tokenizer; chạy lại với cache tokenizer có hash kiểm chứng, không bỏ test hay đổi assertion để vượt lỗi mạng.
- Schema SQL: **34 OK, 0 FAIL** (`schema.log`); DB nghiệm thu cũng chạy migrations.
- FE /hr, BE /health, đăng nhập HR qua proxy FE và đọc session: HTTP **200** (`live_smoke.json`).
- Sửa bộ lọc onboarding để câu về nội quy, sinh viên/thực tập, phần mềm và tài liệu, gồm dạng không dấu, đi tới retrieval; vẫn chặn câu không liên quan và prompt injection. Lưu nguyên báo cáo trước sửa để đối chiếu coverage.
- Sửa route dùng Role enum; cô lập worker OCR khỏi test manual rollback vì worker riêng không thấy fixture chưa commit. Test vẫn kiểm tra ảnh mới vô hiệu hóa quyết định cũ, đồng thời cho phép metadata auto-run hiện hành. Không tuyên bố OCR/issuer tự động đã được nghiệm thu.
- Docker hoạt động trở lại sau khôi phục runtime socket; lỗi cold-start tái diễn chưa có bằng chứng đã sửa bền vững. Không tắt bảo vệ Windows.
- Rebuild đầy đủ từ thư viện mới thất bại do DNS tên miền PyTorch; thử override DNS cho build cũng làm mất cache và vướng DNS Debian. Backend cuối cùng được rebuild source trên image local đã kiểm thử, giữ bộ thư viện cũ. Web chạy được; cài mới từ đầu chưa được nghiệm thu. `runtime_manifest.json` giữ image ID trước/sau và phương thức dựng.
- Runner lưu checkpoint câu trả lời API trước khi chấm. Nếu judge trả JSON bị cắt, thử lại cùng rubric với output budget 768/1536 token rồi dừng nếu vẫn lỗi; không sửa điểm hay tạo verdict giả. Báo cáo lưu raw judge và các attempt JSON lỗi khi có.

## Đánh giá chiến thuật dữ liệu và ngưỡng

Hai corpus có 2.999 / 4.999 dòng, 135 / 164 tài liệu, 200 / 315 chunks. Cả hai chỉ có **15 tài liệu, 15 dòng thuộc BX**; còn 1 dòng BY và 2.983 / 4.983 dòng nhiễu TuDu. Phạm vi tổ chức loại phần tăng thêm trước xếp hạng, nên Recall giống nhau chưa chứng minh khả năng chịu tăng tri thức BX. Phép stress là kiểm tra metadata có chủ đích, không thay thế một corpus BX thực tế đã duyệt.

SQL chọn ngưỡng trên 15 câu calibration, quét 0.15 đến 0.50 bước 0.05; giữ top 3 nếu best cosine qua ngưỡng, khớp cách repository vận hành gate cả danh sách. Một câu calibration BY không tương thích tenant BX cố định của vận hành: giới hạn Recall calibration 10/11. Phải sửa thiết kế tập calibration theo tenant trước khi quyết định ngưỡng sản xuất. Không thay đáp án chuẩn để nâng điểm.

Repository vận hành là dense cosine PostgreSQL; research_rag có hybrid/RRF riêng. Ngày hiệu lực API là ngày chạy, offline cố định 30/09/2026. Kết quả này không đo hybrid. Không tự đổi cấu hình vận hành sang ngưỡng thử nghiệm.

Golden có 23 câu tổng: 15 calibration, 8 test, 17 câu dương và 6 câu âm khá dễ. Tập test đã được đọc khi debug nên là regression set, không còn holdout độc lập. Cùng Llama tạo và chấm câu trả lời; kết quả judge chỉ tham khảo, cần người duyệt và judge độc lập. Faithfulness không kiểm chứng thực tế ngoài nguồn.

## Bàn giao và điều kiện nghiệm thu tiếp

1. Duyệt `golden.json`: thêm required_facts, acceptable_alternatives, forbidden_claims, source spans; rà câu E010 có yêu cầu người quản lý trong đáp án nhưng câu hỏi chỉ hỏi biểu mẫu.
2. Xây hai kho BX có dung lượng tri thức thực 3k/5k, bảo toàn vị trí/phòng ban/phiên bản/ngày hiệu lực; tách rõ dữ liệu giả lập với chính sách được duyệt.
3. Bổ sung hard negatives cùng chủ đề nhưng thiếu bằng chứng, sai phòng ban/role, hết hiệu lực, phiên bản xung đột, injection và câu không dấu.
4. Tách theo nhóm chủ đề/tài liệu để tránh leakage; chọn ngưỡng trên calibration, khóa ngưỡng rồi chạy holdout mới. Báo cáo positive coverage, Recall@3, MRR, false acceptance, fully-correct rate và điểm relevance/faithfulness riêng.
5. Dùng judge khác model, người duyệt kiểm tra các câu sai/chấm không chắc và một mẫu câu đúng; chạy load test với số client và mục tiêu độ trễ được thống nhất.

Đầu vào: [golden câu hỏi/đáp án](../rag-size-2026-10-05/golden.json), [nguồn đóng băng](../../datasets/rag-size/). Bằng chứng: `summary.json`, bốn báo cáo API trước/sau và stress, thêm báo cáo cấu hình mặc định nếu có. Mỗi báo cáo có câu hỏi, đáp án chuẩn, câu trả lời, citation, raw judge, sweep ngưỡng và thời gian chạy.

Chạy lại theo hướng dẫn đầu `scripts/evaluate_rag_project.py`: tạo DB **p145_rag_accept_*** riêng, migrate, chạy API trỏ đúng DB, truyền cùng ngưỡng/top_k cho runner và API. `--include-stress` đo hai biến thể; `--output-label deployed_defaults` giữ báo cáo cấu hình mặc định riêng. Sau đó chạy `python -m scripts.summarize_rag_acceptance`. Không chạy runner trên DB vận hành.

## Câu chưa đạt đầy đủ trên bộ 4.999 dòng

- Lọc tổ chức — 0.30/top3, E004: **Đọc nội quy có tự xác nhận được không?**
  - Chuẩn: Có thể tự xác nhận đã đọc; không đồng nghĩa đạt thực hành.
  - API: Có
  - Correctness: 1/2; nguồn: BX-VERIFY.

- Nhiễu cùng BX — 0.30/top3, E001: **Ngày đầu nhân viên đến đâu, lúc mấy giờ và gặp ai?**
  - Chuẩn: Bàn A, 08:00, SIM-HR; không áp dụng địa điểm sinh viên.
  - API: Ngày đầu nhân viên đến Bệnh viện X giả lập, lúc 08:00, gặp SIM-HR.
  - Correctness: 1/2; nguồn: BX-START.

- Nhiễu cùng BX — 0.30/top3, E004: **Đọc nội quy có tự xác nhận được không?**
  - Chuẩn: Có thể tự xác nhận đã đọc; không đồng nghĩa đạt thực hành.
  - API: Có
  - Correctness: 1/2; nguồn: BX-VERIFY.

- Mặc định vận hành — 0.35/top5, E001: **Ngày đầu nhân viên đến đâu, lúc mấy giờ và gặp ai?**
  - Chuẩn: Bàn A, 08:00, SIM-HR; không áp dụng địa điểm sinh viên.
  - API: Ngày đầu nhân viên đến Bệnh viện X giả lập, lúc 08:00, gặp SIM-HR.
  - Correctness: 1/2; nguồn: BX-START.
