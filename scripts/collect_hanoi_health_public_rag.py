"""Archive the Hanoi Department of Health's public document portal for RAG research.

The corpus is deliberately marked as raw, staging, non-operational material. It must
be reviewed before conversion to eligible research paraphrases or use as policy.
"""

import argparse
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE = "https://soyte.hanoi.gov.vn"
DATA_HOSTS = {"soyte.hanoi.gov.vn", "datafiles.hanoi.gov.vn"}
ROOT = Path(__file__).resolve().parents[1] / "data" / "sources" / "so-y-te-ha-noi"
MAX_BYTES = 30 * 1024 * 1024
CATEGORIES = (
    ("van-ban-quy-pham-phap-luat", "Văn bản quy phạm pháp luật"),
    ("van-ban-chi-dao-dieu-hanh", "Văn bản chỉ đạo điều hành"),
    ("van-ban-huong-dan", "Văn bản hướng dẫn"),
)


def checked_get(session: requests.Session, url: str) -> requests.Response:
    if urlparse(url).hostname not in DATA_HOSTS:
        raise ValueError("Từ chối URL ngoài cổng Sở Y tế Hà Nội / kho tệp Hà Nội")
    error = None
    for attempt in range(3):
        try:
            response = session.get(url, timeout=30, allow_redirects=True)
            if urlparse(response.url).hostname not in DATA_HOSTS:
                raise ValueError("Từ chối chuyển hướng ra ngoài tên miền nguồn đã cho phép")
            response.raise_for_status()
            if len(response.content) > MAX_BYTES:
                raise ValueError("Tệp nguồn vượt giới hạn 30 MB")
            return response
        except (requests.RequestException, ValueError) as exc:
            error = exc
            if isinstance(exc, ValueError):
                raise
            time.sleep(1 + attempt)
    raise error


def article_links(soup: BeautifulSoup, slug: str) -> list[tuple[str, str]]:
    found: dict[str, str] = {}
    prefix = f"/{slug}/"
    for anchor in soup.select("a[href]"):
        href = anchor.get("href", "")
        title = " ".join(anchor.get_text(" ", strip=True).split())
        if href.startswith(prefix) and title and title.casefold() != "xem chi tiết":
            found.setdefault(urljoin(BASE, href), title)
    return [(title, url) for url, title in found.items()]


def page_links(soup: BeautifulSoup) -> list[tuple[str, str]]:
    found = []
    for anchor in soup.select("a[href^='javascript:__doPostBack']"):
        match = re.search(r"__doPostBack\('([^']+)','Page\$(\d+)'\)", anchor["href"])
        if match:
            found.append((match.group(1), match.group(2)))
    return found


def hidden_form_values(soup: BeautifulSoup) -> tuple[str, dict[str, str]]:
    form = soup.select_one("form#form1") or soup.select_one("form")
    if form is None:
        raise ValueError("Không tìm thấy form phân trang của cổng văn bản")
    values = {
        field["name"]: field.get("value", "")
        for field in form.select("input[type='hidden'][name]")
    }
    return form.get("action", ""), values


def list_category(session: requests.Session, slug: str, max_pages: int) -> list[tuple[str, str]]:
    url = f"{BASE}/{slug}"
    response = checked_get(session, url)
    soup = BeautifulSoup(response.content, "html.parser")
    items = article_links(soup, slug)
    for page in range(2, max_pages + 1):
        buttons = page_links(soup)
        if not buttons:
            break
        target = next((event_target for event_target, page_no in buttons if page_no == str(page)), None)
        if target is None:
            break
        action, payload = hidden_form_values(soup)
        payload["__EVENTTARGET"] = target
        payload["__EVENTARGUMENT"] = f"Page${page}"
        page_url = urljoin(url, action) if action else url
        response = session.post(page_url, data=payload, timeout=30)
        if urlparse(response.url).hostname not in DATA_HOSTS:
            raise ValueError("Phân trang chuyển hướng ra ngoài cổng nguồn")
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "html.parser")
        items.extend(article_links(soup, slug))
    deduplicated = {url: title for title, url in items}
    return [(title, url) for url, title in deduplicated.items()]


def safe_name(value: str, max_length: int = 100) -> str:
    value = re.sub(r"[^\w.-]+", "-", value, flags=re.UNICODE).strip("-.")
    return value[:max_length] or "document"


def extract_pdf(path: Path) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(str(path), strict=False)
    return [(page.extract_text() or "").strip() for page in reader.pages]


def document_metadata(soup: BeautifulSoup) -> dict[str, str | None]:
    fields = {
        "số ký hiệu văn bản": "document_number",
        "ngày ban hành": "published_date",
        "loại văn bản": "document_type",
        "lĩnh vực": "document_domain",
        "người ký": "signer",
    }
    metadata: dict[str, str | None] = {}
    for row in soup.select("tr"):
        cells = [" ".join(cell.get_text(" ", strip=True).split()) for cell in row.select("th, td")]
        if len(cells) < 2:
            continue
        key = cells[0].rstrip(":").casefold()
        field = fields.get(key)
        if field:
            metadata[field] = cells[1] or None
    return metadata


def capture_article(
    session: requests.Session, category_slug: str, category_title: str, title: str, article_url: str
) -> tuple[list[dict], list[dict]]:
    soup = BeautifulSoup(checked_get(session, article_url).content, "html.parser")
    heading = soup.select_one("h1, .detail-title, .title-article")
    title = " ".join((heading or soup.title).get_text(" ", strip=True).split()) if (heading or soup.title) else title
    source_metadata = document_metadata(soup)
    date_el = soup.select_one(".detail-date, .date, .date-news-item, time")
    published = source_metadata.get("published_date") or (
        " ".join(date_el.get_text(" ", strip=True).split()) if date_el else None
    )
    body_el = soup.select_one(".detail-content, .article-content, .detail-news, #content_article")
    article_text = "\n".join(
        line.strip() for line in (body_el.get_text("\n", strip=True).splitlines() if body_el else []) if line.strip()
    )
    doc_key = hashlib.sha256(article_url.encode()).hexdigest()[:16]
    folder = ROOT / category_slug
    folder.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    candidates: list[dict] = []
    article = {
        "id": f"hanoi-{doc_key}-article",
        "document_id": f"hanoi-{doc_key}",
        "title": title,
        "section": category_title,
        "source_uri": article_url,
        "source_organization": "Sở Y tế Thành phố Hà Nội",
        "source_id": "so-y-te-ha-noi",
        "category": category_title,
        "published_date": published,
        **source_metadata,
        "kind": "article_text",
        "operational_enabled": False,
        "research_review_required": True,
    }
    if len(article_text) >= 80:
        article_path = folder / f"{safe_name(doc_key)}-article.txt"
        article_path.write_text(f"{title}\nNguồn: {article_url}\n\n{article_text}\n", encoding="utf-8")
        article.update(path=str(article_path.relative_to(ROOT)), sha256=hashlib.sha256(article_path.read_bytes()).hexdigest())
        records.append(article)
        candidates.append({
            **article,
            "content": article_text,
            "audience": ["HR", "healthcare_worker", "student_y"],
            "status": "staging",
            "synthetic": False,
            "research_enabled": True,
            "operational_enabled": False,
            "content_kind": "public_primary_source",
        })

    for index, anchor in enumerate(soup.select("a[href]")):
        file_url = urljoin(BASE, anchor.get("href", ""))
        label = " ".join(anchor.get_text(" ", strip=True).split())
        path_suffix = Path(urlparse(file_url).path).suffix.lower()
        if path_suffix not in {".pdf", ".docx"}:
            continue
        record = {
            "id": f"hanoi-{doc_key}-file-{index}",
            "document_id": f"hanoi-{doc_key}",
            "title": title,
            "section": category_title,
            "source_uri": file_url,
            "article_uri": article_url,
            "source_organization": "Sở Y tế Thành phố Hà Nội",
            "source_id": "so-y-te-ha-noi",
            "category": category_title,
            "published_date": published,
            **source_metadata,
            "label": label,
            "kind": "attachment",
            "operational_enabled": False,
            "research_review_required": True,
        }
        try:
            response = checked_get(session, file_url)
            if path_suffix == ".pdf" and not response.content.startswith(b"%PDF-"):
                continue
            if path_suffix == ".docx" and not response.content.startswith(b"PK\x03\x04"):
                continue
            filename = f"{safe_name(doc_key)}-{index}{path_suffix}"
            dest = folder / filename
            dest.write_bytes(response.content)
            record.update(
                status="downloaded",
                path=str(dest.relative_to(ROOT)),
                bytes=len(response.content),
                sha256=hashlib.sha256(response.content).hexdigest(),
            )
            records.append(record)
            if path_suffix == ".pdf":
                pages = extract_pdf(dest)
                attachment_key = hashlib.sha256(file_url.encode()).hexdigest()[:8]
                for page_no, content in enumerate(pages, 1):
                    if len(content) < 40:
                        continue
                    candidates.append({
                        **record,
                        "id": f"hanoi-{doc_key}-{attachment_key}-page-{page_no}",
                        "section": f"{category_title} · trang {page_no}",
                        "source_uri": file_url,
                        "source_id": "so-y-te-ha-noi",
                        "pdf_page": page_no,
                        "content": content,
                        "audience": ["HR", "healthcare_worker", "student_y"],
                        "status": "staging",
                        "synthetic": False,
                        "research_enabled": True,
                        "operational_enabled": False,
                        "content_kind": "public_primary_source",
                    })
                record["pages"] = len(pages)
                record["text_pages"] = sum(len(page) >= 40 for page in pages)
        except Exception as exc:
            record.update(status="download_error", error=str(exc)[:300])
            records.append(record)
    return records, candidates


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=1, help="Số trang mới nhất mỗi danh mục (1..10)")
    parser.add_argument("--limit", type=int, default=20, help="Giới hạn bài/danh mục")
    args = parser.parse_args()
    if not 1 <= args.pages <= 10 or not 1 <= args.limit <= 100:
        parser.error("--pages phải 1..10 và --limit phải 1..100")

    ROOT.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update({"User-Agent": "P145-public-research-archive/1.0 (source attribution enabled)"})
    records: list[dict] = []
    candidates: list[dict] = []
    articles_total = 0
    for slug, category_title in CATEGORIES:
        articles = list_category(session, slug, args.pages)[: args.limit]
        articles_total += len(articles)
        for title, article_url in articles:
            try:
                found, extracted = capture_article(session, slug, category_title, title, article_url)
                records.extend(found)
                candidates.extend(extracted)
            except Exception as exc:
                records.append({
                    "title": title,
                    "article_uri": article_url,
                    "category": category_title,
                    "source_organization": "Sở Y tế Thành phố Hà Nội",
                    "status": "article_error",
                    "error": str(exc)[:300],
                    "operational_enabled": False,
                })

    records.sort(key=lambda row: (row.get("category", ""), row.get("article_uri", row.get("source_uri", "")), row.get("path", "")))
    candidates.sort(key=lambda row: (row["document_id"], row.get("pdf_page", 0), row["id"]))
    manifest = {
        "source": BASE,
        "categories": [dict(slug=slug, title=title, url=f"{BASE}/{slug}") for slug, title in CATEGORIES],
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "organization": "Sở Y tế Thành phố Hà Nội",
        "namespace": "research",
        "research_only": True,
        "operational_enabled": False,
        "human_review_required": True,
        "article_count": articles_total,
        "downloaded_files": sum(row.get("status") == "downloaded" for row in records),
        "extracted_candidate_records": len(candidates),
        "records": records,
    }
    (ROOT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (ROOT / "research_candidates.jsonl").open("w", encoding="utf-8") as file:
        for candidate in candidates:
            file.write(json.dumps(candidate, ensure_ascii=False) + "\n")
    print(json.dumps({
        "articles": articles_total,
        "files_downloaded": manifest["downloaded_files"],
        "candidate_records": len(candidates),
        "manifest": str(ROOT / "manifest.json"),
        "candidates": str(ROOT / "research_candidates.jsonl"),
        "operational_enabled": False,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
