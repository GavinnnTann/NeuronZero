"use client";
// The uncut runs on the overview: three small tabs side by side, and one
// player under them with a few lines beside it, so the page holds one
// video at a time.
import Link from "next/link";
import { useState } from "react";
import { pic, type PicName } from "@/lib/site/images";
import { VIDEOS, type VideoSlot } from "@/lib/site/videos";
import Video from "./Video";
import s from "./uncut.module.css";

const RUNS: { slot: VideoSlot; name: string; title: string; poster: PicName; text: string; lab: string }[] = [
  {
    slot: "relays",
    name: "CNN",
    title: "NeuronZero CNN digit recognition full run",
    poster: "side",
    text: "A handwritten digit, read by a small convolutional network that puts about 1,100 questions to the one neuron, one after another.",
    lab: "cnn",
  },
  {
    slot: "snake",
    name: "Snake",
    title: "NeuronZero Snake full run",
    poster: "twin-snake",
    text: "For each move the neuron weighs safe, gain and tidy for left, straight and right: two questions a move.",
    lab: "snake",
  },
  {
    slot: "flappy",
    name: "Flappy Bird",
    title: "NeuronZero Flappy Bird full run",
    poster: "twin-flappy",
    text: "Each frame, nine facts about the bird and the pipe ahead go in, and MATCH is a flap.",
    lab: "flappy",
  },
];

export default function UncutRuns({ className }: { className?: string }) {
  const runs = RUNS.filter((r) => VIDEOS[r.slot]);
  const [on, setOn] = useState(0);
  if (!runs.length) return null;
  const run = runs[on];
  return (
    <section className={`${s.uncut} ${className ?? ""}`} aria-labelledby="uncut-h">
      <h2 id="uncut-h" className={s.head}>
        See it run, uncut
      </h2>
      <div className={s.tabs} role="tablist" aria-labelledby="uncut-h">
        {runs.map((r, i) => {
          const p = pic(r.poster);
          return (
            <button
              key={r.slot}
              type="button"
              role="tab"
              id={`uncut-tab-${r.slot}`}
              aria-selected={i === on}
              aria-controls="uncut-panel"
              tabIndex={i === on ? 0 : -1}
              className={s.tab}
              onClick={() => setOn(i)}
              onKeyDown={(e) => {
                const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
                if (!step) return;
                const next = (on + step + runs.length) % runs.length;
                setOn(next);
                document.getElementById(`uncut-tab-${runs[next].slot}`)?.focus();
              }}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={p.small} width={p.w} height={p.h} alt="" loading="lazy" decoding="async" />
              <span className={s.tabName}>{r.name}</span>
            </button>
          );
        })}
      </div>
      <div className={s.panel} role="tabpanel" id="uncut-panel" aria-labelledby={`uncut-tab-${run.slot}`}>
        <Video key={run.slot} slot={run.slot} title={run.title} poster={run.poster} />
        <div className={`prose ${s.text}`}>
          <h3>{run.name}</h3>
          <p>{run.text}</p>
          <p>
            <Link href={`/lab?tab=${run.lab}`}>Try it in the lab</Link>
          </p>
        </div>
      </div>
    </section>
  );
}
