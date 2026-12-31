# Report eval RAG — 05/10/2026

## Kết luận

Đã chạy hoàn tất embedding, quét ngưỡng 0,15–0,50 (bước 0,05), truy xuất và
chấm đủ 16 câu test trên hai bộ 2.999/4.999 dòng. Kiểm tra đủ kết quả PASS;
13 kiểm thử eval và 3 kiểm thử kiểm tra nguồn của câu trả lời PASS.
Ngưỡng bên dưới là kết quả thử nghiệm dense cosine offline, chưa là ngưỡng
khuyến nghị cho PostgreSQL hybrid hoặc bằng chứng độ chính xác sản phẩm.

## Truy xuất: tập test độc lập với chọn ngưỡng

| Dòng | Bộ lọc | Ngưỡng calibration | Recall@3 | Precision@3 | MRR | Từ chối câu âm | QPS* | p95 ms* |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 2999 | scoped | 0.30 | 100.0% | 33.3% | 1.000 | 100.0% | 3.09 | 324.0 |
| 2999 | unscoped_ablation | 0.45 | 83.3% | 27.8% | 0.833 | 100.0% | 3.09 | 324.1 |
| 4999 | scoped | 0.30 | 100.0% | 33.3% | 1.000 | 100.0% | 3.09 | 324.1 |
| 4999 | unscoped_ablation | 0.45 | 83.3% | 27.8% | 0.833 | 100.0% | 3.09 | 324.1 |

*QPS và độ trễ là thời gian embedding chia bình quân theo batch cộng xếp hạng
trong RAM, không phải tốc độ web/API. Xem report.json để đọc cả 8 ngưỡng,
calibration/test, nguồn trả về và điểm từng câu.

## Sinh câu trả lời và chấm hồi quy

| Dòng | Câu test | Đúng đáp án* | Liên quan* | Có căn cứ* | Lỗi chấm |
|---:|---:|---:|---:|---:|---:|
| 2999 | 8 | 81.2% | 100.0% | 93.8% | 0 |
| 4999 | 8 | 81.2% | 100.0% | 93.8% | 0 |

*Điểm trung bình chuẩn hóa từ thang 0/1/2, không phải accuracy được người
xác minh. Cùng Llama 3.1 sinh và chấm có thiên lệch tương quan; cần người rà
lại câu trả lời và lý do chấm trong report.json, rồi dùng judge độc lập.
Hai câu âm mỗi bộ được chấm bằng quy tắc: trả đúng lời từ chối chuẩn và không
có nguồn. Các câu dương vẫn dùng LLM chấm. Tập test đã được xem khi sửa lỗi;
đây là hồi quy chẩn đoán, không còn là tập holdout chưa được xem cho sinh/chấm.
PASS kiểm tra thực thi chỉ xác nhận đủ kết quả hợp lệ, không ép điểm chất lượng.

### Phát hiện chất lượng cần xử lý

Lượt cũ (commit 8e726b2) từ chối sai 5/6 câu dương mỗi bộ, điểm correctness
chuẩn hóa 12,5%. Sau sửa hướng dẫn và cấu trúc câu trả lời, lượt mới không còn
các lời từ chối sai này; correctness đạt 81,25%, relevance 100%, faithfulness
93,75% theo giao thức chấm mới. Vẫn có câu thiếu chi tiết như bàn tiếp nhận,
điều kiện tự xác nhận hoặc loại quyền phần mềm. Đây chưa phải accuracy thực tế.

Cả hướng dẫn sinh và rubric chấm đã thay đổi; chênh lệch điểm không chỉ do model
trả lời tốt hơn. quality_baseline.json giữ đáp án và điểm cũ để đối chiếu.
report.json giữ câu trả lời, context, mã nguồn được chọn và raw_judge mới.
Không đổi đáp án chuẩn, corpus, bộ lọc hoặc ngưỡng để tăng điểm. Shared prompt
được dùng cho chat production; server vẫn kiểm tra ID nguồn trước khi gắn citation.
Chất lượng vẫn cần người rà soát và tập holdout mới trước khi công bố.

## Chiến thuật dữ liệu và giới hạn

Bộ nhỏ là tiền tố nội dung của bộ lớn, không nhân bản. Dòng là dòng văn bản
không rỗng sau trích xuất, không phải dòng JSON hoặc token. Phần nguồn cuối
có thể bị cắt ở ranh giới dòng. Có 17 câu dương với đáp án nguồn BX giả lập,
6 câu âm ngoài phạm vi; chia 15 calibration/8 test. Mốc hiệu lực cố định
2026-09-30. Model AITeamVN/Vietnamese_Embedding_v2, 1024 chiều, chunk 400 token,
overlap 60. Tài liệu Từ Dũ là dữ liệu nghiên cứu/nhiễu, không phải chính sách BX
đã duyệt. Bộ scoped lọc tổ chức/đối tượng/phạm vi; unscoped cố ý bỏ lọc.

Thiết kế phù hợp cho kiểm tra hồi quy ban đầu, chưa đủ để công bố accuracy
trên tài liệu thật. Cần bổ sung câu âm khó cùng chủ đề, câu đa nguồn, bản hết
hiệu lực, nguồn thật có người duyệt và đo API hybrid với cùng tập test.
Không chọn lại ngưỡng bằng điểm test hoặc tự sửa đáp án để nâng điểm.

## Lỗi Windows và cách chạy lại

Log Code Integrity lúc 22:05 ghi 3077/3033: DLL SciPy và SQLAlchemy không đạt
yêu cầu chữ ký App Control. Lần kiểm tra mới, cả SciPy/SQLAlchemy/Sentence
Transformers import được và tạo vector thật (1, 1024) PASS;
nguyên nhân Windows cho phép lại chưa được xác minh.
Không thay đổi chính sách bảo mật. Docker lỗi socket runtime cũ đã được sao lưu
và tạo lại; volume database được giữ. Dùng runner Docker để cố định môi trường.
Tham chiếu mã lỗi: https://learn.microsoft.com/en-us/windows/security/application-security/application-control/app-control-for-business/operations/event-id-explanations

```powershell
python -m scripts.run_rag_size_eval
python -m scripts.summarize_rag_size_eval
python -m pytest tests/test_rag_size_eval.py -q
```

Runner cần backend image đã build với INSTALL_LOCAL_EMBEDDINGS=true,
cache Hugging Face tại USERPROFILE/.cache/huggingface và Ollama llama3.1:latest.
Không commit vectors.npz. Hai corpus kèm theo chạy lại được khi không có
source_blocks.json. Lệnh summarize chỉ ghi report sau khi kiểm tra đầy đủ PASS.
