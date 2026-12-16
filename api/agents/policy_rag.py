"""Policy RAG node: a cited coverage answer from retrieved clauses (gpt-oss-20b + tool calling).

Why: coverage claims must be grounded. Round 1 lets the model call `search_policy_clauses`
(real Groq tool calling; if it skips the tool we run the search ourselves). Round 2 answers
from those clauses only, and a schema validator rejects any citation that wasn't retrieved,
which triggers the one repair retry. With no clauses we return "unclear" without an LLM call.
"""
from __future__ import annotations

import json

from api.agents.base import Ctx, NodeResult, CoverageAnswer, ask, coverage_schema, load_prompt, messages_for_display
from api.graph.state import RunState
from api.llm.models import GPT_OSS_20B
from api.llm.router import CallFailed, QuotaExhausted
from api.tools.clause_search import SEARCH_TOOL, clamp_k, parse_tool_call

PRODUCT = {"health": "Health Indemnity", "motor": "Private Car Package", "travel": "Travel"}


def build_question(state: RunState) -> str:
    if state.triage and state.triage.intent in ("support_query", "complaint") and state.masked_message:
        return state.masked_message
    ext = state.extraction
    what = (ext.diagnosis_or_damage if ext and ext.diagnosis_or_damage else "the claimed event")
    return f"Is {what} covered, and do any waiting periods, exclusions or deductibles apply?"


def run(state: RunState, ctx: Ctx) -> NodeResult:
    question = build_question(state)
    lob = state.triage.line_of_business if state.triage else "unknown"
    product = PRODUCT.get(lob)
    prompt = load_prompt("policy_rag")
    user = f"<customer_message>\n{question}\n</customer_message>\nProduct: {product or 'unknown'}"
    routers, logs = [], []

    try:
        r1, msgs1 = ask(ctx, agent="policy_rag", model=GPT_OSS_20B, prompt=prompt, user=user,
                        schema=None, tools=[SEARCH_TOOL], max_tokens=300)
        routers.append(r1)
        args = parse_tool_call(r1.tool_calls[0]) if r1.tool_calls else {}
    except (CallFailed, QuotaExhausted) as e:
        # No model could make a valid tool call (quota, or every fallback emitted a malformed one). Retrieval does not
        # need the model, so run it ourselves and let the answer round decide whether the clauses are enough.
        logs += [f"tool round failed: {a.model} {a.outcome} {a.detail[:120]}" for a in e.attempts] or [f"tool round failed: {e}"]
        args = {}
    if args.get("query"):
        logs.append(f"model called search_policy_clauses({args})")
        query, k = args["query"], clamp_k(args.get("k"))
    else:
        logs.append("model did not call the tool; server ran the search with the question text")
        query, k = question, 5
    clauses = ctx.catalog.search_clauses(query, product, k)        # product is enforced by us, not the model
    logs.append(f"retrieved {[c['clause_no'] for c in clauses]}")

    if not clauses:
        cov = CoverageAnswer(answer="No relevant policy clause was found.", covered="unclear", citations=[], confidence=0.2)
        state.coverage = cov
        return NodeResult(output=cov.model_dump(), prompt_version=prompt.version, router=routers, logs=logs,
                          input={"slice": {"question": question, "query": query}},
                          summary="no clauses retrieved · unclear")
    allowed = {c["clause_no"] for c in clauses}
    followup = ("Result of search_policy_clauses(query=%r):\n%s\nNow answer in the required JSON, citing only these clause numbers."
                % (query, json.dumps([{k_: c[k_] for k_ in ("clause_no", "title", "body")} for c in clauses])))
    res, msgs = ask(ctx, agent="policy_rag", model=GPT_OSS_20B, prompt=prompt, user=user,
                    schema=coverage_schema(allowed), extra=[{"role": "user", "content": followup}])
    routers.append(res)
    cov = CoverageAnswer(**res.parsed.model_dump())
    state.coverage = cov
    return NodeResult(output=cov.model_dump(), prompt_version=prompt.version, router=routers, logs=logs,
                      input={"slice": {"question": question, "product": product, "retrieved": sorted(allowed)},
                             "messages": messages_for_display(msgs)},
                      summary=f"{cov.covered} · cites {', '.join(cov.citations) or 'none'} · conf {cov.confidence:.2f}")
