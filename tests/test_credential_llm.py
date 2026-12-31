import json
from types import SimpleNamespace

import httpx
import pytest

from backend.services.credentials.llm_extract import extract_with_llm, prepare_lines, validate_selections
from backend.services.credentials.rules import FIELD_NAMES


def selections(**values):
    return {name: values.get(name, {"operation": "MISSING", "evidence": []}) for name in FIELD_NAMES}


def choice(operation, *parts):
    return {"operation": operation, "evidence": [{"line_id": line_id, "quote": quote} for line_id, quote in parts]}


def lines(*texts):
    return [{"text": text, "page": 1, "bbox": [[0, i * 20], [600, i * 20], [600, i * 20 + 10], [0, i * 20 + 10]],
             "confidence": 0.95} for i, text in enumerate(texts)]


def settings(**overrides):
    return SimpleNamespace(**{
        "credential_llm_enabled": True, "credential_llm_base_url": None, "credential_llm_model": None,
        "credential_llm_api_key": "", "credential_llm_timeout_seconds": 5,
        "openai_api_key": "test-only-key", "model_small": "synthetic-model", **overrides})


def test_exact_evidence_constructs_values_without_repairing_ocr():
    source = lines("Số: MOCK-", "0042/HCM-CCHN", "Ho va ten: NGUYEN MINH AN", "Ngay,thang,nam sinh: 21/04/1993")
    raw = selections(license_number=choice("JOIN_COMPACT", ("p1-l1", "MOCK-"), ("p1-l2", "0042/HCM-CCHN")),
                     full_name=choice("COPY", ("p1-l3", "NGUYEN MINH AN")),
                     date_of_birth=choice("DATE_DMY", ("p1-l4", "21/04/1993")))
    result = validate_selections(raw, source, prepare_lines(source))
    assert result["license_number"]["value"] == "MOCK-0042/HCM-CCHN"
    assert result["full_name"]["value"] == "NGUYEN MINH AN"
    assert result["date_of_birth"]["value"] == "1993-04-21"
    assert all(value["requires_confirmation"] for value in result.values())


@pytest.mark.parametrize("evidence", [("p1-l99", "An"), ("p1-l1", "Nguyễn Minh An")])
def test_hallucinated_quote_or_id_is_rejected(evidence):
    source = lines("Ho va ten: NGUYEN MINH AN")
    result = validate_selections(selections(full_name=choice("COPY", evidence)), source, prepare_lines(source))
    assert result["full_name"]["value"] is None
    assert "INVALID_EVIDENCE" in result["full_name"]["validation_warnings"]


def test_identity_dates_addresses_and_numbers_are_not_sent():
    source = lines("Giấy chứng minh nhân dân số: 123456789", "Ngày cấp: 21/04/2000 Nơi cấp: Công an X",
                   "Chỗ ở hiện nay: số 12 phố thử", "Phường giả lập, quận thử",
                   "Văn bằng chuyên môn: Bác sĩ", "Phạm vi hoạt động chuyên môn: Nội khoa")
    prepared = prepare_lines(source)
    assert all("[REDACTED" in item["text"] for item in prepared[:4])
    assert prepared[4]["text"] == source[4]["text"]
    raw = selections(issued_on=choice("DATE_DMY", ("p1-l2", "21/04/2000")))
    assert validate_selections(raw, source, prepared)["issued_on"]["value"] is None


def test_identity_date_on_separate_line_is_rejected_by_context():
    source = lines("Giấy chứng minh nhân dân số:", "Ngày cấp: 21/04/2000")
    raw = selections(issued_on=choice("DATE_DMY", ("p1-l2", "21/04/2000")))
    prepared = prepare_lines(source)
    assert "[REDACTED" in prepared[1]["text"]
    prepared[1]["text"] = source[1]["text"]  # Exercise the second safety layer independently.
    result = validate_selections(raw, source, prepared)
    assert "IDENTITY_OR_LEGAL_DATE" in result["issued_on"]["validation_warnings"]


def test_qualification_is_not_automatically_professional_title():
    source = lines("Văn bằng chuyên môn: Bác sĩ")
    raw = selections(professional_title=choice("COPY", ("p1-l1", "Bác sĩ")))
    result = validate_selections(raw, source, prepare_lines(source))
    assert result["professional_title"]["value"] is None
    assert "QUALIFICATION_NOT_TITLE" in result["professional_title"]["validation_warnings"]


def test_date_order_conflict_and_invalid_dates():
    source = lines("Ngày cấp chứng chỉ: 21/04/2025", "Hết hạn: 20/04/2020", "Ngày sinh: 31/02/1993")
    raw = selections(issued_on=choice("DATE_DMY", ("p1-l1", "21/04/2025")),
                     expires_on=choice("DATE_DMY", ("p1-l2", "20/04/2020")),
                     date_of_birth=choice("DATE_DMY", ("p1-l3", "31/02/1993")))
    result = validate_selections(raw, source, prepare_lines(source))
    assert all(result[name]["value"] is None for name in ("issued_on", "expires_on", "date_of_birth"))


@pytest.mark.asyncio
async def test_bounded_http_request_validates_response_and_has_no_tools_or_profile():
    source = lines("Họ tên: NHAN VAT GIA LAP", "CMND: 123456789")
    def handler(request):
        payload = json.loads(request.content)
        assert "tools" not in payload and "123456789" not in request.content.decode()
        assert set(json.loads(payload["messages"][1]["content"])) == {"pages", "lines"}
        assert request.headers["authorization"] == "Bearer test-only-key"
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(
            selections(full_name=choice("COPY", ("p1-l1", "NHAN VAT GIA LAP"))))}}], "usage": {"total_tokens": 42}})
    result = await extract_with_llm(source, [{"page": 1, "width": 900, "height": 900}], settings(), transport=httpx.MockTransport(handler))
    assert result["technical_status"] == "SUCCEEDED"
    assert result["draft_fields"]["full_name"]["value"] == "NHAN VAT GIA LAP"
    assert result["redacted_lines"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("status,body,code", [
    (429, {}, "LLM_HTTP_429"),
    (200, {"choices": [{"finish_reason": "length"}]}, "LLM_INCOMPLETE_RESPONSE"),
    (200, {"choices": [{"finish_reason": "stop", "message": {"content": "not json"}}]}, "LLM_INVALID_RESPONSE"),
    (200, {"choices": [{"finish_reason": "stop", "message": {"content": '{}'}}]}, "LLM_INVALID_RESPONSE"),
])
async def test_failed_model_responses_do_not_claim_extraction(status, body, code):
    result = await extract_with_llm(lines("synthetic"), [], settings(), transport=httpx.MockTransport(lambda r: httpx.Response(status, json=body)))
    assert result["technical_status"] == "FAILED" and result["error_code"] == code
    assert "draft_fields" not in result


@pytest.mark.asyncio
async def test_timeout_and_disabled_mode():
    def timeout(request):
        raise httpx.ReadTimeout("test")
    result = await extract_with_llm(lines("synthetic"), [], settings(), transport=httpx.MockTransport(timeout))
    assert result["error_code"] == "LLM_TIMEOUT"
    result = await extract_with_llm(lines("synthetic"), [], settings(credential_llm_enabled=False), transport=httpx.MockTransport(timeout))
    assert result["error_code"] == "LLM_DISABLED"


@pytest.mark.asyncio
async def test_dedicated_destination_never_receives_other_provider_key():
    def handler(request):
        assert "authorization" not in request.headers
        return httpx.Response(401)
    await extract_with_llm(lines("synthetic"), [], settings(credential_llm_base_url="https://other.invalid/v1"), transport=httpx.MockTransport(handler))
