/**
 * Canvas layout: node positions and edges, matching design/prototype.html (columns 235 px
 * apart, three rows). Node IDs equal the backend's (api/graph/workflow.py).
 * Edges follow what the executor really does: Doc Reader -> RAG -> Checker run in sequence, so
 * they are drawn as a chain rather than the prototype's parallel fan-out.
 */
export type NodeKind = "trigger" | "guard" | "agent" | "boss" | "human" | "output";
export type IconKey = "zap" | "shield" | "filter" | "crown" | "scan" | "book" | "checks" | "merge" | "user" | "mail" | "log";

export interface NodeDef {
  id: string;
  title: string;
  model: string;
  kind: NodeKind;
  icon: IconKey;
  col: number;
  row: number;
}

const X = (c: number) => 30 + c * 235;
const Y = (r: number) => [30, 210, 390][r];

export const NODES: NodeDef[] = [
  { id: "trigger", title: "Trigger", model: "upload / chat", kind: "trigger", icon: "zap", col: 0, row: 0 },
  { id: "guard", title: "Guard", model: "prompt-guard-2-86m + PII mask", kind: "guard", icon: "shield", col: 1, row: 0 },
  { id: "triage", title: "Triage", model: "gpt-oss-20b", kind: "agent", icon: "filter", col: 2, row: 0 },
  { id: "boss_plan", title: "Boss · Plan", model: "gpt-oss-120b", kind: "boss", icon: "crown", col: 3, row: 0 },
  { id: "doc_reader", title: "Doc Reader", model: "qwen3.8-27b · vision", kind: "agent", icon: "scan", col: 2, row: 1 },
  { id: "policy_rag", title: "Policy RAG", model: "gpt-oss-20b + clause search", kind: "agent", icon: "book", col: 3, row: 1 },
  { id: "claim_checker", title: "Claim Checker", model: "rules + qwen3.8-27b", kind: "agent", icon: "checks", col: 4, row: 1 },
  { id: "boss_synth", title: "Boss · Synthesise", model: "gpt-oss-120b", kind: "boss", icon: "merge", col: 4, row: 2 },
  { id: "human_review", title: "Claims Officer", model: "human in the loop", kind: "human", icon: "user", col: 3, row: 2 },
  { id: "comms", title: "Comms", model: "gpt-oss-20b + outbound check", kind: "output", icon: "mail", col: 2, row: 2 },
  { id: "audit", title: "Audit log", model: "Neon Postgres · no LLM", kind: "output", icon: "log", col: 1, row: 2 },
];

export const position = (n: NodeDef) => ({ x: X(n.col), y: Y(n.row) });
export const NODE_BY_ID = Object.fromEntries(NODES.map((n) => [n.id, n]));

export interface EdgeDef {
  id: string;
  source: string;
  target: string;
  alt: boolean;
  sourceHandle: string;
  targetHandle: string;
}

/** Same row -> side handles; different rows -> bottom/top. Alt edges along a row loop under the nodes. */
function edge(source: string, target: string, alt = false): EdgeDef {
  const a = NODE_BY_ID[source], b = NODE_BY_ID[target];
  let sourceHandle: string, targetHandle: string;
  if (a.row === b.row) {
    if (alt) [sourceHandle, targetHandle] = ["b", "b"];
    else if (b.col > a.col) [sourceHandle, targetHandle] = ["r", "l"];
    else [sourceHandle, targetHandle] = ["l", "r"];
  } else [sourceHandle, targetHandle] = ["b", "t"];
  // Handle ids are role-prefixed (s = source, t = target) because React Flow looks them up per role.
  return { id: `${source}->${target}`, source, target, alt, sourceHandle: `s${sourceHandle}`, targetHandle: `t${targetHandle}` };
}

export const EDGES: EdgeDef[] = [
  edge("trigger", "guard"), edge("guard", "triage"), edge("triage", "boss_plan"),
  edge("boss_plan", "doc_reader"), edge("doc_reader", "policy_rag"), edge("policy_rag", "claim_checker"),
  edge("claim_checker", "boss_synth"), edge("boss_synth", "human_review"), edge("human_review", "comms"),
  edge("comms", "audit"),
  edge("boss_plan", "policy_rag", true),   // support route: no documents, Doc Reader skipped
  edge("boss_synth", "comms", true),       // confident support answer: human review skipped
  edge("guard", "human_review", true),     // quarantine path
];
