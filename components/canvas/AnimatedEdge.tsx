"use client";
import { BaseEdge, getBezierPath, type Edge, type EdgeProps } from "@xyflow/react";
import type { EdgeState } from "@/lib/runView";

export interface CanvasEdgeData extends Record<string, unknown> {
  state: EdgeState;
  alt: boolean;
}

/** Grey by default; animated dashes while data flows into the running node; solid ink once data has passed;
 *  faded when the boss's plan skips it (UI_UX §3). Motion is disabled under prefers-reduced-motion in globals.css. */
export function AnimatedEdge(props: EdgeProps<Edge<CanvasEdgeData>>) {
  const { sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data } = props;
  const [path] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition });
  const cls = ["cp-edge", data?.alt ? "alt" : "", data?.state && data.state !== "idle" ? data.state : ""].join(" ");
  return <BaseEdge id={props.id} path={path} className={cls} />;
}
