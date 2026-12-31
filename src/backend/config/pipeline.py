"""Pipeline nhập liệu: giới hạn và núm chỉnh của trích xuất tài liệu."""

from pydantic import Field


class PipelineSection:
    max_chunks: int = 200  # trần số đoạn một tài liệu, chống file khổng lồ
    max_archive_files: int = 50
    max_archive_bytes: int = Field(default=40 * 1024 * 1024, ge=1)
    max_archive_member_bytes: int = Field(default=5 * 1024 * 1024, ge=1)
    max_pdf_pages: int = Field(default=200, ge=1)

    # Pipeline PDF 5 bước: dưới ngưỡng chữ này mà có vùng ảnh thì trang coi như scan.
    pdf_min_native_chars: int = Field(default=50, ge=1)
    pdf_ocr_scale: int = Field(default=3, ge=1, le=4)  # render PNG trước OCR cho đủ nét chữ nhỏ
    pdf_ocr_psm: int = Field(default=3, ge=0, le=13)  # 3 = tự nhận diện bố cục (đo trên tài liệu thật tốt hơn 6)
    pdf_ocr_page_timeout: int = Field(default=30, ge=5, le=300)  # giây cho mỗi trang OCR
    pdf_ocr_languages: str = "vie+eng"
    pdf_ocr_min_confidence: float = Field(default=70.0, ge=0, le=100)  # dưới ngưỡng → cảnh báo, vẫn giữ text
    pdf_max_table_cells: int = Field(default=500, ge=1)  # chặn bảng trích ra quá lớn
    pdf_proofread_enabled: bool = True  # LLM sửa dấu trang OCR/vá bằng OCR lúc nhập (sai là bỏ, giữ bản gốc)
