from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader


ROOT = Path(r"artifacts/rendered_report_word_v2")
PAGES = sorted((ROOT / "pages").glob("page-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
CONTACT_DIR = ROOT / "contact_sheets"
CONTACT_DIR.mkdir(parents=True, exist_ok=True)

reader = PdfReader(ROOT / "report.pdf")
targets = [
    "图 3-12",
    "图 3-14",
    "图 3-15",
    "图 3-16",
    "图 3-18",
    "图 3-19",
    "图 3-20",
    "图 3-21",
    "图 3-23",
]
for page_no, page in enumerate(reader.pages, start=1):
    text = page.extract_text() or ""
    for target in targets:
        if target in text:
            print(f"{target}: page {page_no}")

thumb_w, thumb_h = 210, 297
label_h = 22
cols, rows = 5, 4
margin = 12
sheet_w = margin + cols * (thumb_w + margin)
sheet_h = margin + rows * (thumb_h + label_h + margin)
font = ImageFont.load_default()

for sheet_index, start in enumerate(range(0, len(PAGES), cols * rows), start=1):
    sheet = Image.new("RGB", (sheet_w, sheet_h), "#d9dde2")
    draw = ImageDraw.Draw(sheet)
    for slot, path in enumerate(PAGES[start : start + cols * rows]):
        row, col = divmod(slot, cols)
        x = margin + col * (thumb_w + margin)
        y = margin + row * (thumb_h + label_h + margin)
        with Image.open(path) as image:
            thumb = image.convert("RGB")
            thumb.thumbnail((thumb_w, thumb_h), Image.Resampling.LANCZOS)
            canvas = Image.new("RGB", (thumb_w, thumb_h), "white")
            canvas.paste(thumb, ((thumb_w - thumb.width) // 2, (thumb_h - thumb.height) // 2))
            sheet.paste(canvas, (x, y))
        page_no = int(path.stem.split("-")[-1])
        draw.text((x + 4, y + thumb_h + 3), f"Page {page_no}", fill="black", font=font)
    output = CONTACT_DIR / f"contact-{sheet_index:02d}.png"
    sheet.save(output)
    print(f"contact={output}")
