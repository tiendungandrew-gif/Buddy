"""Generate synthetic layouts or run offline reading acceptance checks.

python scripts/evaluate_cv_reader.py generate .tmp/cv-reader-fixtures
PYTHONPATH=src python scripts/evaluate_cv_reader.py check .tmp/cv-reader-fixtures
"""

import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def native_pdf(columns=False, table=False):
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    rows = [(40, 760, "SYNTHETIC CV - TEST DATA ONLY")]
    if columns:
        rows += [
            (40, 700, "SKILLS"),
            (40, 675, "Patient care"),
            (40, 650, "Emergency response"),
            (40, 625, "HIS and EMR"),
            (330, 700, "EXPERIENCE"),
            (330, 675, "2019-2024 Nurse"),
            (330, 650, "Internal medicine"),
            (330, 625, "Clinical training"),
        ]
    elif table:
        rows += [
            (50, 700, "DATE"),
            (200, 700, "ROLE"),
            (50, 660, "2019-2024"),
            (200, 660, "Nurse in Internal medicine"),
            (50, 620, "SYSTEMS"),
            (200, 620, "HIS and EMR"),
        ]
    else:
        rows += [
            (40, 700, "Experience: 5 years nursing in Internal medicine."),
            (40, 675, "Systems: HIS and EMR. Skills: patient care."),
            (40, 650, "Certificate: clinical training 2025."),
        ]
    commands = [f"BT /F1 12 Tf {x} {y} Td ({text}) Tj ET" for x, y, text in rows]
    if table:
        commands += [f"40 {y} m 560 {y} l S" for y in (720, 680, 640, 600)]
        commands += [f"{x} 600 m {x} 720 l S" for x in (40, 190, 560)]
    stream = DecodedStreamObject()
    stream.set_data("\n".join(commands).encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def generate(directory):
    directory.mkdir(parents=True, exist_ok=True)
    fonts = [Path("C:/Windows/Fonts/arial.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")]
    font_path = next((path for path in fonts if path.exists()), None)
    if font_path is None:
        raise SystemExit("A Unicode font is required to generate Vietnamese fixtures")
    font = ImageFont.truetype(str(font_path), 30)
    content = [
        "CV GIẢ LẬP - DỮ LIỆU KIỂM TRA",
        "Điều dưỡng khoa Nội, kinh nghiệm 5 năm",
        "2019-2024: chăm sóc người bệnh",
        "Kỹ năng: cấp cứu và chăm sóc",
        "Hệ thống: HIS và EMR",
        "Chứng chỉ đào tạo năm 2025",
    ]
    manifests = []
    for layout in ("one-column", "two-columns", "portrait", "table"):
        image = Image.new("RGB", (1800, 2200), "white")
        draw = ImageDraw.Draw(image)
        draw.text((90, 90), content[0], fill="black", font=font)
        if layout == "two-columns":
            for index, line in enumerate(["KỸ NĂNG", "Chăm sóc người bệnh", "Cấp cứu cơ bản", "HIS và EMR"]):
                draw.text((90, 250 + index * 65), line, fill="black", font=font)
            for index, line in enumerate(["KINH NGHIỆM", *content[1:3], content[-1]]):
                draw.text((850, 250 + index * 65), line, fill="black", font=font)
        else:
            for index, line in enumerate(content[1:]):
                draw.text((90, 250 + index * 95), line, fill="black", font=font)
            if layout == "portrait":
                draw.rectangle((1430, 90, 1660, 370), fill="#cccccc")
                draw.ellipse((1490, 110, 1600, 220), fill="#888888")
                draw.ellipse((1460, 230, 1630, 360), fill="#888888")
            if layout == "table":
                for index, label in enumerate(["Vị trí", "Thời gian", "Kỹ năng", "Hệ thống", "Chứng chỉ"]):
                    draw.text((1250, 250 + index * 95), label, fill="black", font=font)
                for y in range(230, 801, 95):
                    draw.line((60, y, 1680, y), fill="black", width=2)
                for x in (60, 1210, 1680):
                    draw.line((x, 230, x, 800), fill="black", width=2)
        image.save(directory / f"{layout}.png")
        image.save(directory / f"{layout}.pdf", resolution=180)
        for extension in ("png", "pdf"):
            manifests.append(
                {"file": f"{layout}.{extension}", "needles": ["Điều dưỡng", "HIS", "2019", "2025"], "ocr": True}
            )
    second = image.copy()
    ImageDraw.Draw(second).text((90, 1200), "SECOND PAGE CLINICAL TRAINING 2026", fill="black", font=font)
    image.save(directory / "two-pages.pdf", save_all=True, append_images=[second], resolution=180)
    manifests.append({"file": "two-pages.pdf", "needles": ["HIS", "SECOND PAGE", "2026"], "ocr": True})
    native = native_pdf()
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(native)))
    writer.append(PdfReader(directory / "one-column.pdf"))
    with (directory / "hybrid.pdf").open("wb") as output:
        writer.write(output)
    manifests.append({"file": "hybrid.pdf", "needles": ["Experience", "Điều dưỡng", "HIS"], "ocr": True})
    for name, data in [
        ("native.pdf", native),
        ("native-columns.pdf", native_pdf(columns=True)),
        ("native-table.pdf", native_pdf(table=True)),
    ]:
        (directory / name).write_bytes(data)
        manifests.append(
            {"file": name, "needles": ["HIS", "2019" if name != "native.pdf" else "Experience"], "ocr": False}
        )
    (directory / "manifest.json").write_text(json.dumps(manifests, ensure_ascii=True), encoding="utf-8")
    print(f"Generated {len(manifests)} synthetic CV cases")


def check(directory):
    from backend.services.intake.worker import read_document

    results = []
    for case in json.loads((directory / "manifest.json").read_text(encoding="utf-8")):
        path = directory / case["file"]
        result = read_document(path.suffix[1:], path.read_bytes())
        text = result["text"] or ""
        missing = [needle for needle in case["needles"] if needle.casefold() not in text.casefold()]
        passed = not missing and ("cv_ocr_used" in result["flags"]) == case["ocr"]
        if case["file"] == "native-columns.pdf":
            passed &= text.index("HIS") < text.index("EXPERIENCE") if text else False
        if case["file"] == "native-table.pdf":
            passed &= " | " in text
        results.append({"file": case["file"], "passed": passed, "flags": result["flags"], "missing": missing})
        print(json.dumps(results[-1], ensure_ascii=True))
    (directory / "report.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    if not all(result["passed"] for result in results):
        raise SystemExit(1)


if __name__ == "__main__":
    action, folder = sys.argv[1:]
    {"generate": generate, "check": check}[action](Path(folder))
