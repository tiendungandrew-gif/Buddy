"""Download original attachments from the specified Tu Du article listing page.

This is a source archive, not an operational-policy import. Re-run safely: files
are named by attachment ID and hashes are recorded in manifest.json.
"""

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE = "https://www.tudu.com.vn"
LISTING = BASE + "/vn/gioi-thieu/van-ban-cua-benh-vien/to-chuc-can-bo/4/"
OUT = Path(__file__).resolve().parents[1] / "data" / "sources" / "tudu-to-chuc-can-bo-page4"
MAX_BYTES = 25 * 1024 * 1024


def get(url: str) -> requests.Response:
    if urlparse(url).hostname != "www.tudu.com.vn":
        raise ValueError("Unexpected attachment host")
    response = requests.get(url, timeout=30, headers={"User-Agent": "P145-source-archive/1.0"})
    response.raise_for_status()
    if len(response.content) > MAX_BYTES:
        raise ValueError("Attachment exceeds 25 MB")
    return response


def article_links(html: str) -> list[tuple[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    result = []
    for anchor in soup.select("a[href]"):
        href = anchor.get("href", "")
        if "/vn/gioi-thieu/van-ban-cua-benh-vien/to-chuc-can-bo/" not in href:
            continue
        url = urljoin(BASE, href)
        if url.rstrip("/") == LISTING.rstrip("/") or url in [item[1] for item in result]:
            continue
        title = anchor.get_text(" ", strip=True)
        if title and not title.isdigit():
            result.append((title, url))
    return result


def attachment_links(html: str) -> list[tuple[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    return [(a.get_text(" ", strip=True), urljoin(BASE, a["href"]))
            for a in soup.select("#casefile a[href^='/attachment.aspx?id=']")]


def extension(response: requests.Response, label: str) -> str:
    disposition = response.headers.get("Content-Disposition", "")
    match = re.search(r"filename\*?=(?:UTF-8''|\")?([^\";]+)", disposition, re.I)
    if match:
        suffix = Path(match.group(1).strip()).suffix.lower()
        if suffix in {".pdf", ".doc", ".docx", ".xls", ".xlsx"}:
            return suffix
    body = response.content
    if body.startswith(b"%PDF-"):
        return ".pdf"
    if body.startswith(b"\xd0\xcf\x11\xe0"):
        mime = response.headers.get("Content-Type", "").lower()
        if "excel" in mime:
            return ".xls"
        if "word" in mime:
            return ".doc"
        if Path(label).suffix.lower() in {".xls", ".doc"}:
            return Path(label).suffix.lower()
        raise ValueError("Cannot distinguish legacy Word/Excel attachment")
    if body.startswith(b"PK\x03\x04"):
        return ".zip"
    raise ValueError("Unknown file type; refusing to save HTML as attachment")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    records = []
    for title, article_url in article_links(get(LISTING).text):
        try:
            attachments = attachment_links(get(article_url).text)
        except Exception as exc:
            records.append({"title": title, "article_url": article_url, "status": "article_error", "error": str(exc)})
            continue
        if not attachments:
            records.append({"title": title, "article_url": article_url, "status": "no_attachment"})
        for label, file_url in attachments:
            record = {"title": title, "article_url": article_url, "label": label, "file_url": file_url}
            try:
                response = get(file_url)
                suffix = extension(response, label)
                attachment_id = re.search(r"id=(\d+)", file_url).group(1)
                filename = attachment_id + suffix
                (OUT / filename).write_bytes(response.content)
                record.update(status="downloaded", filename=filename, bytes=len(response.content),
                              sha256=hashlib.sha256(response.content).hexdigest(),
                              content_type=response.headers.get("Content-Type", ""))
            except Exception as exc:
                record.update(status="download_error", error=str(exc))
            records.append(record)
    manifest = {"listing_url": LISTING, "organization": "Bệnh viện Từ Dũ",
                "retrieved_at": datetime.now(UTC).isoformat(),
                "operational_enabled": False, "records": records}
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"articles": len({r['article_url'] for r in records}),
                      "downloaded": sum(r["status"] == "downloaded" for r in records),
                      "errors": sum(r["status"].endswith("error") for r in records),
                      "output": str(OUT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
