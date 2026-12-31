"""Render the staff-facing healthcare handbook as an A5 PDF booklet."""

from __future__ import annotations

import html
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer
from reportlab.platypus.tableofcontents import TableOfContents


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "knowledge-base-healthcare"
OUTPUT = ROOT / "output" / "pdf"
HANDBOOK = SOURCE / "so-tay-nhan-su-y-te.md"
FONT_DIR = Path("/System/Library/Fonts/Supplemental")
INK = colors.HexColor("#17324D")
TEAL = colors.HexColor("#137C79")
PAPER = colors.HexColor("#FBF8F0")
MUTED = colors.HexColor("#5C6C79")
RULE = colors.HexColor("#D8E5E4")
PAGE_WIDTH, PAGE_HEIGHT = A5


def register_fonts() -> None:
    pdfmetrics.registerFont(TTFont("ArialVN", str(FONT_DIR / "Arial.ttf")))
    pdfmetrics.registerFont(TTFont("ArialVNBold", str(FONT_DIR / "Arial Bold.ttf")))
    pdfmetrics.registerFont(TTFont("GeorgiaVN", str(FONT_DIR / "Georgia.ttf")))
    pdfmetrics.registerFont(TTFont("GeorgiaVNBold", str(FONT_DIR / "Georgia Bold.ttf")))
    pdfmetrics.registerFontFamily("ArialVN", normal="ArialVN", bold="ArialVNBold")
    pdfmetrics.registerFontFamily("GeorgiaVN", normal="GeorgiaVN", bold="GeorgiaVNBold")


def styles() -> dict[str, ParagraphStyle]:
    return {
        "h1": ParagraphStyle("h1", fontName="GeorgiaVNBold", fontSize=16, leading=21, textColor=INK, spaceBefore=15, spaceAfter=11, keepWithNext=True),
        "h2": ParagraphStyle("h2", fontName="ArialVNBold", fontSize=11.2, leading=15, textColor=TEAL, spaceBefore=13, spaceAfter=7, keepWithNext=True),
        "h3": ParagraphStyle("h3", fontName="ArialVNBold", fontSize=9.5, leading=13, textColor=INK, spaceBefore=9, spaceAfter=5, keepWithNext=True),
        "body": ParagraphStyle("body", fontName="GeorgiaVN", fontSize=8.8, leading=14, textColor=INK, spaceAfter=8),
        "bullet": ParagraphStyle("bullet", fontName="GeorgiaVN", fontSize=8.5, leading=13.2, textColor=INK, leftIndent=11, firstLineIndent=-8, spaceAfter=5),
        "toc": ParagraphStyle("toc", fontName="ArialVN", fontSize=9.1, leading=17, textColor=INK, leftIndent=12, firstLineIndent=-12),
    }


def rich_text(value: str) -> str:
    normalized = value.replace("\u2013", "-").replace("\u2014", "-").replace("\u2011", "-")
    escaped = html.escape(normalized)
    escaped = re.sub(
        r"\[([^\]]+)\]\((https?://[^)]+)\)",
        lambda match: f'<link href="{match.group(2)}" color="#137C79"><u>{match.group(1)}</u></link>',
        escaped,
    )
    escaped = re.sub(r"\[([^\]]+)\]\(([^)]+\.md)\)", r"\1", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"`([^`]+)`", r'<font color="#137C79">\1</font>', escaped)
    return escaped


def content_flowables(lines: list[str], style: dict[str, ParagraphStyle], chapter_breaks: bool = False) -> list:
    story = []
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not line:
            index += 1
            continue
        if line.startswith("# "):
            if chapter_breaks:
                story.append(PageBreak())
            story.append(Paragraph(rich_text(line[2:]), style["h1"]))
        elif line.startswith("## "):
            story.append(Paragraph(rich_text(line[3:]), style["h2"]))
        elif line.startswith("### "):
            story.append(Paragraph(rich_text(line[4:]), style["h3"]))
        elif line.startswith("- "):
            story.append(Paragraph("- " + rich_text(line[2:]), style["bullet"]))
        elif line[0].isdigit() and re.match(r"^\d+\. ", line):
            story.append(Paragraph(rich_text(line), style["bullet"]))
        else:
            paragraph = [line]
            while index + 1 < len(lines) and lines[index + 1].strip() and not re.match(r"^(#|- |\d+\. )", lines[index + 1].strip()):
                index += 1
                paragraph.append(lines[index].strip())
            story.append(Paragraph(rich_text(" ".join(paragraph)), style["body"]))
        index += 1
    return story


def cover_page(canvas, document) -> None:
    canvas.setFillColor(PAPER)
    canvas.rect(0, 0, PAGE_WIDTH, PAGE_HEIGHT, fill=1, stroke=0)
    canvas.setStrokeColor(colors.HexColor("#B9DEE3"))
    for index in range(9):
        canvas.setLineWidth(0.8)
        canvas.arc(-100 + index * 23, PAGE_HEIGHT - 170, PAGE_WIDTH + 70, PAGE_HEIGHT + 90, 5, 78)
    canvas.setFillColor(INK)
    canvas.rect(0, 235, PAGE_WIDTH, 173, fill=1, stroke=0)
    canvas.setFillColor(TEAL)
    canvas.rect(0, 229, PAGE_WIDTH, 6, fill=1, stroke=0)
    canvas.setStrokeColor(RULE)
    canvas.line(46, 86, PAGE_WIDTH - 46, 86)
    canvas.setFont("ArialVNBold", 8)
    canvas.setFillColor(TEAL)
    canvas.drawString(46, PAGE_HEIGHT - 72, "BẢN NỀN DÙNG CHUNG  ·  VIỆT NAM")
    canvas.setFillColor(colors.white)
    canvas.setFont("GeorgiaVNBold", 22)
    canvas.drawString(46, 340, "SỔ TAY NHÂN SỰ")
    canvas.drawString(46, 306, "Y TẾ")
    canvas.setFont("ArialVN", 10.5)
    canvas.drawString(46, 270, "Bệnh viện và phòng khám")
    canvas.setFillColor(MUTED)
    canvas.setFont("ArialVN", 8)
    canvas.drawString(46, 66, "Biên soạn 08.10.2026  ·  Cơ sở phê duyệt trước sử dụng")


def notebook_page(canvas, document) -> None:
    canvas.setFillColor(PAPER)
    canvas.rect(0, 0, PAGE_WIDTH, PAGE_HEIGHT, fill=1, stroke=0)
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.5)
    canvas.line(46, PAGE_HEIGHT - 42, PAGE_WIDTH - 46, PAGE_HEIGHT - 42)
    canvas.line(46, 39, PAGE_WIDTH - 46, 39)
    canvas.setStrokeColor(TEAL)
    canvas.setLineWidth(1.4)
    canvas.line(33, 46, 33, PAGE_HEIGHT - 54)
    canvas.setFont("ArialVNBold", 7.2)
    canvas.setFillColor(TEAL)
    canvas.drawString(46, PAGE_HEIGHT - 30, "SỔ TAY NHÂN SỰ Y TẾ")
    canvas.setFont("ArialVN", 7.2)
    canvas.setFillColor(MUTED)
    canvas.drawString(46, 26, "Đối chiếu SOP cơ sở trước áp dụng")
    canvas.drawRightString(PAGE_WIDTH - 46, 26, f"{document.page}")


class HandbookDocTemplate(SimpleDocTemplate):
    def afterFlowable(self, flowable) -> None:
        if isinstance(flowable, Paragraph) and flowable.style.name == "h1" and re.match(r"^\d+\. ", flowable.getPlainText()):
            key = f"chapter-{self.seq.nextf('chapter')}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(flowable.getPlainText(), key, level=0)
            self.notify("TOCEntry", (0, flowable.getPlainText(), self.page, key))


def document_story(style: dict[str, ParagraphStyle]) -> list:
    lines = HANDBOOK.read_text(encoding="utf-8").splitlines()
    preface_start = lines.index("## Lời mở đầu")
    toc_start = lines.index("## Mục lục")
    chapter_start = next(index for index, line in enumerate(lines) if line.startswith("# 1. "))
    assert len([line for line in lines if re.match(r"^# \d+\. ", line)]) == 17
    toc = TableOfContents()
    toc.levelStyles = [style["toc"]]
    story = [Spacer(1, 470), PageBreak()]
    story.extend(content_flowables(lines[preface_start:toc_start], style))
    story.extend([PageBreak(), Paragraph("MỤC LỤC", style["h1"]), Spacer(1, 12), toc])
    story.extend(content_flowables(lines[chapter_start:], style, chapter_breaks=True))
    return story


def render_pdf(destination: Path) -> None:
    document = HandbookDocTemplate(
        str(destination), pagesize=A5, leftMargin=46, rightMargin=46,
        topMargin=53, bottomMargin=52, title="Sổ tay nhân sự y tế: bệnh viện và phòng khám",
        author="Bộ tri thức y tế dùng chung",
    )
    document.multiBuild(document_story(styles()), onFirstPage=cover_page, onLaterPages=notebook_page)


def main() -> None:
    register_fonts()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    render_pdf(OUTPUT / "so-tay-nhan-su-y-te.pdf")


if __name__ == "__main__":
    main()
