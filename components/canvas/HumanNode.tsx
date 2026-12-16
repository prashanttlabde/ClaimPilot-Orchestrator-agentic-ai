"use client";
import type { Node, NodeProps } from "@xyflow/react";
import { NodeCard, type CanvasNodeData } from "./NodeCard";

/** The human is visually different (UI_UX §1.3): wider, accent border, the only person icon; fills with the accent while blocked. */
export function HumanNode({ data }: NodeProps<Node<CanvasNodeData>>) {
  return <NodeCard {...data} />;
}
