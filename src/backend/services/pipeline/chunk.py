"""Validated source records -> deterministic, token-bounded chunks for the research RAG store.

Ported from origin/truongan (src/services/corpus.py). Only records that pass the namespace's
eligibility rules become chunks; nothing here touches the database or the network (the
cl100k tokenizer is loaded on first use, not at import).
"""

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

CHUNKER_VERSION = "unicode-window-v1"
NAMESPACES = frozenset({"research", "simulation"})


@lru_cache(maxsize=1)
def _encoding():
    import tiktoken

    return tiktoken.get_encoding("cl100k_base")


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def lexical(text: str) -> str:
    """Lower-case, accent-free text for PostgreSQL 'simple' full-text search."""
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c))


def token_count(text: str) -> int:
    return len(_encoding().encode(text, disallowed_special=()))


def split_text(text: str, max_tokens: int = 400, overlap: int = 60, counter=token_count) -> list[str]:
    """Split at Unicode character boundaries, preferring paragraph/sentence breaks.

    Token boundaries alone may cut a Vietnamese codepoint. Overlap is a token budget on a
    character suffix and always leaves forward progress.
    """
    if not 8 <= max_tokens <= 2000 or not 0 <= overlap < max_tokens // 2:
        raise ValueError("Require 8..2000 tokens and overlap < half the window")
    text = unicodedata.normalize("NFC", text).strip()
    chunks, start = [], 0
    while start < len(text):
        lo, hi = start + 1, len(text)
        end = lo
        while lo <= hi:
            mid = (lo + hi) // 2
            if counter(text[start:mid]) <= max_tokens:
                end, lo = mid, mid + 1
            else:
                hi = mid - 1
        if end < len(text):
            boundaries = list(re.finditer(r"\n\s*\n|[.!?;]\s+|\s+", text[start:end]))
            preferred = [start + m.end() for m in boundaries if m.end() > (end - start) * 0.6]
            if preferred:
                end = preferred[-1]
        part = text[start:end].strip()
        if part:
            chunks.append(part)
        if end == len(text):
            break
        new_start = end
        while new_start > start + 1 and counter(text[new_start - 1 : end]) <= overlap:
            new_start -= 1
        start = max(start + 1, new_start)
    return chunks


# ---- Chunking theo cấu trúc tài liệu (kho tri thức) ----
# Markdown trung gian đã có mục (#/##), danh sách, bảng, marker trang. Cấu trúc quyết định chỗ cắt,
# token chỉ là trần: chunk không vắt qua hai mục, không cắt giữa câu, bảng cắt theo hàng và lặp dòng
# tiêu đề bảng. Tài liệu không có cấu trúc (TXT, DOCX hiện chưa giữ style) rơi về gom theo câu.
_PAGE_MARKER = re.compile(r"<!--\s*source:.*?\bpage (\d+)/\d+.*?-->")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_LIST_ITEM = re.compile(r"^\s*(?:[•\-*+]|\d{1,3}[.)])\s+")
_SENTENCE_END = re.compile(r"(?<=[.!?…;:])\s+")
MIN_SECTION_TOKENS = 80  # mục ngắn hơn thì gộp với mục sau: vector của 2 dòng lẻ quá yếu để truy xuất


@dataclass(frozen=True)
class Chunk:
    content: str
    section: str  # đường dẫn mục "Mục cha > Mục con"; rỗng khi tài liệu không có tiêu đề
    page_start: int | None = None
    page_end: int | None = None

    @property
    def page_label(self) -> str:
        if self.page_start is None:
            return ""
        if self.page_end in (None, self.page_start):
            return f"tr. {self.page_start}"
        return f"tr. {self.page_start}–{self.page_end}"


@dataclass
class _Block:
    kind: str  # paragraph | item | table
    lines: list[str]
    section: str
    page_start: int | None
    page_end: int | None

    @property
    def text(self) -> str:
        if self.kind == "table":
            return "\n".join(self.lines)
        return " ".join(line.strip() for line in self.lines)  # bỏ xuống dòng vật lý của PDF


def _blocks(markdown: str) -> list[_Block]:
    """Markdown → khối (đoạn, mục danh sách, bảng) kèm mục và trang. Marker trang chỉ để biết số trang."""
    blocks: list[_Block] = []
    path: list[tuple[int, str]] = []
    page: int | None = None
    current: _Block | None = None
    skip_separator = False
    for raw in markdown.replace("\r\n", "\n").split("\n"):
        if marker := _PAGE_MARKER.search(raw):
            page = int(marker.group(1))
        line = _COMMENT.sub("", raw).rstrip()
        if not line.strip() or line.strip() == "---":
            current = None  # dòng trống / ngăn trang kết thúc khối đang mở (bảng nối trang mở bảng mới)
            continue
        if heading := _HEADING.match(line):
            level = len(heading.group(1))
            path = [(lvl, name) for lvl, name in path if lvl < level] + [(level, heading.group(2))]
            current = None
            continue
        section = " > ".join(name for _, name in path)
        if skip_separator:
            skip_separator = False
            if set(line.replace("|", "").strip()) <= set("-: "):
                continue
        previous = blocks[-1] if blocks else None
        if current is None and previous and previous.kind == "table" and previous.section == section \
                and line.strip() == previous.lines[0].strip():
            # Bảng nối sang trang sau lặp lại dòng tiêu đề: nối hàng vào bảng cũ, bỏ tiêu đề lặp.
            current, skip_separator = previous, True
            continue
        kind = "table" if line.lstrip().startswith("|") else "item" if _LIST_ITEM.match(line) else "paragraph"
        continues = current is not None and (
            current.kind == kind == "table" or (kind == "paragraph" and current.kind in ("paragraph", "item"))
        )
        if continues:
            current.lines.append(line)
            current.page_end = page
        else:
            current = _Block(kind, [line], section, page, page)
            blocks.append(current)
    return blocks


def _split_block(block: _Block, max_tokens: int, counter) -> list[str]:
    """Khối vượt trần: bảng cắt theo hàng (mỗi phần lặp dòng tiêu đề bảng), chữ cắt theo câu;
    câu đơn lẻ vẫn quá dài mới cắt theo cửa sổ token."""
    if block.kind == "table":
        header, rows = block.lines[:2], block.lines[2:]
        if len(header) < 2 or not set(header[1].replace("|", "").strip()) <= set("-: "):
            header, rows = [], block.lines
        units, joiner = rows, "\n"
        prefix = "\n".join(header) + "\n" if header else ""
    else:
        units, joiner, prefix = _SENTENCE_END.split(block.text), " ", ""
    parts, current = [], ""
    for unit in units:
        candidate = f"{current}{joiner}{unit}" if current else unit
        if current and counter(prefix + candidate) > max_tokens:
            parts.append(prefix + current)
            candidate = unit
        current = candidate
    if current:
        parts.append(prefix + current)
    out = []
    for part in parts:
        out.extend(split_text(part, max_tokens, 0, counter) if counter(part) > max_tokens else [part])
    return out


def document_text(markdown: str) -> str:
    """Toàn văn dựng từ Markdown trung gian bằng ĐÚNG bộ tách khối của chunker: tiêu đề mục, đoạn đã nối dòng
    vật lý của PDF, mục danh sách, bảng; bỏ marker nguồn. So sánh phiên bản, trích bộ yêu cầu và trích dẫn
    cho nhân viên cùng đọc bản này, nên câu trích lấy ở bước này tìm lại được ở bước kia."""
    out: list[str] = []
    shown: list[str] = []
    for block in _blocks(unicodedata.normalize("NFC", markdown)):
        path = block.section.split(" > ") if block.section else []
        same = 0
        while same < min(len(path), len(shown)) and path[same] == shown[same]:
            same += 1
        # In mọi cấp mục vừa đổi, kể cả mục cha không có chữ riêng (Chương → Điều): mất nó là mất ngữ cảnh.
        for depth in range(same, len(path)):
            out += ["", "#" * min(depth + 1, 6) + " " + path[depth], ""]
        shown = path
        out += ["", block.text, ""] if block.kind == "table" else [block.text]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def chunk_markdown(markdown: str, max_tokens: int = 400, counter=token_count) -> list[Chunk]:
    """Chunk theo cấu trúc: gom khối của CÙNG một mục tới trần `max_tokens`; sang mục mới thì mở chunk mới,
    trừ khi chunk đang mở còn dưới MIN_SECTION_TOKENS (mục quá ngắn) — khi đó gộp, và tiêu đề mục sau
    nằm trong nội dung để không mất. Không overlap: đã cắt đúng ranh giới ý, ngữ cảnh do `section` mang."""
    if max_tokens < 8:
        raise ValueError("Require at least 8 tokens per chunk")
    chunks: list[Chunk] = []
    texts: list[str] = []
    section, pages = "", [None, None]

    def joined(parts: list[str]) -> str:
        # Bảng cần dòng trống bao quanh mới thành bảng Markdown; đoạn/mục danh sách thì xuống dòng là đủ.
        out = ""
        for part in parts:
            table = part.startswith("|") or out.rstrip().endswith("|")
            out = f"{out}{chr(10) * (2 if table else 1) if out else ''}{part}"
        return out

    def flush():
        if texts:
            chunks.append(Chunk(joined(texts).strip(), section, pages[0], pages[1]))
        texts.clear()

    active = ""  # mục của khối vừa thêm (khác `section` khi chunk đã gộp mục ngắn)
    for block in _blocks(unicodedata.normalize("NFC", markdown)):
        pieces = [block.text] if counter(block.text) <= max_tokens else _split_block(block, max_tokens, counter)
        for piece in pieces:
            merging = False
            if texts and block.section != active:
                if counter(joined(texts)) >= MIN_SECTION_TOKENS:
                    flush()
                else:
                    merging = True
            candidate = f"{block.section.split(' > ')[-1]}\n{piece}" if merging and block.section else piece
            if texts and counter(joined([*texts, candidate])) > max_tokens:
                flush()
                candidate = piece  # chunk mới mang mục ở `section`, không chép tên mục vào nội dung
            if not texts:
                section, pages[:] = block.section, [block.page_start, block.page_end]
            texts.append(candidate)
            active = block.section
            pages[1] = block.page_end if block.page_end is not None else pages[1]
    flush()
    return chunks


def _eligible(record: dict, namespace: str) -> bool:
    if namespace == "research":
        return (
            record.get("synthetic") is False
            and record.get("research_enabled") is True
            and record.get("operational_enabled") is False
            and record.get("content_kind") in {"reviewed_paraphrase", "public_primary_source"}
            and record["status"] == "staging"
        )
    return (
        record.get("synthetic") is True
        and record.get("trusted") is True
        and record["status"] == "active"
        and bool(record.get("approved_by"))
    )


def prepare(path: Path, namespace: str, max_tokens: int = 400, overlap: int = 60, model: str | None = None) -> dict:
    """Chunks for one full snapshot of a JSONL corpus. Ineligible records are listed in `excluded`;
    malformed or duplicate records fail the whole run; an empty snapshot is refused."""
    if namespace not in NAMESPACES:
        raise ValueError("Only research and simulation namespaces are supported")
    chunks, excluded, seen = [], [], set()
    for line_number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        record = json.loads(line)
        for key in ("id", "document_id", "title", "content", "source_uri", "audience", "status"):
            if not record.get(key):
                raise ValueError(f"Line {line_number}: missing {key}; raw mining candidates cannot be indexed")
        rid = record["id"]
        if rid in seen:
            raise ValueError(f"Duplicate record id: {rid}")
        seen.add(rid)
        audience = record["audience"]
        if not isinstance(audience, list) or not all(isinstance(x, str) and x for x in audience):
            raise ValueError(f"{rid}: audience must be a nonempty string list")
        if not _eligible(record, namespace):
            excluded.append({"record_id": rid, "reason": "not_eligible_for_namespace"})
            continue
        organization = record.get("source_organization") if namespace == "research" else record.get("organization")
        if namespace == "simulation" and not record.get("effective_from"):
            raise ValueError(f"{rid}: active simulation needs effective_from")
        if not organization:
            raise ValueError(f"{rid}: missing organization")
        for key in ("effective_from", "effective_to"):
            if record.get(key):
                date.fromisoformat(record[key])
        if (
            record.get("effective_to")
            and record.get("effective_from")
            and record["effective_to"] < record["effective_from"]
        ):
            raise ValueError(f"{rid}: invalid effective range")
        scope = record.get("scope", {})
        if not isinstance(scope, dict) or any(
            not isinstance(v, list) or not v or not all(isinstance(x, str) for x in v) for v in scope.values()
        ):
            raise ValueError(f"{rid}: scope values must be nonempty string lists")
        prefix = f"{record['title']}\n{record.get('section', '')}\n"
        if token_count(prefix) > 500:
            raise ValueError(f"{rid}: title/section too long")
        counter, window, actual_overlap = token_count, max_tokens, overlap
        for index, content in enumerate(split_text(record["content"], window, actual_overlap, counter)):
            metadata = {k: v for k, v in record.items() if k not in {"content", "example_question"}}
            metadata.update(
                organization=organization,
                ord=index,
                content_tokens=counter(content),
                operational_enabled=False,
                execution_authorization=False,
                chunker_version=CHUNKER_VERSION,
            )
            chunks.append(
                dict(
                    chunk_id=digest([namespace, rid, index, content]),
                    record_id=rid,
                    content=content,
                    embedding_text=prefix + content,
                    metadata=metadata,
                )
            )
    if not chunks:
        raise ValueError("No eligible chunks; refusing an empty snapshot")
    return dict(
        namespace=namespace,
        input_records=len(seen),
        chunks=chunks,
        excluded=excluded,
        chunker=dict(version=CHUNKER_VERSION, max_tokens=max_tokens, overlap=overlap, tokenizer="cl100k_base"),
    )
