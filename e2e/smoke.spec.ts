import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

const PIN = process.env.DEMO_OFFICER_PIN ?? /DEMO_OFFICER_PIN=(.*)/.exec(readFileSync(".env.local", "utf8"))?.[1]?.trim() ?? "";
test.beforeEach(({ page }) => page.addInitScript(() => localStorage.setItem("cp-replay", "0")));

// The one happy path (IMPLEMENTATION M8): open scenario A, Run, approve as the officer, see "Completed". ~11 live Groq calls.
test("smoke: scenario A runs, the officer approves, the run completes with a settlement letter", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("mode-label")).toContainText("Live");
  await page.getByRole("button", { name: "Start scenario A" }).click();
  await page.waitForURL(/\/run\//);
  await expect(page.getByTestId("mode-badge")).toHaveText(/Live/);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Waiting for claims officer", { timeout: 180_000 });
  await page.getByTestId("open-review").click();
  const dlg = page.getByRole("dialog");
  await expect(page.getByTestId("ai-rec")).toContainText("Approve");
  await dlg.getByRole("button", { name: "Approve" }).click();
  await dlg.getByLabel("Officer PIN").fill(PIN);
  await dlg.getByRole("button", { name: /Record decision/ }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Completed", { timeout: 120_000 });
  await page.getByTestId("node-comms").click();
  await page.getByRole("tab", { name: "Output" }).click();
  await expect(page.getByLabel("JSON")).toContainText("settlement_letter");
});
