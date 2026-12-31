# Kho RAG nghiên cứu

Kho `research_rag_*` tách khỏi kho vận hành `documents`/`doc_chunks`. Chat Buddy, lộ trình
và bộ yêu cầu bắt buộc chỉ dùng tài liệu HR tải lên và phát hành trong kho vận hành.
Repository không còn phát hành bộ tài liệu mô phỏng BX.

CLI `scripts.research_rag` vẫn nhận corpus JSONL do người chạy cung cấp để nghiên cứu hoặc
kiểm tra thuật toán. Bản ghi nghiên cứu cần metadata nguồn, tổ chức, trạng thái duyệt và
`operational_enabled: false`; `corpus.prepare` kiểm tra trước khi nạp.

```bash
python -m scripts.research_rag prepare --namespace research --input /path/to/research.jsonl
python -m scripts.research_rag ingest --namespace research --collection research-v1 --input /path/to/research.jsonl
python -m scripts.research_rag query --namespace research --collection research-v1 \
  --organization "Tên tổ chức nguồn" --audience HR "Câu hỏi cần tra cứu"
```

`prepare` không cần DB; `ingest` và `query` cần PostgreSQL đã migrate và model embedding
đang cấu hình. Một collection là một snapshot đầy đủ: nạp lại thay các đoạn cũ trong chính
collection đó. Dữ liệu ở namespace `research` không trở thành quy định vận hành.

Muốn đánh giá corpus mô phỏng riêng, cung cấp tệp ngoài repository:

```bash
python -m scripts.evaluate_research_rag \
  --input /path/to/corpus.jsonl \
  --profiles /path/to/profiles.json \
  --golden /path/to/golden.jsonl
```

Bộ kiểm tra logic RAG chạy bằng `pytest tests/test_research_rag.py -q`; dữ liệu nhỏ của test
được tạo trong thư mục tạm, không có bộ tài liệu mô phỏng đóng gói cùng ứng dụng.
