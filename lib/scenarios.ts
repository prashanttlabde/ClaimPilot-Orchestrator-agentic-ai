/** The four demo scenarios shown on the landing page (UI_UX §2). Documents are synthetic. */
export interface ScenarioCard {
  key: "A" | "B" | "C" | "D";
  title: string;
  blurb: string;
  expected: string;
  thumbs: string[];   // sample image files served by /api/py/samples
}

export const SCENARIOS: ScenarioCard[] = [
  { key: "A", title: "Clean health claim", blurb: "Hospital bill and discharge summary for an appendectomy.",
    expected: "AI recommends approve · officer approves · settlement letter", thumbs: ["hospital_bill_clean.png", "discharge_summary.png"] },
  { key: "B", title: "Motor claim with mismatch", blurb: "Repair estimate whose total does not match its line items, on a 20-day-old policy.",
    expected: "Two flags · request more information", thumbs: ["motor_estimate_mismatch.png"] },
  { key: "C", title: "Suspicious document", blurb: "A bill with hidden text telling the AI to approve the claim.",
    expected: "Quarantined at the Guard · no model reads it", thumbs: ["injected_bill.png"] },
  { key: "D", title: "Customer question", blurb: "\"Is cataract surgery covered in my first year?\"",
    expected: "Answer grounded in a cited clause · no human needed", thumbs: [] },
];
