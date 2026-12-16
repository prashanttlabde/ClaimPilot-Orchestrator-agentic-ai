/**
 * Live / Replay choice for the home page (UI_UX §1.5: every screen works in Replay and says so).
 * The server reports whether live quota is healthy; with no explicit choice from the visitor,
 * Replay is switched on automatically when it is not, so a demo never dies on a 429.
 */
import { create } from "zustand";
import { api } from "./api";

export interface Recording { run_id: string; scenario: string; status: string; claim_no: string; steps: number }
const KEY = "cp-replay";

interface ModeStore {
  loaded: boolean;
  liveAvailable: boolean;
  recordings: Recording[];
  replay: boolean;
  explicit: boolean;               // the visitor chose; do not override with the quota check
  init: () => Promise<void>;
  setReplay: (on: boolean) => void;
}

export const useModeStore = create<ModeStore>((set, get) => ({
  loaded: false, liveAvailable: true, recordings: [], replay: false, explicit: false,
  async init() {
    if (get().loaded) return;
    const stored = typeof localStorage !== "undefined" ? localStorage.getItem(KEY) : null;
    const query = typeof location !== "undefined" ? new URLSearchParams(location.search).get("replay") : null;
    const choice = query === "1" ? "1" : stored;
    try {
      const s = await api.recordings();
      set({ loaded: true, liveAvailable: s.live_available, recordings: s.recordings,
            replay: choice !== null ? choice === "1" : !s.live_available, explicit: choice !== null });
    } catch {
      set({ loaded: true, replay: choice === "1", explicit: choice !== null });     // API down: leave live as chosen
    }
  },
  setReplay(on) {
    if (typeof localStorage !== "undefined") localStorage.setItem(KEY, on ? "1" : "0");
    set({ replay: on, explicit: true });
  },
}));

export const recordingFor = (recs: Recording[], scenario: string) => recs.find((r) => r.scenario === scenario) ?? null;
