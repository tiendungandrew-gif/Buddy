# PDF → Markdown so với đáp án (2026-10-17)

Tỷ lệ từ sai, giữ dấu / bỏ dấu. `python -m eval.pdf_extract.run` — cách đo xem docstring.

| Tài liệu | Trang | pypdf | pdfplumber | ocr | pipeline | Cách đọc | Cảnh báo |
| --- | --- | --- | --- | --- | --- | --- | --- |
| c02-noi-quy-ung-xu | 1 | 116.2% / 115.8% | 10.7% / 10.1% | 9.3% / 4.3% | 12.0% / 7.3% | ocr | suspect_tokens, fragmented_words, reading_order_suspect, native_text_garbled |
| c02-noi-quy-ung-xu | 2 | 119.4% / 118.5% | 11.6% / 10.1% | 21.5% / 16.2% | 21.5% / 16.2% | ocr | suspect_tokens, fragmented_words, reading_order_suspect, native_text_garbled |
| c02-noi-quy-ung-xu | 3 | 122.4% / 121.7% | 7.2% / 5.9% | 5.9% / 0.0% | 5.9% / 0.0% | ocr | suspect_tokens, fragmented_words, reading_order_suspect, native_text_garbled |
| v03-dieu-duong-khoa-cap-cuu | 1 | 120.4% / 118.3% | 26.3% / 24.0% | 9.2% / 0.4% | 12.6% / 3.7% | ocr | suspect_tokens, fragmented_words, reading_order_suspect, native_text_garbled |
| v03-dieu-duong-khoa-cap-cuu | 2 | 114.7% / 109.4% | 27.7% / 22.2% | 26.7% / 21.3% | 26.7% / 21.3% | ocr | suspect_tokens, fragmented_words, reading_order_suspect, native_text_garbled |
| v03-dieu-duong-khoa-cap-cuu | 3 | 119.5% / 117.7% | 20.7% / 18.6% | 11.7% / 3.3% | 11.7% / 3.3% | ocr | suspect_tokens, fragmented_words, reading_order_suspect, native_text_garbled |
| **Tổng** | | **118.2% / 116.1%** | **18.6% / 16.2%** | **15.5% / 9.2%** | **16.7% / 10.4%** | | |
