import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Evals, Fallbacks, Meters, Overrides } from "@/components/observability/Panels";
import { evalSummary, headline, meterLevel, overrideRate, pct, type Observability } from "@/lib/observability";

vi.mock("recharts", async () => ({}));   // charts are exercised in Playwright; unit tests cover the logic and text panels
afterEach(cleanup);

const base: Observability = {
  as_of: "2026-12-16T10:00:00Z", day: "2026-12-16",
  meters: [{ model: "openai/gpt-oss-20b", requests: 63, tokens: 30000, rpd: 100, tpd: 200000 }, { model: "openai/gpt-oss-120b", requests: 5, tokens: 100, rpd: 100, tpd: 200000 }],
  latency: [], per_run: [], daily: [], avg_llm_calls_per_run: 5.8, avg_tokens_per_run: 4388,
  overrides: { decisions: 8, overridden: 2, reasons: [{ note: "Hospital not on network list", count: 2 }] },
  fallbacks: { events: [{ requested: "qwen/qwen3.8-27b", used: "openai/gpt-oss-120b", count: 1 }], total: 1, llm_steps: 122 },
  evals: { history: [{ eval_run_id: "e1", at: "2026-12-16T09:00:00Z", passed: 1, total: 2 }],
    cases: [{ id: 1, name: "approve-1", type: "approve", passed: true, tokens: 9000, latency_ms: 20000, run_id: "r1", failed: [] },
            { id: 2, name: "reject-1", type: "reject", passed: false, tokens: 8000, latency_ms: 18000, run_id: null, failed: ["decision_agreement"] }],
    by_type: { approve: { passed: 1, total: 1 }, reject: { passed: 0, total: 1 } } },
};

describe("derivations", () => {
  it("pct clamps and guards zero caps", () => { expect(pct(63, 100)).toBe(63); expect(pct(500, 100)).toBe(100); expect(pct(1, 0)).toBe(0); });
  it("meter levels carry thresholds", () => { expect([10, 70, 90].map(meterLevel)).toEqual(["ok", "warn", "high"]); });
  it("headline states the finding with the busiest model", () => {
    expect(headline(base)).toBe("5.8 LLM calls per run; busiest model today (gpt-oss-20b) is at 63% of its daily cap");
    expect(headline({ ...base, avg_llm_calls_per_run: null })).toMatch(/No runs yet/);
    expect(headline({ ...base, meters: [] })).toMatch(/no model used today/);
  });
  it("override rate and eval summary", () => {
    expect(overrideRate(base.overrides)).toBe(25);
    expect(overrideRate({ decisions: 0, overridden: 0, reasons: [] })).toBeNull();
    expect(evalSummary(base.evals)).toEqual({ passed: 1, total: 2, at: "2026-12-16T09:00:00Z" });
  });
});

describe("panels", () => {
  it("meters show percentages as text, not colour alone", () => {
    render(<Meters o={base} />);
    expect(screen.getAllByTestId("meter-row")).toHaveLength(4);
    expect(screen.getByText(/63 \/ 100 req · 63%/)).toBeInTheDocument();
  });
  it("override and fallback panels", () => {
    render(<><Overrides o={base} /><Fallbacks o={base} /></>);
    expect(screen.getByTestId("override-rate")).toHaveTextContent("25%");
    expect(screen.getByText("Hospital not on network list")).toBeInTheDocument();
    expect(screen.getByTestId("fallback-count")).toHaveTextContent("1");
  });
  it("eval panel tags re-runs with the first attempt's failures", () => {
    const o = { ...base, evals: { ...base.evals, cases: [{ ...base.evals.cases[0], rerun_of: { passed: false, failed_checks: ["comms_kind"] } }] } };
    render(<Evals o={o} />);
    expect(screen.getByTestId("rerun-tag")).toHaveTextContent("first attempt failed: comms_kind");
  });
  it("eval panel lists failures with the failed check and links passing runs", () => {
    render(<Evals o={base} />);
    expect(screen.getByTestId("eval-rate")).toHaveTextContent("1/2");
    expect(screen.getByText("✕ FAIL")).toBeInTheDocument();
    expect(screen.getByText(/failed: decision_agreement/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "approve-1" })).toHaveAttribute("href", "/run/r1");
  });
});
