"""Windows-compatible single-worker backend launcher; run from repository root."""

import argparse
import asyncio
import os
import sys
from pathlib import Path

import uvicorn

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
os.environ["DEV_BYPASS_AUTH"] = "0"
ocr_python = root / ".venv/credential-ocr" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
os.environ.setdefault("CREDENTIAL_OCR_PYTHON", str(ocr_python))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--enable-credential-llm", action="store_true", help="Enable explicit LLM extraction with the configured provider")
    args = parser.parse_args()
    if args.enable_credential_llm:
        os.environ["CREDENTIAL_LLM_ENABLED"] = "true"
    config = uvicorn.Config("backend.main:app", host="127.0.0.1", port=args.port, loop="asyncio")
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else asyncio.new_event_loop
    asyncio.run(uvicorn.Server(config).serve(), loop_factory=factory)
