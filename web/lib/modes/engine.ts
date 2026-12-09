// A mode as the CYD runs it, one step at a time: each step asks the relay
// neuron what that screen would ask it (cyd/src/main.cpp) and says how long
// the step takes on the bench - the board's own time plus the pause the
// CYD leaves so it can be followed. The page ticks the active mode at that
// pace, times the speed setting; frozen, it holds where it is.
import { useEffect, useRef, useState } from "react";
import { Relay } from "../cyd/neuron.ts";

export interface Engine {
  relay: Relay;
  version: number;
  labels: string[]; // the nine inputs' names, in relay order
  // One step: the ms it takes at x1, or null when there is nothing to do.
  tick(): number | null;
  // The CYD running this screen itself says what it is doing: a !G line.
  live?(words: string[]): void;
}

export abstract class Base implements Engine {
  relay = new Relay();
  version = 0;
  abstract labels: string[];
  abstract tick(): number | null;

  changed() {
    this.version++;
  }

  // Settings from the page: set, and redrawn.
  set(patch: Partial<this>) {
    Object.assign(this, patch);
    this.changed();
  }
}

// Tick `engine` while the tab is open: at the pace its steps ask for over
// `speed` (0: as fast as the page can draw), holding while `frozen`.
export function useTicker(engine: Engine, speed: number, frozen: boolean) {
  useEffect(() => {
    if (frozen) return;
    let timer: ReturnType<typeof setTimeout>;
    let live = true;
    const run = () => {
      if (!live) return;
      if (speed === 0) {
        const until = performance.now() + 10;
        let ms: number | null = 0;
        while (performance.now() < until && (ms = engine.tick()) !== null);
        timer = setTimeout(run, ms === null ? 100 : 0);
        return;
      }
      const ms = engine.tick();
      timer = setTimeout(run, ms === null ? 100 : ms / speed);
    };
    timer = setTimeout(run, 0);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [engine, speed, frozen]);
}

// Re-render when the engine or its relay moves, at most every `ms`.
export function useVersion(engine: Engine, ms = 80): number {
  const [, set] = useState(0);
  const seen = useRef(-1);
  useEffect(() => {
    const t = setInterval(() => {
      const v = engine.version + engine.relay.version;
      if (v !== seen.current) {
        seen.current = v;
        set(v);
      }
    }, ms);
    return () => clearInterval(t);
  }, [engine, ms]);
  return engine.version + engine.relay.version;
}

export const randomSeed = () => (Math.random() * 2 ** 32) >>> 0;
