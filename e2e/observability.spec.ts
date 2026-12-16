import { expect, test } from "@playwright/test";

const SHOTS = process.env.SHOT_DIR;

// Read-only: needs runs and one eval run in the database (python -m api.evals.run).
test("observability shows the finding title, meters, latency, cost, overrides, fallbacks and eval results", async ({ page }) => {
  await page.goto("/observability");
  await expect(page.getByTestId("obs-title")).toContainText(/LLM calls per run/, { timeout: 30_000 });
  await expect(page.getByRole("heading", { name: "Daily caps by model" })).toBeVisible();
  expect(await page.getByTestId("meter-row").count()).toBeGreaterThanOrEqual(8);
  await expect(page.getByTestId("eval-rate")).toContainText(/\d+\/12/);
  await expect(page.getByRole("heading", { name: "Latency per node" })).toBeVisible();
  await expect(page.locator("figure svg").first()).toBeVisible();                 // a real chart rendered
  await expect(page.getByTestId("override-rate")).toBeVisible();
  await expect(page.getByTestId("fallback-count")).toBeVisible();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/observability.png`, fullPage: true });
});
