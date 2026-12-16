import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { AskBox, ASK_MAX } from "@/components/AskBox";
import { api } from "@/lib/api";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
afterEach(() => { cleanup(); vi.restoreAllMocks(); push.mockClear(); });

test("submits the typed question as scenario D and opens the run", async () => {
  const create = vi.spyOn(api, "createRun").mockResolvedValue({ run_id: "abc", status: "created", plan: [] });
  const u = userEvent.setup();
  render(<AskBox />);
  expect(screen.getByRole("button", { name: "Ask" })).toBeDisabled();
  await u.type(screen.getByRole("textbox"), "Is dental covered?");
  await u.click(screen.getByRole("button", { name: "Ask" }));
  expect(create).toHaveBeenCalledWith("D", "Is dental covered?");
  await waitFor(() => expect(push).toHaveBeenCalledWith("/run/abc"));
});

test("suggestion chips fill the box, the limit disables Ask, errors are shown", async () => {
  vi.spyOn(api, "createRun").mockRejectedValue(new Error("boom"));
  const u = userEvent.setup();
  render(<AskBox />);
  await u.click(screen.getByRole("button", { name: /cataract/ }));
  expect(screen.getByRole("textbox")).toHaveValue("Is cataract surgery covered in my first policy year?");
  await u.click(screen.getByRole("button", { name: "Ask" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("boom");
  await u.clear(screen.getByRole("textbox"));
  await u.click(screen.getByRole("textbox"));
  await u.paste("x".repeat(ASK_MAX + 1));
  expect(screen.getByRole("button", { name: "Ask" })).toBeDisabled();
});
