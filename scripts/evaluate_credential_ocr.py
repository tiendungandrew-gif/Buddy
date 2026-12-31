"""Evaluate the actual local OCR/extraction pipeline on an explicitly supplied image directory.

Outputs contain personal data: default to ignored data/, never upload to a lookup source or RAG.
This measures execution/extraction coverage, not authenticity or accuracy without reviewed labels.
"""

import argparse
import hashlib
import html
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from backend.services.credentials.images import inspect_image, recognize  # noqa: E402
from backend.services.credentials.rules import RULESET_VERSION, extract_fields  # noqa: E402


def render_report(input_dir: Path, output_dir: Path):
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    sections = []
    for summary in manifest["files"]:
        result = json.loads((output_dir / summary["result_file"]).read_text(encoding="utf-8"))
        esc = html.escape
        image_path = os.path.relpath((input_dir / result["filename"]).resolve(), output_dir.resolve()).replace("\\", "/")
        fields = "<tr><th>Trường</th><th>Giá trị</th><th>Trạng thái</th><th>Cảnh báo</th></tr>" + "".join(
            f"<tr><th>{esc(key)}</th>"
            f"<td>{esc(str(value['value'])) if value['value'] is not None else 'Chưa trích được / không có'}</td>"
            f"<td>{esc(value.get('status', ''))}</td>"
            f"<td>{esc(', '.join(value.get('warnings', [])))}</td></tr>"
            for key, value in result.get("extraction", {}).items())
        if "llm" in result:
            fields = "<tr><th>Trường</th><th>Rule baseline</th><th>LLM + kiểm tra</th><th>Bằng chứng / cảnh báo</th></tr>" + "".join(
                f"<tr><th>{esc(key)}</th><td>{esc(str(result['baseline_extraction'][key]['value']))}</td><td>{esc(str(value['value']))}</td>"
                f"<td>{esc(' | '.join(c.get('line_id', '') + ': ' + c['value'] for c in value['candidates']))}"
                f"<br>{esc(', '.join(value.get('validation_warnings', [])))}</td></tr>"
                for key, value in result.get("extraction", {}).items())
        lines = "".join(f"<li>{esc(line['text'])} <small>OCR {line['confidence']:.3f}</small></li>"
                        for line in result.get("ocr", {}).get("lines", []))
        flags = ", ".join(result.get("image", {}).get("flags", []))
        sections.append(f"""<section><h2>{esc(result['filename'])}</h2>
            <p>{esc(summary['technical_status'])} · {summary['line_count']} dòng · {result['elapsed_seconds']} giây ·
            {len(result['populated_fields'])}/{len(result.get('extraction', {}))} trường được điền (không phải số trường đúng)</p>
            <p>{esc(flags)}</p><div class="pair"><a href="{esc(image_path, quote=True)}"><img src="{esc(image_path, quote=True)}" alt="Ảnh chứng chỉ đầu vào"></a>
            <div><table>{fields}</table><details><summary>Chữ OCR nguyên bản — có thông tin cá nhân</summary><ol>{lines}</ol></details>
            <a href="{esc(summary['result_file'], quote=True)}">JSON đầy đủ, bbox và SHA-256</a></div></div></section>""")
    document = """<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <meta name="referrer" content="no-referrer"><title>Kiểm thử OCR chứng chỉ — local</title><style>
    body{font-family:system-ui,sans-serif;max-width:1400px;margin:auto;padding:24px;background:#f4f6f5;color:#18352a}
    section{background:white;padding:24px;margin:24px 0;border:1px solid #cddbd1;border-radius:12px}.pair{display:grid;grid-template-columns:1fr 1fr;gap:24px}
    img{max-width:100%;max-height:900px;object-fit:contain}table{border-collapse:collapse;width:100%}th,td{padding:10px;border:1px solid #d7dfd9;text-align:left;overflow-wrap:anywhere}
    th{font-size:13px}small{color:#69786f}li{padding:4px}details{margin:20px 0}summary{cursor:pointer}a{color:#116148}
    @media(max-width:800px){.pair{grid-template-columns:1fr}body{padding:12px}}
    </style><h1>Kết quả chạy OCR local</h1><p>Ảnh gốc, văn bản OCR và trường trích xuất để đối chiếu bằng mắt.
    SUCCEEDED chỉ có nghĩa chương trình OCR chạy được. Không xác minh cơ quan cấp, danh tính hoặc hiệu lực giấy tờ.
    Điểm OCR không phải độ xác thực. Báo cáo chứa dữ liệu cá nhân và chỉ lưu local.</p>"""
    if manifest.get("scope") == "OCR_PLUS_LLM_NO_ISSUER_LOOKUP":
        document += "<p><strong>So sánh rule với LLM chọn bằng chứng.</strong> Thời gian ghi dưới đây chỉ là bước LLM. OCR được dùng lại từ baseline. Chỉ --run mới gửi text/bbox tới model; NOT_RUN nghĩa chưa gọi nhà cung cấp. Ảnh không được gửi. Số trường điền được không phải số trường đúng. None = chưa có giá trị.</p>"
    (output_dir / "report.html").write_text(document + "".join(sections) + "</html>", encoding="utf-8")


def evaluate(input_dir: Path, output_dir: Path, python_path: Path):
    files = sorted(p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"})
    if not files:
        raise SystemExit("No PNG/JPEG images found")
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"checked_at": datetime.now(UTC).isoformat(), "ruleset_version": RULESET_VERSION,
                "scope": "LOCAL_OCR_ONLY_NO_ISSUER_LOOKUP", "accuracy_evaluated": False, "files": []}
    for index, path in enumerate(files, 1):
        data = path.read_bytes()
        entry = {"filename": path.name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        start = time.monotonic()
        try:
            inspection = inspect_image(data)
            inspection.pop("normalized_png")
            result = recognize([data], str(python_path.resolve()))
            fields = extract_fields(result["lines"])
            entry.update(image=inspection, ocr=result, extraction=fields)
            entry["populated_fields"] = [k for k, v in fields.items() if v["value"] is not None]
        except Exception as exc:
            entry.update(error_type=type(exc).__name__, error=str(exc), populated_fields=[])
        entry["elapsed_seconds"] = round(time.monotonic() - start, 2)
        result_name = f"{index:02d}.json"
        (output_dir / result_name).write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
        summary = {k: entry[k] for k in ("filename", "sha256", "bytes", "elapsed_seconds", "populated_fields")}
        summary.update(result_file=result_name, technical_status=entry.get("ocr", {}).get("technical_status", "FAILED"),
                       line_count=len(entry.get("ocr", {}).get("lines", [])), image=entry.get("image"))
        manifest["files"].append(summary)
        print(f"{index}/{len(files)}: {summary['technical_status']}; {summary['line_count']} lines; "
              f"{len(entry['populated_fields'])}/{len(entry.get('extraction', {}))} populated fields; "
              f"{entry['elapsed_seconds']}s", flush=True)
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    render_report(input_dir, output_dir)
    print(f"Private local results: {output_dir}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/certificate_for_test")
    parser.add_argument("--output", type=Path, default=ROOT / "data/credential-evaluation" / datetime.now().strftime("%Y%m%d-%H%M%S"))
    parser.add_argument("--ocr-python", type=Path,
                        default=ROOT / ".venv/credential-ocr" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python"))
    parser.add_argument("--render-only", action="store_true", help="Regenerate local HTML from existing output JSON; do not rerun OCR")
    args = parser.parse_args()
    if args.render_only:
        render_report(args.input, args.output)
    else:
        evaluate(args.input, args.output, args.ocr_python)
