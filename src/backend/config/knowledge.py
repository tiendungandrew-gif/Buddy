"""Kho tri thức + RAG: embeddings, retrieval, bằng chứng lộ trình."""

from pydantic import Field


class KnowledgeSection:
    embedding_model: str = "text-embedding-3-small"
    operational_embedding_model: str | None = None
    # Model riêng cho kho nghiên cứu/mô phỏng (OpenAI); để trống thì dùng embedding_model.
    research_embedding_model: str | None = None

    # Bằng chứng quy trình cho lộ trình riêng: đọc từ kho vận hành documents/doc_chunks,
    # cùng nguồn chat agent dùng. Tắt → lộ trình vẫn sinh, chỉ không truy xuất và không trích dẫn.
    plan_evidence_enabled: bool = True
    plan_evidence_max_chunks: int = Field(default=12, ge=1, le=40)
    # Số chiều khi dùng OpenAI; doc_chunks cũng lưu model để không trộn vector.
    embedding_dimensions: int = Field(default=1536, ge=1)
    # So với điểm gộp 0.7×cosine + 0.3×từ khóa (top-3 sau rerank), text-embedding-3-small. Hiệu chỉnh ở
    # eval/results/chat_threshold.md: câu có đáp án 0.47–0.73, câu tài liệu không có 0.34–0.54 → chọn
    # thiên về trả lời (0.45), vì câu lọt ngưỡng mà nguồn không đỡ vẫn bị LLM trả rỗng → kiến thức chung,
    # còn câu đúng bị chặn thì mất hẳn. 0.72 cũ chặn 19/20 câu có đáp án.
    rag_similarity_threshold: float = Field(default=0.45, ge=0.0, le=1.0)
    # Ngưỡng tối thiểu để một chunk được dùng làm nguồn học (learning_assessment). Chat không dùng:
    # dưới `rag_similarity_threshold` thì chat trả lời bằng kiến thức chung kèm cảnh báo.
    rag_out_of_scope_threshold: float = Field(default=0.45, ge=0.0, le=1.0)
    retrieval_top_k: int = Field(default=5, ge=1, le=50)
    # Recall tầng ứng viên trước khi rerank: lấy rộng rồi gộp RRF + rerank từ vựng,
    # thay vì chỉ lấy 5 vector-top rồi xét mỗi chunks[0].
    retrieval_candidate_k: int = Field(default=20, ge=1, le=50)
    # Viết lại truy vấn bằng LLM-small (chuẩn hoá dấu, đồng nghĩa, tách multi-intent).
    # Tắt khi LLM yếu/muốn giữ p95 thấp — vẫn còn fold + multi-embed thủ công.
    query_rewrite_enabled: bool = True
    # Rerank từ vựng sau fusion: cộng điểm khi chunk chứa cụm từ của câu hỏi.
    lexical_rerank_enabled: bool = True
    auto_extract_requirements_enabled: bool = False

    @property
    def operational_embedding_name(self) -> str:
        return self.operational_embedding_model or self.research_embedding_model or self.embedding_model
