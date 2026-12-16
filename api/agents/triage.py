"""Triage node: classify intent, line of business and urgency (gpt-oss-20b, cheapest model).

Why: the intent decides the whole route, so it runs before the boss. It sees only the
masked message and document metadata, never document text.
"""
from __future__ import annotations

from api.agents.base import Ctx, NodeResult, TriageResult, ask, load_prompt, messages_for_display
from api.graph.state import RunState
from api.llm.models import GPT_OSS_20B


def run(state: RunState, ctx: Ctx) -> NodeResult:
    docs = [{"filename": d.filename, "mime": d.mime, "pages": d.pages} for d in state.documents]
    slice_ = {"customer_message": state.masked_message, "documents": docs, "channel": state.channel}
    user = (f"<customer_message>\n{state.masked_message or '(none)'}\n</customer_message>\n"
            f"Channel: {state.channel}\nAttached documents: {docs or 'none'}")
    prompt = load_prompt("triage")
    res, msgs = ask(ctx, agent="triage", model=GPT_OSS_20B, prompt=prompt, user=user, schema=TriageResult)
    state.triage = res.parsed
    t = state.triage
    return NodeResult(output=t.model_dump(), prompt_version=prompt.version, router=[res],
                      input={"slice": slice_, "messages": messages_for_display(msgs)},
                      summary=f"{t.intent} · {t.line_of_business} · {t.urgency} · conf {t.confidence:.2f}")
