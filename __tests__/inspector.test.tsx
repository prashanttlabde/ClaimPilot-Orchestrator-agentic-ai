import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, test } from "vitest";
import { NodeInspector } from "@/components/inspector/NodeInspector";
import { TokenBars } from "@/components/inspector/TokenBar";
import { modelMeters } from "@/lib/runView";
import { useRunStore } from "@/lib/store";
import { CLAIM_PLAN, run, step } from "./fixtures";

const steps = [step("guard", { model: "meta-llama/llama-prompt-guard-2-86m", input: { slice: { text_chars: 10 } } }),
  step("doc_reader", { model: "qwen/qwen3.8-27b", fallback_used: true, output: { document_type: "hospital_bill" },
    logs: { lines: ["post-OCR guard score 0.001"], attempts: [{ model: "openai/gpt-oss-120b", outcome: "rate_limited", detail: "429", status_code: 429, headers: {} }], retries_or_skips: 1, by_model: {} } })];

function open(node: string | null, tab: "in" | "out" | "prompt" | "model" | "logs" = "out") {
  useRunStore.setState({ run: run({ plan: CLAIM_PLAN, cursor: 4, steps, status: "running" }), selected: node, tab, running: null });
}
beforeEach(() => useRunStore.setState({ run: null, selected: null, tab: "out", running: null }));

describe("NodeInspector", () => {
  test("empty state asks the user to pick a node", () => {
    open(null);
    render(<NodeInspector />);
    expect(screen.getByText(/Nothing selected yet/i)).toBeInTheDocument();
  });

  test("Output tab shows the validated JSON for the selected node", () => {
    open("doc_reader");
    render(<NodeInspector />);
    expect(screen.getByTestId("inspector-title")).toHaveTextContent("Doc Reader");
    expect(screen.getByLabelText("JSON")).toHaveTextContent('"document_type": "hospital_bill"');
  });

  test("all five tabs exist and switch the content", () => {
    open("doc_reader");
    render(<NodeInspector />);
    const tabs = screen.getAllByRole("tab").map((t) => t.textContent);
    expect(tabs).toEqual(["Input", "Output", "Prompt", "Model", "Logs"]);
    fireEvent.click(screen.getByRole("tab", { name: "Prompt" }));
    expect(screen.getByText("SYSTEM PROMPT")).toBeInTheDocument();
    expect(screen.getByText(/Prompt version/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Model" }));
    expect(screen.getByText("qwen/qwen3.8-27b")).toBeInTheDocument();
    expect(screen.getByText("none → needs_human")).toBeInTheDocument();     // vision has no fallback
    expect(screen.getByText(/300 \/ 95/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Logs" }));
    expect(screen.getByLabelText("Logs")).toHaveTextContent("rate_limited (429)");
  });

  test("guard has no prompt, so the Prompt tab explains what it does instead", () => {
    open("guard", "prompt");
    useRunStore.setState({ run: run({ cursor: 1, steps: [step("guard", { input: { slice: {} } })] }) });
    render(<NodeInspector />);
    expect(screen.getByText(/pii\.mask/)).toBeInTheDocument();
  });

  test("a node the plan skipped says so, and an unrun node says it has not run", () => {
    useRunStore.setState({ run: run({ status: "completed", cursor: 3, steps: [step("guard")] }), selected: "doc_reader", tab: "out" });
    const { rerender } = render(<NodeInspector />);
    expect(screen.getByText(/skipped this node/)).toBeInTheDocument();
    useRunStore.setState({ run: run({ plan: CLAIM_PLAN, cursor: 1, steps: [step("guard")], status: "running" }), selected: "triage" });
    rerender(<NodeInspector />);
    expect(screen.getByText(/has not run yet/)).toBeInTheDocument();
  });

  test("trigger shows the files and message from run state", () => {
    useRunStore.setState({ run: run(), selected: "trigger", tab: "out" });
    render(<NodeInspector />);
    expect(screen.getByLabelText("JSON")).toHaveTextContent("d0.png");
  });

  test("JSON view toggles raw and copies", () => {
    open("doc_reader");
    render(<NodeInspector />);
    fireEvent.click(screen.getByRole("button", { name: "Raw" }));
    expect(screen.getByLabelText("JSON").textContent).toBe('{"document_type":"hospital_bill"}');
  });
});

describe("TokenBars", () => {
  test("shows per-model tokens against the cap and a run total", () => {
    render(<TokenBars rows={modelMeters(steps)} totalCost={0.0012} />);
    const bar = within(screen.getByTestId("meter-gpt-oss-20b"));
    expect(bar.getByText(/395 tok · 1 call$/)).toBeInTheDocument();
    expect(bar.getByRole("meter")).toHaveAttribute("aria-valuemax", "8000");
    expect(screen.getByTestId("run-total")).toHaveTextContent("395 tokens · 1 LLM call");
    expect(screen.getByText(/Shadow cost \$0\.0012/)).toBeInTheDocument();
  });
});

test("Policy RAG output shows confidence and cited clauses above the JSON", () => {
  const rag = step("policy_rag", { output: { answer: "Covered after 2 years", covered: "partial", citations: ["4.2"], confidence: 0.9 } });
  useRunStore.setState({ run: run({ plan: CLAIM_PLAN, cursor: 5, steps: [rag], status: "running" }), selected: "policy_rag", tab: "out", running: null });
  render(<NodeInspector />);
  const facts = screen.getByTestId("answer-facts");
  expect(facts).toHaveTextContent("Confidence 90%");
  expect(facts).toHaveTextContent("Clause 4.2");
});
