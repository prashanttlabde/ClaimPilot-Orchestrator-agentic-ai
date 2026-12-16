"""Public-demo safety: per-client run limit, upload validation, recordings status."""
import io

import pymupdf
import pytest
from PIL import Image
from fastapi.testclient import TestClient

from api.index import app
from api.recordings import live_available
from api.tools import uploads
from api.tools.uploads import UploadError, validate_upload
from tests.test_api import client, teardown_function  # noqa: F401


def png(size=(300, 400), color="white") -> bytes:
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, format="PNG")
    return b.getvalue()


def pdf(pages=1) -> bytes:
    d = pymupdf.open()
    for i in range(pages):
        d.new_page().insert_text((50, 50), f"page {i}")
    return d.tobytes()


# ───────────── run limit ─────────────
def test_run_limit_returns_429_with_retry_after_and_replay_hint(monkeypatch):
    c, _ = client({})
    monkeypatch.setenv("RUNS_PER_HOUR", "3")
    assert [c.post("/api/py/runs", json={"scenario": "A"}).status_code for _ in range(3)] == [200] * 3
    r = c.post("/api/py/runs", json={"scenario": "A"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0 and "Replay" in r.json()["detail"]


def test_limit_is_per_client_and_loopback_is_exempt(monkeypatch):
    c, _ = client({})
    monkeypatch.setenv("RUNS_PER_HOUR", "1")
    h1, h2 = {"x-forwarded-for": "203.0.113.5"}, {"x-forwarded-for": "203.0.113.6"}
    assert c.post("/api/py/runs", json={"scenario": "A"}, headers=h1).status_code == 200
    assert c.post("/api/py/runs", json={"scenario": "A"}, headers=h1).status_code == 429
    assert c.post("/api/py/runs", json={"scenario": "A"}, headers=h2).status_code == 200       # another visitor is unaffected
    lo = {"x-forwarded-for": "127.0.0.1"}
    assert all(c.post("/api/py/runs", json={"scenario": "A"}, headers=lo).status_code == 200 for _ in range(4))


# ───────────── uploads ─────────────
def test_valid_png_is_reencoded_and_pdf_kept():
    out = validate_upload([("My Bill (1).PNG", png((3000, 1000))), ("scan.pdf", pdf(2))])
    assert [n for n, _ in out] == ["My_Bill_1.png", "scan.pdf"]
    im = Image.open(io.BytesIO(out[0][1]))
    assert im.format == "PNG" and max(im.size) == uploads.OUT_SIDE


def test_jpeg_is_accepted_and_converted():
    b = io.BytesIO(); Image.new("RGB", (50, 50)).save(b, format="JPEG")
    assert Image.open(io.BytesIO(validate_upload([("a.jpg", b.getvalue())])[0][1])).format == "PNG"


@pytest.mark.parametrize("files,status", [
    ([], 422),
    ([("a.png", png())] * 4, 422),
    ([("a.png", b"")], 422),
    ([("evil.png", b"<svg onload=alert(1)>")], 415),                    # type from magic bytes, not the name
    ([("a.png", b"MZ\x90\x00 not an image")], 415),
    ([("big.png", png() + b"0" * (uploads.MAX_FILE_BYTES + 1))], 413),
    ([("a.png", png() + b"0" * (2 * 1024 * 1024)), ("b.png", png() + b"0" * (2 * 1024 * 1024 + 100))], 413),   # 4 MB total
    ([("bad.png", uploads.PNG + b"garbage")], 422),                     # right magic, undecodable
    ([("many.pdf", pdf(4))], 422),
    ([("bad.pdf", b"%PDF-1.4 garbage")], 422),
])
def test_invalid_uploads_are_rejected(files, status):
    with pytest.raises(UploadError) as e:
        validate_upload(files)
    assert e.value.status == status


def test_huge_dimension_image_rejected():
    with pytest.raises(UploadError) as e:
        validate_upload([("wide.png", png((uploads.MAX_PIXELS_SIDE + 1, 10)))])
    assert e.value.status == 422


def test_upload_endpoint_creates_a_run_and_guards_message_and_count():
    c, router = client({})
    files = [("files", ("bill.png", png(), "image/png"))]
    r = c.post("/api/py/runs/upload", data={"message": "Please process my claim."}, files=files)
    assert r.status_code == 200
    st = c.get(f"/api/py/runs/{r.json()['run_id']}").json()["state"]
    assert st["scenario"] == "U" and st["customer_message"] == "Please process my claim." and st["documents"][0]["filename"] == "bill.png"
    assert c.post("/api/py/runs/upload", data={"message": ""}, files=files).status_code == 422
    assert c.post("/api/py/runs/upload", data={"message": "x" * 501}, files=files).status_code == 422
    assert c.post("/api/py/runs/upload", data={"message": "hi"}, files=files * 4).status_code == 422
    bad = [("files", ("x.png", b"<html>", "image/png"))]
    assert c.post("/api/py/runs/upload", data={"message": "hi"}, files=bad).status_code == 415
    assert router.calls == []                                           # nothing reached a model


def test_upload_is_rate_limited_too(monkeypatch):
    c, _ = client({})
    monkeypatch.setenv("RUNS_PER_HOUR", "1")
    h, files = {"x-forwarded-for": "198.51.100.9"}, [("files", ("a.png", png(), "image/png"))]
    assert c.post("/api/py/runs/upload", data={"message": "hi"}, files=files, headers=h).status_code == 200
    assert c.post("/api/py/runs/upload", data={"message": "hi"}, files=files, headers=h).status_code == 429


# ───────────── recordings / live status ─────────────
def test_live_available_needs_two_chat_models_with_headroom():
    full = {"openai/gpt-oss-20b": (100, 10)}
    assert live_available({}) and live_available(full)                  # one full model falls back to the others
    assert not live_available({**full, "qwen/qwen3.8-27b": (5, 199_000)})   # token cap nearly gone counts as full
    assert not live_available({**full, "openai/gpt-oss-120b": (99, 0)})
