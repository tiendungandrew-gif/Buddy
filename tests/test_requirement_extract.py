"""The gate between the LLM and the mandatory floor: nothing enters without a real quote."""

from backend.services.plans.extract import (
    MAX_KEY_LENGTH,
    MAX_REQUIREMENTS,
    Document,
    ExtractedRequirement,
    ExtractedSet,
    deadline_in_quote,
    documents_payload,
    phase_for,
    quote_in_document,
    slug,
    validate,
)

DOCS = [
    Document(
        document_id="BX-VERIFY",
        title="Xác nhận hoàn thành đào tạo",
        content="Ngày đầu, đọc nội quy có thể tự xác nhận đã đọc. Khóa học trực tuyến phải có kết quả hoàn thành từ hệ thống học tập.",
        topic_key="BX-VERIFY",
    ),
    Document(
        document_id="BX-START",
        title="Tiếp nhận ngày đầu",
        content="Ngày đầu nhân viên mới đến bàn tiếp nhận A lúc 08:00, gặp SIM-HR.",
        topic_key="BX-START",
    ),
]


def item(**over) -> ExtractedRequirement:
    base = {
        "key": "doc-noi-quy",
        "title": "Đọc nội quy",
        "offset_days": 0,
        "verify_by": "self",
        "source_document_id": "BX-VERIFY",
        "source_quote": "Ngày đầu, đọc nội quy có thể tự xác nhận đã đọc.",
    }
    return ExtractedRequirement(**{**base, **over})


def run(*items) -> tuple[list, list]:
    result = validate(ExtractedSet(items=list(items)), DOCS)
    return result.accepted, [r["reason"] for r in result.rejected]


def test_a_real_quote_is_accepted_with_its_document_and_topic():
    accepted, rejected = run(item())
    assert rejected == []
    assert accepted[0]["source_document_id"] == "BX-VERIFY"
    assert accepted[0]["source_quote"] == "Ngày đầu, đọc nội quy có thể tự xác nhận đã đọc."
    # The topic comes from the document, never from the model.
    assert accepted[0]["topic_key"] == "BX-VERIFY" and accepted[0]["sort_order"] == 10


def test_topic_key_from_the_model_is_overwritten_by_the_document():
    accepted, _ = run(item(topic_key="BX-SOMETHING-ELSE"))
    assert accepted[0]["topic_key"] == "BX-VERIFY"


def test_invented_quote_is_rejected():
    accepted, rejected = run(item(source_quote="Nhân viên phải nộp chứng chỉ PCCC bản gốc."))
    assert accepted == [] and rejected == ["quote_not_found"]


def test_paraphrased_quote_is_rejected_but_whitespace_and_case_are_forgiven():
    assert run(item(source_quote="NGÀY ĐẦU, đọc   NỘI QUY có thể tự   xác nhận đã đọc."))[1] == []
    assert run(item(source_quote="Người mới tự xác nhận là đã đọc nội quy xong."))[1] == ["quote_not_found"]


def test_quote_from_another_document_is_rejected():
    assert run(item(source_document_id="BX-START"))[1] == ["quote_not_found"]


def test_unknown_document_is_rejected():
    assert run(item(source_document_id="BX-LEAVE"))[1] == ["unknown_document"]


def test_unknown_vocabulary_is_rejected():
    assert run(item(verify_by="vibes"))[1] == ["unknown_verify_by"]
    # Vai trò lạ không loại yêu cầu — coi như tài liệu không nêu (normalize_owner_role).
    accepted, rejected = run(item(owner_role="ceo"))
    assert rejected == [] and accepted[0]["owner_role"] is None
    assert run(item(owner_role="mentor"))[1] == []


def test_out_of_range_numbers_are_rejected():
    assert run(item(offset_days=-31))[1] == ["out_of_range"]
    assert run(item(offset_days=366))[1] == ["out_of_range"]
    assert run(item(weight=0))[1] == ["out_of_range"]


def test_phase_is_derived_from_the_deadline_not_taken_from_the_model():
    assert phase_for(-3) == "preboarding"
    assert phase_for(0) == "day1"
    assert phase_for(7) == "week1"
    assert phase_for(30) == "day30"
    assert phase_for(90) == "day90"
    assert run(item(offset_days=0))[0][0]["phase"] == "day1"


def test_deadline_must_be_in_the_quote_not_invented_by_the_model():
    assert run(item(offset_days=None))[1] == ["missing_deadline"]
    assert run(item(offset_days=7))[1] == ["deadline_not_in_quote"]
    assert deadline_in_quote(7, "Phải hoàn thành trong tuần đầu tiên.")
    assert deadline_in_quote(30, "Hoàn thành trong 30 ngày kể từ ngày nhận việc.")
    assert deadline_in_quote(-3, "Hoàn thành 3 ngày trước ngày bắt đầu làm việc.")
    assert not deadline_in_quote(7, "Hoàn thành trước khi vận hành thiết bị.")
    assert not deadline_in_quote(0, "Hoàn thành trước ngày đầu tiên.")


def test_event_deadline_is_kept_verbatim_without_inventing_a_day_offset():
    document = Document("SOP", "Hướng dẫn", "Nhân viên phải hoàn thành đào tạo an toàn trước khi được giao nhiệm vụ độc lập.")
    requirement = item(
        source_document_id="SOP",
        source_quote=document.content,
        offset_days=None,
        deadline_event="trước khi được giao nhiệm vụ độc lập",
    )
    accepted = validate(ExtractedSet(items=[requirement]), [document]).accepted
    assert len(accepted) == 1
    assert accepted[0]["offset_days"] is None
    assert accepted[0]["deadline_event"] == requirement.deadline_event
    assert accepted[0]["phase"] == "preboarding"


def test_prohibitions_are_not_requirements():
    """A document sentence that bans something has no due date and nobody verifies it."""
    for title in ("Không nộp giấy tờ qua chat", "Cấm gửi ảnh người bệnh", "không dùng điểm trắc nghiệm"):
        assert run(item(title=title))[1] == ["prohibition_not_a_task"], title


def test_long_keys_are_truncated():
    accepted, _ = run(item(key="ngay-dau-den-ban-tiep-nhan-a-luc-08-00-gap-sim-hr-va-quan-ly"))
    assert len(accepted[0]["key"]) <= MAX_KEY_LENGTH and not accepted[0]["key"].endswith("-")


def test_duplicate_key_and_duplicate_title_are_rejected_once():
    accepted, rejected = run(item(), item(title="Đọc nội quy lần hai"))
    assert len(accepted) == 1 and rejected == ["duplicate_key"]
    accepted, rejected = run(item(), item(key="doc-noi-quy-2"))
    assert len(accepted) == 1 and rejected == ["duplicate_title"]


def test_same_evidence_cannot_create_two_tasks_with_different_names():
    accepted, rejected = run(
        item(),
        item(key="xac-nhan-noi-quy", title="Xác nhận đã đọc quy định"),
    )
    assert len(accepted) == 1 and rejected == ["duplicate_source_quote"]


def test_keys_are_slugged_so_the_model_cannot_choose_the_shape():
    accepted, _ = run(item(key="Đọc Nội Quy!!"))
    assert accepted[0]["key"] == "doc-noi-quy"


def test_missing_key_and_title_is_rejected():
    assert run(item(key="", title=" "))[1] == ["missing_key_or_title"]


def test_the_floor_is_capped():
    documents = [Document(f"D{i}", f"Tài liệu {i}",
                          f"Ngày đầu, hoàn thành việc {i}.") for i in range(MAX_REQUIREMENTS + 2)]
    many = [item(key=f"k{i}", title=f"Việc {i}", source_document_id=f"D{i}",
                 source_quote=documents[i].content) for i in range(MAX_REQUIREMENTS + 2)]
    result = validate(ExtractedSet(items=many), documents)
    assert len(result.accepted) == MAX_REQUIREMENTS
    assert [row["reason"] for row in result.rejected] == ["over_limit", "over_limit"]


def test_the_model_never_sees_status_or_version_metadata():
    payload = documents_payload(DOCS)
    assert set(payload[0]) == {"document_id", "title", "text"}


def test_quote_helpers():
    assert quote_in_document("gặp SIM-HR", DOCS[1].content)
    assert not quote_in_document("   ", DOCS[1].content)
    assert slug("Khoa Nội — Điều dưỡng") == "khoa-noi-dieu-duong"


def test_prior_cert_needs_the_quote_to_say_so():
    """`accepts_prior_cert` là trường duy nhất bỏ qua được một khoá bắt buộc, nên phải có căn cứ."""
    assert run(item(accepts_prior_cert=True))[1] == ["prior_cert_unsupported"]
    ok, rejected = run(
        item(
            accepts_prior_cert=True,
            source_document_id="BX-START",
            source_quote="Ngày đầu nhân viên mới đến bàn tiếp nhận A lúc 08:00, gặp SIM-HR.",
        )
    )
    assert rejected == ["prior_cert_unsupported"]  # câu trích không nói gì về chứng chỉ


def test_prior_cert_allowed_when_the_document_waives_it():
    docs = [Document(document_id="D", title="T", content="Ngày đầu, chứng chỉ an toàn còn hiệu lực được công nhận thay.")]
    extracted = ExtractedSet(
        items=[
            item(
                accepts_prior_cert=True,
                source_document_id="D",
                source_quote="Ngày đầu, chứng chỉ an toàn còn hiệu lực được công nhận thay.",
            )
        ]
    )
    result = validate(extracted, docs)
    assert result.rejected == [] and result.accepted[0]["accepts_prior_cert"] is True


def test_description_defaults_to_the_verified_quote():
    """Mô tả chuẩn đi vào lộ trình người thật, nên mặc định là câu đã kiểm, không phải prose của model."""
    accepted, _ = run(item())
    assert accepted[0]["description"] == "Ngày đầu, đọc nội quy có thể tự xác nhận đã đọc."


def test_reviewer_wording_survives_revalidation():
    result = validate(ExtractedSet(items=[item()]), DOCS, descriptions={"doc-noi-quy": "Đọc rồi tự tick trong app."})
    assert result.accepted[0]["description"] == "Đọc rồi tự tick trong app."


def test_prohibition_in_the_description_is_rejected_too():
    result = validate(ExtractedSet(items=[item()]), DOCS, descriptions={"doc-noi-quy": "Không được chụp ảnh hồ sơ."})
    assert result.rejected[0]["reason"] == "prohibition_not_a_task"


def test_weight_is_bounded_like_the_agent_path():
    assert run(item(weight=11))[1] == ["out_of_range"]
    assert run(item(weight=10))[1] == []


def test_source_document_title_is_carried_for_display():
    accepted, _ = run(item())
    assert accepted[0]["source_document_title"] == "Xác nhận hoàn thành đào tạo"
