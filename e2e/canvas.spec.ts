import { expect, test } from "@playwright/test";

// These specs exercise Live mode even when the quota check would auto-enable Replay.
test.beforeEach(({ page }) => page.addInitScript(() => localStorage.setItem("cp-replay", "0")));

const SHOTS = process.env.SHOT_DIR;
const shot = async (page: import("@playwright/test").Page, name: string) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true }); };

test("landing shows four scenario cards and the disclaimer", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId(/^scenario-/)).toHaveCount(4);
  await expect(page.getByText("Independent student project. Not affiliated with, endorsed by, or built for any insurer. All data is synthetic.")).toBeVisible();
  await expect(page.getByRole("img", { name: /hospital bill clean/i }).first()).toBeVisible();
  await shot(page, "landing");
});

test("scenario C is quarantined at the Guard and the inspector shows real data", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto("/");
  await page.getByRole("button", { name: "Start scenario C" }).click();
  await page.waitForURL(/\/run\//);
  await expect(page.getByTestId("run-title")).toContainText("CLM-");
  await expect(page.getByTestId("mode-badge")).toHaveText(/Live/);
  await page.getByRole("button", { name: "Step", exact: true }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Quarantined", { timeout: 60_000 });
  await expect(page.getByTestId("node-guard")).toHaveClass(/quarantined/);
  await expect(page.getByTestId("node-triage")).toHaveClass(/skipped/);
  await expect(page.getByTestId("inspector-title")).toHaveText("Guard");          // auto-follows the node that just ran
  await expect(page.getByLabel("JSON")).toContainText('"verdict": "unsafe"');
  await page.getByRole("tab", { name: "Model" }).click();
  await expect(page.getByText("meta-llama/llama-prompt-guard-2-86m")).toBeVisible();
  await page.getByRole("tab", { name: "Logs" }).click();
  await expect(page.getByLabel("Logs")).toContainText("score");
  // Regression: nodes must be clickable (React Flow disables pointer events on non-selectable nodes by default).
  await page.getByTestId("node-triage").click();
  await expect(page.getByTestId("inspector-title")).toHaveText("Triage");
  await expect(page.getByText(/skipped this node/)).toBeVisible();
  await shot(page, "quarantined");
  expect(errors.filter((e) => !/favicon/.test(e))).toEqual([]);
});
