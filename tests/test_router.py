"""ModelRouter behaviour with a fake Groq client and a fake clock (no network, no real sleeping)."""
from datetime import date
from types import SimpleNamespace

import groq
import httpx
import pytest
from pydantic import BaseModel

from api.llm.models import GPT_OSS_120B, GPT_OSS_20B, MODELS, PROMPT_GUARD, QWEN_VISION
from api.llm.router import (CallFailed, MemoryUsageStore, ModelRouter, QuotaExhausted,
                            ValidationFailed, estimate_tokens, parse_duration, parse_model_json,
                            validate_or_retry)

MSG = [{"role": "user", "content": "hi"}]


def rate_limit(retry_after: str) -> groq.RateLimitError:
    req = httpx.Request("POST", "https://api.groq.com/x")
    resp = httpx.Response(429, headers={"retry-after": retry_after}, request=req)
    return groq.RateLimitError("rate limited", response=resp, body=None)


def status_error(code: int) -> groq.APIStatusError:
    req = httpx.Request("POST", "https://api.groq.com/x")
    return groq.APIStatusError("bad", response=httpx.Response(code, request=req), body={"error": "raw body"})


def ok(text="pong", p=10, c=5, headers=None):
    resp = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text, tool_calls=None))],
                           usage=SimpleNamespace(prompt_tokens=p, completion_tokens=c))
    return SimpleNamespace(headers=headers or {}, parse=lambda: resp)


class FakeClient:
    """Scripted per model: a list of items, each a response or an exception to raise."""
    def __init__(self, script: dict[str, list]):
        self.script, self.calls = script, []
        self.chat = SimpleNamespace(completions=SimpleNamespace(
            with_raw_response=SimpleNamespace(create=self._create)))

    def _create(self, **kw):
        self.calls.append(kw)
        item = self.script[kw["model"]].pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class Clock:
    def __init__(self):
        self.t, self.slept = 1000.0, []
    def now(self):
        return self.t
    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def make(script, usage=None):
    clk = Clock()
    r = ModelRouter(client=FakeClient(script), usage=usage or MemoryUsageStore(),
                    clock=clk.now, sleep=clk.sleep, today=lambda: date(2026, 12, 16))
    return r, clk


def call(r, model=GPT_OSS_120B, **kw):
    return r.call(agent="t", model=model, messages=MSG, max_tokens=100, **kw)


def test_success_records_tokens_cost_and_daily_usage():
    r, _ = make({GPT_OSS_120B: [ok(p=1000, c=500)]})
    res = call(r)
    assert (res.model_used, res.fallback_used, res.prompt_tokens, res.completion_tokens) == (GPT_OSS_120B, False, 1000, 500)
    assert res.cost_usd == pytest.approx((0.15 * 1000 + 0.60 * 500) / 1e6)
    assert r.usage.get(GPT_OSS_120B, date(2026, 12, 16)) == (1, 1500)


def test_429_with_retry_after_1_falls_back_and_logs_it():
    """M2 acceptance: 429 retry-after:1 -> fallback model used and logged."""
    r, clk = make({GPT_OSS_120B: [rate_limit("1"), rate_limit("1")], QWEN_VISION: [ok("from qwen")]})
    res = call(r)
    assert res.model_used == QWEN_VISION and res.fallback_used and res.requested_model == GPT_OSS_120B
    assert clk.slept == [1.0]                      # retried once after retry-after, then fell back
    assert [a.outcome for a in res.attempts] == ["rate_limited", "rate_limited", "ok"]
    assert res.attempts[0].status_code == 429 and res.attempts[0].headers["retry-after"] == "1"


def test_single_429_is_retried_on_same_model_without_fallback():
    r, clk = make({GPT_OSS_120B: [rate_limit("2"), ok()]})
    res = call(r)
    assert res.model_used == GPT_OSS_120B and not res.fallback_used and clk.slept == [2.0]


def test_long_retry_after_blocks_model_without_sleeping():
    r, clk = make({GPT_OSS_120B: [rate_limit("3600")], QWEN_VISION: [ok()]})
    res = call(r)
    assert res.model_used == QWEN_VISION and clk.slept == []
    assert res.attempts[0].outcome == "blocked"
    assert r.buckets[GPT_OSS_120B].wait_needed(10) > 3000     # later calls skip it too


def test_rpm_bucket_waits_when_short_then_proceeds():
    spec = MODELS[GPT_OSS_120B]
    r, clk = make({GPT_OSS_120B: [ok() for _ in range(spec.rpm + 1)]})
    for _ in range(spec.rpm):
        call(r)
    assert clk.slept == []
    clk.t += 55                                    # 5 s until the oldest request leaves the window
    res = call(r)
    assert res.model_used == GPT_OSS_120B and clk.slept and 0 < clk.slept[0] <= 5.01


def test_wait_longer_than_8s_falls_back_instead_of_sleeping():
    spec = MODELS[GPT_OSS_120B]
    r, clk = make({GPT_OSS_120B: [ok() for _ in range(spec.rpm)], QWEN_VISION: [ok("q")]})
    for _ in range(spec.rpm):
        call(r)
    res = call(r)                                  # window is full for ~60 s
    assert res.model_used == QWEN_VISION and clk.slept == []
    assert res.attempts[0].outcome == "skipped_wait"


def test_tpm_estimate_over_cap_is_skipped():
    r, _ = make({GPT_OSS_120B: [], GPT_OSS_20B: [], QWEN_VISION: []})
    with pytest.raises(QuotaExhausted):
        r.call(agent="t", model=GPT_OSS_120B, messages=MSG, max_tokens=9000)   # > 8K TPM everywhere


def test_daily_request_cap_skips_to_fallback():
    usage = MemoryUsageStore()
    usage.add(GPT_OSS_120B, date(2026, 12, 16), MODELS[GPT_OSS_120B].rpd, 0)
    r, _ = make({QWEN_VISION: [ok()]}, usage)
    res = call(r)
    assert res.model_used == QWEN_VISION and res.attempts[0].outcome == "skipped_quota"


def test_everything_exhausted_raises_with_attempts():
    usage = MemoryUsageStore()
    for m in (GPT_OSS_120B, QWEN_VISION, GPT_OSS_20B):
        usage.add(m, date(2026, 12, 16), 100, 0)
    r, _ = make({}, usage)
    with pytest.raises(QuotaExhausted) as ei:
        call(r)
    assert len(ei.value.attempts) == 3


def test_headers_correct_counters_and_drive_next_wait():
    hdr = {"x-ratelimit-remaining-requests": "40", "x-ratelimit-remaining-tokens": "50",
           "x-ratelimit-reset-tokens": "6s"}
    r, clk = make({GPT_OSS_120B: [ok(headers=hdr), ok()]})
    res = call(r)
    assert res.headroom.remaining_requests == 40 and res.headroom.reset_tokens_s == 6
    assert r.usage.get(GPT_OSS_120B, date(2026, 12, 16))[0] == 60        # 100 - 40 used today
    call(r)                                                               # needs > 50 tokens: waits for reset
    assert clk.slept and clk.slept[0] == pytest.approx(6.0, abs=0.1)


def test_vision_never_falls_back_to_text_models():
    usage = MemoryUsageStore()
    usage.add(QWEN_VISION, date(2026, 12, 16), 100, 0)
    r, _ = make({GPT_OSS_120B: [ok()]}, usage)
    with pytest.raises(QuotaExhausted):
        call(r, model=QWEN_VISION, images=1)
    assert r.client.calls == []


def test_more_than_two_images_rejected():
    r, _ = make({})
    with pytest.raises(ValueError):
        call(r, model=QWEN_VISION, images=3)


def test_400_raises_immediately_with_raw_body():
    r, _ = make({GPT_OSS_120B: [status_error(400)]})
    with pytest.raises(CallFailed) as ei:
        call(r)
    assert "raw body" in str(ei.value) and ei.value.attempts[0].status_code == 400


def test_5xx_falls_back():
    r, _ = make({GPT_OSS_120B: [status_error(503)], QWEN_VISION: [ok()]})
    assert call(r).model_used == QWEN_VISION


class Out(BaseModel):
    answer: int


def test_schema_ok_first_time_sets_json_mode():
    r, _ = make({GPT_OSS_120B: [ok('{"answer": 4}')]})
    res = call(r, schema=Out)
    assert res.parsed == Out(answer=4) and res.llm_calls == 1
    assert r.client.calls[0]["response_format"] == {"type": "json_object"}


def test_schema_repair_turn_includes_error_and_sums_tokens():
    r, _ = make({GPT_OSS_120B: [ok('{"answer": "x"}', p=10, c=5), ok('{"answer": 7}', p=20, c=6)]})
    res = call(r, schema=Out)
    assert res.parsed == Out(answer=7) and res.llm_calls == 2
    assert (res.prompt_tokens, res.completion_tokens) == (30, 11)
    assert "failed validation" in r.client.calls[1]["messages"][-1]["content"]


def test_schema_fails_twice_raises_validation_failed():
    r, _ = make({GPT_OSS_120B: [ok("nope"), ok("still nope")]})
    with pytest.raises(ValidationFailed):
        call(r, schema=Out)


def test_validate_or_retry_calls_repair_once():
    seen = []
    parsed, n = validate_or_retry(Out, "bad", lambda err: (seen.append(err), '{"answer": 1}')[1])
    assert parsed.answer == 1 and n == 1 and len(seen) == 1


def test_helpers():
    assert parse_duration("7.66s") == pytest.approx(7.66)
    assert parse_duration("2m59.56s") == pytest.approx(179.56)
    assert parse_duration("250ms") == pytest.approx(0.25)
    assert parse_duration(None) is None
    assert parse_model_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_model_json('Sure! {"a": 1} done') == {"a": 1}
    assert estimate_tokens([{"role": "user", "content": "x" * 400}], images=1) == 100 + 2048


def test_guard_model_has_no_fallback_and_own_quota_pool():
    r, _ = make({PROMPT_GUARD: [ok("0.0001")]})
    assert call(r, model=PROMPT_GUARD).model_used == PROMPT_GUARD


def test_vision_waits_up_to_30s_instead_of_failing_when_quota_is_temporarily_full():
    spec = MODELS[QWEN_VISION]
    r, clk = make({QWEN_VISION: [ok() for _ in range(spec.rpm)] + [ok("late")]})
    for _ in range(spec.rpm):
        r.call(agent="t", model=QWEN_VISION, messages=MSG, max_tokens=50, images=1)
        clk.slept.clear()
    clk.t += 40                                    # oldest request leaves the window in ~20 s
    res = r.call(agent="t", model=QWEN_VISION, messages=MSG, max_tokens=50, images=1)
    assert res.text == "late" and 0 < clk.slept[0] <= 30
    assert [a.outcome for a in res.attempts][:2] == ["skipped_wait", "waiting"]


def test_wait_beyond_30s_still_fails_over_to_needs_human():
    spec = MODELS[QWEN_VISION]
    r, clk = make({QWEN_VISION: [ok() for _ in range(spec.rpm)]})
    for _ in range(spec.rpm):
        r.call(agent="t", model=QWEN_VISION, messages=MSG, max_tokens=50, images=1)
    with pytest.raises(QuotaExhausted):            # window full for ~60 s > 30 s cap
        r.call(agent="t", model=QWEN_VISION, messages=MSG, max_tokens=50, images=1)


def test_text_call_on_qwen_falls_back_to_gpt_oss_when_rate_limited():
    """Found live: Claim Checker (text on qwen) hit two 429s and went needs_human; it must fall back."""
    r, _ = make({QWEN_VISION: [rate_limit("1"), rate_limit("1")], GPT_OSS_120B: [ok("from 120b")]})
    res = call(r, model=QWEN_VISION)
    assert res.model_used == GPT_OSS_120B and res.fallback_used


def test_vision_call_still_never_falls_back_to_text_models():
    r, _ = make({QWEN_VISION: [rate_limit("1"), rate_limit("1")], GPT_OSS_120B: [ok()]})
    with pytest.raises(QuotaExhausted):
        call(r, model=QWEN_VISION, images=1)


def test_malformed_tool_call_moves_to_the_next_model_instead_of_failing():
    req = httpx.Request("POST", "https://api.groq.com/x")
    bad = groq.APIStatusError("bad", response=httpx.Response(400, request=req),
                              body={"error": {"code": "tool_use_failed", "message": "attempted to call tool 'searchPolicy_clauses'"}})
    r, _ = make({GPT_OSS_20B: [bad], QWEN_VISION: [ok("fine")]})
    res = call(r, model=GPT_OSS_20B, tools=[{"type": "function", "function": {"name": "t"}}])
    assert res.model_used == QWEN_VISION and res.fallback_used
    assert [(a.model, a.outcome) for a in res.attempts][:1] == [(GPT_OSS_20B, "error")] and "tool_use_failed" in res.attempts[0].detail
