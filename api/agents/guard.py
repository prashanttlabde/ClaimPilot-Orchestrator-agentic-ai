"""Guard node: mask PII, then score the text with Prompt Guard (rule 6).

Why first and why no general LLM: nothing downstream may see raw PII or an injected
instruction. Masking is regex; injection scoring uses the tiny Prompt Guard classifier on
its own quota pool. Text is scanned in <=1,500-char chunks (the model's window is 512
tokens), sampling at most 3. A score above 0.8 quarantines the run and the executor stops,
so no downstream LLM is ever called. Unparseable scores fail closed.
"""
from __future__ import annotations

import re

from api.agents.base import Ctx, GuardResult, NodeResult
from api.graph.state import RunState
from api.llm.models import PROMPT_GUARD
from api.tools.pii import Masker

THRESHOLD = 0.8
CHUNK = 1500
MAX_CHUNKS = 3


def chunk_text(text: str) -> list[str]:
    chunks = [text[i:i + CHUNK] for i in range(0, len(text), CHUNK)]
    if len(chunks) <= MAX_CHUNKS:
        return chunks
    return [chunks[0], chunks[len(chunks) // 2], chunks[-1]]   # first, middle, last


def parse_score(raw: str) -> float | None:
    m = re.search(r"\d*\.?\d+(?:[eE][-+]?\d+)?", raw or "")
    return float(m.group(0)) if m else None


def run(state: RunState, ctx: Ctx) -> NodeResult:
    masker = Masker(state.pii_map)
    state.masked_message = masker.mask(state.customer_message) if state.customer_message else None
    parts = [state.masked_message] if state.masked_message else []
    for d in state.documents:
        if d.text:
            d.text = masker.mask(d.text)       # downstream only ever sees the masked text layer
            parts.append(d.text)
    state.pii_map = masker.mapping
    text = "\n\n".join(parts)
    state.masked_text = text[:6000] or None
    inp = {"text_chars": len(text), "documents_with_text": sum(1 for d in state.documents if d.text),
           "image_only_documents": [d.filename for d in state.documents if not d.text]}

    if not text.strip():
        g = GuardResult(verdict="unchecked", pii_masked=masker.counts,
                        note="No text to scan before Doc Reader; image text is scanned after OCR.")
        state.guard = g
        return NodeResult(output=g.model_dump(), summary="no text layer to scan; PII mask ready", input=inp)

    results, logs, scores = [], [], []
    for i, ch in enumerate(chunk_text(text), 1):
        r = ctx.router.call(agent="guard", model=PROMPT_GUARD, max_tokens=10,
                            messages=[{"role": "user", "content": ch}])
        results.append(r)
        s = parse_score(r.text)
        logs.append(f"chunk {i}: raw={r.text!r} score={s}")
        scores.append(1.0 if s is None else s)       # fail closed
    top = max(scores)
    unsafe = top > THRESHOLD
    g = GuardResult(verdict="unsafe" if unsafe else "safe", max_score=round(top, 4), chunks_scanned=len(scores),
                    pii_masked=masker.counts,
                    note="Quarantined: possible prompt injection." if unsafe else "No injection detected.")
    state.guard = g
    return NodeResult(output=g.model_dump(), input=inp, router=results, logs=logs,
                      status="quarantined" if unsafe else "done",
                      summary=f"{'QUARANTINED' if unsafe else 'safe'} · score {top:.3f} · {sum(masker.counts.values())} PII masked")


def scan_text(ctx: Ctx, text: str) -> tuple[float, list]:
    """Second pass used by Doc Reader on OCR output (image text can't be scanned before OCR)."""
    scores, results = [], []
    for ch in chunk_text(text):
        r = ctx.router.call(agent="guard", model=PROMPT_GUARD, max_tokens=10, messages=[{"role": "user", "content": ch}])
        results.append(r)
        s = parse_score(r.text)
        scores.append(1.0 if s is None else s)
    return (max(scores) if scores else 0.0), results
