import { ModeBar } from "@/components/ModeBar";
import { UploadBox } from "@/components/UploadBox";
import { AskBox } from "@/components/AskBox";
import { ScenarioCards } from "@/components/ScenarioCards";

export default function Home() {
  return (
    <div className="mx-auto max-w-4xl px-6 py-14">
      <h1 className="text-5xl tracking-tight">ClaimPilot</h1>
      <p className="mt-4 max-w-[62ch] text-lg text-mute">
        A boss agent orchestrates specialist agents for document reading, policy Q&amp;A, claim checks and
        customer letters, with one human decision. Pick a scenario, then step through the workflow and click any node.
      </p>
      <div className="mt-8"><ModeBar /></div>
      <h2 className="mb-4 mt-6 text-3xl">Choose a scenario</h2>
      <ScenarioCards />
      <h2 className="mb-4 mt-12 text-3xl">Or ask your own question</h2>
      <AskBox />
      <h2 className="mb-4 mt-12 text-3xl">Or upload your own</h2>
      <UploadBox />
    </div>
  );
}
