import { describe, expect, test } from "vitest";
import { deriveEdgeStates, deriveNodeViews, modelMeters, statusLabel } from "@/lib/runView";
import { CLAIM_PLAN, run, step, SUPPORT_PLAN } from "./fixtures";

const statuses = (r: ReturnType<typeof run>, running: string | null = null) =>
  Object.fromEntries(Object.entries(deriveNodeViews(r, running)).map(([k, v]) => [k, v.status]));

describe("deriveNodeViews", () => {
  test("fresh run: trigger done, first three queued, the rest idle (not yet planned)", () => {
    const s = statuses(run());
    expect(s.trigger).toBe("done");
    expect([s.guard, s.triage, s.boss_plan]).toEqual(["queued", "queued", "queued"]);
    expect([s.doc_reader, s.human_review, s.audit]).toEqual(["idle", "idle", "idle"]);
  });

  test("the node whose request is in flight is running", () => {
    expect(statuses(run(), "guard").guard).toBe("running");
  });

  test("after the plan is installed, nodes outside it are skipped and the rest queued", () => {
    const steps = [step("guard"), step("triage"), step("boss_plan")];
    const s = statuses(run({ plan: SUPPORT_PLAN, cursor: 3, steps, status: "running" }));
    expect(s.doc_reader).toBe("skipped");
    expect(s.human_review).toBe("skipped");
    expect(s.policy_rag).toBe("queued");
    expect(s.guard).toBe("done");
  });

  test("a step that used a fallback model shows fallback, not plain done", () => {
    expect(statuses(run({ steps: [step("guard", { fallback_used: true })], cursor: 1 })).guard).toBe("fallback");
  });

  test("blocked human step while awaiting_human is 'blocked' with the waiting chip", () => {
    const steps = ["guard", "triage", "boss_plan", "doc_reader", "policy_rag", "claim_checker", "boss_synth"].map((n) => step(n))
      .concat(step("human_review", { status: "blocked", model: null, summary: "Waiting for claims officer" }));
    const v = deriveNodeViews(run({ plan: CLAIM_PLAN, cursor: 7, steps, status: "awaiting_human" }), null);
    expect(v.human_review.status).toBe("blocked");
    expect(v.human_review.chip).toBe("waiting");
    expect(v.comms.status).toBe("queued");
  });

  test("quarantine: guard quarantined, everything not run is skipped", () => {
    const s = statuses(run({ status: "quarantined", cursor: 1, steps: [step("guard", { status: "quarantined" })] }));
    expect(s.guard).toBe("quarantined");
    expect([s.triage, s.boss_plan, s.audit]).toEqual(["skipped", "skipped", "skipped"]);
  });

  test("needs_human step is amber state; summary and meta come from the step", () => {
    const v = deriveNodeViews(run({ cursor: 4, plan: ["doc_reader", "human_review"], steps: [step("doc_reader", { status: "needs_human", summary: "Document needs manual reading" })] }), null);
    expect(v.doc_reader.status).toBe("needs_human");
    expect(v.doc_reader.summary).toBe("Document needs manual reading");
    expect(v.doc_reader.meta).toBe("395 tok · 1.2 s");
  });

  test("trigger summary counts files, or says message received", () => {
    expect(deriveNodeViews(run({ docs: 2 }), null).trigger.summary).toBe("2 files received");
    expect(deriveNodeViews(run({ docs: 0 }), null).trigger.summary).toBe("message received");
  });

  test("no run yet: everything idle", () => {
    expect(Object.values(deriveNodeViews(null, null)).every((v) => v.status === "idle")).toBe(true);
  });
});

describe("deriveEdgeStates", () => {
  test("edge into the running node flows once its source has passed data", () => {
    const steps = [step("guard")];
    const e = deriveEdgeStates(deriveNodeViews(run({ steps, cursor: 1 }), "triage"));
    expect(e["guard->triage"]).toBe("flow");
    expect(e["trigger->guard"]).toBe("on");
    expect(e["triage->boss_plan"]).toBe("idle");
  });

  test("conditional edges light up only when they are the route taken", () => {
    const base = ["guard", "triage", "boss_plan"].map((n) => step(n));
    const support = deriveEdgeStates(deriveNodeViews(run({ plan: SUPPORT_PLAN, cursor: 4, steps: [...base, step("policy_rag")], status: "running" }), null));
    expect(support["boss_plan->policy_rag"]).toBe("on");          // doc_reader skipped
    expect(support["boss_plan->doc_reader"]).toBe("off");
    const claim = deriveEdgeStates(deriveNodeViews(run({ plan: CLAIM_PLAN, cursor: 4, steps: [...base, step("doc_reader")], status: "running" }), null));
    expect(claim["boss_plan->policy_rag"]).toBe("idle");
    expect(claim["guard->human_review"]).toBe("idle");
  });

  test("support run that skips human review uses the synth -> comms edge", () => {
    const steps = ["guard", "triage", "boss_plan", "policy_rag", "boss_synth"].map((n) => step(n)).concat(step("human_review", { status: "skipped" }), step("comms"));
    const plan = ["guard", "triage", "boss_plan", "policy_rag", "boss_synth", "human_review", "comms", "audit"];
    const e = deriveEdgeStates(deriveNodeViews(run({ plan, cursor: 7, steps, status: "running" }), null));
    expect(e["boss_synth->comms"]).toBe("on");
  });
});

describe("modelMeters / statusLabel", () => {
  test("meters sum tokens and calls per model across steps", () => {
    const steps = [step("a"), step("b", { logs: { lines: [], attempts: [], retries_or_skips: 0, by_model: { "openai/gpt-oss-20b": { tokens: 5, calls: 1 }, "meta-llama/llama-prompt-guard-2-86m": { tokens: 7, calls: 2 } } } })];
    const m = Object.fromEntries(modelMeters(steps).map((r) => [r.label, [r.tokens, r.calls]]));
    expect(m["gpt-oss-20b"]).toEqual([400, 2]);
    expect(m["prompt-guard-2"]).toEqual([7, 2]);
    expect(m["qwen3.8-27b"]).toEqual([0, 0]);
  });

  test("status labels", () => {
    expect(statusLabel(run({ status: "awaiting_human" }), null, null).text).toBe("Waiting for claims officer");
    expect(statusLabel(run(), "guard", null)).toEqual({ text: "Running · Guard", tone: "run" });
    expect(statusLabel(run({ status: "quarantined" }), null, null).tone).toBe("bad");
    expect(statusLabel(run(), null, "boom").text).toBe("Error");
  });
});
