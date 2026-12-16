import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

const SHOTS = process.env.SHOT_DIR;
const PIN = process.env.DEMO_OFFICER_PIN ?? /DEMO_OFFICER_PIN=(.*)/.exec(readFileSync(".env.local", "utf8"))?.[1]?.trim() ?? "";

// Needs a run already blocked at human review (created by the scenario A test or the inbox seed); uses 1 Groq call (the letter).
test("officer reviews a blocked run, override needs a note, decision resumes the run", async ({ page, request }) => {
  const inbox = await (await request.get("/api/py/review")).json();
  const item = inbox.items.find((i: { scenario: string; recommendation: { action: string; payable_amount: number } | null }) => i.scenario === "A" && i.recommendation?.action === "approve" && i.recommendation.payable_amount === 48250);
  test.skip(!item, "no blocked scenario A run available");
  await page.goto(`/run/${item.run_id}`);
  await expect(page.getByTestId("run-status")).toHaveText("Waiting for claims officer", { timeout: 30_000 });
  await page.getByTestId("open-review").click();
  const dlg = page.getByRole("dialog");
  await expect(dlg).toBeVisible();
  await expect(page.getByTestId("ai-rec")).toContainText("Approve ₹48,250");
  const imgs = dlg.getByRole("img");
  await expect(imgs).toHaveCount(2);
  await expect.poll(() => imgs.evaluateAll((els) => els.every((e) => (e as HTMLImageElement).naturalWidth > 0)), { timeout: 45_000 }).toBe(true);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/review-dialog.png`, fullPage: true });

  // Esc closes, clicking the blocked human node reopens.
  await page.keyboard.press("Escape");
  await expect(dlg).toBeHidden();
  await page.getByTestId("node-human_review").click();
  await expect(dlg).toBeVisible();

  // Overriding without a note is refused client-side.
  await dlg.getByRole("button", { name: "Reject" }).click();
  await dlg.getByLabel("Officer PIN").fill(PIN);
  await dlg.getByRole("button", { name: /Record decision/ }).click();
  await expect(dlg.getByRole("alert")).toContainText("at least 15 characters");

  // Back to the AI's recommendation, wrong PIN is refused by the server, right PIN resumes the run.
  await dlg.getByRole("button", { name: "Approve" }).click();
  await dlg.getByLabel("Officer PIN").fill("wrong-pin");
  await dlg.getByRole("button", { name: /Record decision/ }).click();
  await expect(dlg.getByRole("alert")).toContainText("Wrong officer PIN");
  await dlg.getByLabel("Officer PIN").fill(PIN);
  await dlg.getByRole("button", { name: /Record decision/ }).click();
  await expect(page.getByTestId("toast")).toContainText(/Decision recorded · audit #\d+/);
  await expect(page.getByTestId("run-status")).toHaveText(/Completed|Done|complete/i, { timeout: 90_000 });
  await page.getByTestId("node-comms").click();
  await page.getByRole("tab", { name: "Output" }).click();
  await expect(page.getByLabel("JSON")).toContainText("48,250");
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/review-completed.png`, fullPage: true });
});
