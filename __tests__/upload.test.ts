import { describe, expect, it } from "vitest";
import { checkFiles, MAX_FILE_BYTES } from "@/lib/upload";

const f = (name: string, size = 1000, type = "image/png") => ({ name, size, type });

describe("checkFiles", () => {
  it("accepts up to three png/jpeg/pdf files", () => {
    expect(checkFiles([f("a.png"), f("b.jpg", 10, "image/jpeg"), f("c.pdf", 10, "application/pdf")])).toEqual([]);
  });
  it("rejects none, too many, wrong type, empty, too big, too big together", () => {
    expect(checkFiles([])[0]).toMatch(/at least one/);
    expect(checkFiles([f("a"), f("b"), f("c"), f("d")])).toContain("At most 3 files per run.");
    expect(checkFiles([f("x.svg", 10, "image/svg+xml")])[0]).toMatch(/only PNG, JPEG and PDF/);
    expect(checkFiles([f("e.png", 0)])[0]).toMatch(/empty/);
    expect(checkFiles([f("big.png", MAX_FILE_BYTES + 1)])[0]).toMatch(/3 MB/);
    expect(checkFiles([f("a.png", 2.5 * 1024 * 1024), f("b.png", 2.5 * 1024 * 1024)])).toContain("Files are too large together (4 MB total).");
  });
});
