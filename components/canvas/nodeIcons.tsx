import { BookOpen, Crown, Filter, GitMerge, ListChecks, Mail, ScanLine, ScrollText, ShieldCheck, User, Zap } from "lucide-react";
import type { IconKey } from "@/lib/graph";

const ICONS = {
  zap: Zap, shield: ShieldCheck, filter: Filter, crown: Crown, scan: ScanLine, book: BookOpen,
  checks: ListChecks, merge: GitMerge, user: User, mail: Mail, log: ScrollText,
} as const;

export function NodeIcon({ name }: { name: IconKey }) {
  const Icon = ICONS[name];
  return <Icon className="i" aria-hidden="true" strokeWidth={1.8} />;
}
