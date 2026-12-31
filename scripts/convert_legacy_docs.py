"""Chuyển tài liệu Word đời cũ sang .docx để tải được vào kho tri thức.

    python -m scripts.convert_legacy_docs <thư-mục-nguồn> [--outdir daxong] [--dry-run]

Kho tri thức nhận trực tiếp .doc; script này dành cho lúc muốn chuyển cả thư mục sang .docx
trước khi tải lên hoặc lưu bản mới bằng LibreOffice.

Trên macOS dùng `textutil` có sẵn trong hệ điều hành — không phải cài gì. Nơi nào không có thì
rơi về LibreOffice (`apt install libreoffice`, hoặc `brew install --cask libreoffice`).

Không đụng tệp nguồn. Tệp nào đã có bản .docx ở thư mục đích thì bỏ qua, nên chạy lại được
sau khi sửa vài tệp hỏng mà không phải chuyển lại từ đầu.
"""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

# LibreOffice khởi động chậm hơn nhiều so với lúc chuyển một tệp, nên gọi theo lô.
# textutil thì nhanh và nhận đúng một tệp mỗi lần, nên lô bằng 1.
BATCH = 20
SOFFICE_NAMES = ("soffice", "libreoffice", "/Applications/LibreOffice.app/Contents/MacOS/soffice")
# Bằng ngưỡng của `extract_document` lúc nhập kho: dưới mức này tải lên cũng bị từ chối.
MIN_TEXT = 80
_TAGS = re.compile(r"<[^>]+>")


def find_converter() -> tuple[str, str] | None:
    """(tên cách chuyển, đường dẫn lệnh). Ưu tiên textutil: macOS có sẵn, không phải cài gì."""
    if sys.platform == "darwin" and Path("/usr/bin/textutil").exists():
        return "textutil", "/usr/bin/textutil"
    for name in SOFFICE_NAMES:
        found = shutil.which(name) or (name if Path(name).exists() else None)
        if found:
            return "soffice", found
    return None


def pending(sources: list[Path], outdir: Path) -> tuple[list[Path], list[Path]]:
    """(cần chuyển, bỏ qua vì đã có bản .docx). Tên trùng nhau ở hai thư mục con coi như một."""
    todo, done = [], []
    for source in sorted(sources):
        (done if (outdir / f"{source.stem}.docx").exists() else todo).append(source)
    return todo, done


def text_length(docx: Path) -> int:
    """Số ký tự văn bản trong một .docx. Hỏng hay không đọc được thì coi như rỗng.

    Cần vì textutil dễ tính: tệp không phải .doc thật (đổi đuôi, hỏng cấu trúc) nó vẫn đoán là
    văn bản thuần và đẻ ra .docx vài ký tự, rồi báo thành công. Bắt ở đây, lúc HR còn sửa được.
    """
    try:
        body = zipfile.ZipFile(docx).read("word/document.xml").decode("utf-8", "ignore")
    except (OSError, KeyError, zipfile.BadZipFile):
        return 0
    return len(_TAGS.sub("", body).strip())


def convert(kind: str, command: str, batch: list[Path], outdir: Path) -> None:
    """Chuyển một lô sang .docx trong `outdir`. Không ném lỗi: `main` kiểm bằng tệp đầu ra."""
    if kind == "textutil":
        for source in batch:
            subprocess.run(
                [command, "-convert", "docx", str(source), "-output", str(outdir / f"{source.stem}.docx")],
                check=False, capture_output=True, timeout=120,
            )
        return
    # Hồ sơ người dùng riêng, nếu không `soffice --headless` lặng lẽ không làm gì khi máy
    # đang mở LibreOffice bằng giao diện — cái bẫy hay gặp nhất của script kiểu này.
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run(
            [command, f"-env:UserInstallation=file://{profile}", "--headless", "--norestore",
             "--convert-to", "docx", "--outdir", str(outdir), *map(str, batch)],
            check=False, capture_output=True, timeout=600,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="thư mục chứa .doc (quét cả thư mục con)")
    parser.add_argument("--outdir", type=Path, default=None, help="mặc định: <nguồn>/daxong")
    parser.add_argument("--dry-run", action="store_true", help="chỉ liệt kê, không chuyển")
    args = parser.parse_args()

    if not args.source.is_dir():
        print(f"Không thấy thư mục {args.source}")
        return 1
    outdir = args.outdir or args.source / "daxong"
    sources = [p for p in args.source.rglob("*") if p.suffix.lower() == ".doc" and p.is_file()]
    if not sources:
        print(f"Không có tệp .doc nào trong {args.source}")
        return 0

    outdir.mkdir(parents=True, exist_ok=True)
    todo, skipped = pending(sources, outdir)
    for path in skipped:
        print(f"  bỏ qua (đã có bản .docx)  {path.name}")
    if args.dry_run:
        print(f"\n{len(todo)} tệp sẽ được chuyển vào {outdir}, {len(skipped)} tệp bỏ qua.")
        return 0

    converter = find_converter()
    if not converter:
        print("Không tìm thấy textutil (macOS) hay LibreOffice. Cài: apt install libreoffice")
        return 1
    kind, command = converter
    print(f"dùng {kind}: {command}\n")

    step = 1 if kind == "textutil" else BATCH
    for index in range(0, len(todo), step):
        batch = todo[index:index + step]
        print(f"đang chuyển {index + 1}–{index + len(batch)} / {len(todo)}…")
        convert(kind, command, batch, outdir)

    # Cả hai lệnh đều trả mã 0 cả khi bỏ sót tệp, nên kiểm bằng tệp đầu ra, không tin mã thoát.
    failed = [p for p in todo if not (outdir / f"{p.stem}.docx").exists()]
    thin = [p for p in todo if p not in failed and text_length(outdir / f"{p.stem}.docx") < MIN_TEXT]
    done = len(todo) - len(failed) - len(thin)
    print(f"\nXong: {done} chuyển được, {len(thin)} gần như rỗng, {len(failed)} hỏng, "
          f"{len(skipped)} bỏ qua. Đầu ra: {outdir}")
    for path in failed:
        print(f"  HỎNG   {path}")
    for path in thin:
        print(f"  RỖNG   {path}")
    if failed or thin:
        print(f"\nTệp RỖNG chuyển xong nhưng dưới {MIN_TEXT} ký tự văn bản, nên tải lên cũng bị từ chối:"
              "\nthường là bản scan chỉ có ảnh (cần OCR), hoặc tệp .rtf/.odt bị đổi đuôi thành .doc."
              "\nMở thử bằng Word rồi 'Lưu thành .docx' từng tệp.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
