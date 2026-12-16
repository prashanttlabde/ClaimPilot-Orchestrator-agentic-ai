import { expect, test } from "@playwright/test";

// These specs exercise Live mode even when the quota check would auto-enable Replay.
test.beforeEach(({ page }) => page.addInitScript(() => localStorage.setItem("cp-replay", "0")));

const SHOTS = process.env.SHOT_DIR;

// Uses ~10 live Groq requests. M4 acceptance: scenario A animates to the review node and every node has a real inspector.
test("scenario A runs to the claims-officer review and every node opens a real inspector", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Start scenario A" }).click();
  await page.waitForURL(/\/run\//);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Waiting for claims officer", { timeout: 150_000 });
  await expect(page.getByTestId("node-human_review")).toHaveClass(/blocked/);
  for (const id of ["guard", "triage", "boss_plan", "doc_reader", "policy_rag", "claim_checker", "boss_synth"]) {
    await expect(page.getByTestId(`node-${id}`)).toHaveClass(/done|fallback/);
  }
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/scenarioA-blocked.png`, fullPage: true });

  // Every node: real output, model, tokens and latency in the inspector.
  for (const [id, title] of [["doc_reader", "Doc Reader"], ["policy_rag", "Policy RAG"], ["claim_checker", "Claim Checker"], ["boss_synth", "Boss · Synthesise"]] as const) {
    await page.getByTestId(`node-${id}`).click();
    await expect(page.getByTestId("inspector-title")).toHaveText(title);
    await page.getByRole("tab", { name: "Output" }).click();
    await expect(page.getByLabel("JSON")).not.toBeEmpty();
    await page.getByRole("tab", { name: "Model" }).click();
    await expect(page.getByText(/Tokens in \/ out/)).toBeVisible();
    await expect(page.getByText(/Latency/)).toBeVisible();
    await page.getByRole("tab", { name: "Prompt" }).click();
    await expect(page.getByText(/Prompt version/)).toBeVisible();
  }
  await page.getByTestId("node-boss_synth").click();
  await page.getByRole("tab", { name: "Output" }).click();
  await expect(page.getByLabel("JSON")).toContainText('"action": "approve"');
  await expect(page.getByLabel("JSON")).toContainText("48250");
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/scenarioA-inspector.png`, fullPage: true });
  await page.getByTestId("node-doc_reader").click();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("inspector-title")).toHaveText("Node inspector");
});
