"""Build the readable A5 requirements booklet from its structured catalog."""

from __future__ import annotations

import json
from pathlib import Path

from render_healthcare_handbook import (
    INK,
    MUTED,
    PAPER,
    RULE,
    TEAL,
    HandbookDocTemplate,
    content_flowables,
    register_fonts,
    styles,
)
from reportlab.lib import colors
from reportlab.lib.pagesizes import A5
from reportlab.platypus import PageBreak, Paragraph, Spacer
from reportlab.platypus.tableofcontents import TableOfContents

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "knowledge-base-healthcare"
CATALOG = SOURCE / "danh-muc-yeu-cau-bat-buoc.json"
MARKDOWN = SOURCE / "danh-muc-yeu-cau-bat-buoc.md"
PDF = ROOT / "output" / "pdf" / "danh-muc-yeu-cau-bat-buoc.pdf"
BASIS_LABELS = {
    "legal_prerequisite": "Điều kiện pháp lý trực tiếp",
    "legal_derived_gate": "Bước xác minh để đáp ứng điều kiện pháp lý",
    "local_policy_gate": "Chỉ kích hoạt khi cơ sở phê duyệt quy chế hoặc SOP",
}


def check_catalog(catalog: dict) -> None:
    identifiers = [item["id"] for item in catalog["requirements"]]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("Mã yêu cầu bị trùng")
    chapters = set(range(1, 18))
    roles = set(catalog["role_codes"])
    for item in catalog["requirements"]:
        if item["basis"] not in BASIS_LABELS:
            raise ValueError(f"Loại căn cứ không hợp lệ: {item['id']}")
        if not item["roles"] or not set(item["roles"]) <= roles:
            raise ValueError(f"Vai trò không hợp lệ: {item['id']}")
        if not set(item["facility_types"]) <= {"hospital", "clinic"}:
            raise ValueError(f"Loại cơ sở không hợp lệ: {item['id']}")
        if item["deadline"]["offset_days"] is not None:
            raise ValueError(f"Hạn ngày chưa được xác minh: {item['id']}")
        if not set(item["handbook_chapters"]) <= chapters:
            raise ValueError(f"Dẫn chiếu sổ tay không hợp lệ: {item['id']}")
        if item["approval"]["status"] != "pending_facility_review":
            raise ValueError(f"Trạng thái phê duyệt không hợp lệ: {item['id']}")
        if item["basis"] != "local_policy_gate" and not item["authority_url"]:
            raise ValueError(f"Thiếu nguồn pháp lý: {item['id']}")


def catalog_markdown(catalog: dict) -> str:
    role_names = catalog["role_codes"]
    lines = [
        "# DANH MỤC YÊU CẦU BẮT BUỘC THEO VAI TRÒ",
        "",
        "## Bệnh viện và phòng khám tại Việt Nam",
        "",
        f"Ấn bản {catalog['version']} · Biên soạn {catalog['compiled_on']} · Bản nền để cơ sở rà soát và phê duyệt.",
        "",
        "## Cách dùng cuốn này",
        "",
        "Mỗi mục là một điều kiện có thể kiểm chứng trước khi giao việc hoặc cấp quyền. "
        "Các mục ghi 'Điều kiện pháp lý trực tiếp' cần đối chiếu ngoại lệ, phạm vi và hiệu lực văn bản. "
        "Các mục ghi 'Chỉ kích hoạt khi cơ sở phê duyệt' là ứng viên để đơn vị ban hành theo dịch vụ và SOP thực tế. "
        "Không tự gán tất cả mục cho mọi người chỉ vì cùng chức danh.",
        "",
        "**Hạn thực hiện:** tất cả hạn trong bản này gắn với sự kiện, ví dụ trước khi làm độc lập hoặc trước khi cấp quyền. "
        "Chưa có hạn số ngày tính từ ngày nhận việc. Nếu phần mềm chỉ nhận hạn số ngày, giữ mục ở trạng thái đề xuất "
        "cho đến khi cơ sở chọn mốc đã được phê duyệt.",
        "",
        "**Bằng chứng và người xác nhận:** là cấu trúc đề xuất để kiểm tra hoàn thành; cơ sở quyết định mẫu biểu, người ký và nơi lưu. "
        "Không dùng kết quả AI như xác nhận đủ điều kiện hành nghề hoặc đạt năng lực.",
        "",
        "## Mục lục",
        "",
    ]
    groups = list(dict.fromkeys(item["group"] for item in catalog["requirements"]))
    for group_index, group in enumerate(groups, 1):
        lines.extend([f"# {group_index}. {group}", ""])
        for item in catalog["requirements"]:
            if item["group"] != group:
                continue
            roles = ", ".join(role_names[role] for role in item["roles"])
            facilities = "bệnh viện và phòng khám" if len(item["facility_types"]) == 2 else ", ".join(item["facility_types"])
            chapters = ", ".join(str(number) for number in item["handbook_chapters"])
            lines.extend([
                f"## {item['id']} · {item['title']}",
                "",
                f"**Mức căn cứ.** {BASIS_LABELS[item['basis']]}. **Áp dụng.** {roles}; {facilities}. {item['condition']}",
                "",
                f"**Điểm phải hoàn tất.** {item['deadline']['event']}",
                "",
                f"**Việc cần kiểm tra.** {item['action']}",
                "",
                f"**Bằng chứng.** {item['evidence']} **Người xác nhận.** {item['verifier']}.",
                "",
                f"**Đối chiếu.** Sổ tay chương {chapters}; {item['authority']}.",
                "",
            ])
    lines.extend([
        f"# {len(groups) + 1}. Quy tắc thường xuyên để AI tra cứu",
        "",
        "Các quy tắc sau áp dụng trong công việc hằng ngày. Chúng không phải nhiệm vụ hội nhập có thể đánh dấu hoàn thành một lần.",
        "",
    ])
    for rule in catalog["continuous_rules_not_onboarding_tasks"]:
        chapters = ", ".join(str(number) for number in rule["handbook_chapters"])
        lines.extend([f"- **{rule['id']}.** {rule['rule']} (Sổ tay chương {chapters}).", ""])
    return "\n".join(lines).rstrip() + "\n"


def cover_page(canvas, document) -> None:
    width, height = A5
    canvas.setFillColor(PAPER)
    canvas.rect(0, 0, width, height, fill=1, stroke=0)
    canvas.setStrokeColor(colors.HexColor("#B9DEE3"))
    for index in range(9):
        canvas.setLineWidth(0.8)
        canvas.arc(-100 + index * 23, height - 170, width + 70, height + 90, 5, 78)
    canvas.setFillColor(INK)
    canvas.rect(0, 225, width, 190, fill=1, stroke=0)
    canvas.setFillColor(TEAL)
    canvas.rect(0, 219, width, 6, fill=1, stroke=0)
    canvas.setFont("ArialVNBold", 8)
    canvas.setFillColor(TEAL)
    canvas.drawString(46, height - 72, "BẢN NỀN DÙNG CHUNG  ·  VIỆT NAM")
    canvas.setFillColor(colors.white)
    canvas.setFont("GeorgiaVNBold", 18)
    canvas.drawString(46, 360, "YÊU CẦU BẮT BUỘC")
    canvas.drawString(46, 331, "THEO VAI TRÒ")
    canvas.setFont("ArialVN", 10.5)
    canvas.drawString(46, 281, "Bệnh viện và phòng khám")
    canvas.setStrokeColor(RULE)
    canvas.line(46, 86, width - 46, 86)
    canvas.setFont("ArialVN", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(46, 66, "Cơ sở rà soát và phê duyệt trước khi giao việc")


def notebook_page(canvas, document) -> None:
    width, height = A5
    canvas.setFillColor(PAPER)
    canvas.rect(0, 0, width, height, fill=1, stroke=0)
    canvas.setStrokeColor(RULE)
    canvas.line(46, height - 42, width - 46, height - 42)
    canvas.line(46, 39, width - 46, 39)
    canvas.setStrokeColor(TEAL)
    canvas.setLineWidth(1.4)
    canvas.line(33, 46, 33, height - 54)
    canvas.setFont("ArialVNBold", 7.2)
    canvas.setFillColor(TEAL)
    canvas.drawString(46, height - 30, "YÊU CẦU BẮT BUỘC THEO VAI TRÒ")
    canvas.setFont("ArialVN", 7.2)
    canvas.setFillColor(MUTED)
    canvas.drawString(46, 26, "Đối chiếu phạm vi và SOP trước áp dụng")
    canvas.drawRightString(width - 46, 26, str(document.page))


def render_pdf(markdown: str) -> None:
    style = styles()
    lines = markdown.splitlines()
    first_group = next(index for index, line in enumerate(lines) if line.startswith("# 1. "))
    preface = lines[4:first_group]
    toc_start = preface.index("## Mục lục")
    toc = TableOfContents()
    toc.levelStyles = [style["toc"]]
    story = [Spacer(1, 470), PageBreak()]
    story.extend(content_flowables(preface[:toc_start], style))
    story.extend([PageBreak(), Paragraph("MỤC LỤC", style["h1"]), Spacer(1, 12), toc])
    story.extend(content_flowables(lines[first_group:], style))
    PDF.parent.mkdir(parents=True, exist_ok=True)
    document = HandbookDocTemplate(
        str(PDF), pagesize=A5, leftMargin=46, rightMargin=46,
        topMargin=53, bottomMargin=52, title="Yêu cầu bắt buộc theo vai trò: bệnh viện và phòng khám",
        author="Bộ tri thức y tế dùng chung",
    )
    document.multiBuild(story, onFirstPage=cover_page, onLaterPages=notebook_page)


def main() -> None:
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    check_catalog(catalog)
    markdown = catalog_markdown(catalog)
    MARKDOWN.write_text(markdown, encoding="utf-8")
    register_fonts()
    render_pdf(markdown)


if __name__ == "__main__":
    main()
