import hashlib
import json

import httpx

from backend.services.credentials.auto import _diploma_fields, automatic_match
from backend.services.credentials.hanoi import lookup_hanoi_license, lookup_hmu


def test_hmu_requires_one_exact_result():
    assert _diploma_fields([{"text": "TRƯỜNG ĐẠI HỌC Y HÀ NỘI"},
                            {"text": "Họ và tên: Nguyễn Văn An"},
                            {"text": "Số hiệu văn bằng: HMU-123"}]) == {
        "issuer": "Đại học Y Hà Nội", "full_name": "Nguyễn Văn An", "diploma_number": "HMU-123"}
    def response(request):
        if request.method == "GET":
            return httpx.Response(200, text="form")
        body = json.loads(request.content)
        expected = hashlib.sha256(json.dumps(dict(sorted(body.items())), ensure_ascii=False,
                                             separators=(",", ":")).encode()).hexdigest()
        assert request.headers["x-check-sum"] == expected
        return httpx.Response(200, json={"success": True, "data": {
            "fullName": "Nguyễn Văn An", "diplomNumber": "HMU-123"}})

    fields = {"issuer": "Đại học Y Hà Nội", "full_name": "Nguyễn Văn An", "diploma_number": "HMU-123"}
    found = lookup_hmu(fields, transport=httpx.MockTransport(response))
    assert automatic_match("HMU_UNIVERSITY_DIPLOMA", fields, found, {"full_name": "Nguyễn Văn An"})
    assert not automatic_match("HMU_UNIVERSITY_DIPLOMA", fields, found, {"full_name": "Nguyễn Văn Bình"})


def test_hmu_unknown_contract_stays_pending():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"success": True, "result": []}))
    result = lookup_hmu({"full_name": "Nguyễn Văn An", "diploma_number": "HMU-123"}, transport=transport)
    assert result["outcome"] == "UNAVAILABLE"


def test_hanoi_requires_exact_number_name_and_birth_date():
    page = '<input type="hidden" name="__VIEWSTATE" value="a"><input type="hidden" name="__EVENTVALIDATION" value="b">'
    cells = ["1", "Nguyễn Văn An", "21/04/1993", "Hà Nội", "Bác sĩ", "Cấp mới", "Nội khoa", "HN-123", "01/01/2025"]
    table = '<table id="ctrl_256961_1308_grvDocument"><tr><th>Họ tên</th></tr><tr>' + ''.join(
        f'<td>{cell}</td>' for cell in cells) + '</tr></table>'
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=page if request.method == "GET" else table))
    fields = {"issuer": "Sở Y tế Hà Nội", "full_name": "Nguyễn Văn An", "license_number": "HN-123",
              "date_of_birth": "1993-04-21"}
    found = lookup_hanoi_license(fields, transport=transport)
    assert automatic_match("KCB_PRACTICE_LICENSE", fields, found,
                           {"full_name": "Nguyễn Văn An", "date_of_birth": "1993-04-21"})
    assert not automatic_match("KCB_PRACTICE_LICENSE", {**fields, "date_of_birth": "1993-04-22"}, found,
                               {"full_name": "Nguyễn Văn An", "date_of_birth": "1993-04-21"})


def test_hanoi_wrong_column_never_verifies():
    page = '<input type="hidden" name="__VIEWSTATE" value="a"><input type="hidden" name="__EVENTVALIDATION" value="b">'
    cells = ["1", "Nguyễn Văn An", "21/04/1993", "Hà Nội", "Bác sĩ", "Cấp mới", "HN-123", "Nội khoa", "01/01/2025"]
    table = '<table id="ctrl_256961_1308_grvDocument"><tr><th>Họ tên</th></tr><tr>' + ''.join(
        f'<td>{cell}</td>' for cell in cells) + '</tr></table>'
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=page if request.method == "GET" else table))
    result = lookup_hanoi_license({"license_number": "HN-123"}, transport=transport)
    assert result["outcome"] == "NOT_FOUND"
