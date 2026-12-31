from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt


INPUT = Path(r"report-input.docx")
OUTPUT = Path(r"report-output.docx")

FIGURES = {
    "图 3-12 Coze外部资料审核与结构化抽取工作流": (
        Path(r"artifacts/report_screenshots/overview.png"),
        Inches(6.05),
    ),
    "图 3-14 文档台账、状态筛选与失败追踪界面": (
        Path(r"artifacts/report_screenshots/figure-3-14-documents.png"),
        Inches(6.15),
    ),
    "图 3-15 附件下载、解析状态与异常分类界面": (
        Path(r"artifacts/report_screenshots/figure-3-15-attachments.png"),
        Inches(6.15),
    ),
    "图 3-16 文档审核、批准与索引入库界面": (
        Path(r"artifacts/report_screenshots/figure-3-16-review.png"),
        Inches(6.15),
    ),
    "图 3-18 BM25、向量、RRF与重排检索轨迹界面": (
        Path(r"artifacts/report_screenshots/figure-3-18-retrieval-trace.png"),
        Inches(6.15),
    ),
    "图 3-19 知识问答、证据引用与来源回跳界面": (
        Path(r"artifacts/report_screenshots/figure-3-19-answer-citations.png"),
        Inches(6.15),
    ),
    "图 3-20 证据不足时安全拒答界面": (
        Path(r"artifacts/report_screenshots/figure-3-20-refusal.png"),
        Inches(6.15),
    ),
    "图 3-21 检索、引用与回答质量评测界面": (
        Path(r"artifacts/report_screenshots/figure-3-21-evaluations.png"),
        Inches(6.15),
    ),
    "图 3-23 服务健康、监控指标与告警界面": (
        Path(r"artifacts/report_screenshots/figure-3-23-monitoring.png"),
        Inches(6.15),
    ),
}


def find_paragraph(doc: Document, exact_text: str):
    matches = [paragraph for paragraph in doc.paragraphs if paragraph.text.strip() == exact_text]
    if len(matches) != 1:
        raise RuntimeError(f"Expected one paragraph for {exact_text!r}, found {len(matches)}")
    return matches[0]


def remove_paragraph(paragraph) -> None:
    element = paragraph._element
    element.getparent().remove(element)


def get_compatible_figure_style(doc: Document):
    """Return a paragraph style whose line box expands for inline pictures."""
    style_name = "Figure Image Compatible"
    try:
        style = doc.styles[style_name]
    except KeyError:
        style = doc.styles.add_style(style_name, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = doc.styles["Normal"]
    style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    style.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
    style.paragraph_format.line_spacing = 1.0
    style.paragraph_format.space_before = Pt(6)
    style.paragraph_format.space_after = Pt(3)
    style.paragraph_format.keep_with_next = True
    style.paragraph_format.keep_together = True
    return style


def force_expandable_image_line(paragraph) -> None:
    """Override fixed template line spacing and Chinese document-grid clipping."""
    paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
    paragraph.paragraph_format.line_spacing = 1.0

    properties = paragraph._p.get_or_add_pPr()
    spacing = properties.find(qn("w:spacing"))
    if spacing is None:
        spacing = OxmlElement("w:spacing")
        properties.append(spacing)
    spacing.set(qn("w:line"), "240")
    spacing.set(qn("w:lineRule"), "auto")

    snap_to_grid = properties.find(qn("w:snapToGrid"))
    if snap_to_grid is None:
        snap_to_grid = OxmlElement("w:snapToGrid")
        properties.append(snap_to_grid)
    snap_to_grid.set(qn("w:val"), "0")


def main() -> None:
    for image_path, _ in FIGURES.values():
        if not image_path.is_file():
            raise FileNotFoundError(image_path)

    doc = Document(INPUT)
    figure_style = get_compatible_figure_style(doc)
    placeholder_tables = []
    for table in doc.element.body.xpath(".//w:tbl"):
        table_text = "".join(table.xpath(".//w:t/text()"))
        if "此处插入" in table_text and "实际截图" in table_text:
            placeholder_tables.append(table)
    if len(placeholder_tables) != 9:
        raise RuntimeError(f"Expected 9 screenshot placeholder tables, found {len(placeholder_tables)}")
    for table in placeholder_tables:
        table.getparent().remove(table)

    inserted = []
    for caption_text, (image_path, width) in FIGURES.items():
        caption = find_paragraph(doc, caption_text)
        picture_paragraph = caption.insert_paragraph_before()
        picture_paragraph.style = figure_style
        picture_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        picture_paragraph.paragraph_format.space_before = Pt(6)
        picture_paragraph.paragraph_format.space_after = Pt(3)
        picture_paragraph.paragraph_format.keep_with_next = True
        picture_paragraph.paragraph_format.keep_together = True
        force_expandable_image_line(picture_paragraph)
        run = picture_paragraph.add_run()
        run.add_picture(str(image_path), width=width)

        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption.paragraph_format.keep_together = True
        caption.paragraph_format.widow_control = True
        inserted.append(caption_text)

    placeholder = next(
        (
            paragraph
            for paragraph in doc.paragraphs
            if paragraph.text.startswith("图中预留位置用于放置本人在Coze上完成的实际工作流全景截图")
        ),
        None,
    )
    if placeholder is not None:
        remove_paragraph(placeholder)

    doc.save(OUTPUT)
    print(f"saved={OUTPUT}")
    print(f"inserted={len(inserted)}")
    print(f"removed_placeholder_tables={len(placeholder_tables)}")
    for caption in inserted:
        print(caption)


if __name__ == "__main__":
    main()
