import { expect, test } from "@playwright/test";
import { mkdirSync } from "node:fs";

// Not a test: regenerates README screenshots and GIF frames. Run with CAPTURE=1 (uses Replay mode and one stored blocked run, no model calls).
test.skip(!process.env.CAPTURE, "set CAPTURE=1 to regenerate docs/img");
const OUT = "docs/img";
const FRAMES = process.env.FRAME_DIR ?? "/tmp/cp-frames";

test("capture README screenshots and demo frames", async ({ page, request }) => {
  mkdirSync(OUT, { recursive: true }); mkdirSync(FRAMES, { recursive: true });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.addInitScript(() => localStorage.setItem("cp-replay", "1"));

  await page.goto("/");
  await expect(page.getByTestId("mode-label")).toContainText("Replay");
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${OUT}/landing.png` });

  // GIF: replay scenario A, one frame every ~700 ms, through the officer pause to completion.
  await page.getByRole("button", { name: "Replay scenario A" }).click();
  await page.waitForURL(/replay=1/);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  let n = 0;
  const snap = async () => page.screenshot({ path: `${FRAMES}/f${String(n++).padStart(3, "0")}.png` });
  const status = () => page.getByTestId("run-status").innerText();
  for (let i = 0; i < 80 && (await status()) !== "Waiting for claims officer"; i++) { await snap(); await page.waitForTimeout(500); }
  for (let k = 0; k < 4; k++) { await snap(); await page.waitForTimeout(300); }
  await page.getByRole("button", { name: "Run", exact: true }).click();
  for (let i = 0; i < 40 && (await status()) !== "Completed"; i++) { await snap(); await page.waitForTimeout(500); }
  await page.getByTestId("node-comms").click();
  await page.getByRole("tab", { name: "Output" }).click();
  await page.waitForTimeout(400);
  for (let k = 0; k < 6; k++) { await snap(); await page.waitForTimeout(250); }
  await page.screenshot({ path: `${OUT}/canvas-completed.png` });

  await page.goto(`/run/${(await (await request.get("/api/py/recordings")).json()).recordings.find((r: { scenario: string }) => r.scenario === "C").run_id}?replay=1`);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Quarantined", { timeout: 30_000 });
  await page.screenshot({ path: `${OUT}/quarantine.png` });

  // Live review dialog on a stored blocked run (read-only: the decision is never submitted).
  const inbox = await (await request.get("/api/py/review")).json();
  const blocked = inbox.items.find((i: { recommendation: { action: string } | null }) => i.recommendation?.action === "request_info") ?? inbox.items.find((i: { recommendation: unknown }) => i.recommendation);
  if (blocked) {
    await page.addInitScript(() => localStorage.setItem("cp-replay", "0"));
    await page.goto(`/run/${blocked.run_id}`);
    await page.getByTestId("open-review").click();
    await expect(page.getByTestId("ai-rec")).toBeVisible({ timeout: 30_000 });
    await expect.poll(() => page.getByRole("dialog").getByRole("img").evaluateAll((els) => els.every((e) => (e as HTMLImageElement).naturalWidth > 0))).toBe(true);
    await page.screenshot({ path: `${OUT}/review.png` });
  }

  await page.goto("/observability");
  await expect(page.getByTestId("eval-rate")).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${OUT}/observability.png`, fullPage: true });
});
