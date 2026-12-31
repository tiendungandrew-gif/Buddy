"""Credential source adapters.

The public-portal adapter is deliberately restricted to two fixed hosts, sends only
the licence number and is disabled in production.  It is an experimental website
integration, not a documented or authorized issuer API.
"""

import hashlib
import html
import json
import re
import shutil
import subprocess
import unicodedata
from html.parser import HTMLParser
from typing import Literal, Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError

from backend.exceptions import ForbiddenError, InvalidInputError
from backend.models.credentials import CredentialFields

SOURCES = [
    {"id": "authorized-official-api", "mode": "OFFICIAL_API", "name": "API cơ quan cấp đã được phê duyệt",
     "permission_status": "REQUIRES_EXPLICIT_CONFIGURATION", "url": None, "enabled": False,
     "coverage": "Chỉ bật khi có endpoint, host và xác nhận quyền tích hợp bằng văn bản."},
    {"id": "issuer-confirmation", "mode": "MANUAL_LOOKUP", "name": "Văn bản xác nhận từ cơ quan có thẩm quyền",
     "permission_status": "PER_EVIDENCE_CONFIRMATION", "url": None, "enabled": True,
     "coverage": "Theo cơ quan và phạm vi ghi trong văn bản; HR chịu trách nhiệm kiểm tra xuất xứ."},
    {"id": "medinet-legacy", "mode": "MANUAL_LOOKUP", "name": "Medinet — cổng thông tin KCB",
     "permission_status": "UNCONFIRMED", "url": "https://thongtin.medinet.org.vn/", "enabled": False,
     "coverage": "TP.HCM; truy vấn mẫu thành công ngày 02/10/2026, chưa xác nhận quyền tích hợp lâu dài."},
    {"id": "medinet-current", "mode": "MANUAL_LOOKUP", "name": "Medinet — tra cứu hành nghề y dược",
     "permission_status": "UNCONFIRMED", "url": "https://tracuu.medinet.org.vn/", "enabled": False,
     "coverage": "TP.HCM; điều khoản hạn chế khai thác thương mại; chưa xác nhận quyền tích hợp."},
    {"id": "suckhoethudo-hanoi-manual", "mode": "MANUAL_LOOKUP", "name": "Sức khỏe Thủ đô — chứng chỉ hành nghề",
     "permission_status": "PUBLIC_MANUAL_ONLY", "url": "https://suckhoethudo.vn/data-lookup",
     "enabled": False,
     "coverage": "Dữ liệu Hà Nội do Sở Y tế hướng dẫn tra cứu; chỉ dùng thủ công, chưa xác nhận API/quyền tích hợp và độ mới của từng bản ghi."},
    {"id": "hmu-diploma-manual", "mode": "MANUAL_LOOKUP", "name": "Đại học Y Hà Nội — tra cứu văn bằng",
     "permission_status": "PUBLIC_MANUAL_ONLY", "url": "https://portal.hmu.edu.vn/students/certificate",
     "enabled": True, "coverage": "Văn bằng Đại học Y Hà Nội; HR xác minh thủ công khi máy không xác nhận được."},
    {"id": "hanoi-health-manual", "mode": "MANUAL_LOOKUP", "name": "Sở Y tế Hà Nội — giấy phép hành nghề",
     "permission_status": "PUBLIC_MANUAL_ONLY", "url": "https://soyte.hanoi.gov.vn/giay-phep-hanh-nghe",
     "enabled": True, "coverage": "Giấy phép hành nghề do Sở Y tế Hà Nội cấp; HR kiểm tra khi máy không xác nhận được."},
    {"id": "public-portals-experimental", "mode": "EXPERIMENTAL_PUBLIC_LOOKUP",
     "name": "Thử nghiệm — Medinet TP.HCM + cổng YDCT Bộ Y tế",
     "permission_status": "PUBLIC_WEBSITE_EXPERIMENT_ONLY", "url": None, "enabled": True,
     "coverage": "Tra đúng số trên hai biểu mẫu công khai; một nguồn khớp là đủ cho bước đối chiếu. "
                 "YDCT là cổng Bộ Y tế có phạm vi dữ liệu chuyên biệt, không phải nguồn Hà Nội."},
    {"id": "mock-v1", "mode": "MOCK", "name": "MÔ PHỎNG — fixture cố định",
     "permission_status": "SIMULATION_ONLY", "url": None, "enabled": True,
     "coverage": "Chỉ số MOCK-0042; không phải phản hồi của cơ quan cấp."},
]


class LookupAdapter(Protocol):
    mode: Literal["OFFICIAL_API", "MANUAL_LOOKUP", "MOCK", "EXPERIMENTAL_PUBLIC_LOOKUP"]

    def lookup(self, fields: dict) -> dict: ...


class AuthorizedOfficialApiAdapter:
    """Strict JSON adapter for a documented API; never scrapes a public website."""

    mode = "OFFICIAL_API"

    def __init__(self, endpoint: str, allowed_host: str, token: str = "", *, transport=None):
        parsed = urlsplit(endpoint)
        if (parsed.scheme != "https" or parsed.hostname != allowed_host or parsed.username or parsed.password
                or parsed.port not in (None, 443) or not parsed.path):
            raise InvalidInputError("Endpoint API chính thức không khớp host HTTPS đã phê duyệt")
        self.endpoint = endpoint
        self.allowed_host = allowed_host
        self.token = token
        self.transport = transport

    def lookup(self, fields: dict) -> dict:
        # Do not disclose identity-document numbers or the uploaded image.
        query = {name: fields.get(name) for name in ("license_number", "full_name", "issuer")
                 if fields.get(name)}
        headers = {"Accept": "application/json", "User-Agent": "onboarding-buddy-credential/1.0"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0), follow_redirects=False,
                              transport=self.transport) as client:
                response = client.post(self.endpoint, json=query, headers=headers)
        except httpx.HTTPError:
            return {"technical_status": "FAILED", "outcome": "UNAVAILABLE", "fields": {},
                    "license_status": "UNKNOWN", "error_code": "SOURCE_NETWORK_ERROR",
                    "capture_method": "OFFICIAL_API"}
        if 300 <= response.status_code < 400:
            return {"technical_status": "FAILED", "outcome": "UNAVAILABLE", "fields": {},
                    "license_status": "UNKNOWN", "error_code": "SOURCE_REDIRECT_REJECTED",
                    "capture_method": "OFFICIAL_API"}
        if response.status_code == 404:
            return {"technical_status": "SUCCEEDED", "outcome": "NOT_FOUND", "fields": {},
                    "license_status": "UNKNOWN", "capture_method": "OFFICIAL_API",
                    "response_sha256": hashlib.sha256(response.content).hexdigest()}
        if response.status_code != 200 or len(response.content) > 256 * 1024:
            return {"technical_status": "FAILED", "outcome": "UNAVAILABLE", "fields": {},
                    "license_status": "UNKNOWN", "error_code": "SOURCE_RESPONSE_REJECTED",
                    "capture_method": "OFFICIAL_API"}
        try:
            payload = response.json()
            if set(payload) - {"found", "record", "license_status", "source_updated_at", "reference"}:
                raise ValueError("unknown response keys")
            if payload.get("found") is False:
                return {"technical_status": "SUCCEEDED", "outcome": "NOT_FOUND", "fields": {},
                        "license_status": "UNKNOWN", "capture_method": "OFFICIAL_API",
                        "response_sha256": hashlib.sha256(response.content).hexdigest(),
                        "reference": payload.get("reference")}
            if payload.get("found") is not True or not isinstance(payload.get("record"), dict):
                raise ValueError("invalid found contract")
            record = CredentialFields.model_validate(payload["record"]).model_dump(mode="json")
            if not all(record.get(name) for name in ("license_number", "issuer", "full_name")):
                raise ValueError("missing required record identity")
            license_status = payload.get("license_status", "UNKNOWN")
            if license_status not in {"ACTIVE", "SUSPENDED", "REVOKED", "EXPIRED", "UNKNOWN"}:
                raise ValueError("invalid status")
        except (ValueError, TypeError, json.JSONDecodeError, ValidationError):
            return {"technical_status": "FAILED", "outcome": "UNAVAILABLE", "fields": {},
                    "license_status": "UNKNOWN", "error_code": "SOURCE_SCHEMA_CHANGED",
                    "capture_method": "OFFICIAL_API"}
        return {"technical_status": "SUCCEEDED", "outcome": "FOUND", "fields": record,
                "license_status": license_status, "capture_method": "OFFICIAL_API",
                "source_updated_at": payload.get("source_updated_at"), "reference": payload.get("reference"),
                "response_sha256": hashlib.sha256(response.content).hexdigest()}


class ManualLookupAdapter:
    mode = "MANUAL_LOOKUP"

    def lookup(self, fields: dict) -> dict:
        return {"technical_status": "SUCCEEDED", "outcome": "PENDING_MANUAL", "fields": {},
                "license_status": "UNKNOWN", "capture_method": "HR_TRANSCRIPTION"}


class MockLookupAdapter:
    mode = "MOCK"

    def lookup(self, fields: dict) -> dict:
        # Independent fixture, never echo the submitted fields as an alleged source result.
        record = {"license_number": "MOCK-0042", "issuer": "Cơ quan cấp giả lập", "full_name": "Nguyễn Minh An",
                  "date_of_birth": "1993-04-21", "issued_on": "2025-06-01", "expires_on": None,
                  "professional_title": "Bác sĩ", "practice_scope": "Phạm vi giả lập dùng kiểm thử"}
        found = fields.get("license_number") == record["license_number"]
        return {"technical_status": "SUCCEEDED", "outcome": "FOUND" if found else "NOT_FOUND",
                "fields": record if found else {}, "license_status": "UNKNOWN", "fixture_version": "1",
                "capture_method": "MOCK_FIXTURE", "source_updated_at": None}


class _HiddenInputs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        item = dict(attrs)
        if tag.lower() == "input" and item.get("type", "").lower() == "hidden" and item.get("name"):
            self.values[item["name"]] = item.get("value", "")


def _hidden_inputs(document: str) -> dict[str, str]:
    parser = _HiddenInputs()
    parser.feed(document)
    return parser.values


def _plain_html(fragment: str) -> str:
    value = re.sub(r"<script\b[\s\S]*?</script>|<style\b[\s\S]*?</style>|<[^>]+>", " ", fragment,
                   flags=re.I)
    return re.sub(r"\s+", " ", html.unescape(value)).strip()


def _medinet_rows(document: str) -> list[dict]:
    table = re.search(r'id="dnn_ctr419_TimKiemCCHNY_grvCCHNY"[\s\S]*?</table>', document, re.I)
    if not table:
        return []
    output = []
    for raw_row in re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", table.group(0), re.I)[1:]:
        cells = [_plain_html(cell) for cell in re.findall(r"<t[dh][^>]*>([\s\S]*?)</t[dh]>", raw_row, re.I)]
        target = re.search(r"__doPostBack\('([^']*btnSoChungChi)'", html.unescape(raw_row), re.I)
        if len(cells) >= 6:
            output.append({"cells": cells, "detail_target": target.group(1) if target else None})
    return output


def _licence_key(value: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def _status(value: str | None) -> str:
    text = compact_text(value or "")
    if "thuhoi" in text:
        return "REVOKED"
    if "dinhchi" in text or "tamngung" in text:
        return "SUSPENDED"
    if "hethieuluc" in text or "hethan" in text:
        return "EXPIRED"
    if "danghoatdong" in text or text == "active":
        return "ACTIVE"
    return "UNKNOWN"


def compact_text(value: str) -> str:
    value = "".join(c for c in unicodedata.normalize("NFD", value.casefold()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", value.replace("đ", "d"))


def _detail_value(text: str, start: str, end: str) -> str | None:
    found = re.search(re.escape(start) + r"\s*(.*?)\s*" + re.escape(end), text, re.I)
    return found.group(1).strip(" |") if found else None


class MedinetPublicPortalAdapter:
    """Fixed WebForms adapter used only inside the non-production experiment."""

    mode = "EXPERIMENTAL_PUBLIC_LOOKUP"
    source_id = "medinet-tphcm"
    # Python/OpenSSL on the demo machine cannot negotiate the site's legacy TLS,
    # while the HTTP URL supplied by the portal remains available. Never enable in production.
    url = "http://thongtin.medinet.org.vn/Ch%E1%BB%A9ng-ch%E1%BB%89-h%C3%A0nh-ngh%E1%BB%81"

    def __init__(self, *, transport=None):
        self.transport = transport

    def lookup(self, fields: dict) -> dict:
        number = fields.get("license_number")
        if not number:
            return _portal_result("AMBIGUOUS", self.source_id, error_code="LICENSE_NUMBER_REQUIRED")
        try:
            with httpx.Client(timeout=httpx.Timeout(20, connect=5), follow_redirects=False,
                              transport=self.transport, headers={"User-Agent": "onboarding-buddy-experiment/1.0"}) as client:
                initial = client.get(self.url)
                if initial.status_code != 200 or len(initial.content) > 1024 * 1024:
                    return _portal_result("UNAVAILABLE", self.source_id, error_code="SOURCE_RESPONSE_REJECTED")
                form = _hidden_inputs(initial.text)
                form.update({"__EVENTTARGET": "dnn$ctr419$TimKiemCCHNY$btnSearchCCHN", "__EVENTARGUMENT": "",
                             "dnn$ctr419$TimKiemCCHNY$txtSoChungChiSearch": number,
                             "dnn$ctr419$TimKiemCCHNY$txtHoTenSearch": ""})
                response = client.post(self.url, data=form)
                if response.status_code != 200 or len(response.content) > 1024 * 1024:
                    return _portal_result("UNAVAILABLE", self.source_id, error_code="SOURCE_RESPONSE_REJECTED")
                rows = _medinet_rows(response.text)
                exact = [row for row in rows if len(row["cells"]) > 3
                         and _licence_key(row["cells"][3]) == _licence_key(number)]
                if not exact:
                    return _portal_result("NOT_FOUND", self.source_id,
                                          response_sha256=hashlib.sha256(response.content).hexdigest(),
                                          nonmatching_rows=len(rows))
                if len(exact) != 1 or not exact[0]["detail_target"]:
                    return _portal_result("AMBIGUOUS", self.source_id, error_code="NON_UNIQUE_OR_NO_DETAIL")
                detail_form = _hidden_inputs(response.text)
                detail_form.update({"__EVENTTARGET": exact[0]["detail_target"], "__EVENTARGUMENT": ""})
                detail = client.post(self.url, data=detail_form)
                if detail.status_code != 200 or len(detail.content) > 2 * 1024 * 1024:
                    return _portal_result("UNAVAILABLE", self.source_id, error_code="DETAIL_RESPONSE_REJECTED")
        except httpx.HTTPError:
            return _portal_result("UNAVAILABLE", self.source_id, error_code="SOURCE_NETWORK_ERROR")

        text = _plain_html(detail.text)
        owner = _detail_value(text, "Họ tên:", "Quốc tịch:")
        issuer = _detail_value(text, "Nơi cấp chứng chỉ:", "Ngày cấp chứng chỉ:")
        issued = _detail_value(text, "Ngày cấp chứng chỉ:", "Phạm vi hành nghề:")
        scope = _detail_value(text, "Phạm vi hành nghề:", "Tình trạng:")
        status_text = _detail_value(text, "Tình trạng:", "Đơn vị công tác:")
        if not owner or not issuer:
            return _portal_result("AMBIGUOUS", self.source_id, error_code="DETAIL_FIELDS_MISSING")
        issued_match = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", issued or "")
        record = {"license_number": exact[0]["cells"][3], "issuer": issuer, "full_name": owner,
                  "issued_on": (f"{issued_match.group(3)}-{issued_match.group(2)}-{issued_match.group(1)}"
                                if issued_match else None), "practice_scope": scope}
        return _portal_result("FOUND", self.source_id, fields=record, license_status=_status(status_text),
                              status_quote=status_text,
                              response_sha256=hashlib.sha256(response.content + detail.content).hexdigest(),
                              transport_security="PLAINTEXT_HTTP")


class YdctPublicPortalAdapter:
    mode = "EXPERIMENTAL_PUBLIC_LOOKUP"
    source_id = "moh-ydct"
    endpoint = "https://ydct-dichvucong.moh.gov.vn/api/services/app/chungChiHanhNghe/GetAllPublicServerPaging"

    def __init__(self, *, transport=None):
        self.transport = transport

    def lookup(self, fields: dict) -> dict:
        number = fields.get("license_number")
        if not number:
            return _portal_result("AMBIGUOUS", self.source_id, error_code="LICENSE_NUMBER_REQUIRED")
        body = {"soGiayCCHN": number, "filterText": "", "skipCount": 0, "maxResultCount": 15,
                "sorting": None}
        try:
            with httpx.Client(timeout=httpx.Timeout(15, connect=5), follow_redirects=False,
                              transport=self.transport) as client:
                response = client.post(self.endpoint, json=body, headers={"X-Requested-With": "XMLHttpRequest"})
        except httpx.HTTPError:
            # The public server currently closes TLS early with Python/OpenSSL on Windows.
            # curl.exe uses Schannel there. Arguments and destination remain fixed; JSON goes on stdin.
            curl = shutil.which("curl.exe") or shutil.which("curl")
            if self.transport is not None or not curl:
                return _portal_result("UNAVAILABLE", self.source_id, error_code="SOURCE_NETWORK_ERROR")
            try:
                completed = subprocess.run([
                    curl, "--fail-with-body", "--silent", "--show-error", "--max-time", "15",
                    "--request", "POST", "--header", "Content-Type: application/json; charset=utf-8",
                    "--header", "X-Requested-With: XMLHttpRequest", "--data-binary", "@-", self.endpoint,
                ], input=json.dumps(body).encode(), capture_output=True, timeout=20, check=False)
            except (OSError, subprocess.SubprocessError):
                return _portal_result("UNAVAILABLE", self.source_id, error_code="SOURCE_NETWORK_ERROR")
            if completed.returncode != 0:
                return _portal_result("UNAVAILABLE", self.source_id, error_code="SOURCE_NETWORK_ERROR")
            content = completed.stdout
            status_code = 200
        else:
            content = response.content
            status_code = response.status_code
        digest = hashlib.sha256(content).hexdigest()
        if status_code != 200 or len(content) > 512 * 1024:
            return _portal_result("UNAVAILABLE", self.source_id, error_code="SOURCE_RESPONSE_REJECTED")
        try:
            payload = json.loads(content)
            items = payload["result"]["items"]
            if payload.get("success") is not True or not isinstance(items, list) or len(items) > 15:
                raise ValueError
        except (ValueError, TypeError, KeyError, json.JSONDecodeError):
            return _portal_result("UNAVAILABLE", self.source_id, error_code="SOURCE_SCHEMA_CHANGED")
        exact = [item for item in items if isinstance(item, dict)
                 and _licence_key(item.get("soGiayCCHN")) == _licence_key(number)]
        if not exact:
            return _portal_result("NOT_FOUND", self.source_id, response_sha256=digest)
        if len(exact) != 1:
            return _portal_result("AMBIGUOUS", self.source_id, error_code="NON_UNIQUE_RECORD")
        item = exact[0]
        owner = item.get("tenNguoiDeNghiCapCCHN")
        issuer = item.get("noiCapChungChiHanhNghe")
        if not owner or not issuer:
            return _portal_result("AMBIGUOUS", self.source_id, error_code="REQUIRED_FIELDS_MISSING",
                                  response_sha256=digest)
        issued = item.get("ngayCapGiay")
        record = {"license_number": item.get("soGiayCCHN"), "issuer": issuer, "full_name": owner,
                  "issued_on": issued[:10] if isinstance(issued, str) and len(issued) >= 10 else None,
                  "practice_scope": item.get("phamViHoatDong")}
        return _portal_result("FOUND", self.source_id, fields=record,
                              license_status="ACTIVE" if item.get("isActive") is True else "UNKNOWN",
                              response_sha256=digest)


def _portal_result(outcome: str, source_id: str, **extra) -> dict:
    return {"technical_status": "FAILED" if outcome == "UNAVAILABLE" else "SUCCEEDED", "outcome": outcome,
            "fields": {}, "license_status": "UNKNOWN", "capture_method": "EXPERIMENTAL_PUBLIC_WEBSITE",
            "source_id": source_id, **extra}


class PublicPortalCascadeAdapter:
    """Accept one exact portal match; preserve disagreement as ambiguous."""

    mode = "EXPERIMENTAL_PUBLIC_LOOKUP"

    def __init__(self, adapters=None):
        self.adapters = adapters or [MedinetPublicPortalAdapter(), YdctPublicPortalAdapter()]

    def lookup(self, fields: dict) -> dict:
        attempts = [adapter.lookup(fields) for adapter in self.adapters]
        found = [item for item in attempts if item["outcome"] == "FOUND"]
        summaries = [{key: item.get(key) for key in
                      ("source_id", "outcome", "technical_status", "license_status", "error_code",
                       "response_sha256", "nonmatching_rows", "transport_security") if item.get(key) is not None}
                     for item in attempts]
        if found:
            first = found[0]
            for other in found[1:]:
                if (_licence_key(first["fields"].get("license_number")) !=
                        _licence_key(other["fields"].get("license_number"))
                        or compact_text(first["fields"].get("full_name", "")) !=
                        compact_text(other["fields"].get("full_name", ""))):
                    return _portal_result("AMBIGUOUS", "public-portals", error_code="PORTAL_RECORD_CONFLICT",
                                          sources_checked=summaries)
            return {**first, "matched_source_id": first["source_id"], "sources_checked": summaries}
        if any(item["outcome"] == "AMBIGUOUS" for item in attempts):
            outcome = "AMBIGUOUS"
        elif all(item["outcome"] == "NOT_FOUND" for item in attempts):
            outcome = "NOT_FOUND"
        else:
            outcome = "UNAVAILABLE"
        return _portal_result(outcome, "public-portals", sources_checked=summaries)


def recommend_source(fields: dict, *, simulation: bool) -> dict:
    """Route by confirmed issuer; never let an LLM invent a URL or source."""
    if simulation:
        return {"source_id": "mock-v1", "reason": "SIMULATION_DOCUMENT"}
    issuer = fields.get("issuer") or ""
    normalized = "".join(c for c in unicodedata.normalize("NFD", issuer.casefold())
                         if not unicodedata.combining(c)).replace("đ", "d")
    normalized = re.sub(r"[^a-z0-9]", "", normalized)
    if fields.get("diploma_number") and "daihocyhanoi" in normalized:
        return {"source_id": "hmu-diploma-manual", "reason": "HMU_DIPLOMA"}
    if "hanoi" in normalized:
        return {"source_id": "hanoi-health-manual", "reason": "ISSUER_HANOI"}
    if "hochiminh" in normalized or "tphcm" in normalized or normalized.endswith("hcm"):
        return {"source_id": "public-portals-experimental", "reason": "ISSUER_HO_CHI_MINH_PUBLIC_PORTALS"}
    if "boyte" in normalized:
        return {"source_id": "public-portals-experimental", "reason": "ISSUER_MINISTRY_OF_HEALTH_YDCT"}
    return {"source_id": "issuer-confirmation", "reason": "NO_AUTHORIZED_PORTAL_FOR_ISSUER"}


def source_by_id(source_id: str, *, simulation: bool, production: bool) -> dict:
    source = next((s.copy() for s in SOURCES if s["id"] == source_id), None)
    if not source:
        raise InvalidInputError("Nguồn chưa được đăng ký")
    if source_id == "authorized-official-api":
        from backend.config import get_settings

        settings = get_settings()
        if (settings.credential_official_api_permission_confirmed and settings.credential_official_api_url
                and settings.credential_official_api_allowed_host):
            AuthorizedOfficialApiAdapter(settings.credential_official_api_url,
                                         settings.credential_official_api_allowed_host)
            source.update(enabled=True, url=settings.credential_official_api_url,
                          permission_status="CONFIRMED_BY_DEPLOYMENT_ADMIN")
    if source["mode"] == "EXPERIMENTAL_PUBLIC_LOOKUP" and production:
        raise ForbiddenError("Adapter website thử nghiệm bị tắt trong production")
    if not source["enabled"]:
        raise ForbiddenError("Chưa xác nhận quyền sử dụng nguồn; cần văn bản xác nhận được phép sử dụng")
    if source["mode"] == "MOCK" and (production or not simulation):
        raise ForbiddenError("MOCK chỉ dùng cho hồ sơ mô phỏng ngoài production")
    return {**source, "checked_at": "2026-10-02", "config_version": "3"}


def validate_source_url(value: str | None) -> None:
    # MVP does not fetch ANY supplied URL. Only approved portal hosts may be stored as links.
    if not value:
        return
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise InvalidInputError("URL không hợp lệ") from exc
    if (parsed.scheme != "https" or parsed.hostname not in {"thongtin.medinet.org.vn", "tracuu.medinet.org.vn",
                                                              "soyte.hanoi.gov.vn", "suckhoethudo.vn", "portal.hmu.edu.vn",
                                                              "ydct-dichvucong.moh.gov.vn"}
            or parsed.username or parsed.password or port not in (None, 443)):
        raise InvalidInputError("URL không thuộc danh mục cho phép; dùng số văn bản trong ô tham chiếu")
