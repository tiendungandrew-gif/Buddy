"""Process evidence for per-person plans, read from the operational knowledge base.

Same store the chat agent grounds on and the same store mandatory requirements are extracted
from: `documents`/`doc_chunks`, status `active`, organisation `operational_organization`. One
way in for HR documents, one way out.

Who is asking — position, department, branch, contract type — comes from the Excel roster,
never from CV text or LLM output, and is matched against each document's `scope`. The employee
record does not exist yet at this point, so the scope travels as plain values. Any failure
means "no evidence", never a failed plan.
"""

import json
import logging
from itertools import zip_longest
from typing import Any, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.models.intake import CapabilityProfile
from backend.repositories.knowledge import retrieve_chunks_in_scope
from backend.security import injection_reason
from backend.services.pipeline.embed import provider
from backend.services.plans.draft import Evidence, Requirement

logger = logging.getLogger(__name__)

TOP_K_PER_QUERY = 3
MAX_PROFILE_QUERIES = 8

T = TypeVar("T")


async def embed(queries: list[str]) -> list[list[float]]:
    """One batched call: one query per requirement, one general, plus this person's own."""
    return await provider(get_settings().operational_embedding_name).aembed_documents(queries)


def _round_robin(*groups: list[T]) -> list[T]:
    """One from each group in turn, so a long group cannot starve the others."""
    return [value for row in zip_longest(*groups) for value in row if value is not None]


def _profile_queries(profile: CapabilityProfile | None, scope: dict[str, str]) -> list[str]:
    """What THIS person has done, used and been certified in — asked of the knowledge base.

    Without these every query is a mandatory-requirement title, so the agent only ever sees
    process text about the floor every hire shares, and a "personal" item has nothing concrete
    to stand on but "ask whoever is in charge".
    """
    if profile is None:
        return []
    where = " ".join(filter(None, (scope["position"], scope["department"])))
    queries = _round_robin(
        [f"{entry.role} {entry.field} {where}" for entry in profile.experience],
        [f"sử dụng {entry.name} {where}" for entry in profile.systems],
        [f"{entry.name} {where}" for entry in profile.skills],
        [entry.name for entry in profile.certificates],
        # Tổ chức có tài liệu về hoạt động nội bộ thì mục hoà nhập mới có nguồn để dẫn thay vì bịa.
        [f"hoạt động đoàn thể, câu lạc bộ {entry.name}" for entry in profile.interests],
    )
    seen, unique = set(), []
    for query in (" ".join(q.split()) for q in queries):
        if query and query.casefold() not in seen:
            seen.add(query.casefold())
            unique.append(query)
    return unique[:MAX_PROFILE_QUERIES]


def _pick_fairly(per_query: list[list[dict[str, Any]]], limit: int) -> list[dict[str, Any]]:
    """Best still-unused chunk of each query in turn.

    With more queries than slots, every query — requirement and profile alike — contributes
    before any query contributes twice; a global sort by similarity would hand all the slots
    to the requirement titles, which is exactly how the plan stopped being personal.
    """
    picked: dict[str, dict[str, Any]] = {}
    cursors = [0] * len(per_query)
    while len(picked) < limit:
        before = len(picked)
        for index, rows in enumerate(per_query):
            while cursors[index] < len(rows) and str(rows[cursors[index]]["chunk_id"]) in picked:
                cursors[index] += 1
            if cursors[index] < len(rows) and len(picked) < limit:
                chunk = rows[cursors[index]]
                picked[str(chunk["chunk_id"])] = chunk
                cursors[index] += 1
        if len(picked) == before:  # every query is exhausted
            break
    return list(picked.values())


def _citation(chunk: dict[str, Any]) -> dict[str, Any]:
    """What HR sees under a plan item. Written from the row, never from the model."""
    return {
        "document_id": str(chunk["document_id"]),
        "title": chunk["title"],
        "section": chunk.get("heading"),
        "version": chunk.get("version"),
        "effective_from": chunk.get("effective_date"),
        "synthetic": bool(chunk.get("synthetic")),
        "chunk_id": str(chunk["chunk_id"]),
    }


async def gather(
    session: AsyncSession,
    roster: dict[str, Any],
    requirements: list[Requirement],
    *,
    profile: CapabilityProfile | None = None,
    retrieve_fn=None,
    embed_fn=None,
) -> list[Evidence]:
    """Evidence chunks for one roster row; [] when disabled or anything fails.

    `profile` is the capability profile already extracted from the CV, so retrieval can ask
    about this person's own work as well as the mandatory titles. It only steers the query —
    scope still comes from the roster, never from CV text.
    """
    settings = get_settings()
    if not settings.plan_evidence_enabled:
        return []
    retrieve_fn = retrieve_fn or retrieve_chunks_in_scope
    embed_fn = embed_fn or embed
    scope = {
        "position": roster.get("vi_tri") or "",
        "department": roster.get("phong_ban") or "",
        "branch": roster.get("chi_nhanh") or "",
        "contract_type": roster.get("loai_hd") or "",
    }
    personal = _profile_queries(profile, scope)
    queries = _round_robin(
        [r.title for r in requirements] + [f"ngày đầu tiên {scope['position']} {scope['department']}".strip()],
        personal,
    )
    best: dict[str, float] = {}
    per_query: list[list[dict[str, Any]]] = []
    try:
        for vector in await embed_fn(queries):
            rows = [
                chunk
                for chunk in await retrieve_fn(session, embedding=vector, top_k=TOP_K_PER_QUERY, **scope)
                if not injection_reason(json.dumps(chunk, ensure_ascii=False, default=str))
            ]
            per_query.append(rows)
            for chunk in rows:  # the same chunk reached by two queries keeps its better score
                key = str(chunk["chunk_id"])
                best[key] = max(best.get(key, -1.0), float(chunk["similarity"]))
    except Exception:  # missing embedding model, nothing ingested, DB error: plan without evidence
        logger.warning("plan_evidence_unavailable", exc_info=True)
        await session.rollback()  # a failed query must not poison the session that saves the plan
        return []
    picked = _pick_fairly(per_query, settings.plan_evidence_max_chunks)
    logger.info(
        "plan_evidence_gathered",
        extra={"queries": len(queries), "profile_queries": len(personal), "chunks": len(picked)},
    )
    return [
        Evidence(
            chunk_id=str(c["chunk_id"]),
            title=c["title"] or "",
            section=c.get("heading"),
            text=c["content"],
            citation=_citation(c),
            score=best[str(c["chunk_id"])],
        )
        for c in sorted(picked, key=lambda c: (-best[str(c["chunk_id"])], str(c["chunk_id"])))
    ]
