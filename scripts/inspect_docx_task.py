from pathlib import Path
from docx import Document


path = Path(r"report-input.docx")
doc = Document(path)
print("PARAGRAPHS", len(doc.paragraphs))
for i, paragraph in enumerate(doc.paragraphs):
    drawings = len(paragraph._p.xpath(".//w:drawing"))
    text = paragraph.text
    if 270 <= i <= 350:
        print(f"{i:04d}|{paragraph.style.name}|{text!r}|drawings={drawings}")
