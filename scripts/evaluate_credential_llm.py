"""Compare one LLM evidence-selection pass with cached OCR; no image/profile/issuer lookup upload."""

import argparse
import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from evaluate_credential_ocr import render_report  # noqa: E402

from backend.config import get_settings  # noqa: E402
from backend.services.credentials.llm_extract import extract_with_llm, prepare_lines  # noqa: E402


async def evaluate(baseline: Path, output: Path, images: Path, limit: int | None, run: bool):
    if baseline.resolve() == output.resolve():
        raise SystemExit("Output must differ from baseline")
    settings = get_settings().model_copy(update={"credential_llm_enabled": True})
    manifest = json.loads((baseline / "manifest.json").read_text(encoding="utf-8"))
    entries = manifest["files"][:limit]
    output.mkdir(parents=True, exist_ok=True)
    results = []
    for index, summary in enumerate(entries, 1):
        original = json.loads((baseline / summary["result_file"]).read_text(encoding="utf-8"))
        page = {"page": 1, "width": original["image"]["width"], "height": original["image"]["height"]}
        prepared = {"pages": [page], "lines": prepare_lines(original["ocr"]["lines"])}
        (output / f"{index:02d}-prepared-input.json").write_text(json.dumps(prepared, ensure_ascii=False, indent=2), encoding="utf-8")
        started = time.monotonic()
        llm = await extract_with_llm(original["ocr"]["lines"], [page], settings) if run else {
            "technical_status": "NOT_RUN", "error_code": "PROVIDER_APPROVAL_REQUIRED", "image_uploaded": False}
        elapsed = round(time.monotonic() - started, 2)
        entry = {**original, "baseline_extraction": original["extraction"], "llm": llm,
                 "elapsed_seconds": elapsed, "baseline_ocr_seconds": original["elapsed_seconds"],
                 "extraction": llm.get("draft_fields", {}),
                 "populated_fields": [k for k, v in llm.get("draft_fields", {}).items() if v["value"] is not None]}
        (output / summary["result_file"]).write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
        results.append({**summary, "technical_status": llm["technical_status"], "error_code": llm.get("error_code"),
                        "elapsed_seconds": elapsed, "populated_fields": entry["populated_fields"]})
        print(f"{index}/{len(entries)}: {llm['technical_status']}; {len(entry['populated_fields'])} populated fields; "
              f"{elapsed}s; {llm.get('error_code') or 'OK'}", flush=True)
    manifest.update(checked_at=datetime.now(UTC).isoformat(), scope="OCR_PLUS_LLM_NO_ISSUER_LOOKUP",
                    baseline=str(baseline), files=results, accuracy_evaluated=False)
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    render_report(images, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=ROOT / "data/credential-evaluation/2026-10-02-baseline")
    parser.add_argument("--output", type=Path, default=ROOT / "data/credential-evaluation" / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-llm"))
    parser.add_argument("--images", type=Path, default=ROOT / "data/certificate_for_test")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--run", action="store_true", help="Send the prepared OCR text to the configured provider after its use has been authorized; default only prepares local files")
    args = parser.parse_args()
    asyncio.run(evaluate(args.baseline, args.output, args.images, args.limit, args.run))
