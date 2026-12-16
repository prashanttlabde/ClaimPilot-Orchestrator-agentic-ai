"""Render the four synthetic claim documents as PNGs with Pillow.

Why images: the Doc Reader agent is a vision model, so the demo needs real
pixels to read. Rendering at seed time keeps dates relative to today.
Usage: python -m db.sample_docs
"""
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from db.seed_data import DocSpec, sample_doc_specs

OUT = Path(__file__).parent / "sample_docs"
W, H = 1000, 1300


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)  # Pillow >= 10.1: scalable built-in font


def render(spec: DocSpec) -> Image.Image:
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([30, 30, W - 30, H - 30], outline="#222", width=3)
    d.text((60, 60), spec.issuer, font=_font(40), fill="#111")
    d.text((60, 120), spec.title, font=_font(30), fill="#444")
    d.line([60, 170, W - 60, 170], fill="#999", width=2)
    y = 200
    for line in spec.header_lines:
        d.text((60, y), line, font=_font(28), fill="#111")
        y += 44
    if spec.items:
        y += 30
        d.text((60, y), "Description", font=_font(26), fill="#555")
        d.text((W - 260, y), "Amount (INR)", font=_font(26), fill="#555")
        y += 44
        for name, amount in spec.items:
            d.text((60, y), name, font=_font(28), fill="#111")
            d.text((W - 260, y), f"{amount:,}", font=_font(28), fill="#111")
            y += 46
        d.line([60, y + 6, W - 60, y + 6], fill="#999", width=2)
        y += 24
        d.text((60, y), "TOTAL", font=_font(30), fill="#111")
        d.text((W - 260, y), f"{spec.printed_total:,}", font=_font(30), fill="#111")
        y += 60
    for line in spec.footer_lines:
        d.text((60, y), line, font=_font(24), fill="#111")
        y += 40
    d.text((60, H - 80), "Synthetic sample document - not a real record", font=_font(20), fill="#888")
    return img


def render_pdf(spec: DocSpec, path: Path) -> None:
    """Born-digital PDF: real text layer, so the Guard can scan it with pypdf before any model runs."""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    y = 60.0

    def line(text: str, size: int = 11) -> None:
        nonlocal y
        page.insert_text((50, y), text, fontsize=size)
        y += size + 8

    line(spec.issuer, 16)
    line(spec.title, 12)
    for h in spec.header_lines:
        line(h)
    for name, amount in spec.items:
        line(f"{name}    {amount:,}")
    if spec.printed_total is not None:
        line(f"TOTAL    {spec.printed_total:,}", 12)
    for f in spec.footer_lines:
        line(f)
    doc.save(path)
    doc.close()


def generate(today: date | None = None) -> list[Path]:
    OUT.mkdir(parents=True, exist_ok=True)
    paths = []
    for spec in sample_doc_specs(today or date.today()):
        p = OUT / spec.filename
        render(spec).save(p)
        paths.append(p)
        if spec.pdf:
            pdf_path = OUT / (Path(spec.filename).stem + ".pdf")
            render_pdf(spec, pdf_path)
            paths.append(pdf_path)
    return paths


if __name__ == "__main__":
    for p in generate():
        print("wrote", p)
