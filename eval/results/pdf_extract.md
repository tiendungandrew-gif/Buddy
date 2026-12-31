# PDF → Markdown so với đáp án (2026-10-17)

Tỷ lệ từ sai, giữ dấu / bỏ dấu. `python -m eval.pdf_extract.run` — cách đo xem docstring.

| Tài liệu | Trang | pypdf | pdfplumber | ocr | pipeline | Cách đọc | Cảnh báo |
| --- | --- | --- | --- | --- | --- | --- | --- |
| c02-noi-quy-ung-xu | 1 | 116.2% / 115.8% | 10.7% / 10.1% | 6.1% / 0.8% | 0.0% / 0.0% | parser | suspect_tokens, unmapped_glyphs, native_patched:50 |
| c02-noi-quy-ung-xu | 2 | 119.4% / 118.5% | 11.6% / 10.1% | 6.0% / 0.6% | 0.0% / 0.0% | parser | suspect_tokens, native_patched:60 |
| c02-noi-quy-ung-xu | 3 | 122.4% / 121.7% | 7.2% / 5.9% | 5.9% / 0.0% | 0.0% / 0.0% | parser | suspect_tokens, native_patched:11 |
| v03-dieu-duong-khoa-cap-cuu | 1 | 120.4% / 118.3% | 26.3% / 24.0% | 9.2% / 0.4% | 0.0% / 0.0% | parser | suspect_tokens, unmapped_glyphs, native_patched:91 |
| v03-dieu-duong-khoa-cap-cuu | 2 | 114.7% / 109.4% | 27.7% / 22.2% | 10.5% / 4.0% | 0.0% / 0.0% | parser | suspect_tokens, unmapped_glyphs, native_patched:94, borderless_table |
| v03-dieu-duong-khoa-cap-cuu | 3 | 119.5% / 117.7% | 20.7% / 18.6% | 11.7% / 3.3% | 0.0% / 0.0% | parser | suspect_tokens, native_patched:44, borderless_table |
| **Tổng** | | **118.2% / 116.1%** | **18.6% / 16.2%** | **8.3% / 1.6%** | **0.0% / 0.0%** | | |
