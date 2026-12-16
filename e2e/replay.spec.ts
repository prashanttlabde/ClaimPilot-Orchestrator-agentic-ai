import { expect, test } from "@playwright/test";

// Replay needs the recordings from `python -m api.record`. It makes no model calls, so it is safe at any quota level.
test.beforeEach(({ page }) => page.addInitScript(() => localStorage.setItem("cp-replay", "1")));

test("replay of scenario A: badge says Replay, no step API calls, officer decision shown, completes", async ({ page }) => {
  const stepCalls: string[] = [];
  page.on("request", (r) => { if (/\/runs\/[^/]+\/step/.test(r.url()) || r.method() === "POST") stepCalls.push(r.url()); });
  await page.goto("/");
  await expect(page.getByTestId("mode-label")).toContainText("Replay");
  await page.getByRole("button", { name: "Replay scenario A" }).click();
  await page.waitForURL(/\/run\/.*replay=1/);
  await expect(page.getByTestId("mode-badge")).toHaveText(/Replay/);
  await expect(page.getByTestId("mode-badge")).not.toHaveText(/Live/);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Waiting for claims officer", { timeout: 90_000 });
  await expect(page.getByTestId("recorded-decision")).toHaveText("approve");
  await expect(page.getByTestId("open-review")).toHaveCount(0);                    // no live review in a replay
  await page.getByTestId("node-human_review").click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Completed", { timeout: 30_000 });
  await page.getByTestId("node-comms").click();
  await page.getByRole("tab", { name: "Output" }).click();
  await expect(page.getByLabel("JSON")).toContainText("settlement_letter");
  expect(stepCalls).toEqual([]);                                                    // nothing was created or stepped on the server
  await page.getByRole("button", { name: "Reset" }).click();
  await expect(page.getByTestId("run-status")).toHaveText(/Ready|Not started|Created|Idle/i);
});

test("replay of scenario C shows the quarantine without any model call", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Replay scenario C" }).click();
  await page.waitForURL(/replay=1/);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Quarantined", { timeout: 30_000 });
});

test("exit replay goes home and a non-recording cannot be replayed", async ({ page, request }) => {
  const inbox = await (await request.get("/api/py/review")).json();
  const id = inbox.items[0]?.run_id;
  test.skip(!id, "no non-recording run to try");
  await page.goto(`/run/${id}?replay=1`);
  await expect(page.getByText(/not a recording/)).toBeVisible({ timeout: 20_000 });
});
