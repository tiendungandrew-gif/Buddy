"""Deterministic evidence-backed extraction and three-way comparison."""
import hashlib
import json
import re
import unicodedata
from datetime import date
from difflib import SequenceMatcher

from backend.models.credentials import CredentialFields

RULESET_VERSION = "credential-rules-5"
FIELD_NAMES = tuple(CredentialFields.model_fields)


def fingerprint(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split()).casefold()


def unaccent(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", normalized(value)) if not unicodedata.combining(c)).replace("đ", "d")


def compact(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unaccent(value))


def match(field: str, left: str | None, right: str | None) -> str:
    if not left or not right:
        return "MISSING"
    if left == right:
        return "EXACT_MATCH"
    if field in ("date_of_birth", "identity_document_issued_on", "issued_on", "expires_on"):
        return "CONFLICT"
    if normalized(left) == normalized(right):
        return "NORMALIZED_MATCH"
    if field in ("full_name", "issuer", "identity_document_type", "identity_document_issuer",
                 "professional_title", "practice_scope"):
        if unaccent(left) == unaccent(right):
            return "NORMALIZED_MATCH"
        if SequenceMatcher(None, normalized(left), normalized(right)).ratio() >= 0.88:
            return "POSSIBLE_MATCH"
    return "CONFLICT"


def compare(document: dict, source: dict, employee: dict, outcome: str) -> dict:
    fields = []
    for field in FIELD_NAMES:
        a, b, c = document.get(field), source.get(field), employee.get(field)
        fields.append({"field": field, "values": {"document": a, "issuer_source": b, "employee": c},
                       "pairs": {"document_source": match(field, a, b),
                                 "document_employee": match(field, a, c), "source_employee": match(field, b, c)}})
    pairs = [result for f in fields for result in f["pairs"].values()]
    required = ("diploma_number", "issuer", "full_name") if document.get("diploma_number") else (
        "license_number", "issuer", "full_name")
    source_matches = all(match(f, document.get(f), source.get(f)) in ("EXACT_MATCH", "NORMALIZED_MATCH") for f in required)
    overall = "CONFLICT" if "CONFLICT" in pairs else (
        "NO_CONFLICT_IN_AVAILABLE_FIELDS" if source_matches and outcome == "FOUND" and "POSSIBLE_MATCH" not in pairs
        else "INSUFFICIENT_DATA")
    identity_assessment = _identity_assessment(document, source, employee)
    routing = ("READY_FOR_PROFESSIONAL_REVIEW"
               if outcome == "FOUND" and source.get("license_status") not in {"SUSPENDED", "REVOKED", "EXPIRED"}
               and overall == "NO_CONFLICT_IN_AVAILABLE_FIELDS"
               and identity_assessment == "SAME_PERSON_SUPPORTED"
               else "ESCALATE_TO_APPROVER")
    return {"ruleset_version": RULESET_VERSION, "fields": fields, "overall": overall,
            "identity_assessment": identity_assessment, "scope_assessment": "PROFESSIONAL_REVIEW_REQUIRED",
            "routing": routing,
            "missing_fields": [f["field"] for f in fields if "MISSING" in f["pairs"].values()]}


def _identity_assessment(document: dict, source: dict, employee: dict) -> str:
    """Support a same-person link without claiming biometric identity verification."""
    identity_fields = ("full_name", "date_of_birth", "identity_document_number")
    observed = []
    for field in identity_fields:
        for left, right in ((document.get(field), employee.get(field)),
                            (document.get(field), source.get(field)),
                            (source.get(field), employee.get(field))):
            if left and right:
                observed.append((field, match(field, str(left), str(right))))
    if any(result == "CONFLICT" for _, result in observed):
        return "IDENTITY_CONFLICT"
    name_document_employee = match("full_name", document.get("full_name"), employee.get("full_name"))
    name_document_source = match("full_name", document.get("full_name"), source.get("full_name"))
    accepted_name = {"EXACT_MATCH", "NORMALIZED_MATCH", "POSSIBLE_MATCH"}
    strong_document_employee = any(
        match(field, document.get(field), employee.get(field)) == "EXACT_MATCH"
        for field in ("date_of_birth", "identity_document_number")
    )
    source_stable_fields = [field for field in ("date_of_birth", "identity_document_number")
                            if source.get(field)]
    source_stable_match = (not source_stable_fields or all(
        match(field, document.get(field), source.get(field)) == "EXACT_MATCH"
        for field in source_stable_fields
    ))
    if (name_document_employee in accepted_name and name_document_source in accepted_name
            and strong_document_employee and source_stable_match):
        return "SAME_PERSON_SUPPORTED"
    return "INSUFFICIENT_IDENTITY_DATA"


def _bounds(line):
    box = line.get("bbox") or []
    xs, ys = ([point[0] for point in box] or [0]), ([point[1] for point in box] or [0])
    return min(xs), min(ys), max(xs), max(ys)


def _field(value=None, raw=None, status="not_present_on_page", *, evidence=(), method="RULE_V2",
           source_label=None, warnings=()):
    candidates = [{"value": quote, "line_id": line["line_id"], "page": line.get("page", 1),
                   "bbox": line.get("bbox"), "ocr_confidence": line.get("confidence")}
                  for line, quote in evidence]
    return {"value": value, "raw_value": raw, "normalized_value": value, "status": status,
            "candidates": candidates, "source_label": source_label, "extraction_method": method,
            "evidence": candidates, "warnings": list(warnings), "requires_confirmation": True}


def _label_value(text, labels):
    raw = unaccent(text)
    for label in labels:
        pattern = re.sub(r"\s+", lambda _: r"[\s,.'’:-]*", unaccent(label))
        found = re.search(pattern, raw, re.I)
        if found:
            return text[found.end():].lstrip(" .,:;-"), text[:found.end()].strip(" .,:;-")
    return None, None


def _date_value(raw):
    found = re.search(r"(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})(?!\d)", raw)
    if not found:
        return None
    try:
        return date(int(found.group(3)), int(found.group(2)), int(found.group(1))).isoformat()
    except ValueError:
        return None


def _prepare(lines):
    prepared, counts = [], {}
    for line in lines:
        page = int(line.get("page", 1))
        counts[page] = counts.get(page, 0) + 1
        item = dict(line)
        item.setdefault("line_id", f"p{page}-base-l{counts[page]}")
        item["bounds"] = _bounds(item)
        prepared.append(item)
    return prepared


def _extract_license(lines):
    def number_in(text):
        # Dotted writing guides are commonly recognized between the red digits.
        # Reject letters so dates and legal references cannot become a licence.
        candidate = re.sub(r"^\s*s[oố6]\s*[:.]?", "", text, flags=re.I)
        combined = re.match(r"^\s*(\d{5,10})(?=\s*/\s*[A-Z0-9]{2,5}\s*-\s*CCHN\b)", candidate, re.I)
        if combined:
            return combined.group(1)
        if re.search(r"[a-z]", unaccent(candidate), re.I):
            return None
        digits = re.sub(r"\D", "", candidate)
        return digits if 5 <= len(digits) <= 10 else None

    def suffix_in(text):
        found = re.search(r"/?\s*([A-Z]{2,5})\s*-\s*CCHN\b", text, re.I)
        return f"/{found.group(1).upper()}-CCHN" if found else None

    for line in lines:
        if compact(line["text"]) not in ("so", "s6") and not compact(line["text"]).startswith(("so", "s6")):
            continue
        x1, y1, _, y2 = line["bounds"]
        height = max(10, y2 - y1)
        nearby = [item for item in lines if item.get("page", 1) == line.get("page", 1)
                  and abs(((item["bounds"][1] + item["bounds"][3]) / 2) - ((y1 + y2) / 2)) <= height * 1.25
                  and item["bounds"][0] >= x1 and item is not line]
        nearby.sort(key=lambda item: item["bounds"][0])
        candidates = [line, *nearby]
        number = next(((item, number_in(item["text"])) for item in candidates if number_in(item["text"])), None)
        suffix = next(((item, suffix_in(item["text"])) for item in candidates if suffix_in(item["text"])), None)
        if number:
            number_line, number_value = number
            selected = [(number_line, number_line["text"].strip())]
            raw = number_value
            if suffix:
                suffix_line, suffix_value = suffix
                if suffix_line is not number_line:
                    selected.append((suffix_line, suffix_line["text"].strip()))
                raw += suffix_value
            return _field(raw, " | ".join(value for _, value in selected),
                          "extracted" if suffix else "needs_review", evidence=selected,
                          source_label=line["text"], warnings=() if suffix else ("LICENSE_SUFFIX_NOT_READ",))
    explicit = []
    for line in lines:
        value, label = _label_value(line["text"], ("số giấy phép", "số chứng chỉ", "s gi&y phép"))
        if value:
            explicit.append((line, value, label))
    if len(explicit) == 1:
        line, value, label = explicit[0]
        return _field(value, value, "extracted", evidence=((line, value),), source_label=label)
    if len(explicit) > 1:
        return _field(status="ambiguous", evidence=tuple((line, value) for line, value, _ in explicit),
                      warnings=("MULTIPLE_LICENSE_NUMBERS",))
    direct = [(line, re.fullmatch(r"\d{5,10}", line["text"].strip())) for line in lines
              if line.get("provenance") == "TARGETED_LICENSE_RECOGNITION"]
    direct = [(line, found.group(0)) for line, found in direct if found]
    if len(direct) == 1:
        line, value = direct[0]
        return _field(value, value, "needs_review", evidence=((line, value),),
                      source_label="Vùng số chứng chỉ đầu trang",
                      warnings=("LICENSE_SUFFIX_NOT_READ", "TARGETED_OCR_REQUIRES_HUMAN_CONFIRMATION"))
    return _field(status="unreadable", warnings=("LICENSE_HEADER_NOT_READ",))


def _extract_issuer(lines):
    health = next((line for line in lines if compact(line["text"]) == "soyte"), None)
    if not health:
        return _field(status="unreadable", warnings=("ISSUER_HEADER_NOT_READ",))
    hx1, hy1, _, _ = health["bounds"]
    authority = next((line for line in lines if line.get("page", 1) == health.get("page", 1)
                      and line["bounds"][1] <= hy1 and abs(line["bounds"][0] - hx1) < 180
                      and "ubnd" in compact(line["text"])), None)
    evidence = [(health, health["text"])]
    if authority:
        evidence.insert(0, (authority, authority["text"]))
        authority_part = re.split(r"\bCONG\s*HOA\b", authority["text"], maxsplit=1, flags=re.I)[0]
        locality = re.sub(r"^\s*UBND\s*", "", authority_part, flags=re.I).strip()
        value = f"SO Y TE {locality}".strip()
        return _field(value, " | ".join(text for _, text in evidence), "needs_review", evidence=evidence,
                      source_label="Khối cơ quan đầu trang", warnings=("ACCENTS_REQUIRE_HUMAN_CONFIRMATION",))
    return _field("SO Y TE", health["text"], "needs_review", evidence=evidence, source_label="Cơ quan đầu trang",
                  warnings=("ISSUER_LOCALITY_NOT_READ", "ACCENTS_REQUIRE_HUMAN_CONFIRMATION"))


def _extract_label(lines, labels, *, kind, map_qualification=False):
    for line in lines:
        value, label = _label_value(line["text"], labels)
        # The Latin recognizer regularly drops one or two letters from
        # "Văn bằng chuyên môn" while keeping the colon and value intact.
        if value is None and map_qualification and compact(line["text"]).startswith("vanbangchuyenm"):
            parts = re.split(r"[:;]", line["text"], maxsplit=1)
            if len(parts) == 2:
                label, value = parts[0], parts[1]
        if value:
            raw = value.strip()
            normalized_value = _date_value(raw) if kind == "date" else raw
            if kind == "date" and not normalized_value:
                return _field(None, raw, "unreadable", evidence=((line, raw),), source_label=label,
                              warnings=("INVALID_OR_UNREADABLE_DATE",))
            warnings = ["OCR_TEXT_REQUIRES_HUMAN_CONFIRMATION"] if kind != "date" else []
            if map_qualification:
                warnings.append("MAPPED_FROM_PROFESSIONAL_QUALIFICATION")
            return _field(normalized_value, raw, "needs_review" if warnings else "extracted",
                          evidence=((line, raw),), source_label=label, warnings=warnings)
    return _field(status="unreadable", warnings=("LABEL_OR_VALUE_NOT_READ",))


def _extract_scope(lines):
    for index, line in enumerate(lines):
        value, label = _label_value(line["text"], ("phạm vi hoạt động chuyên môn", "phạm vi hành nghề"))
        if value is None:
            continue
        selected = [(line, value.strip())] if value.strip() else []
        bottom = line["bounds"][3]
        base_height = max(10, line["bounds"][3] - line["bounds"][1])
        for following in lines[index + 1:index + 5]:
            if following.get("page", 1) != line.get("page", 1):
                break
            if (following["bounds"][1] - bottom > base_height * 1.8
                    or compact(following["text"]).startswith(("thanhpho", "ngay", "ktgiamdoc", "giamdoc"))):
                break
            if following.get("confidence", 1) < 0.45 or len(following["text"].strip()) < 3:
                continue
            selected.append((following, following["text"].strip()))
            bottom = following["bounds"][3]
        if not selected:
            return _field(status="unreadable", source_label=label, warnings=("SCOPE_VALUE_NOT_READ",))
        raw = " ".join(text for _, text in selected).strip()
        return _field(raw, raw, "needs_review", evidence=selected, source_label=label,
                      warnings=("MULTILINE_OCR_TEXT_REQUIRES_HUMAN_CONFIRMATION",))
    return _field(status="unreadable", warnings=("SCOPE_LABEL_NOT_READ",))


def _extract_issue_date(lines):
    for index, line in enumerate(lines):
        text = unaccent(line["text"])
        if "ngay" not in text or "thang" not in text:
            continue
        evidence = [(line, line["text"])]
        combined = text
        # Signature dates are often split into two OCR boxes: the first contains
        # "ngay ... thang ..." and the next contains "nam 20xx".
        for following in lines[index + 1:index + 3]:
            if following.get("page", 1) != line.get("page", 1):
                break
            gap = following["bounds"][1] - line["bounds"][3]
            height = max(10, line["bounds"][3] - line["bounds"][1])
            if gap > height * 2.5:
                break
            following_text = unaccent(following["text"])
            if re.search(r"\bnam\s*\d{4}\b", following_text):
                combined += " " + following_text
                evidence.append((following, following["text"]))
                break
        marker = re.search(r"ngay\s*(\d{1,2}).*?thang\s*(\d{1,2}).*?nam\s*(\d{4})", combined)
        if marker:
            raw = marker.group(0)
            try:
                value = date(int(marker.group(3)), int(marker.group(2)), int(marker.group(1))).isoformat()
                return _field(value, raw, "needs_review", evidence=evidence, source_label="Ngày ký cuối chứng chỉ",
                              warnings=("HANDWRITTEN_DATE_REQUIRES_HUMAN_CONFIRMATION",))
            except ValueError:
                pass
        return _field(None, " ".join(value for _, value in evidence), "unreadable", evidence=evidence,
                      source_label="Ngày ký cuối chứng chỉ",
                      warnings=("HANDWRITTEN_DATE_INCOMPLETE",))
    legacy_certificate = any("cchn" in compact(line["text"]) for line in lines)
    if legacy_certificate:
        return _field(status="unreadable", warnings=("SIGNATURE_DATE_NOT_READ",))
    return _field(status="not_present_on_page")


def _extract_identity(lines):
    """Read the identity block without confusing its issue date with the certificate date."""
    for index, line in enumerate(lines):
        normalized_line = compact(line["text"])
        has_identity_label = any(token in normalized_line for token in
                                 ("chungminhnhandan", "cmnd", "cancuoccongdan", "cccd"))
        # Typical OCR corruption: "chứng" -> "churng". Require both the
        # identity phrase and a 9-12 digit candidate before accepting it.
        has_legacy_label_with_number = ("nhandan" in normalized_line
                                        and re.search(r"(?<!\d)\d{9,12}(?!\d)", line["text"]))
        if not has_identity_label and not has_legacy_label_with_number:
            continue
        number_match = re.search(r"(?<!\d)(\d{9,12})(?!\d)", line["text"])
        document_type = "CCCD" if any(token in normalized_line for token in ("cancuoccongdan", "cccd")) else "CMND"
        type_field = _field(document_type, document_type, "extracted", evidence=((line, line["text"]),),
                            source_label="Loại giấy tờ định danh")
        number_field = (_field(number_match.group(1), number_match.group(1), "extracted",
                               evidence=((line, number_match.group(1)),), source_label=line["text"])
                        if number_match else _field(status="unreadable", evidence=((line, line["text"]),),
                                                    warnings=("IDENTITY_NUMBER_NOT_READ",)))
        issued_field = _field(status="not_present_on_page")
        issuer_field = _field(status="not_present_on_page")
        for following in lines[index:index + 4]:
            issue_value, issue_label = _label_value(following["text"], ("ngày cấp",))
            if issue_value is not None:
                parsed = _date_value(issue_value)
                issued_field = (_field(parsed, issue_value, "extracted", evidence=((following, issue_value),),
                                       source_label=issue_label) if parsed else
                                _field(None, issue_value, "unreadable", evidence=((following, issue_value),),
                                       source_label=issue_label, warnings=("INVALID_OR_UNREADABLE_DATE",)))
            issuer_value, issuer_label = _label_value(following["text"], ("nơi cấp",))
            if issuer_value:
                issuer_field = _field(issuer_value.strip(), issuer_value.strip(), "needs_review",
                                      evidence=((following, issuer_value.strip()),), source_label=issuer_label,
                                      warnings=("OCR_TEXT_REQUIRES_HUMAN_CONFIRMATION",))
        return type_field, number_field, issued_field, issuer_field
    missing = _field(status="not_present_on_page")
    return missing, _field(status="not_present_on_page"), _field(status="not_present_on_page"), _field(status="not_present_on_page")


def extract_fields(lines: list[dict]) -> dict:
    lines = _prepare(lines)
    identity_type, identity_number, identity_issued_on, identity_issuer = _extract_identity(lines)
    result = {
        "license_number": _extract_license(lines), "issuer": _extract_issuer(lines),
        "full_name": _extract_label(lines, ("họ và tên", "họ tên"), kind="name"),
        "date_of_birth": _extract_label(lines, ("ngày, tháng, năm sinh", "ngày tháng năm sinh", "ngày sinh"), kind="date"),
        "identity_document_type": identity_type,
        "identity_document_number": identity_number,
        "identity_document_issued_on": identity_issued_on,
        "identity_document_issuer": identity_issuer,
        "issued_on": _extract_issue_date(lines),
        "expires_on": _field(status="not_present_on_page", warnings=("NO_EXPLICIT_EXPIRY_LABEL",)),
        "professional_title": _extract_label(lines, ("chức danh chuyên môn", "chức danh", "văn bằng chuyên môn"), kind="text", map_qualification=True),
        "practice_scope": _extract_scope(lines),
    }
    CredentialFields.model_validate({name: item["value"] for name, item in result.items()})
    return result
