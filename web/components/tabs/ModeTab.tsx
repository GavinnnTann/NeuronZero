"use client";
// What every mode's tab shares: it ticks its engine while open, at the
// page's pace; the sidebar holds the mode's controls over the relay
// neuron's panel; the main area is the mode's 2D scene.
import type { ReactNode } from "react";
import NeuronPanel from "@/components/NeuronPanel";
import type { Source } from "@/components/Shell";
import { type Engine, useTicker, useVersion } from "@/lib/modes/engine";

export interface TabProps<E extends Engine> {
  engine: E;
  speed: number;
  frozen: boolean;
  source: Source;
  remote: ((key: string) => void) | null; // the CYD's keys, on the relay board
}

type Remote = TabProps<Engine>["remote"];

// A button: on the relay board it presses the CYD's (a serial-monitor
// key); otherwise it acts here.
export const act = (remote: Remote, key: string, here: () => void) => () => {
  if (!remote) here();
  else if (key) remote(key);
};

// A setting the CYD steps through with one key: pressed until it lands.
export function cycle(remote: Remote, key: string, from: number, to: number, count: number, here: () => void) {
  if (!remote) return here();
  for (let i = 0; i < (to - from + count) % count; i++) remote(key);
}

// Tick and re-render. On the relay board the CYD runs the screen itself.
export function useMode(engine: Engine, { speed, frozen, source }: { speed: number; frozen: boolean; source: Source }) {
  useTicker(engine, speed, frozen || source === "relay");
  return useVersion(engine);
}

interface Props {
  engine: Engine;
  source: Source;
  frozen: boolean;
  lede: string;
  note: string; // the CYD's banner line
  children: ReactNode; // the controls
  scene: ReactNode;
  below?: ReactNode; // under the scene
}

export function ModeTab({ engine, source, frozen, lede, note, children, scene, below }: Props) {
  return (
    <>
      <aside className="side">
        <p className="lede">{lede}</p>
        {children}
        <p className="banner">{frozen ? "frozen - the relays hold" : note}</p>
        <NeuronPanel relay={engine.relay} labels={engine.labels} />
        {source === "relay" && (
          <p className="note">
            On the relay board the CYD runs this screen and the tab follows it; the buttons here press the CYD&apos;s.
            Drawing and taps on the board are the CYD&apos;s own.
          </p>
        )}
      </aside>
      <section className={`main ${below ? "split" : ""}`}>
        {scene}
        {below}
      </section>
    </>
  );
}
