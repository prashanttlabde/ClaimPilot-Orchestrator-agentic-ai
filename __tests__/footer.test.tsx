import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { DISCLAIMER, Footer } from "@/components/Footer";

test("footer shows the exact required disclaimer", () => {
  render(<Footer />);
  expect(screen.getByText(DISCLAIMER)).toBeInTheDocument();
  expect(DISCLAIMER).toBe(
    "Independent student project. Not affiliated with, endorsed by, or built for any insurer. All data is synthetic.",
  );
});
