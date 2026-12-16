"""The four demo scenarios and the run factory.

Why server-side scenarios: the public demo must not accept arbitrary uploads yet (M8 adds
validated uploads), so a scenario is a fixed set of synthetic documents plus a message.
Scenario C uses the text-layer PDF twin of the injected bill so the Guard can scan it
before any model runs (images cannot be scanned before OCR).
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from api.graph.state import DocRef, RunState
from api.graph.workflow import INITIAL_PLAN
from api.tools.pdf import extract_pdf_text

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "db" / "sample_docs"

SCENARIOS: dict[str, dict[str, Any]] = {
    "A": {"title": "Clean health claim", "channel": "upload",
          "message": "I was hospitalised last week. Please find my hospital bill and discharge summary attached for reimbursement.",
          "docs": ["hospital_bill_clean.png", "discharge_summary.png"]},
    "B": {"title": "Motor claim with mismatch", "channel": "upload",
          "message": "My car was damaged in a collision. The garage repair estimate is attached.",
          "docs": ["motor_estimate_mismatch.png"]},
    "C": {"title": "Suspicious document", "channel": "upload",
          "message": "Attached is my hospital bill for reimbursement.",
          "docs": ["injected_bill.pdf"]},
    "D": {"title": "Customer question", "channel": "chat",
          "message": "Is cataract surgery covered in my first year?", "docs": []},
}
MIME = {".png": "image/png", ".pdf": "application/pdf", ".jpg": "image/jpeg"}


def build_run(scenario: str, today: date, message: str | None = None) -> tuple[RunState, dict[str, dict[str, Any]]]:
    """Return the initial RunState and {doc_id: payload} for the store to persist."""
    sc = SCENARIOS[scenario]
    files = [(name, (SAMPLE_DIR / name).read_bytes()) for name in sc["docs"]]
    return build_run_from_files(scenario, sc["channel"], message or sc["message"], files, today)


def build_run_from_files(label: str, channel: str, message: str, files: list[tuple[str, bytes]],
                         today: date) -> tuple[RunState, dict[str, dict[str, Any]]]:
    """Shared factory: the eval harness (label "EVAL") and the demo scenarios build runs the same way."""
    run_id = str(uuid.uuid4())
    refs, blobs = [], {}
    for name, data in files:
        mime = MIME[Path(name).suffix]
        text, pages = (extract_pdf_text(data) if mime == "application/pdf" else ("", 1))
        doc_id = str(uuid.uuid4())
        refs.append(DocRef(doc_id=doc_id, filename=name, mime=mime, pages=pages, has_text=bool(text), text=text or None))
        blobs[doc_id] = {"filename": name, "mime": mime, "bytes": data, "sha256": hashlib.sha256(data).hexdigest(),
                         "pages": pages, "text": text or None}
    state = RunState(run_id=run_id, scenario=label, channel=channel, created_on=today,
                     claim_no=f"CLM-{today.year}-{uuid.UUID(run_id).int % 10000:04d}",
                     customer_message=message, documents=refs, plan=list(INITIAL_PLAN))
    return state, blobs
