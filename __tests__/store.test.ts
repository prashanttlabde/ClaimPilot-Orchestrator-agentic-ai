import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { ApiError } from "@/lib/api";
import { useRunStore } from "@/lib/store";
import { run, step } from "./fixtures";

vi.mock("@/lib/api", async (orig) => {
  const actual = await orig<typeof import("@/lib/api")>();
  return { ...actual, api: { step: vi.fn(), getRun: vi.fn(), createRun: vi.fn(), sampleUrl: (f: string) => f } };
});
import { api } from "@/lib/api";
const mocked = vi.mocked(api);

beforeEach(() => {
  vi.useFakeTimers();
  useRunStore.getState().dispose();
  useRunStore.setState({ runId: "r1", run: run(), running: null, playing: false, selected: null, pinned: false, error: null });
});
afterEach(() => { useRunStore.getState().dispose(); vi.useRealTimers(); vi.resetAllMocks(); });

describe("run store", () => {
  test("stepOnce marks the next plan node running, then applies the fresh run and follows it", async () => {
    mocked.step.mockResolvedValue({ run_id: "r1", status: "running", node: "guard", node_status: "done", summary: "" });
    mocked.getRun.mockResolvedValue(run({ status: "running", cursor: 1, steps: [step("guard")] }));
    const p = useRunStore.getState().stepOnce();
    expect(useRunStore.getState().running).toBe("guard");
    await p;
    const s = useRunStore.getState();
    expect(s.running).toBeNull();
    expect(s.run?.steps).toHaveLength(1);
    expect(s.selected).toBe("guard");
  });

  test("a pinned selection is not stolen by auto-follow", async () => {
    useRunStore.getState().select("triage", true);
    mocked.step.mockResolvedValue({ run_id: "r1", status: "running", node: "guard", node_status: "done", summary: "" });
    mocked.getRun.mockResolvedValue(run({ status: "running", cursor: 1, steps: [step("guard")] }));
    await useRunStore.getState().stepOnce();
    expect(useRunStore.getState().selected).toBe("triage");
  });

  test("409 (another request is stepping) is retried once", async () => {
    mocked.step.mockRejectedValueOnce(new ApiError(409, "busy")).mockResolvedValueOnce({ run_id: "r1", status: "running", node: "guard", node_status: "done", summary: "" });
    mocked.getRun.mockResolvedValue(run({ status: "running", cursor: 1, steps: [step("guard")] }));
    const p = useRunStore.getState().stepOnce();
    await vi.advanceTimersByTimeAsync(800);
    expect((await p)?.node).toBe("guard");
    expect(mocked.step).toHaveBeenCalledTimes(2);
  });

  test("a step that failed on the wire but was committed server-side is recovered, not shown as an error", async () => {
    mocked.step.mockRejectedValue(new ApiError(500, "socket hang up"));
    mocked.getRun.mockResolvedValue(run({ status: "running", cursor: 1, steps: [step("guard")] }));
    const r = await useRunStore.getState().stepOnce();
    expect(r?.node).toBe("guard");
    expect(useRunStore.getState().error).toBeNull();
    expect(useRunStore.getState().run?.steps).toHaveLength(1);
  });

  test("errors surface the server message and stop playing", async () => {
    mocked.step.mockRejectedValue(new ApiError(500, "groq exploded"));
    mocked.getRun.mockResolvedValue(run());                 // nothing was committed: no new step
    await useRunStore.getState().stepOnce();
    const s = useRunStore.getState();
    expect(s.error).toBe("groq exploded");
    expect(s.running).toBeNull();
    expect(s.playing).toBe(false);
  });

  test("play steps one node per request until the run blocks for the officer", async () => {
    const seq = [
      { status: "running", node: "guard" }, { status: "running", node: "triage" }, { status: "awaiting_human", node: "human_review" },
    ] as const;
    let i = 0;
    mocked.step.mockImplementation(async () => ({ run_id: "r1", status: seq[i].status, node: seq[i++].node, node_status: "done", summary: "" }));
    mocked.getRun.mockImplementation(async () => run({ status: seq[i - 1].status, plan: ["guard", "triage", "human_review"], cursor: i }));
    const p = useRunStore.getState().play();
    await vi.advanceTimersByTimeAsync(2000);
    await p;
    expect(mocked.step).toHaveBeenCalledTimes(3);
    expect(useRunStore.getState().run?.status).toBe("awaiting_human");
    expect(useRunStore.getState().playing).toBe(true);      // stays armed so it resumes after the decision
  });

  test("a second play() while a step is in flight does not stall the run (poller + decide race)", async () => {
    const calls: string[] = [];
    let release: (v: unknown) => void = () => {};
    mocked.step
      .mockImplementationOnce(() => new Promise((res) => { release = res; calls.push("slow"); }) as never)
      .mockImplementation(async () => { calls.push("next"); return { run_id: "r1", status: "completed", node: "triage", node_status: "done", summary: "" } as never; });
    mocked.getRun.mockResolvedValue(run({ status: "running", cursor: 1, steps: [step("guard")] }));
    const a = useRunStore.getState().play();                // loop A: its step is in flight
    await vi.advanceTimersByTimeAsync(10);
    const b = useRunStore.getState().play();                // loop B starts while A's step is still running (what the poller does)
    await vi.advanceTimersByTimeAsync(10);
    release({ run_id: "r1", status: "running", node: "guard", node_status: "done", summary: "" });
    await vi.advanceTimersByTimeAsync(5000);
    await Promise.all([a, b]);
    expect(calls).toEqual(["slow", "next"]);               // B carried on after A's step finished
  });

  test("pause cancels the loop between nodes", async () => {
    mocked.step.mockResolvedValue({ run_id: "r1", status: "running", node: "guard", node_status: "done", summary: "" });
    mocked.getRun.mockResolvedValue(run({ status: "running", cursor: 1 }));
    const p = useRunStore.getState().play();
    await vi.advanceTimersByTimeAsync(10);
    useRunStore.getState().pause();
    await vi.advanceTimersByTimeAsync(2000);
    await p;
    expect(mocked.step.mock.calls.length).toBeLessThanOrEqual(2);
    expect(useRunStore.getState().playing).toBe(false);
  });

  test("terminal runs are not stepped", async () => {
    useRunStore.setState({ run: run({ status: "completed" }) });
    expect(await useRunStore.getState().stepOnce()).toBeNull();
    expect(mocked.step).not.toHaveBeenCalled();
  });

  test("load shows a friendly message for an unknown run", async () => {
    mocked.getRun.mockRejectedValue(new ApiError(404, "run not found"));
    await useRunStore.getState().load("nope");
    expect(useRunStore.getState().error).toMatch(/not found/i);
  });
});
