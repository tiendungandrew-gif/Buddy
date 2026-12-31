"""Archive selected public Từ Dũ source documents into the requested RAG folders.

Source capture only: never changes the application database or marks policy active.
"""

import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1] / "data" / "BV_Tu_Du_RAG"
BASE = "https://www.tudu.com.vn"
HOSPITAL = BASE + "/vn/gioi-thieu/van-ban-cua-benh-vien/"
MAX_FILE = 25 * 1024 * 1024
FOLDERS = [
    "01_So_tay_nhan_vien", "02_To_chuc_can_bo/tuyen_dung",
    "02_To_chuc_can_bo/tiep_nhan", "02_To_chuc_can_bo/nghi_phep",
    "02_To_chuc_can_bo/danh_gia", "02_To_chuc_can_bo/bo_nhiem",
    "02_To_chuc_can_bo/dao_tao", "02_To_chuc_can_bo/nghi_viec",
    "03_Quy_che_benh_vien", "04_Quy_tac_ung_xu", "05_Dao_tao",
    "06_Tai_chinh_ke_toan", "07_Duoc", "08_Quy_trinh_chuyen_mon", "09_Bieu_mau",
]


def fetch(url: str) -> requests.Response:
    if urlparse(url).hostname not in {"www.tudu.com.vn", "tudu.com.vn"}:
        raise ValueError("Nguồn ngoài tên miền Bệnh viện Từ Dũ")
    error = None
    for attempt in range(3):
        try:
            response = requests.get(url, timeout=35, headers={"User-Agent": "P145-public-source-archive/1.0"})
            response.raise_for_status()
            if len(response.content) > MAX_FILE:
                raise ValueError("Tệp vượt 25 MB")
            return response
        except (requests.RequestException, ValueError) as exc:
            error = exc
            time.sleep(1 + attempt * 2)
    raise error


def listing(slug: str, pages: int) -> list[tuple[str, str]]:
    found = {}
    for page in range(1, pages + 1):
        url = HOSPITAL + slug + "/" + (f"{page}/" if page > 1 else "")
        try:
            soup = BeautifulSoup(fetch(url).text, "html.parser")
            for anchor in soup.select(".article-list .name-item a[href]"):
                found[urljoin(BASE, anchor["href"])] = anchor.get_text(" ", strip=True)
        except Exception:
            continue
    return [(title, url) for url, title in found.items()]


def category(title: str) -> str | None:
    import unicodedata
    value = unicodedata.normalize("NFD", title.lower().replace("đ", "d"))
    value = "".join(c for c in value if not unicodedata.combining(c))
    if any(w in value for w in ("danh sach", "ket qua phong van", "cong nhan ket qua", "trieu tap")):
        return None  # applicant lists are not policy or onboarding knowledge
    if "quy che" in value and ("danh gia" in value or "bo nhiem" in value):
        return "03_Quy_che_benh_vien"
    rules = [
        (("mau ho so du tuyen", "don dang ky du tuyen", "quy che xet tuyen"), "02_To_chuc_can_bo/tuyen_dung"),
        (("bo nhiem", "chuc danh", "thang hang"), "02_To_chuc_can_bo/bo_nhiem"),
        (("tiep nhan", "ban giao", "ly lich", "ho so"), "02_To_chuc_can_bo/tiep_nhan"),
        (("nghi phep", "nghi khong luong"), "02_To_chuc_can_bo/nghi_phep"),
        (("danh gia", "thanh tich", "nang luong"), "02_To_chuc_can_bo/danh_gia"),
        (("dao tao", "chung chi hanh nghe", "di nuoc ngoai"), "02_To_chuc_can_bo/dao_tao"),
        (("nghi viec", "thoi viec", "cham dut hop dong"), "02_To_chuc_can_bo/nghi_viec"),
    ]
    for terms, folder in rules:
        if any(term in value for term in terms):
            return folder
    return None


def selected_articles() -> list[tuple[str, str, str]]:
    articles = [
        ("Sổ tay nhân viên", HOSPITAL + "to-chuc-can-bo/so-tay-nhan-vien/", "01_So_tay_nhan_vien"),
        ("Quy tắc ứng xử", BASE + "/vn/tin-tuc-su-kien/tin-tuc/tin-hoat-dong/quy-tac-ung-xu/", "04_Quy_tac_ung_xu"),
        ("Nội quy bệnh viện", BASE + "/vn/huong-dan-dich-vu/bang-gia/noi-quy-benh-vien/", "03_Quy_che_benh_vien"),
        ("Quy chế đào tạo, bồi dưỡng công chức, viên chức", HOSPITAL + "quan-ly-chat-luong/quy-che-dao-tao-boi-duong-cong-chuc-vien-chuc/", "05_Dao_tao"),
        ("Quy chế kê đơn", BASE + "/vn/gioi-thieu/van-ban-qui-pham-phap-luat/duoc/quy-che-ke-don/", "07_Duoc"),
        ("Tổ chức hoạt động khoa Dược", BASE + "/vn/gioi-thieu/van-ban-qui-pham-phap-luat/duoc/thong-tu-quy-dinh-va-to-chuc-hoat-dong-khoa-duoc-cua-benh-vien/", "07_Duoc"),
        ("Hội đồng thuốc và điều trị", BASE + "/vn/gioi-thieu/van-ban-qui-pham-phap-luat/duoc/thong-tu-quy-dinh-ve-to-chuc-va-hoat-dong-cua-hoi-dong-thuoc-va-dieu-tri-trong-benh-vien/", "07_Duoc"),
        ("Phác đồ Sản khoa", HOSPITAL + "ke-hoach-tong-hop/phac-do-san-khoa/", "08_Quy_trinh_chuyen_mon"),
        ("Phác đồ Phụ khoa", HOSPITAL + "ke-hoach-tong-hop/phac-do-phu-khoa/", "08_Quy_trinh_chuyen_mon"),
    ]
    for title, url in listing("to-chuc-can-bo", 4):
        folder = category(title)
        if folder:
            articles.append((title, url, folder))
        if any(term in title.lower() for term in ("mẫu", "đơn", "giấy đề nghị", "tờ trình", "biên bản")):
            articles.append((title, url, "09_Bieu_mau"))
    for title, url in listing("tai-chinh-ke-toan", 1):
        if "quy chế" in title.lower() or "quyết định" in title.lower():
            articles.append((title, url, "06_Tai_chinh_ke_toan"))
    return list(dict.fromkeys(articles))


def file_suffix(response: requests.Response, label: str) -> str:
    body = response.content
    mime = response.headers.get("Content-Type", "").lower()
    if body.startswith(b"%PDF-"):
        return ".pdf"
    if body.startswith(b"\xd0\xcf\x11\xe0"):
        return ".xls" if "excel" in mime or label.lower().endswith(".xls") else ".doc"
    if body.startswith(b"PK\x03\x04"):
        return ".xlsx" if "excel" in mime else ".docx"
    if body.startswith(b"Rar!\x1a\x07"):
        return ".rar"
    raise ValueError("Phản hồi không phải tệp PDF/Office")


def capture(article: tuple[str, str, str]) -> list[dict]:
    title, url, folder = article
    base = {"title": title, "article_url": url, "folder": folder,
            "source_organization": "Bệnh viện Từ Dũ", "effective_from": None,
            "operational_enabled": False}
    try:
        soup = BeautifulSoup(fetch(url).text, "html.parser")
        heading = soup.find("h1")
        if heading is None:
            raise ValueError("Không tìm thấy nội dung bài viết")
        posted = soup.select_one(".date-news-item")
        published = posted.get_text(" ", strip=True).replace("Ngày", "").strip() if posted else None
        content = soup.select_one("#content_article")
        body = content.get_text("\n", strip=True) if content else ""
        stem = re.sub(r"[^a-z0-9-]+", "-", urlparse(url).path.rstrip("/").split("/")[-1].lower()).strip("-")
        target = ROOT / folder
        target.mkdir(parents=True, exist_ok=True)
        records = []
        if len(body) >= 100:
            path = target / f"{stem}.txt"
            path.write_text(f"{heading.get_text(' ',strip=True)}\nNguồn: {url}\nNgày đăng: {published or 'không rõ'}\n\n{body}\n", encoding="utf-8")
            records.append(base | {"kind": "article_text", "path": str(path.relative_to(ROOT)),
                                   "published_date": published, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                                   "status": "downloaded"})
        links = [(a.get_text(" ", strip=True), urljoin(BASE, a["href"]))
                 for a in soup.select("#casefile a[href^='/attachment.aspx?id=']")]
        for label, file_url in links:
            record = base | {"kind": "attachment", "label": label, "file_url": file_url,
                             "published_date": published}
            try:
                response = fetch(file_url)
                attachment_id = re.search(r"id=(\d+)", file_url).group(1)
                path = target / (attachment_id + file_suffix(response, label))
                path.write_bytes(response.content)
                record.update(path=str(path.relative_to(ROOT)), sha256=hashlib.sha256(response.content).hexdigest(),
                              bytes=len(response.content), status="downloaded")
            except Exception as exc:
                record.update(status="download_error", error=str(exc))
            records.append(record)
        if not records:
            records.append(base | {"status": "no_readable_content"})
        return records
    except Exception as exc:
        return [base | {"status": "article_error", "error": str(exc)}]


def main() -> None:
    for folder in FOLDERS:
        (ROOT / folder).mkdir(parents=True, exist_ok=True)
    articles = selected_articles()
    records = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for future in as_completed([pool.submit(capture, article) for article in articles]):
            records.extend(future.result())
    records.sort(key=lambda row: (row["folder"], row["article_url"], row.get("path", "")))
    meta = {"source": "https://www.tudu.com.vn/", "captured_at": datetime.now(UTC).isoformat(),
            "organization": "Bệnh viện Từ Dũ", "operational_enabled": False,
            "article_count": len(articles), "records": records}
    (ROOT / "manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (ROOT / "sources.jsonl").open("w", encoding="utf-8") as file:
        for row in records:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps({"articles": len(articles), "downloaded": sum(r["status"] == "downloaded" for r in records),
                      "errors": sum(r["status"].endswith("error") for r in records), "root": str(ROOT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
