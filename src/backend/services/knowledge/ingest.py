"""HR-reviewed operational knowledge import from a concrete uploaded file.

DB orchestration only. Text extraction lives in `pipeline.extract`,
chunking in `pipeline.chunk`, embeddings in `pipeline.embed`.
"""

import asyncio
import hashlib
import json
import logging
from collections.abc import Awaitable, Callable
from datetime import date
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.db import Session, unit_of_work
from backend.exceptions import ConflictError, InvalidInputError, UpstreamUnavailableError
from backend.security import injection_reason
from backend.services.intake.files import normalize_label
from backend.services.pipeline.chunk import chunk_markdown
from backend.services.pipeline.embed import chunk_embedding_text, dimensions, provider, validate_vector
from backend.services.pipeline.extract import (
    extract_archive,
    extract_document,
)

logger = logging.getLogger(__name__)


async def match_topic(session: AsyncSession, typed: str) -> tuple[str, str | None]:
    """`(slug, key của chủ đề đã có hoặc None)`. Chỉ đọc — không lập chủ đề mới.

    Tách khỏi `resolve_topic` để đường chỉ-đọc (gợi ý phiên bản kế tiếp) dùng đúng luật khớp của
    đường ghi. Hai luật khớp khác nhau thì gợi ý sẽ nói về một chủ đề khác chủ đề thật sẽ nhận.
    """
    typed = (typed or "").strip()
    if not typed:
        raise InvalidInputError("Phải có chủ đề cho tài liệu")
    if len(typed) > 120:
        raise InvalidInputError("Tên chủ đề quá dài")
    slug = normalize_label(typed).replace("_", "-")
    if not slug:
        raise InvalidInputError("Chủ đề phải có ít nhất một chữ cái hoặc chữ số")
    # So khớp trong Python chứ không trong SQL: khớp theo TÊN phải bỏ dấu, mà `unaccent` là
    # extension có thể không được cài ở DB đích. Bảng topics chỉ cỡ vài chục dòng.
    # ponytail: quét cả bảng; đánh index trên cột slug nếu một ngày nào đó topics lên hàng nghìn.
    rows = (await session.execute(text("SELECT key, name FROM topics"))).mappings().all()
    for row in rows:
        if row["key"] == typed or row["key"] == slug or normalize_label(row["name"]).replace("_", "-") == slug:
            return slug, row["key"]
    return slug, None


async def resolve_topic(session: AsyncSession, typed: str, *, actor_user_id: UUID) -> str:
    """Khớp chủ đề HR gõ với chủ đề đã có, hoặc lập chủ đề mới.

    HR gõ bằng tiếng người ("Đào tạo bắt buộc"); khớp theo key trước, rồi theo tên, bỏ dấu và
    không phân biệt hoa thường, nên gõ lệch dấu vẫn trúng chủ đề cũ thay vì đẻ ra bản trùng.
    Chủ đề mới nhận người tải lên làm người phụ trách: ai mang tài liệu vào thì chịu trách nhiệm
    trả lời về nó cho tới khi HR giao lại.
    """
    typed = (typed or "").strip()
    slug, existing = await match_topic(session, typed)
    if existing is not None:
        return existing
    await session.execute(
        text("INSERT INTO topics (key, name, volatility, owner_staff_id) "
             "VALUES (:key, :name, 'low', (SELECT staff_id FROM users WHERE id = :actor))"),
        {"key": slug, "name": typed, "actor": actor_user_id},
    )
    logger.info("knowledge_topic_created", extra={"topic_key": slug})
    return slug


async def _import_document(
    session: AsyncSession, *, changeset_id: UUID, filename: str, data: bytes,
    title: str, topic_key: str, version: str, effective_from: date,
    source_organization: str, actor_user_id: UUID, source_uri: str | None = None,
    scope: dict | None = None, synthetic: bool = False, content: str | None = None,
) -> dict:
    """`content` = văn bản đã trích sẵn (ZIP trích ở vòng kiểm tra) để khỏi OCR + proofread lần hai."""
    settings = get_settings()
    if source_organization.strip() != settings.operational_organization:
        raise InvalidInputError("Tổ chức nguồn khác tổ chức của hệ thống; chỉ lưu ở kho nghiên cứu")
    if not title.strip() or len(title) > 150 or not version.strip() or len(version) > 80:
        raise InvalidInputError("Tên hoặc phiên bản tài liệu không hợp lệ")
    if source_uri and (urlparse(source_uri).scheme != "https" or not urlparse(source_uri).hostname):
        raise InvalidInputError("URL nguồn phải dùng HTTPS")
    if source_uri and urlparse(source_uri).hostname in {"tudu.com.vn", "www.tudu.com.vn"} \
            and source_organization != "Bệnh viện Từ Dũ":
        raise InvalidInputError("Văn bản Từ Dũ không phải chính sách của tổ chức hiện tại")
    model = settings.operational_embedding_name
    scope = scope or {}
    if not isinstance(scope, dict) or any(
        key not in {"position", "department", "branch", "contract_type", "level"}
        or not isinstance(values, list) or not values
        or not all(isinstance(value, str) and value for value in values)
        for key, values in scope.items()
    ):
        raise InvalidInputError("Phạm vi tài liệu không hợp lệ")
    if content is None:
        content = await asyncio.to_thread(
            extract_document, filename, data, proofread=get_settings().pdf_proofread_enabled
        )
    # `content` là Markdown trung gian (PDF: trang, tiêu đề, bảng). Chunk từ CHÍNH bản này và lưu nó cùng tệp
    # gốc (`knowledge_uploads.markdown`) để HR đối chiếu trước khi phát hành — chunk không vắt qua hai mục,
    # không cắt giữa câu/bảng.
    # 400 token cl100k: text-embedding-3-small nhận tới 8191 nên tên tài liệu + mục không lo tràn.
    chunks = chunk_markdown(content, max_tokens=400)
    if not chunks or len(chunks) > (max_chunks := get_settings().max_chunks):
        raise InvalidInputError(f"Tài liệu vượt quá giới hạn {max_chunks} đoạn")
    # Sàng ngay lúc nhập, không chỉ lúc đọc: đoạn giống chỉ thị không được vào kho, vì sau này còn
    # có đường đọc khác (rút trích bộ yêu cầu bắt buộc) có thể quên sàng.
    for index, chunk in enumerate(chunks):
        reason = injection_reason(chunk.content)
        if reason is not None:
            raise InvalidInputError(
                f"Đoạn {index + 1} giống chỉ thị cho trợ lý ({reason}); tài liệu quy định không được "
                "chứa câu điều khiển. Hãy bỏ đoạn đó rồi tải lại."
            )
    owner = (await session.execute(text(
        "SELECT id FROM changesets WHERE id=:id AND status='draft' AND created_by=:actor"
    ), {"id": changeset_id, "actor": actor_user_id})).scalar_one_or_none()
    if owner is None:
        raise ConflictError("Không tìm thấy đợt cập nhật nháp do bạn tạo")
    topic_key = await resolve_topic(session, topic_key, actor_user_id=actor_user_id)
    try:
        embedder = provider(model)
        vectors = await embedder.aembed_documents([
            chunk_embedding_text(title, chunk.section, chunk.content) for chunk in chunks
        ])
    except Exception as cause:  # khoá sai, hết hạn mức, mạng
        logger.exception("knowledge_embedding_unavailable", extra={"model": model})
        raise UpstreamUnavailableError(
            f"Không lập chỉ mục được: dịch vụ embedding ({model}) báo lỗi — {type(cause).__name__}. "
            "Kiểm tra OPENAI_API_KEY và EMBEDDING_MODEL. "
            "Tài liệu chưa được lưu, tải lại sau khi sửa cấu hình."
        ) from cause
    if len(vectors) != len(chunks):
        raise InvalidInputError("Embedding trả sai số lượng hoặc số chiều")
    vectors = [validate_vector(vector, dimensions(model)) for vector in vectors]
    row = (await session.execute(text("""
        INSERT INTO documents(changeset_id,title,topic_key,source_organization,scope,version,status,
                              effective_from,source_uri,uploaded_by,synthetic)
        VALUES (:changeset,:title,:topic,:source_organization,CAST(:scope AS jsonb),:version,'staging',
                :effective_from,:source_uri,:actor,:synthetic)
        RETURNING id,status
    """), dict(changeset=changeset_id, title=title.strip(), topic=topic_key,
               source_organization=source_organization,
               scope=json.dumps(scope, ensure_ascii=False), version=version.strip(),
               effective_from=effective_from, source_uri=source_uri, actor=actor_user_id,
               synthetic=synthetic))).mappings().one()
    document_id = row["id"]
    await session.execute(text("""
        INSERT INTO knowledge_uploads(document_id,filename,content_type,sha256,body,markdown)
        VALUES (:document_id,:filename,:content_type,:sha256,:body,:markdown)
    """), dict(document_id=document_id, filename=Path(filename).name, markdown=content,
               content_type={".pdf": "application/pdf", ".doc": "application/msword",
                             ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                             ".md": "text/markdown", ".txt": "text/plain"}[Path(filename).suffix.lower()],
               sha256=hashlib.sha256(data).hexdigest(), body=data))
    for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)):
        await session.execute(text("""
            INSERT INTO doc_chunks(document_id,ord,heading,content,embedding,embedding_model)
            VALUES (:document_id,:ord,:heading,:content,CAST(:embedding AS vector),:model)
        """), dict(document_id=document_id, ord=index, model=model, content=chunk.content,
                   # Trích dẫn đọc cột này làm "mục": tên mục thật + trang, không còn là tên tài liệu.
                   heading=" · ".join(filter(None, [chunk.section or title.strip(), chunk.page_label])),
                   embedding=json.dumps(vector)))
    # PRD FR-8.3: chủ đề được đánh dấu "đang cập nhật" ngay khi nhập, trước khi duyệt xong, để
    # agent không trả lời chắc chắn theo bản sắp bị thay.
    await session.execute(text("""
        INSERT INTO topic_flags(topic_key,state,changeset_id,note)
        VALUES (:topic,'stale',:changeset,'Đang nhập tài liệu mới')
        ON CONFLICT (topic_key) DO UPDATE
        SET state='stale', changeset_id=EXCLUDED.changeset_id, note=EXCLUDED.note, set_at=now()
    """), {"topic": topic_key, "changeset": changeset_id})
    await session.execute(text("""
        INSERT INTO audit_log(actor_user_id,actor_kind,action,target_type,target_id,payload)
        VALUES (:actor,'user','knowledge_document_staged','document',:target,CAST(:payload AS jsonb))
    """), dict(actor=actor_user_id, target=str(document_id), payload=json.dumps({
        "filename": filename, "sha256": hashlib.sha256(data).hexdigest(),
        "chunks": len(chunks), "source_organization": source_organization,
    }, ensure_ascii=False)))
    return {"id": str(document_id), "status": "staging", "chunks": len(chunks),
            "sha256": hashlib.sha256(data).hexdigest()}


async def import_in_background(
    importer: Callable[..., Awaitable[dict]],
    *,
    session_factory: Callable[[], AsyncSession] = Session,
    **kwargs: object,
) -> dict:
    """Chạy `import_document`/`import_archive` sau khi request đã trả lời (job), trong phiên riêng.

    Trích xuất + OCR + proofread + embedding một tài liệu dài vượt hạn proxy (30–60s) → 504; chạy
    nền thì HR hỏi tiến độ thay vì giữ kết nối. `status` của job ghi đè `status` của tài liệu (staging).
    """
    async with session_factory() as session:
        result = await importer(session, **kwargs)
    return {**result, "status": "done"}


async def import_document(
    session: AsyncSession, *, changeset_id: UUID, filename: str, data: bytes,
    title: str, topic_key: str, version: str, effective_from: date,
    source_organization: str, actor_user_id: UUID, source_uri: str | None = None,
    scope: dict | None = None, synthetic: bool = False,
) -> dict:
    """Persist one complete document atomically."""
    async with unit_of_work(session):
        return await _import_document(
            session, changeset_id=changeset_id, filename=filename, data=data,
            title=title, topic_key=topic_key, version=version, effective_from=effective_from,
            source_organization=source_organization, actor_user_id=actor_user_id,
            source_uri=source_uri, scope=scope, synthetic=synthetic,
        )


async def import_archive(
    session: AsyncSession, *, changeset_id: UUID, filename: str, data: bytes,
    topic_key: str, version: str, effective_from: date, source_organization: str,
    actor_user_id: UUID, source_uri: str | None = None, scope: dict | None = None,
    synthetic: bool = False,
) -> dict:
    """Commit the entire ZIP together; any member failure rolls everything back."""
    async with unit_of_work(session):
        return await _import_archive(
            session, changeset_id=changeset_id, filename=filename, data=data,
            topic_key=topic_key, version=version, effective_from=effective_from,
            source_organization=source_organization, actor_user_id=actor_user_id,
            source_uri=source_uri, scope=scope, synthetic=synthetic,
        )


async def _import_archive(
    session: AsyncSession, *, changeset_id: UUID, filename: str, data: bytes,
    topic_key: str, version: str, effective_from: date, source_organization: str,
    actor_user_id: UUID, source_uri: str | None = None, scope: dict | None = None,
    synthetic: bool = False,
) -> dict:
    """Import a ZIP as separate, traceable staged documents in one HR changeset."""
    if Path(filename).suffix.lower() != ".zip":
        raise InvalidInputError("Chỉ nhận ZIP ở luồng nhập lô")
    entries, skipped = extract_archive(data)
    # Validate every member before the first document is persisted, so an unreadable
    # scan/corrupt file cannot leave a half-imported changeset behind. Keep the text: extracting
    # twice would OCR every scanned page and pay for LLM proofreading twice.
    contents = [
        await asyncio.to_thread(
            extract_document, member_name, member_data, proofread=get_settings().pdf_proofread_enabled
        )
        for member_name, member_data in entries
    ]
    created = []
    for (member_name, member_data), content in zip(entries, contents, strict=True):
        # Keep the folder path in the title so the hospital's taxonomy survives ZIP extraction.
        relative = Path(member_name)
        title = " / ".join(relative.with_suffix("").parts)[-150:]
        created.append(await _import_document(
            session, changeset_id=changeset_id, filename=relative.name, data=member_data,
            title=title, topic_key=topic_key, version=version, effective_from=effective_from,
            source_organization=source_organization, actor_user_id=actor_user_id,
            source_uri=source_uri, scope=scope, synthetic=synthetic, content=content,
        ))
    if skipped:
        # Vào audit_log chứ không chỉ trả về một lần: ba tháng sau còn trả lời được câu
        # "vì sao quy định này agent không biết" bằng "tệp đó bị bỏ qua lúc nhập, đây là ngày giờ".
        logger.warning("knowledge_archive_skipped", extra={"count": len(skipped)})
        await session.execute(text("""
            INSERT INTO audit_log(actor_user_id,actor_kind,action,target_type,target_id,payload)
            VALUES (:actor,'user','knowledge_archive_files_skipped','changeset',:target,CAST(:payload AS jsonb))
        """), dict(actor=actor_user_id, target=str(changeset_id),
                   payload=json.dumps({"archive": filename, "skipped": skipped}, ensure_ascii=False)))
    return {"documents": created, "count": len(created), "skipped": skipped,
            "chunks": sum(item["chunks"] for item in created)}
