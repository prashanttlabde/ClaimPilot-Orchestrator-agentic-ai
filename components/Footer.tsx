export const DISCLAIMER =
  "Independent student project. Not affiliated with, endorsed by, or built for any insurer. All data is synthetic.";

/** Required on every page (UI_UX §7). One component so the wording can't drift. */
export function Footer() {
  return (
    <footer className="border-t border-border px-6 py-4 text-center text-xs text-muted-foreground">
      {DISCLAIMER}
    </footer>
  );
}
