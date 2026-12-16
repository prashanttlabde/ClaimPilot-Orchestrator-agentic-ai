"use client";
import "@xyflow/react/dist/style.css";
import "../../app/canvas.css";
import { Background, BackgroundVariant, ReactFlow, type Edge, type Node, type ReactFlowInstance } from "@xyflow/react";
import { useMemo } from "react";
import { EDGES, NODES, position } from "@/lib/graph";
import { deriveEdgeStates, deriveNodeViews } from "@/lib/runView";
import { useRunStore } from "@/lib/store";
import { AgentNode } from "./AgentNode";
import { AnimatedEdge, type CanvasEdgeData } from "./AnimatedEdge";
import { HumanNode } from "./HumanNode";
import type { CanvasNodeData } from "./NodeCard";

const nodeTypes = { agent: AgentNode, human: HumanNode };
const edgeTypes = { cp: AnimatedEdge };

/** The n8n-style canvas. Layout is fixed (not draggable) so the demo always looks the same;
 *  pan/zoom stay on and `F` re-fits (the page calls the `fit` handed to onReady). */
export function WorkflowCanvas({ onReady }: { onReady?: (fit: () => void) => void }) {
  const run = useRunStore((s) => s.run);
  const running = useRunStore((s) => s.running);

  const { nodes, edges } = useMemo(() => {
    const views = deriveNodeViews(run, running);
    const states = deriveEdgeStates(views);
    const nodes: Node<CanvasNodeData>[] = NODES.map((def) => ({
      id: def.id, type: def.kind === "human" ? "human" : "agent", position: position(def),
      data: { def, view: views[def.id] }, draggable: false, selectable: false,
      // Initial size lets fitView frame the graph before React Flow has measured the DOM nodes.
      initialWidth: def.kind === "human" ? 210 : 200, initialHeight: 124,
    }));
    const edges: Edge<CanvasEdgeData>[] = EDGES.map((e) => ({
      id: e.id, source: e.source, target: e.target, type: "cp", sourceHandle: e.sourceHandle,
      targetHandle: e.targetHandle, data: { state: states[e.id], alt: e.alt },
    }));
    return { nodes, edges };
  }, [run, running]);

  // v13: a numeric padding means pixels, so use a percentage. On phones keep text readable (pan, don't shrink).
  const onInit = (i: ReactFlowInstance<Node<CanvasNodeData>, Edge<CanvasEdgeData>>) => {
    const fit = (duration: number) => void i.fitView({ padding: "5%" as const, duration, minZoom: window.innerWidth < 700 ? 0.55 : 0.3 });
    fit(0);
    onReady?.(() => fit(200));
  };

  return (
    <div className="h-[520px] w-full sm:h-[620px]" data-testid="canvas">
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} onInit={onInit}
        minZoom={0.3} maxZoom={1.5} nodesDraggable={false}
        nodesConnectable={false} elementsSelectable={false} proOptions={{ hideAttribution: false }}>
        <Background variant={BackgroundVariant.Dots} gap={20} size={1.4} color="var(--dot)" />
      </ReactFlow>
    </div>
  );
}
