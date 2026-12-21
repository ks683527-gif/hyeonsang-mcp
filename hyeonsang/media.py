"""지침서 PDF 읽기·페이지 이미지, 작품 이미지 시트, 대상지 이미지 자르기."""
import base64
import io
import json
import os

from PIL import Image, ImageDraw, ImageFont

Image.MAX_IMAGE_PIXELS = None

try:
    import pymupdf as fitz  # PyMuPDF 1.24+
except Exception:  # pragma: no cover
    try:
        import fitz  # 예전 PyMuPDF
    except Exception:
        fitz = None


def _font(size):
    for p in [r"C:\Windows\Fonts\malgunbd.ttf", "/System/Library/Fonts/AppleSDGothicNeo.ttc", "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"]:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def to_b64(img, max_px=1600, quality=80):
    img = img.convert("RGB")
    img.thumbnail((max_px, max_px))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode()


def find_guideline(root):
    d = os.path.join(root, "00_공모자료")
    if not os.path.isdir(d):
        return None
    pdfs = [f for f in os.listdir(d) if f.lower().endswith(".pdf")]
    for key in ("지침", "공모요강", "과업", "공고"):
        for f in pdfs:
            if key in f:
                return os.path.join(d, f)
    return os.path.join(d, pdfs[0]) if pdfs else None


def _need_fitz():
    if fitz is None:
        raise RuntimeError("PDF 처리를 위해 PyMuPDF가 필요합니다: pip install pymupdf")


def guideline_text(path, pages=None):
    _need_fitz()
    doc = fitz.open(path)
    sel = pages or list(range(1, doc.page_count + 1))
    out = []
    for p in sel:
        if 1 <= p <= doc.page_count:
            out.append(f"\n### p{p}\n" + doc[p - 1].get_text("text"))
    return doc.page_count, "".join(out)


def render_page(path, page, max_px=2000):
    _need_fitz()
    doc = fitz.open(path)
    pg = doc[page - 1]
    zoom = max_px / max(pg.rect.width, pg.rect.height)
    pix = pg.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
    return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")


def pages_sheet(path, cols=8, cell=260):
    """모든 페이지 썸네일을 번호와 함께 한 장으로."""
    _need_fitz()
    doc = fitz.open(path)
    n = doc.page_count
    rows = (n + cols - 1) // cols
    ch = int(cell * 1.42)
    sheet = Image.new("RGB", (cols * cell, rows * ch), "white")
    d = ImageDraw.Draw(sheet)
    f = _font(22)
    for i in range(n):
        im = render_page(path, i + 1, max_px=ch)
        im.thumbnail((cell - 6, ch - 6))
        x, y = (i % cols) * cell, (i // cols) * ch
        sheet.paste(im, (x + 3, y + 3))
        d.rectangle([x + 3, y + 3, x + 46, y + 32], fill="#B4532A")
        d.text((x + 8, y + 5), str(i + 1), fill="white", font=f)
    return sheet, n


def crop_page(path, page, box, out_path):
    """box: [x0, y0, x1, y1] 페이지 크기 대비 0~1 비율."""
    im = render_page(path, page, max_px=2600)
    W, H = im.size
    x0, y0, x1, y1 = [float(v) for v in box]
    crop = im.crop((int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H)))
    crop.save(out_path, "JPEG", quality=92)
    return crop


def work_sheet(root, work, categories=None, limit=12):
    """작품 이미지 접촉 시트(번호·분류 표기). categories 기본값: 메인+설계도판."""
    cats = categories or ["메인", "설계도판"]
    items = [im for im in work["images"] if im.get("file") and im["category"] in cats][:limit]
    if not items:
        return None, []
    cols = 3 if len(items) > 2 else len(items)
    W, H = 640, 400
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * W, rows * H), "white")
    d = ImageDraw.Draw(sheet)
    f = _font(20)
    for i, it in enumerate(items):
        im = Image.open(os.path.join(root, work["folder"], it["file"])).convert("RGB")
        im.thumbnail((W - 8, H - 8))
        x, y = (i % cols) * W, (i // cols) * H
        sheet.paste(im, (x + 4, y + 4))
        label = it["file"].rsplit(".", 1)[0]
        d.rectangle([x + 4, y + 4, x + 14 + int(f.getlength(label)), y + 32], fill="#2A2E35")
        d.text((x + 9, y + 6), label, fill="white", font=f)
    return sheet, [it["file"] for it in items]


def slides_sheet(images, cols=2, w=1100):
    h = int(w * 9 / 16)
    rows = (len(images) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w, rows * h), "white")
    for i, im in enumerate(images):
        t = im.copy()
        t.thumbnail((w - 6, h - 6))
        sheet.paste(t, ((i % cols) * w + 3, (i // cols) * h + 3))
    return sheet
