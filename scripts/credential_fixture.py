"""Create a conspicuously simulated OCR fixture; never download personal documents."""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def create_fixture(path: Path):
    font_path = next((path for path in (
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ) if path.exists()), None)
    font = ImageFont.truetype(str(font_path), 34) if font_path else ImageFont.load_default(size=34)
    image = Image.new("RGB", (1600, 1100), "white")
    draw = ImageDraw.Draw(image)
    lines = ["MÔ PHỎNG - KHÔNG CÓ GIÁ TRỊ HÀNH NGHỀ", "GIẤY PHÉP GIẢ LẬP KIỂM THỬ",
             "Số giấy phép: MOCK-0042", "Cơ quan cấp: Cơ quan cấp giả lập", "Họ và tên: Nguyễn Minh An",
             "Ngày sinh: 21/04/1993", "Ngày cấp: 01/06/2025", "Chức danh: Bác sĩ",
             "Phạm vi hành nghề: Phạm vi giả lập dùng kiểm thử", "Số quyết định: MOCK-QD-99",
             "DỮ LIỆU HƯ CẤU - KHÔNG CÓ CON DẤU / CHỮ KÝ"]
    for index, line in enumerate(lines):
        draw.text((60, 50 + index * 85), line, font=font, fill="black")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path(".venv/credential-demo/mock-license.png"))
    args = parser.parse_args()
    create_fixture(args.output)
    print(args.output)
