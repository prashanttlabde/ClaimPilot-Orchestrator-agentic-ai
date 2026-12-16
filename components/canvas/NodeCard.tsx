"use client";
import { Handle, Position } from "@xyflow/react";
import type { NodeDef } from "@/lib/graph";
import type { NodeView } from "@/lib/runView";
import { useRunStore } from "@/lib/store";
import { NodeIcon } from "./nodeIcons";

const SIDES = [["l", Position.Left], ["r", Position.Right], ["t", Position.Top], ["b", Position.Bottom]] as const;

export interface CanvasNodeData extends Record<string, unknown> {
  def: NodeDef;
  view: NodeView;
}

/** One visual node (UI_UX §3 anatomy): icon + title + status chip, model, one-line result, tokens/latency.
 *  Status is colour + chip text + (for running) a pulsing dot, never colour alone. */
export function NodeCard({ def, view }: CanvasNodeData) {
  const selected = useRunStore((s) => s.selected === def.id);
  const select = useRunStore((s) => s.select);
  const cls = ["cp-node", def.kind === "boss" ? "boss" : "", def.kind === "human" ? "human" : "", view.status, selected ? "sel" : ""].join(" ");
  const label = `${def.title}, ${view.chip}${view.summary ? `. ${view.summary}` : ""}`;
  return (
    <>
      {SIDES.map(([side, pos]) => (
        <span key={side}>
          <Handle id={`s${side}`} type="source" position={pos} className="cp-handle" />
          <Handle id={`t${side}`} type="target" position={pos} className="cp-handle" />
        </span>
      ))}
      <button type="button" className={cls} data-testid={`node-${def.id}`} aria-label={label} onClick={() => select(def.id, true)}>
        <div className="h">
          <NodeIcon name={def.icon} />
          <span className="t">{def.title}</span>
          <i className="cp-dot" />
          <em className="chip">{view.chip}</em>
        </div>
        <div className="mdl">{def.model}</div>
        <div className="sum">{view.summary}</div>
        <div className="meta">{view.meta}</div>
      </button>
    </>
  );
}
