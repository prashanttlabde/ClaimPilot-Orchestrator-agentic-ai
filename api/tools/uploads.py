"""Upload validation for the public demo: untrusted bytes in, safe documents out.

Rules (ARCHITECTURE §7): at most 3 files, 3 MB each, PDFs up to 3 pages, and 4 MB in total (Vercel
rejects request bodies over 4.5 MB). The file type comes from the magic bytes, never from the
filename or the client's Content-Type. Images are decoded and re-encoded as PNG (max 2,000 px), which
removes metadata and anything hiding after the image data; PDFs are kept as-is because the text layer
is scanned by the Guard before any model runs.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

MAX_FILES, MAX_FILE_BYTES, MAX_TOTAL_BYTES, MAX_PDF_PAGES = 3, 3 * 1024 * 1024, 4 * 1024 * 1024, 3
MAX_PIXELS_SIDE, OUT_SIDE = 8000, 2000
PNG, JPEG, PDF = b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"%PDF-"


class UploadError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def safe_name(name: str, ext: str) -> str:
    stem = re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9_-]", "_", Path(name or "document").stem))[:40].strip("_") or "document"
    return f"{stem}{ext}"


def sniff(data: bytes) -> str | None:
    if data.startswith(PNG):
        return "png"
    if data.startswith(JPEG):
        return "jpeg"
    if data.startswith(PDF):
        return "pdf"
    return None


def _image_to_png(data: bytes, label: str) -> bytes:
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as im:
            if max(im.size) > MAX_PIXELS_SIDE:                      # cheap header check before decoding (decompression bombs)
                raise UploadError(422, f"{label}: image is larger than {MAX_PIXELS_SIDE} px on a side.")
            im = im.convert("RGB")
            im.thumbnail((OUT_SIDE, OUT_SIDE))
            out = io.BytesIO()
            im.save(out, format="PNG")
            return out.getvalue()
    except UploadError:
        raise
    except Exception:
        raise UploadError(422, f"{label}: could not read this image.") from None


def _check_pdf(data: bytes, label: str) -> None:
    import pymupdf
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
        pages, locked = doc.page_count, doc.needs_pass
        doc.close()
    except Exception:
        raise UploadError(422, f"{label}: could not read this PDF.") from None
    if locked:
        raise UploadError(422, f"{label}: password-protected PDFs are not accepted.")
    if pages > MAX_PDF_PAGES:
        raise UploadError(422, f"{label}: PDFs may have at most {MAX_PDF_PAGES} pages (this one has {pages}).")


def validate_upload(files: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    """Return [(safe_filename, bytes)] ready for build_run_from_files, or raise UploadError."""
    if not files:
        raise UploadError(422, "Attach at least one document.")
    if len(files) > MAX_FILES:
        raise UploadError(422, f"At most {MAX_FILES} files per run.")
    if sum(len(d) for _, d in files) > MAX_TOTAL_BYTES:
        raise UploadError(413, "Files are too large together (4 MB total).")
    out = []
    for name, data in files:
        label = name or "file"
        if len(data) > MAX_FILE_BYTES:
            raise UploadError(413, f"{label}: larger than 3 MB.")
        if not data:
            raise UploadError(422, f"{label}: the file is empty.")
        kind = sniff(data)
        if kind is None:
            raise UploadError(415, f"{label}: only PNG, JPEG and PDF files are accepted.")
        if kind == "pdf":
            _check_pdf(data, label)
            out.append((safe_name(name, ".pdf"), data))
        else:
            out.append((safe_name(name, ".png"), _image_to_png(data, label)))
    return out
