"""Read the two public Hanoi registries using fixed, bounded requests."""

import hashlib
import html
import json
import re
from html.parser import HTMLParser

import httpx

from backend.services.credentials.rules import compact

HMU_PAGE = "https://portal.hmu.edu.vn/students/certificate"
HMU_API = "https://portal.hmu.edu.vn/student-services/api/v1/certificate"
HANOI_LICENSE_PAGE = "https://soyte.hanoi.gov.vn/giay-phep-hanh-nghe"


def _result(outcome: str, source: str, **details: object) -> dict:
    return {"outcome": outcome, "technical_status": "FAILED" if outcome == "UNAVAILABLE" else "SUCCEEDED",
            "source_id": source, "source_url": HMU_PAGE if source == "hmu-diploma" else HANOI_LICENSE_PAGE,
            "fields": {}, "license_status": "UNKNOWN", **details}


def _bounded(response: httpx.Response) -> bool:
    return response.status_code == 200 and len(response.content) <= 1024 * 1024


def lookup_hmu(fields: dict, *, transport=None) -> dict:
    number, name = fields.get("diploma_number"), fields.get("full_name")
    if not number or not name:
        return _result("AMBIGUOUS", "hmu-diploma", error_code="OCR_FIELDS_MISSING")
    query = {"fullName": name, "diplomNumber": number}
    query["checkSum"] = hashlib.sha256(json.dumps(query, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    signature = hashlib.sha256(json.dumps(dict(sorted(query.items())), ensure_ascii=False,
                                           separators=(",", ":")).encode()).hexdigest()
    try:
        with httpx.Client(timeout=httpx.Timeout(12, connect=4), follow_redirects=False, transport=transport) as client:
            page = client.get(HMU_PAGE)
            if not _bounded(page):
                return _result("UNAVAILABLE", "hmu-diploma", error_code="SOURCE_RESPONSE_REJECTED")
            response = client.post(HMU_API, json=query, headers={"Accept": "application/json", "x-check-sum": signature})
    except httpx.HTTPError:
        return _result("UNAVAILABLE", "hmu-diploma", error_code="SOURCE_NETWORK_ERROR")
    if not _bounded(response):
        return _result("UNAVAILABLE", "hmu-diploma", error_code="SOURCE_RESPONSE_REJECTED")
    digest = hashlib.sha256(response.content).hexdigest()
    try:
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("success"), bool):
            raise ValueError
        if payload["success"] is False:
            return _result("NOT_FOUND", "hmu-diploma", response_sha256=digest)
        record = payload.get("data")
        if isinstance(record, list):
            if len(record) != 1:
                return _result("AMBIGUOUS", "hmu-diploma", response_sha256=digest)
            record = record[0]
        if not isinstance(record, dict):
            raise ValueError
        found_name = record.get("fullName")
        found_number = record.get("diplomNumber")
        if not isinstance(found_name, str) or not isinstance(found_number, str):
            raise ValueError
    except (ValueError, TypeError, json.JSONDecodeError):
        return _result("UNAVAILABLE", "hmu-diploma", error_code="SOURCE_SCHEMA_CHANGED", response_sha256=digest)
    if compact(found_name) != compact(name) or compact(found_number) != compact(number):
        return _result("AMBIGUOUS", "hmu-diploma", error_code="SOURCE_MISMATCH", response_sha256=digest)
    return _result("FOUND", "hmu-diploma", fields={"full_name": found_name,
        "diploma_number": found_number, "issuer": "Đại học Y Hà Nội"}, response_sha256=digest)


class _WebForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "input" and values.get("type") == "hidden" and values.get("name"):
            self.hidden[values["name"]] = values.get("value", "")


def _rows(document: str) -> list[list[str]] | None:
    table = re.search(r'<table\b[^>]*id=["\']ctrl_256961_1308_grvDocument["\'][\s\S]*?</table>', document, re.I)
    if not table:
        return None
    rows = []
    for raw in re.findall(r"<tr\b[^>]*>([\s\S]*?)</tr>", table.group(), re.I)[1:]:
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", cell))).strip()
                 for cell in re.findall(r"<t[dh]\b[^>]*>([\s\S]*?)</t[dh]>", raw, re.I)]
        if cells:
            rows.append(cells)
    return rows


def _iso_date(value: str) -> str | None:
    found = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", value.strip())
    return f"{found.group(3)}-{int(found.group(2)):02d}-{int(found.group(1)):02d}" if found else None


def lookup_hanoi_license(fields: dict, *, transport=None) -> dict:
    number = fields.get("license_number")
    if not number:
        return _result("AMBIGUOUS", "hanoi-license", error_code="OCR_FIELDS_MISSING")
    try:
        with httpx.Client(timeout=httpx.Timeout(12, connect=4), follow_redirects=False, transport=transport) as client:
            initial = client.get(HANOI_LICENSE_PAGE)
            if not _bounded(initial):
                return _result("UNAVAILABLE", "hanoi-license", error_code="SOURCE_RESPONSE_REJECTED")
            parser = _WebForm()
            parser.feed(initial.text)
            if not all(key in parser.hidden for key in ("__VIEWSTATE", "__EVENTVALIDATION")):
                return _result("UNAVAILABLE", "hanoi-license", error_code="SOURCE_SCHEMA_CHANGED")
            form = {**parser.hidden, "ctrl_256961_1308$drpProperties": "SoGPHN",
                    "ctrl_256961_1308$tb_doanhnghiep": number,
                    "ctrl_256961_1308$btn_search": "Tra cứu"}
            response = client.post(HANOI_LICENSE_PAGE, data=form)
    except httpx.HTTPError:
        return _result("UNAVAILABLE", "hanoi-license", error_code="SOURCE_NETWORK_ERROR")
    if not _bounded(response):
        return _result("UNAVAILABLE", "hanoi-license", error_code="SOURCE_RESPONSE_REJECTED")
    digest = hashlib.sha256(response.content).hexdigest()
    rows = _rows(response.text)
    if rows is None:
        return _result("UNAVAILABLE", "hanoi-license", error_code="SOURCE_SCHEMA_CHANGED", response_sha256=digest)
    exact = [row for row in rows if len(row) == 9 and compact(row[7]) == compact(number)]
    if not exact:
        return _result("NOT_FOUND", "hanoi-license", response_sha256=digest)
    if len(exact) != 1 or not exact[0][1]:
        return _result("AMBIGUOUS", "hanoi-license", response_sha256=digest)
    row = exact[0]
    return _result("FOUND", "hanoi-license", fields={"license_number": row[7],
        "full_name": row[1], "issuer": "Sở Y tế Hà Nội", "date_of_birth": _iso_date(row[2])},
        response_sha256=digest)
