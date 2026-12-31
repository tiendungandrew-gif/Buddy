import json
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings, today_local
from backend.services.pipeline.chunk import document_text
from backend.services.pipeline.embed import dimensions


def full_text(markdown: str | None, chunks: str | None) -> str:
    """Toàn văn để so sánh và trích dẫn: dựng từ Markdown trung gian khi tài liệu có (giữ tiêu đề mục, đúng các
    khối chunker đã cắt); tài liệu nạp trước khi lưu Markdown thì ghép chunk như cũ."""
    return document_text(markdown) if markdown else chunks or ""


def published_version_filter(as_of: str) -> str:
    """Select the latest published version effective on a date, including historical ones.

    Identity matches HR publication; future replacements must not hide today's version.
    The expression is supplied only by code, never by request input.
    """
    return f"""
        d.status IN ('active', 'superseded')
        AND NOT EXISTS (
            SELECT 1 FROM documents newer
            WHERE newer.status IN ('active', 'superseded')
              AND newer.topic_key = d.topic_key AND newer.scope = d.scope
              AND newer.title = d.title
              AND newer.source_organization = d.source_organization
              AND newer.source_uri IS NOT DISTINCT FROM d.source_uri
              AND newer.effective_from <= {as_of}
              AND (newer.effective_from, newer.created_at, newer.id)
                  > (d.effective_from, d.created_at, d.id)
        )
    """


async def retrieve_top_chunks(
    session: AsyncSession, employee_id: UUID, embedding: list[float], top_k: int | None = None
) -> list[dict]:
    """Chat path: the employee's own scope, read from their record."""
    row = (
        await session.execute(
            text(
                """
                SELECT position, department, branch, contract_type, COALESCE(level, '') AS level
                FROM employees WHERE id = :employee_id
                """
            ),
            {"employee_id": employee_id},
        )
    ).mappings().one_or_none()
    if row is None:
        return []
    return await retrieve_chunks_in_scope(session, embedding=embedding, top_k=top_k, **dict(row))


async def retrieve_lexical_for_employee(
    session: AsyncSession, employee_id: UUID, keywords: list[str], top_k: int | None = None
) -> list[dict]:
    """Từ vựng cùng scope nhân viên — bổ trợ khi vector bỏ sót từ đồng nghĩa/không dấu."""
    from sqlalchemy import text as _text

    row = (
        await session.execute(
            _text(
                """
                SELECT position, department, branch, contract_type, COALESCE(level, '') AS level
                FROM employees WHERE id = :employee_id
                """
            ),
            {"employee_id": employee_id},
        )
    ).mappings().one_or_none()
    if row is None:
        return []
    return await retrieve_lexical_in_scope(session, keywords=keywords, top_k=top_k, **dict(row))


async def retrieve_chunks_in_scope(
    session: AsyncSession,
    *,
    embedding: list[float],
    position: str,
    department: str,
    branch: str,
    contract_type: str,
    level: str = "",
    top_k: int | None = None,
) -> list[dict]:
    """Scope active knowledge in SQL before ranking; return at most `top_k` (default `retrieval_top_k`).

    Scope comes in as plain values so the intake flow can retrieve for a roster row whose
    employee record does not exist yet. A document naming no key applies to every value of it.
    """
    settings = get_settings()
    expected_dimensions = dimensions(settings.operational_embedding_name)
    if len(embedding) != expected_dimensions:
        raise ValueError(f"Query embedding must have {expected_dimensions} dimensions")
    vector_literal = "[" + ",".join(str(float(value)) for value in embedding) + "]"
    result = await session.execute(
        text(
            f"""
            SELECT c.id AS chunk_id, c.content, c.heading, c.ord,
                   d.id AS document_id, d.title, d.version, d.source_uri, d.synthetic,
                   EXISTS (SELECT 1 FROM knowledge_uploads u WHERE u.document_id=d.id) AS has_upload,
                   d.effective_from::text AS effective_date,
                   t.key AS topic_key, t.name AS topic_name, t.volatility,
                   s.full_name AS contact_name, s.phone AS contact_phone,
                   COALESCE(tf.state, 'ok') AS topic_state, tf.note AS stale_note,
                   (1 - (c.embedding <=> CAST(:embedding AS vector)))::float AS similarity
            FROM doc_chunks AS c
            JOIN documents AS d ON d.id = c.document_id
            JOIN topics AS t ON t.key = d.topic_key
            LEFT JOIN staff AS s ON s.id = t.owner_staff_id
            LEFT JOIN topic_flags AS tf ON tf.topic_key = t.key
            WHERE {published_version_filter(':today')}
              AND c.embedding_model = :model
              AND vector_dims(c.embedding) = :dimensions
              AND d.source_organization = :organization
              AND d.effective_from <= :today
              AND (d.effective_to IS NULL OR d.effective_to >= :today)
              AND (NOT (d.scope ? 'position') OR (d.scope->'position') ? :position)
              AND (NOT (d.scope ? 'department') OR (d.scope->'department') ? :department)
              AND (NOT (d.scope ? 'branch') OR (d.scope->'branch') ? :branch)
              AND (NOT (d.scope ? 'contract_type') OR (d.scope->'contract_type') ? :contract_type)
              AND (NOT (d.scope ? 'level') OR (d.scope->'level') ? :level)
            ORDER BY c.embedding <=> CAST(:embedding AS vector), d.effective_from DESC
            LIMIT :top_k
            """
        ),
        {"embedding": vector_literal, "today": today_local(),
         "position": position, "department": department, "branch": branch,
         "contract_type": contract_type, "level": level,
         "organization": settings.operational_organization, "model": settings.operational_embedding_name,
         "dimensions": expected_dimensions,
         "top_k": top_k or settings.retrieval_top_k},
    )
    return [dict(row) for row in result.mappings().all()]


async def retrieve_lexical_in_scope(
    session: AsyncSession,
    *,
    keywords: list[str],
    position: str,
    department: str,
    branch: str,
    contract_type: str,
    level: str = "",
    top_k: int | None = None,
) -> list[dict]:
    """Bổ trợ từ vựng cùng scope với vector: bắt từ khóa/từ đồng nghĩa mà cosine bỏ sót.

    Không cần pg_trgm/tsvector — dùng ILIKE bất phân biệt hoa thường, chấm điểm bằng
    số từ khóa khớp. Trả `similarity=lexical_hit_ratio` để RRF gộp được với vector.
    """
    settings = get_settings()
    terms = [t.strip() for t in (keywords or []) if t and t.strip()][:8]
    if not terms:
        return []
    like_clauses = " OR ".join(f"(c.content ILIKE :term_{i} OR d.title ILIKE :term_{i})" for i in range(len(terms)))
    params: dict = {
        "today": today_local(),
        "position": position, "department": department, "branch": branch,
        "contract_type": contract_type, "level": level,
        "organization": settings.operational_organization,
        "top_k": top_k or settings.retrieval_top_k,
    }
    for i, term in enumerate(terms):
        params[f"term_{i}"] = f"%{term}%"
    hit_sum = " + ".join(
        f"CASE WHEN (c.content ILIKE :term_{i} OR d.title ILIKE :term_{i}) THEN 1 ELSE 0 END"
        for i in range(len(terms))
    )
    result = await session.execute(
        text(
            f"""
            SELECT c.id AS chunk_id, c.content, c.heading, c.ord,
                   d.id AS document_id, d.title, d.version, d.source_uri, d.synthetic,
                   EXISTS (SELECT 1 FROM knowledge_uploads u WHERE u.document_id=d.id) AS has_upload,
                   d.effective_from::text AS effective_date,
                   t.key AS topic_key, t.name AS topic_name, t.volatility,
                   s.full_name AS contact_name, s.phone AS contact_phone,
                   COALESCE(tf.state, 'ok') AS topic_state, tf.note AS stale_note,
                   (({hit_sum})::float / :n_terms)::float AS similarity
            FROM doc_chunks AS c
            JOIN documents AS d ON d.id = c.document_id
            JOIN topics AS t ON t.key = d.topic_key
            LEFT JOIN staff AS s ON s.id = t.owner_staff_id
            LEFT JOIN topic_flags AS tf ON tf.topic_key = t.key
            WHERE {published_version_filter(':today')}
              AND d.source_organization = :organization
              AND d.effective_from <= :today
              AND (d.effective_to IS NULL OR d.effective_to >= :today)
              AND (NOT (d.scope ? 'position') OR (d.scope->'position') ? :position)
              AND (NOT (d.scope ? 'department') OR (d.scope->'department') ? :department)
              AND (NOT (d.scope ? 'branch') OR (d.scope->'branch') ? :branch)
              AND (NOT (d.scope ? 'contract_type') OR (d.scope->'contract_type') ? :contract_type)
              AND (NOT (d.scope ? 'level') OR (d.scope->'level') ? :level)
              AND ({like_clauses})
            ORDER BY ({hit_sum}) DESC, d.effective_from DESC
            LIMIT :top_k
            """
        ),
        {**params, "n_terms": len(terms)},
    )
    return [dict(row) for row in result.mappings().all()]


async def record_prompt_injection(
    session: AsyncSession,
    *,
    user_id: UUID,
    employee_id: UUID,
    document_id: UUID | str,
    chunk_id: int,
    reason: str,
) -> None:
    """Append a minimal audit event; never persist the malicious document text."""
    payload = json.dumps(
        {"employee_id": str(employee_id), "chunk_id": chunk_id, "reason": reason},
        ensure_ascii=False,
    )
    await session.execute(
        text(
            """
            INSERT INTO audit_log (actor_user_id, actor_kind, action, target_type, target_id, payload)
            VALUES (:user_id, 'agent', 'prompt_injection_blocked', 'document', :document_id, CAST(:payload AS jsonb))
            """
        ),
        {"user_id": user_id, "document_id": str(document_id), "payload": payload},
    )
    await session.commit()


async def list_prompt_injection_events(session: AsyncSession, *, limit: int = 100) -> list[dict]:
    """HR audit view of blocked document instructions; content is not returned."""
    result = await session.execute(
        text(
            """
            SELECT id, actor_user_id,
                   (payload->>'employee_id')::uuid AS employee_id,
                   target_id AS document_id,
                   NULLIF(payload->>'chunk_id', '')::int AS chunk_id,
                   payload->>'reason' AS reason,
                   at::text AS at
            FROM audit_log WHERE action='prompt_injection_blocked'
            ORDER BY at DESC LIMIT :limit
            """
        ),
        {"limit": limit},
    )
    return [dict(row) for row in result.mappings().all()]


async def list_active_documents(
    session: AsyncSession,
    *,
    topic_keys: list[str] | None = None,
    scope: dict | None = None,
    as_of: str | None = None,
    statuses: tuple[str, ...] = ("active",),
) -> list[dict]:
    """Whole active documents, text reassembled from their chunks in order.

    The seam for `scripts/extract_requirements.py --source db`: once HR upload fills
    `documents`/`doc_chunks`, mandatory requirements are extracted from those rows instead of a
    JSONL file. Scope keys absent from a document act as wildcards, exactly as in
    `retrieve_top_chunks`, so one document can serve several departments.
    """
    result = await session.execute(
        text(
            f"""
            SELECT d.id::text AS document_id, d.title, d.topic_key, d.version,
                   d.effective_from::text AS effective_from, d.source_uri,
                   (SELECT u.markdown FROM knowledge_uploads AS u WHERE u.document_id = d.id) AS markdown,
                   string_agg(c.content, E'\n' ORDER BY c.ord) AS content
            FROM documents AS d
            JOIN doc_chunks AS c ON c.document_id = d.id
            WHERE (d.status = ANY(CAST(:statuses AS text[]))
                   OR (:include_history AND d.status = 'superseded'))
              AND (NOT :include_history OR ({published_version_filter("COALESCE(CAST(:as_of AS date), :today)")}))
              AND d.effective_from <= COALESCE(CAST(:as_of AS date), :today)
              AND (d.effective_to IS NULL OR d.effective_to >= COALESCE(CAST(:as_of AS date), :today))
              AND (CAST(:topic_keys AS text[]) IS NULL OR d.topic_key = ANY(CAST(:topic_keys AS text[])))
              AND NOT EXISTS (
                    SELECT 1 FROM jsonb_each(d.scope) AS s(key, allowed)
                    WHERE NOT (CAST(:scope AS jsonb) ? s.key)
                       OR NOT EXISTS (
                            SELECT 1 FROM jsonb_array_elements_text(allowed) AS a(value)
                            WHERE CAST(:scope AS jsonb) -> s.key ? a.value
                          )
                  )
            GROUP BY d.id, d.title, d.topic_key, d.version, d.effective_from, d.source_uri
            ORDER BY d.topic_key, d.title
            """
        ),
        {"topic_keys": topic_keys, "scope": json.dumps(scope or {}), "as_of": as_of,
         "today": today_local(), "statuses": list(statuses), "include_history": statuses == ("active",)},
    )
    rows = [dict(row) for row in result.mappings().all()]
    for row in rows:
        row["content"] = full_text(row.pop("markdown"), row["content"])
    return rows


#: Danh tính của một tài liệu qua các phiên bản: `publish_changeset` dùng đúng năm cột này để
#: quyết định bản nào thay bản nào, nên mọi thứ "bản trước của tài liệu này" phải khớp nó.
_IDENTITY = """
    d.topic_key = other.topic_key AND d.scope = other.scope AND d.title = other.title
    AND d.source_organization = other.source_organization
    AND d.source_uri IS NOT DISTINCT FROM other.source_uri
"""


async def get_document_text(session: AsyncSession, document_id: UUID) -> dict | None:
    """Bản đã trích của tài liệu, cho HR xem trước khi phát hành: `markdown` là Markdown trung gian chunker đã
    đọc (marker từng trang ghi cách đọc và cảnh báo), `content` là chunk nối theo `ord`.

    Không đọc tệp gốc: PDF scan hay DOCX trình duyệt không mở được, còn bản này luôn hiện ra chữ — và
    lệch giữa hai bên chính là dấu hiệu trích xuất lỗi. `markdown` rỗng với tài liệu nạp trước khi lưu nó.
    """
    row = (await session.execute(text("""
        SELECT d.id::text AS document_id, d.title, d.topic_key, d.version, d.status,
               d.effective_from::text AS effective_from, d.effective_to::text AS effective_to,
               d.source_uri, d.scope, d.changeset_id::text AS changeset_id,
               EXISTS (SELECT 1 FROM knowledge_uploads u WHERE u.document_id = d.id) AS has_upload,
               (SELECT u.markdown FROM knowledge_uploads u WHERE u.document_id = d.id) AS markdown,
               count(c.id)::int AS chunks,
               COALESCE(string_agg(c.content, E'\n\n' ORDER BY c.ord), '') AS content
        FROM documents AS d
        LEFT JOIN doc_chunks AS c ON c.document_id = d.id
        WHERE d.id = :id AND d.source_organization = :organization
        GROUP BY d.id
    """), {"id": document_id, "organization": get_settings().operational_organization})).mappings().one_or_none()
    return dict(row) if row else None


async def get_previous_version(session: AsyncSession, document_id: UUID) -> dict | None:
    """Bản mà tài liệu này thay thế, để so sánh trước khi phát hành.

    Hai trường hợp khác nhau: bản `staging` thì bản trước là bản `active` cùng danh tính (chính
    bản mà `publish_changeset` sẽ chuyển sang `superseded`); bản đã phát hành thì bản trước là
    bản trỏ `superseded_by` vào nó. Không có bản nào trước là chuyện thường — tài liệu mới.
    """
    row = (await session.execute(text(f"""
        SELECT other.id::text AS document_id, other.version, other.status,
               other.effective_from::text AS effective_from,
               (SELECT u.markdown FROM knowledge_uploads u WHERE u.document_id = other.id) AS markdown,
               COALESCE(string_agg(c.content, E'\n\n' ORDER BY c.ord), '') AS content
        FROM documents AS d
        JOIN documents AS other ON other.id <> d.id AND {_IDENTITY}
            AND CASE WHEN d.status = 'staging' THEN other.status = 'active'
                     ELSE other.superseded_by = d.id END
        LEFT JOIN doc_chunks AS c ON c.document_id = other.id
        WHERE d.id = :id
        GROUP BY other.id, other.version, other.status, other.effective_from
        ORDER BY other.effective_from DESC, other.id
        LIMIT 1
    """), {"id": document_id})).mappings().one_or_none()
    return dict(row) if row else None


async def latest_version_of(
    session: AsyncSession, *, title: str, topic_key: str, scope: dict | None,
    source_uri: str | None = None,
) -> dict | None:
    """Bản mới nhất của cùng một tài liệu, để gợi ý số phiên bản kế tiếp.

    Khớp theo cùng năm cột `publish_changeset` dùng, nên "trùng" ở đây đúng nghĩa "cùng tài liệu,
    bản khác" — không phải hai tài liệu khác nhau tình cờ cùng tên ở hai khoa.
    """
    row = (await session.execute(text("""
        SELECT d.id::text AS document_id, d.version, d.status,
               d.effective_from::text AS effective_from,
               (SELECT count(*) FROM documents AS all_versions
                WHERE all_versions.topic_key = d.topic_key AND all_versions.scope = d.scope
                  AND all_versions.title = d.title
                  AND all_versions.source_organization = d.source_organization
                  AND all_versions.source_uri IS NOT DISTINCT FROM d.source_uri)::int AS version_count
        FROM documents AS d
        WHERE d.topic_key = :topic_key AND d.scope = CAST(:scope AS jsonb) AND d.title = :title
          AND d.source_organization = :organization AND d.source_uri IS NOT DISTINCT FROM :source_uri
        ORDER BY d.effective_from DESC, d.created_at DESC, d.id DESC
        LIMIT 1
    """), {"title": title.strip(), "topic_key": topic_key, "scope": json.dumps(scope or {}),
           "source_uri": source_uri,
           "organization": get_settings().operational_organization})).mappings().one_or_none()
    return dict(row) if row else None
