import io
import json

import httpx
import pytest
from PIL import Image

from backend.exceptions import ForbiddenError, InvalidInputError
from backend.services.credentials.images import inspect_image, recognize
from backend.services.credentials.rules import compare, extract_fields, match
from backend.services.credentials.sources import (
    AuthorizedOfficialApiAdapter,
    MedinetPublicPortalAdapter,
    MockLookupAdapter,
    PublicPortalCascadeAdapter,
    YdctPublicPortalAdapter,
    recommend_source,
    source_by_id,
    validate_source_url,
)


@pytest.mark.parametrize("field,left,right,expected", [
    ("license_number", "01/O", "O1/0", "CONFLICT"),
    ("license_number", " ABC/12 ", "abc/12", "NORMALIZED_MATCH"),
    ("full_name", "Nguyễn Minh An", "Nguyen Minh An", "NORMALIZED_MATCH"),
    ("full_name", "Nguyễn Minh An", "Nguyễn Minh An", "EXACT_MATCH"),
    ("date_of_birth", "1993-04-21", "1993-01-24", "CONFLICT"),
    ("expires_on", None, None, "MISSING"),
])
def test_comparison_preserves_uncertainty(field, left, right, expected):
    assert match(field, left, right) == expected


def test_no_record_is_insufficient_not_fraud():
    result = compare({"license_number": "123"}, {}, {}, "NOT_FOUND")
    assert result["overall"] == "INSUFFICIENT_DATA"
    assert result["identity_assessment"] == "INSUFFICIENT_IDENTITY_DATA"
    assert result["routing"] == "ESCALATE_TO_APPROVER"


def test_three_way_identity_support_requires_employee_stable_field_and_source_name():
    document = {"license_number": "008380/HCM-CCHN", "issuer": "Sở Y tế TP.HCM",
                "full_name": "Nguyễn Công Viên", "date_of_birth": "1960-04-05",
                "identity_document_number": "020241683"}
    source = {"license_number": "008380/HCM-CCHN", "issuer": "Sở Y tế TP.HCM",
              "full_name": "NGUYEN CONG VIEN"}
    employee = {"full_name": "Nguyễn Công Viên", "date_of_birth": "1960-04-05",
                "identity_document_number": "020241683"}
    result = compare(document, source, employee, "FOUND")
    assert result["identity_assessment"] == "SAME_PERSON_SUPPORTED"
    assert result["routing"] == "READY_FOR_PROFESSIONAL_REVIEW"


def test_three_way_identity_conflict_escalates():
    result = compare({"full_name": "Nguyễn A", "date_of_birth": "1990-01-01"},
                     {"full_name": "Nguyễn A"},
                     {"full_name": "Nguyễn A", "date_of_birth": "1991-01-01"}, "FOUND")
    assert result["identity_assessment"] == "IDENTITY_CONFLICT"
    assert result["routing"] == "ESCALATE_TO_APPROVER"


def test_extractor_rejects_ambiguous_numbers_and_invalid_dates():
    lines = [{"text": text, "page": 1} for text in [
        "Số quyết định: 123", "Số hồ sơ: 456", "Số giấy phép: A", "Số giấy phép: B",
        "Ngày sinh: 31/02/1993", "Ngày cấp: 01/06/2025",
    ]]
    result = extract_fields(lines)
    assert result["license_number"]["value"] is None
    assert result["license_number"]["status"] == "ambiguous"
    assert result["date_of_birth"]["value"] is None
    assert result["issued_on"]["value"] is None
    assert result["expires_on"]["value"] is None
    assert result["expires_on"]["status"] == "not_present_on_page"


def box(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def test_legacy_layout_joins_number_scope_and_preserves_evidence():
    raw = [
        {"text": "UBND TP HO CHI MINH", "bbox": box(100, 80, 280, 100), "confidence": .9, "page": 1},
        {"text": "SO Y TE", "bbox": box(150, 110, 220, 130), "confidence": .9, "page": 1},
        {"text": "S6:", "bbox": box(90, 145, 115, 162), "confidence": .8, "page": 1},
        {"text": "008380", "bbox": box(120, 140, 200, 158), "confidence": .99, "page": 1},
        {"text": "/HCM-CCHN", "bbox": box(202, 143, 300, 162), "confidence": .96, "page": 1},
        {"text": "Ho va tenNGUYEN CONG VIEN", "bbox": box(240, 520, 490, 540), "confidence": .87, "page": 1},
        {"text": "Ngay.thangnam sinh05/04/1960", "bbox": box(240, 542, 480, 560), "confidence": .94, "page": 1},
        {"text": "Van bang chuyen monBac si", "bbox": box(240, 640, 450, 660), "confidence": .9, "page": 1},
        {"text": "Pham vi hoat dong chuyen monKham benh, chua benh", "bbox": box(240, 663, 630, 680), "confidence": .9, "page": 1},
        {"text": "noi khoa, khong lam thu thuat chuyen khoa", "bbox": box(240, 681, 580, 700), "confidence": .86, "page": 1},
    ]
    result = extract_fields(raw)
    assert result["license_number"]["value"] == "008380/HCM-CCHN"
    assert result["license_number"]["raw_value"].startswith("00")
    assert len(result["license_number"]["evidence"]) == 2
    assert result["date_of_birth"]["value"] == "1960-04-05"
    assert result["professional_title"]["value"] == "Bac si"
    assert "MAPPED_FROM_PROFESSIONAL_QUALIFICATION" in result["professional_title"]["warnings"]
    assert result["practice_scope"]["value"].endswith("khong lam thu thuat chuyen khoa")
    assert len(result["practice_scope"]["evidence"]) == 2
    assert all(item["line_id"].startswith("p1-base-l") for item in result["practice_scope"]["evidence"])


def test_legacy_license_removes_dotted_guide_and_can_read_number_on_label_line():
    raw = [
        {"text": "S6...0.0.3.2.8.4.", "bbox": box(90, 145, 205, 162), "confidence": .66, "page": 1},
        {"text": ".... HCM - CCHN", "bbox": box(205, 145, 330, 162), "confidence": .78, "page": 1},
    ]
    result = extract_fields(raw)
    assert result["license_number"]["value"] == "003284/HCM-CCHN"
    assert result["license_number"]["status"] == "extracted"


def test_legacy_license_number_on_combined_line_survives_uncertain_suffix():
    result = extract_fields([{
        "text": "S6: 002241/HN0 - CCHN", "bbox": box(90, 145, 300, 162), "confidence": .8, "page": 1,
    }])
    assert result["license_number"]["value"] == "002241"
    assert result["license_number"]["status"] == "needs_review"


def test_targeted_license_consensus_is_exposed_but_requires_confirmation():
    result = extract_fields([{
        "text": "018967", "bbox": box(400, 300, 600, 350), "confidence": .92, "page": 1,
        "provenance": "TARGETED_LICENSE_RECOGNITION",
    }])
    assert result["license_number"]["value"] == "018967"
    assert result["license_number"]["status"] == "needs_review"
    assert "TARGETED_OCR_REQUIRES_HUMAN_CONFIRMATION" in result["license_number"]["warnings"]


def test_identity_and_legal_dates_are_not_certificate_issue_date():
    raw = [{"text": text, "page": 1} for text in [
        "Can cu Luat kham benh ngay 23/11/2009", "Giay chung minh nhan dan so 123456789",
        "Ngay cap: 26/02/2002 Noi cap: Cong an TP.HCM", "Van bang chuyen mon: Bac si",
    ]]
    result = extract_fields(raw)
    assert result["issued_on"]["value"] is None
    assert result["issued_on"]["status"] == "not_present_on_page"
    assert result["identity_document_type"]["value"] == "CMND"
    assert result["identity_document_number"]["value"] == "123456789"
    assert result["identity_document_issued_on"]["value"] == "2002-02-26"
    assert result["identity_document_issuer"]["value"] == "Cong an TP.HCM"


def test_identity_number_comparison_is_exact_and_not_fuzzy():
    assert match("identity_document_number", "020241683", "020241683") == "EXACT_MATCH"
    assert match("identity_document_number", "020241683", "020241638") == "CONFLICT"


def test_identity_number_tolerates_common_ocr_label_corruption():
    result = extract_fields([
        {"text": "Giay churng minh nhan dan so020241683", "page": 1},
        {"text": "Ngay cap09/11/2006 Noi capCong an TP.HCM", "page": 1},
    ])
    assert result["identity_document_type"]["value"] == "CMND"
    assert result["identity_document_number"]["value"] == "020241683"
    assert result["identity_document_issued_on"]["value"] == "2006-11-09"
    assert result["identity_document_issuer"]["value"] == "Cong an TP.HCM"
    assert result["issued_on"]["value"] is None


def test_incomplete_signature_date_is_unreadable_not_guessed():
    raw = [{"text": "Thanh pho Ho Chi Minh, ngay I4 thang nam 2016", "page": 1}]
    result = extract_fields(raw)
    assert result["issued_on"]["value"] is None
    assert result["issued_on"]["status"] == "unreadable"
    assert result["issued_on"]["evidence"]


def test_split_incomplete_signature_date_and_qualification_typo_need_review():
    raw = [
        {"text": "Van bang chuyen mn: Bac si y hoc co truyen", "bbox": box(100, 500, 500, 525), "page": 1},
        {"text": "Thanh pho Ho Chi Minh, ngay I4 thang", "bbox": box(100, 700, 500, 725), "page": 1},
        {"text": "nam 2016", "bbox": box(500, 720, 610, 745), "page": 1},
    ]
    result = extract_fields(raw)
    assert result["professional_title"]["value"] == "Bac si y hoc co truyen"
    assert result["professional_title"]["status"] == "needs_review"
    assert result["issued_on"]["value"] is None
    assert result["issued_on"]["status"] == "unreadable"
    assert len(result["issued_on"]["evidence"]) == 2


@pytest.mark.parametrize("url", ["http://127.0.0.1", "https://tracuu.medinet.org.vn.evil.test",
    "https://tracuu.medinet.org.vn:bad/", "file:///etc/passwd", "https://user@tracuu.medinet.org.vn"])
def test_url_allowlist(url):
    with pytest.raises(InvalidInputError):
        validate_source_url(url)


def test_hanoi_manual_source_url_is_allowed_but_similar_host_is_rejected():
    validate_source_url("https://suckhoethudo.vn/data-lookup")
    with pytest.raises(InvalidInputError):
        validate_source_url("https://suckhoethudo.vn.evil.test/data-lookup")


def test_source_permissions_and_independent_mock():
    for source, simulation, production in [("medinet-current", False, False),
                                           ("suckhoethudo-hanoi-manual", False, False),
                                           ("mock-v1", False, False),
                                           ("mock-v1", True, True)]:
        with pytest.raises(ForbiddenError):
            source_by_id(source, simulation=simulation, production=production)
    result = MockLookupAdapter().lookup({"license_number": "MOCK-0042", "full_name": "Someone else"})
    assert result["fields"]["full_name"] == "Nguyễn Minh An"
    assert source_by_id("public-portals-experimental", simulation=False, production=False)["enabled"] is True
    with pytest.raises(ForbiddenError):
        source_by_id("public-portals-experimental", simulation=False, production=True)


@pytest.mark.parametrize("issuer,expected", [
    ("SỞ Y TẾ TP HÀ NỘI", "hanoi-health-manual"),
    ("Sở Y tế TP. Hồ Chí Minh", "public-portals-experimental"),
    ("Bộ Y tế", "public-portals-experimental"),
])
def test_source_router_uses_confirmed_issuer_not_agent_choice(issuer, expected):
    assert recommend_source({"issuer": issuer}, simulation=False)["source_id"] == expected
    assert recommend_source({"issuer": issuer}, simulation=True)["source_id"] == "mock-v1"


def test_medinet_adapter_requires_exact_row_and_reads_detail_date():
    initial = '<input type="hidden" name="__VIEWSTATE" value="one">'
    search = '''<input type="hidden" name="__VIEWSTATE" value="two">
      <table id="dnn_ctr419_TimKiemCCHNY_grvCCHNY"><tr><th>STT</th></tr><tr>
      <td>1</td><td>Nguyễn Công Viên</td><td>Việt Nam</td><td>
      <a href="javascript:__doPostBack('dnn$ctr419$TimKiemCCHNY$grvCCHNY$ctl02$btnSoChungChi','')">008380/HCM-CCHN</a>
      </td><td>Nội tổng hợp</td><td>Đang hoạt động</td><td>199228</td></tr></table>'''
    detail = '''<div>Thông tin chi tiết chứng chỉ hành nghề Y
      Họ tên: Nguyễn Công Viên Quốc tịch: Việt Nam Số chứng chỉ: 008380/HCM-CCHN
      Nơi cấp chứng chỉ: Sở Y tế TP. Hồ Chí Minh Ngày cấp chứng chỉ: 13/05/2013
      Phạm vi hành nghề: Khám bệnh, chữa bệnh chuyên khoa Nội tổng hợp |
      Tình trạng: Đang hoạt động Đơn vị công tác:</div>'''
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(200, text=(initial if calls == 1 else search if calls == 2 else detail),
                              headers={"content-type": "text/html; charset=utf-8"})

    result = MedinetPublicPortalAdapter(transport=httpx.MockTransport(handler)).lookup({
        "license_number": "008380/HCM-CCHN"})
    assert result["outcome"] == "FOUND"
    assert result["fields"]["full_name"] == "Nguyễn Công Viên"
    assert result["fields"]["issued_on"] == "2013-05-13"
    assert result["license_status"] == "ACTIVE"
    assert calls == 3


def test_medinet_default_rows_are_not_a_match():
    initial = '<input type="hidden" name="__VIEWSTATE" value="one">'
    unrelated = '''<table id="dnn_ctr419_TimKiemCCHNY_grvCCHNY"><tr><th>STT</th></tr><tr>
      <td>1</td><td>Người khác</td><td>Việt Nam</td><td>000001/HCM-CCHN</td>
      <td>Nội khoa</td><td>Đang hoạt động</td><td>1</td></tr></table>'''
    responses = iter((initial, unrelated))
    adapter = MedinetPublicPortalAdapter(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, text=next(responses))))
    result = adapter.lookup({"license_number": "018967/HNO-CCHN"})
    assert result["outcome"] == "NOT_FOUND"
    assert result["nonmatching_rows"] == 1


def test_ydct_adapter_exact_match_and_one_of_two_cascade_passes():
    def handler(request):
        return httpx.Response(200, json={"success": True, "result": {"totalCount": 1, "items": [{
            "soGiayCCHN": "YDCT-42", "tenNguoiDeNghiCapCCHN": "Nguyễn Minh An",
            "noiCapChungChiHanhNghe": "Bộ Y tế", "ngayCapGiay": "2025-06-01T00:00:00",
            "phamViHoatDong": "Y học cổ truyền", "isActive": True,
        }]}})

    ydct = YdctPublicPortalAdapter(transport=httpx.MockTransport(handler))

    class NotFound:
        def lookup(self, fields):
            return {"source_id": "medinet-tphcm", "technical_status": "SUCCEEDED", "outcome": "NOT_FOUND",
                    "fields": {}, "license_status": "UNKNOWN"}

    result = PublicPortalCascadeAdapter([NotFound(), ydct]).lookup({"license_number": "YDCT-42"})
    assert result["outcome"] == "FOUND"
    assert result["matched_source_id"] == "moh-ydct"
    assert result["fields"]["issued_on"] == "2025-06-01"
    assert [item["outcome"] for item in result["sources_checked"]] == ["NOT_FOUND", "FOUND"]


def test_cascade_does_not_hide_conflicting_records():
    class Found:
        def __init__(self, source, name):
            self.source, self.name = source, name

        def lookup(self, fields):
            return {"source_id": self.source, "technical_status": "SUCCEEDED", "outcome": "FOUND",
                    "fields": {"license_number": "X-1", "issuer": "Cơ quan", "full_name": self.name},
                    "license_status": "ACTIVE"}

    result = PublicPortalCascadeAdapter([Found("one", "Nguyễn A"), Found("two", "Nguyễn B")]).lookup({
        "license_number": "X-1"})
    assert result["outcome"] == "AMBIGUOUS"
    assert result["error_code"] == "PORTAL_RECORD_CONFLICT"


def test_authorized_api_sends_minimum_fields_and_validates_contract():
    def handler(request):
        assert request.url == httpx.URL("https://api.issuer.example/v1/lookup")
        body = json.loads(request.content)
        assert body == {"license_number": "008380/HCM-CCHN", "full_name": "Nguyễn Công Viên",
                        "issuer": "Sở Y tế TP.HCM"}
        assert "identity_document_number" not in body
        return httpx.Response(200, json={"found": True, "record": {
            "license_number": "008380/HCM-CCHN", "issuer": "Sở Y tế TP.HCM",
            "full_name": "Nguyễn Công Viên", "date_of_birth": "1960-04-05",
        }, "license_status": "ACTIVE", "reference": "issuer-record-1"})

    adapter = AuthorizedOfficialApiAdapter("https://api.issuer.example/v1/lookup", "api.issuer.example",
                                           transport=httpx.MockTransport(handler))
    result = adapter.lookup({"license_number": "008380/HCM-CCHN", "full_name": "Nguyễn Công Viên",
                             "issuer": "Sở Y tế TP.HCM", "identity_document_number": "020241683"})
    assert result["outcome"] == "FOUND" and result["license_status"] == "ACTIVE"
    assert result["response_sha256"]


def test_authorized_api_not_found_and_fail_closed_behaviour():
    not_found = AuthorizedOfficialApiAdapter("https://api.issuer.example/v1/lookup", "api.issuer.example",
        transport=httpx.MockTransport(lambda request: httpx.Response(404, json={"detail": "missing"}))).lookup({
            "license_number": "NO-SUCH-LICENSE"})
    assert not_found["outcome"] == "NOT_FOUND"
    redirected = AuthorizedOfficialApiAdapter("https://api.issuer.example/v1/lookup", "api.issuer.example",
        transport=httpx.MockTransport(lambda request: httpx.Response(302, headers={"location": "https://evil.test"}))).lookup({
            "license_number": "008380/HCM-CCHN"})
    assert redirected["outcome"] == "UNAVAILABLE" and redirected["error_code"] == "SOURCE_REDIRECT_REJECTED"
    changed = AuthorizedOfficialApiAdapter("https://api.issuer.example/v1/lookup", "api.issuer.example",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={
            "found": True, "record": {"license_number": "X", "unexpected": "field"}}))).lookup({
                "license_number": "X"})
    assert changed["outcome"] == "UNAVAILABLE" and changed["error_code"] == "SOURCE_SCHEMA_CHANGED"
    with pytest.raises(InvalidInputError):
        AuthorizedOfficialApiAdapter("https://evil.test/v1/lookup", "api.issuer.example")


def test_decode_actual_content_and_quality_flags():
    stream = io.BytesIO()
    Image.new("RGB", (400, 400), "white").save(stream, "PNG")
    result = inspect_image(stream.getvalue())
    assert result["mime"] == "image/png"
    assert "POSSIBLY_BLURRY" in result["flags"]
    for invalid in (b"<svg></svg>", b"", b"not a jpeg"):
        with pytest.raises(InvalidInputError):
            inspect_image(invalid)
    assert recognize([stream.getvalue()], None)["error_code"] == "OCR_NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_credentials_never_use_development_auth_bypass(client, monkeypatch):
    monkeypatch.setenv("DEV_BYPASS_AUTH", "1")
    response = await client.get("/api/v1/credentials/documents")
    assert response.status_code == 401
