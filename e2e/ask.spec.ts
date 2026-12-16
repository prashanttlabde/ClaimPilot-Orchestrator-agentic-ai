import { expect, test } from "@playwright/test";

// These specs exercise Live mode even when the quota check would auto-enable Replay.
test.beforeEach(({ page }) => page.addInitScript(() => localStorage.setItem("cp-replay", "0")));

const SHOTS = process.env.SHOT_DIR;

// Uses ~7 live Groq requests. M6 acceptance: the chat box answers from a cited clause; confidence and citations are visible.
test("ask box: cataract question is answered from clause 4.2 with confidence and citations in the inspector", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /cataract surgery covered/ }).click();
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await page.waitForURL(/\/run\//);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Completed", { timeout: 150_000 });
  await expect(page.getByTestId("node-human_review")).toHaveClass(/skipped/);
  await page.getByTestId("node-policy_rag").click();
  await page.getByRole("tab", { name: "Output" }).click();
  await expect(page.getByTestId("answer-facts")).toContainText("Clause 4.2");
  await expect(page.getByTestId("answer-facts")).toContainText(/Confidence \d+%/);
  await page.getByTestId("node-comms").click();
  await page.getByRole("tab", { name: "Output" }).click();
  await expect(page.getByLabel("JSON")).toContainText("safeguard model: compliant");
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/ask-completed.png`, fullPage: true });
});
