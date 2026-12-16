"""Document helpers: free text extraction from PDFs and image downscaling.

Why: text PDFs are read with pypdf at zero token cost, and images are shrunk to <=1,600 px
before a vision call (rule 8) because each image costs ~2,048 input tokens regardless.
"""
from __future__ import annotations

import base64
import io

from pypdf import PdfReader

MAX_SIDE = 1600


def extract_pdf_text(data: bytes) -> tuple[str, int]:
    """Return (text, page_count). Empty text means a scanned PDF that needs vision."""
    reader = PdfReader(io.BytesIO(data))
    return "\n".join((p.extract_text() or "") for p in reader.pages).strip(), len(reader.pages)


def downscale_to_data_url(data: bytes) -> str:
    """Longest side <= 1,600 px, re-encoded as JPEG, returned as a base64 data URL."""
    from PIL import Image
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
