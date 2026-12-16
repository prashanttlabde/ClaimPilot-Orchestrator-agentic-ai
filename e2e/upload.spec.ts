import { expect, test } from "@playwright/test";
import { writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

test.beforeEach(({ page }) => page.addInitScript(() => localStorage.setItem("cp-replay", "0")));

test("upload: a wrong file type is refused in the browser, a valid image opens a run (no model called yet)", async ({ page }) => {
  await page.goto("/");
  const box = page.getByTestId("upload-box");
  const bad = join(mkdtempSync(join(tmpdir(), "cp-")), "notes.txt");
  writeFileSync(bad, "hello");
  await box.locator("input[type=file]").setInputFiles(bad);
  await expect(box.getByRole("alert")).toContainText("only PNG, JPEG and PDF");
  await expect(box.getByRole("button", { name: "Start run" })).toBeDisabled();
  await box.locator("input[type=file]").setInputFiles("db/sample_docs/hospital_bill_clean.png");
  await expect(box.getByRole("alert")).toHaveCount(0);
  await box.getByRole("button", { name: "Start run" }).click();
  await page.waitForURL(/\/run\//);
  await expect(page.getByTestId("run-title")).toContainText("Run CLM-");
});
