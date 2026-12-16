"use client";
import type { Node, NodeProps } from "@xyflow/react";
import { NodeCard, type CanvasNodeData } from "./NodeCard";

/** Trigger, Guard, Agent, Boss and Output nodes share one look; `kind` adds the heavier border for the boss. */
export function AgentNode({ data }: NodeProps<Node<CanvasNodeData>>) {
  return <NodeCard {...data} />;
}
