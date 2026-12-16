"""ModelRouter: the single gate for every Groq call (engineering rule 3).

Why: free-tier limits are per model (RPM, TPM, RPD, TPD) and tight (8K TPM,
100 RPD here). Pinning each agent to a model spreads load across quota pools;
this class then (1) waits or falls back before a call would break a limit,
(2) corrects its counters from Groq's rate-limit headers, (3) retries a 429
once, then falls back along FALLBACK, and (4) reports tokens, latency, cost and
every attempt so the executor can persist them to run_steps and the UI can show
the real story, including raw errors and headers.

State: per-minute buckets live in memory (they reset on a serverless cold start,
and headers re-teach them on the first call); daily counters live in Neon
(`model_usage`) so they survive cold starts.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Callable, Protocol, TypeVar

import groq
from pydantic import BaseModel, ValidationError

from api.llm.models import (IMAGE_TOKENS, fallback_chain, MAX_IMAGES_PER_CALL, MAX_WAIT_LAST_RESORT_S, MAX_WAIT_S,
                            MODELS, ModelSpec)

T = TypeVar("T", bound=BaseModel)
INF = float("inf")


# ───────────────────────── errors ─────────────────────────
class RouterError(Exception):
    """Base class. Always carries the raw attempts so nothing is swallowed."""
    def __init__(self, message: str, attempts: list["Attempt"] | None = None):
        super().__init__(message)
        self.attempts = attempts or []


class QuotaExhausted(RouterError):
    """No model in the chain could take the call. Executor -> needs_human / Replay mode."""


class CallFailed(RouterError):
    """A non-retryable provider error (e.g. HTTP 400). Message holds the raw body."""


class ValidationFailed(RouterError):
    """Output failed the Pydantic schema twice. Executor marks the node needs_human."""


# ───────────────────────── value objects ─────────────────────────
@dataclass
class Attempt:
    """One HTTP attempt, kept verbatim for the inspector's Logs tab."""
    model: str
    outcome: str                  # ok | rate_limited | skipped_quota | skipped_wait | blocked | server_error | error
    detail: str = ""
    status_code: int | None = None
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class Headroom:
    """Rate-limit headroom reported by Groq after a call (shown on the Model tab)."""
    remaining_requests: int | None = None   # per day
    remaining_tokens: int | None = None     # per minute
    reset_requests_s: float | None = None
    reset_tokens_s: float | None = None


@dataclass
class RouterResult:
    text: str
    model_used: str
    requested_model: str
    fallback_used: bool
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    cost_usd: float
    attempts: list[Attempt]
    headroom: Headroom
    parsed: BaseModel | None = None
    tool_calls: list[Any] | None = None
    llm_calls: int = 1                      # >1 when a repair turn was needed


class UsageStore(Protocol):
    def get(self, model: str, day: date) -> tuple[int, int]: ...
    def add(self, model: str, day: date, requests: int, tokens: int, floor_requests: int | None = None) -> None:
        """Add usage; `floor_requests` (from Groq's remaining-requests header) can only raise the count."""


class MemoryUsageStore:
    """Used in tests and when no database is configured."""
    def __init__(self) -> None:
        self.rows: dict[tuple[str, date], list[int]] = {}

    def get(self, model: str, day: date) -> tuple[int, int]:
        r = self.rows.get((model, day), [0, 0])
        return r[0], r[1]

    def add(self, model: str, day: date, requests: int, tokens: int, floor_requests: int | None = None) -> None:
        r = self.rows.setdefault((model, day), [0, 0])
        r[0] = max(r[0] + requests, floor_requests or 0)
        r[1] += tokens


class DbUsageStore:
    """Daily counters in Neon (`model_usage`). Cold-start safe.

    Why a cache and one upsert: every DB call is a network round trip (~0.5 s from far away), and
    the router runs before every LLM call. Reads are cached for 60 s (response headers correct
    drift anyway) and each call's usage is written with ONE upsert."""
    TTL = 60.0

    def __init__(self) -> None:
        self._cache: dict[tuple[str, date], tuple[int, int, float]] = {}

    def get(self, model: str, day: date) -> tuple[int, int]:
        hit = self._cache.get((model, day))
        if hit and time.monotonic() - hit[2] < self.TTL:
            return hit[0], hit[1]
        from api.db import get_conn
        with get_conn() as c:
            row = c.execute("SELECT requests, tokens FROM model_usage WHERE model=%s AND day=%s", (model, day)).fetchone()
        req, tok = (row[0], row[1]) if row else (0, 0)
        self._cache[(model, day)] = (req, tok, time.monotonic())
        return req, tok

    def add(self, model: str, day: date, requests: int, tokens: int, floor_requests: int | None = None) -> None:
        from api.db import get_conn
        floor = floor_requests or 0
        with get_conn() as c:
            row = c.execute(
                "INSERT INTO model_usage (model, day, requests, tokens) VALUES (%s,%s,GREATEST(%s,%s),%s) "
                "ON CONFLICT (model, day) DO UPDATE SET requests = GREATEST(model_usage.requests + %s, %s), "
                "tokens = model_usage.tokens + %s RETURNING requests, tokens",
                (model, day, requests, floor, tokens, requests, floor, tokens)).fetchone()
        self._cache[(model, day)] = (row[0], row[1], time.monotonic())


# ───────────────────────── helpers ─────────────────────────
_DUR = re.compile(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?$")


def parse_duration(s: str | None) -> float | None:
    """Groq reset headers look like '7.66s', '2m59.56s' or '250ms'. Returns seconds."""
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        pass
    m = _DUR.match(s.strip())
    if not m or not any(m.groups()):
        return None
    h, mi, sec, ms = (float(g) if g else 0.0 for g in m.groups())
    return h * 3600 + mi * 60 + sec + ms / 1000


def estimate_tokens(messages: list[dict], images: int = 0) -> int:
    """len(text)/4 + 2,048 per image (ARCHITECTURE §4). Deliberately rough; headers correct it."""
    chars = 0
    for m in messages:
        c = m.get("content")
        if isinstance(c, str):
            chars += len(c)
        elif isinstance(c, list):
            chars += sum(len(p.get("text", "")) for p in c if isinstance(p, dict))
    return chars // 4 + images * IMAGE_TOKENS


def parse_model_json(text: str) -> Any:
    """Models sometimes wrap JSON in ``` fences or add a sentence. Pull out the object."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start != -1 and end > start:
            return json.loads(t[start:end + 1])
        raise


def validate_or_retry(schema: type[T], raw_text: str, repair: Callable[[str], str]) -> tuple[T, int]:
    """Rule 4: parse -> validate; on failure ask ONCE for a repair with the error appended.

    `repair(error_message)` performs the second model call and returns its text.
    Returns (model, number_of_repair_calls). Raises ValidationFailed after the retry."""
    try:
        return schema.model_validate(parse_model_json(raw_text)), 0
    except (ValueError, ValidationError) as first:
        err = str(first)[:1500]
    second_text = repair(err)
    try:
        return schema.model_validate(parse_model_json(second_text)), 1
    except (ValueError, ValidationError) as second:
        raise ValidationFailed(f"Output invalid after one repair: {str(second)[:500]}") from second


class _Bucket:
    """Sliding 60 s window of (timestamp, tokens): enforces RPM and TPM for one model."""

    def __init__(self, spec: ModelSpec, clock: Callable[[], float]):
        self.spec, self.clock = spec, clock
        self.events: list[list[float]] = []   # [ts, tokens]
        self.hint: tuple[int, float] | None = None   # (remaining tokens, reset_at) from headers
        self.blocked_until = 0.0

    def _prune(self, now: float) -> None:
        self.events = [e for e in self.events if now - e[0] < 60]

    def wait_needed(self, est: int) -> float:
        now = self.clock()
        if now < self.blocked_until:
            return self.blocked_until - now
        if est > self.spec.tpm:
            return INF                      # can never fit in one minute
        self._prune(now)
        events = list(self.events)
        wait = 0.0
        while events and (len(events) + 1 > self.spec.rpm or sum(e[1] for e in events) + est > self.spec.tpm):
            oldest = events.pop(0)
            wait = max(wait, oldest[0] + 60 - now)
        if self.hint and now < self.hint[1] and self.hint[0] < est:
            wait = max(wait, self.hint[1] - now)   # Groq told us the window is fuller than we think
        return max(wait, 0.0)

    def record(self, tokens: int) -> list[float]:
        ev = [self.clock(), float(tokens)]
        self.events.append(ev)
        return ev


def _headers_dict(h: Any) -> dict[str, str]:
    try:
        return {k.lower(): v for k, v in dict(h).items() if k.lower().startswith(("x-ratelimit", "retry-after"))}
    except Exception:  # noqa: BLE001 - headers are best effort
        return {}


# ───────────────────────── the router ─────────────────────────
class ModelRouter:
    def __init__(self, client: Any = None, usage: UsageStore | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep,
                 today: Callable[[], date] = lambda: datetime.now(timezone.utc).date()):
        self._client = client
        self.usage = usage or MemoryUsageStore()
        self.clock, self.sleep, self.today = clock, sleep, today
        self.buckets = {m: _Bucket(s, clock) for m, s in MODELS.items()}

    @property
    def client(self) -> Any:
        if self._client is None:
            from api.llm.groq_client import get_client
            self._client = get_client()
        return self._client

    # -- quota checks -----------------------------------------------------
    def daily_exhausted(self, model: str, est: int) -> bool:
        spec = MODELS[model]
        req, tok = self.usage.get(model, self.today())
        return req + 1 > spec.rpd or tok + est > spec.tpd

    def sync_from_headers(self, model: str, headers: Any, bucket_event: list[float] | None = None) -> Headroom:
        """Correct our counters from Groq's x-ratelimit-* headers (the source of truth)."""
        h = _headers_dict(headers)
        spec, bucket = MODELS[model], self.buckets[model]
        hr = Headroom(
            remaining_requests=int(h["x-ratelimit-remaining-requests"]) if "x-ratelimit-remaining-requests" in h else None,
            remaining_tokens=int(h["x-ratelimit-remaining-tokens"]) if "x-ratelimit-remaining-tokens" in h else None,
            reset_requests_s=parse_duration(h.get("x-ratelimit-reset-requests")),
            reset_tokens_s=parse_duration(h.get("x-ratelimit-reset-tokens")),
        )
        if hr.remaining_tokens is not None and hr.reset_tokens_s is not None:
            bucket.hint = (hr.remaining_tokens, self.clock() + hr.reset_tokens_s)
        return hr

    # -- main entry -------------------------------------------------------
    def call(self, *, agent: str, model: str, messages: list[dict], max_tokens: int,
             schema: type[T] | None = None, tools: list | None = None, images: int = 0,
             run_id: str | None = None, node_id: str | None = None,
             reasoning_effort: str | None = None) -> RouterResult:
        """Run one logical LLM call. `agent`, `run_id`, `node_id` identify the caller in logs."""
        if model not in MODELS:
            raise ValueError(f"Unknown model {model!r}; add it to api/llm/models.py")
        if images > MAX_IMAGES_PER_CALL:
            raise ValueError(f"At most {MAX_IMAGES_PER_CALL} images per vision call (rule 8)")
        res = self._call_once(agent, model, messages, max_tokens, schema, tools, images, reasoning_effort)
        if schema is None:
            return res

        extra: list[RouterResult] = []

        def repair(err: str) -> str:
            fix = messages + [
                {"role": "assistant", "content": res.text},
                {"role": "user", "content": "Your JSON failed validation:\n" + err +
                 "\nReturn only corrected JSON matching the schema."}]
            r2 = self._call_once(agent, res.model_used, fix, max_tokens, schema, tools, images, reasoning_effort)
            extra.append(r2)
            return r2.text

        parsed, _ = validate_or_retry(schema, res.text, repair)
        res.parsed = parsed
        for r2 in extra:   # fold the repair turn into the totals so cost and tokens stay honest
            res.prompt_tokens += r2.prompt_tokens
            res.completion_tokens += r2.completion_tokens
            res.latency_ms += r2.latency_ms
            res.cost_usd += r2.cost_usd
            res.attempts += r2.attempts
            res.llm_calls += 1
            res.headroom = r2.headroom
        return res

    # -- one logical call: walk the fallback chain ------------------------
    def _call_once(self, agent: str, model: str, messages: list[dict], max_tokens: int,
                   schema: type[BaseModel] | None, tools: list | None, images: int,
                   reasoning_effort: str | None) -> RouterResult:
        est = estimate_tokens(messages, images) + max_tokens
        attempts: list[Attempt] = []
        waits: dict[str, float] = {}
        chain = [model, *fallback_chain(model, images)]
        for m in chain:
            if self.daily_exhausted(m, est):
                attempts.append(Attempt(m, "skipped_quota", "daily RPD/TPD would be exceeded"))
                continue
            wait = self.buckets[m].wait_needed(est)
            if wait > MAX_WAIT_S:
                waits[m] = wait
                attempts.append(Attempt(m, "skipped_wait", f"would wait {wait:.1f}s (> {MAX_WAIT_S:.0f}s)"))
                continue
            res = self._attempt(m, model, wait, messages, max_tokens, schema, tools, reasoning_effort, est, attempts)
            if res is not None:
                return res
        # Last resort: nothing was usable now, but some model only needs a short wait (typical for
        # vision, which has no fallback). Sleeping beats failing the node; still bounded for serverless.
        best = min(waits, key=waits.get, default=None)
        if best is not None and waits[best] <= MAX_WAIT_LAST_RESORT_S:
            attempts.append(Attempt(best, "waiting", f"last resort: sleeping {waits[best]:.1f}s for quota"))
            res = self._attempt(best, model, waits[best], messages, max_tokens, schema, tools, reasoning_effort, est, attempts)
            if res is not None:
                return res
        raise QuotaExhausted(f"No model could serve {agent!r} (requested {model}); see attempts.", attempts)

    def _attempt(self, m: str, requested: str, wait: float, messages: list[dict], max_tokens: int,
                 schema: type[BaseModel] | None, tools: list | None, reasoning_effort: str | None,
                 est: int, attempts: list[Attempt]) -> RouterResult | None:
        """Sleep if needed, then call model `m`; one retry on a short 429. None = move on."""
        if wait > 0:
            self.sleep(wait)
        for try_no in (1, 2):
            outcome = self._try_model(m, requested, messages, max_tokens, schema, tools, reasoning_effort, est, attempts)
            if isinstance(outcome, RouterResult):
                return outcome
            if outcome is None or try_no == 2:
                return None
            self.sleep(outcome)                      # outcome = seconds to honour from retry-after
        return None

    def _try_model(self, m: str, requested: str, messages: list[dict], max_tokens: int,
                   schema: type[BaseModel] | None, tools: list | None, reasoning_effort: str | None,
                   est: int, attempts: list[Attempt]) -> RouterResult | float | None:
        """Returns RouterResult on success, seconds-to-wait to retry a short 429, or None to move on."""
        spec, bucket = MODELS[m], self.buckets[m]
        kwargs: dict[str, Any] = dict(model=m, messages=messages, max_tokens=max_tokens, temperature=0.1)
        if schema is not None:
            kwargs["response_format"] = {"type": "json_object"}
        if tools:
            kwargs["tools"] = tools
        effort = reasoning_effort or spec.reasoning_effort
        if effort:
            kwargs["reasoning_effort"] = effort
        event = bucket.record(est)                       # reserve our estimate before the call
        t0 = self.clock()
        try:
            raw = self.client.chat.completions.with_raw_response.create(**kwargs)
            resp = raw.parse()
        except groq.RateLimitError as e:
            hdrs = _headers_dict(e.response.headers)
            retry_after = parse_duration(hdrs.get("retry-after")) or 2.0
            attempts.append(Attempt(m, "rate_limited", f"429: {e.message}", 429, hdrs))
            if retry_after > MAX_WAIT_S:                 # e.g. daily limit: don't sleep, block the model
                bucket.blocked_until = self.clock() + retry_after
                attempts[-1].outcome = "blocked"
                return None
            return retry_after
        except groq.APIStatusError as e:
            body = getattr(e, "body", None) or e.message
            hdrs = _headers_dict(e.response.headers)
            if e.status_code >= 500:
                attempts.append(Attempt(m, "server_error", f"{e.status_code}: {body}", e.status_code, hdrs))
                return None
            if e.status_code == 400 and "tool_use_failed" in str(body):
                # The model produced a malformed tool call (e.g. a misspelt tool name). That is this model's
                # failure, not ours: try the next model in the chain instead of failing the whole node.
                attempts.append(Attempt(m, "error", f"{e.status_code} tool_use_failed: {str(body)[:300]}", e.status_code, hdrs))
                return None
            attempts.append(Attempt(m, "error", f"{e.status_code}: {body}", e.status_code, hdrs))
            raise CallFailed(f"Groq rejected the call to {m}: HTTP {e.status_code} {body}", attempts) from e
        except groq.APIConnectionError as e:
            attempts.append(Attempt(m, "server_error", f"connection error: {e}"))
            return None

        latency = int((self.clock() - t0) * 1000)
        usage = resp.usage
        p_tok, c_tok = usage.prompt_tokens, usage.completion_tokens
        event[1] = float(p_tok + c_tok)                  # replace the estimate with the truth
        headroom = self.sync_from_headers(m, raw.headers, event)
        floor = (spec.rpd - headroom.remaining_requests) if headroom.remaining_requests is not None else None
        self.usage.add(m, self.today(), 1, p_tok + c_tok, floor)   # Groq's request limit is per day
        hdrs = _headers_dict(raw.headers)
        attempts.append(Attempt(m, "ok", "", 200, hdrs))
        msg = resp.choices[0].message
        cost = ((spec.in_price or 0) * p_tok + (spec.out_price or 0) * c_tok) / 1_000_000
        return RouterResult(text=msg.content or "", model_used=m, requested_model=requested,
                            fallback_used=(m != requested), prompt_tokens=p_tok, completion_tokens=c_tok,
                            latency_ms=latency, cost_usd=cost, attempts=attempts, headroom=headroom,
                            tool_calls=getattr(msg, "tool_calls", None))


_router: ModelRouter | None = None


def get_router() -> ModelRouter:
    """Process-wide router with Neon-backed daily counters."""
    global _router
    if _router is None:
        _router = ModelRouter(usage=DbUsageStore())
    return _router
