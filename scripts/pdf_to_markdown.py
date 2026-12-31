"""PDF -> Markdown trung gian (+ chunk JSON tùy chọn).

`python scripts/pdf_to_markdown.py input.pdf [-o out.md] [--chunks]`

Chạy pipeline PDF 5 bước của kho tri thức ngay dưới local: kiểm tra từng trang,
chọn parser/OCR/kết hợp, kiểm chất lượng, ráp Markdown giữ số trang, tiêu đề,
nguồn. In báo cáo từng trang ra terminal và ghi file .md để mở ra đối chiếu
trước khi chunking/nhập kho. `--chunks` ghi thêm .chunks.json bằng đúng chunker
của ingest (theo cấu trúc: mục, trang, bảng; trần 400 tokens) để xem chunk sẽ vào kho ra sao.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

try:
    from backend.services.pipeline.chunk import chunk_markdown, token_count
    from backend.services.pipeline.extract import extract_pdf_markdown
except ModuleNotFoundError as exc:
    print(
        "Thiếu module 'backend': hãy chạy bằng Python của dự án (.venv) từ thư mục repo, "
        "ví dụ `.venv/bin/python scripts/pdf_to_markdown.py file.pdf`. "
        f"({exc})",
        file=sys.stderr,
    )
    raise SystemExit(3)


CHUNK_MAX_TOKENS = 400  # đồng bộ với knowledge.ingest


def main() -> int:
    parser = argparse.ArgumentParser(description="Chạy pipeline PDF 5 bước, xuất Markdown trung gian.")
    parser.add_argument("input", help="Đường dẫn tệp PDF gốc (không bị chỉnh sửa)")
    parser.add_argument("-o", "--out", default=None, help="Đường dẫn file .md (mặc định: cạnh PDF, cùng tên)")
    parser.add_argument("--chunks", action="store_true",
                        help="Ghi thêm .chunks.json bằng chunker của ingest để xem chunk vào kho")
    parser.add_argument("--proofread", action="store_true",
                        help="Cho LLM sửa dấu các trang OCR (cần OPENAI_API_KEY, giống lúc nhập kho)")
    args = parser.parse_args()

    source = Path(args.input)
    if not source.is_file():
        print(f"Không thấy tệp: {source}", file=sys.stderr)
        return 1
    try:
        doc = extract_pdf_markdown(source.read_bytes(), source.name, proofread=args.proofread)
    except Exception as exc:
        print(f"Lỗi: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    out = Path(args.out) if args.out else source.with_suffix(".md")
    out.write_text(doc.markdown + "\n", encoding="utf-8")

    kinds: dict[str, int] = {}
    print(f"{'trang':>5}  {'cách đọc':<7}  {'chữ':>6}  cảnh báo")
    for page in doc.pages:
        kinds[page.kind] = kinds.get(page.kind, 0) + 1
        warnings = ",".join(page.warnings) if page.warnings else "-"
        print(f"{page.index + 1:>5}  {page.kind:<7}  {page.chars:>6}  {warnings}")
    summary = ", ".join(f"{kind}: {count}" for kind, count in sorted(kinds.items()))
    print(f"\n{len(doc.pages)} trang ({summary}) → {out}")
    if args.chunks:
        chunks = [
            {"ord": i, "section": c.section, "pages": c.page_label, "content_tokens": token_count(c.content),
             "content": c.content}
            for i, c in enumerate(chunk_markdown(doc.markdown, max_tokens=CHUNK_MAX_TOKENS))
        ]
        chunks_path = out.with_name(out.stem + ".chunks.json")
        chunks_path.write_text(json.dumps({
            "source": source.name,
            "chunker": {"kind": "structure-aware", "max_tokens": CHUNK_MAX_TOKENS, "tokenizer": "cl100k_base"},
            "chunks": chunks,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{len(chunks)} chunks → {chunks_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
