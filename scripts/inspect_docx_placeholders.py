from docx import Document
from docx.oxml.ns import qn


doc = Document(r"report-input.docx")
for text_node in doc.element.body.xpath(".//w:t"):
    text = text_node.text or ""
    if "此处插入" not in text:
        continue
    print("TEXT", repr(text))
    current = text_node
    for level in range(1, 8):
        current = current.getparent()
        if current is None:
            break
        tag = current.tag.split("}")[-1]
        all_text = "".join(current.xpath(".//w:t/text()"))
        print(level, tag, repr(all_text[:180]))
    print("-")
