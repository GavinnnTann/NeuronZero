"use client";
// The CNN tab: draw a digit and watch the relay CNN read it, every layer
// lighting as its questions are answered - by the model, a simulated board,
// or the relay board through the CYD (the link is the shell's). A reading
// the CYD makes on its own CNN screen plays here too, question by question.
import dynamic from "next/dynamic";
import { type RefObject, useCallback, useEffect, useRef, useState } from "react";
import DrawPad from "@/components/DrawPad";
import Maps from "@/components/Maps";
import { type Ask, gridFromRows, type Net, nodeSteps, parseNet, run } from "@/lib/net";
import { Scene, type View } from "@/lib/scene";
import { gridOf, type Stroke } from "@/lib/sensor";
import type { RelayLink } from "@/lib/serial";
import { type BoardModel, modelBoard, Pace, simulatedBoard, Stopped } from "@/lib/sources";
import type { Source } from "./Shell";

const Stack = dynamic(() => import("@/components/Stack"), { ssr: false });

interface Entry {
  name: string;
  title: string;
  note: string;
  grid: number;
  accuracy: number;
  questions: number;
  seconds: number;
}
interface Samples {
  digits: { label: number; rows: string[] }[];
}

const getJson = async <T,>(path: string): Promise<T> => (await fetch(path)).json();

// The CYD's own readings (!N !C !E), handed over as they come, or kept
// until this tab is up to take them.
export interface CnnFeed {
  take: ((tag: string, words: string[]) => void) | null;
  waiting: [string, string[]][];
}

interface Props {
  source: Source;
  link: RelayLink | null;
  board: BoardModel | null;
  speed: number;
  frozen: boolean;
  feed: RefObject<CnnFeed>;
  remote: ((key: string) => void) | null; // the CYD's keys, on the relay board
  cydNets: { names: string[]; chosen: string } | null; // the networks the CYD carries, and its choice
}

// One of the CYD's questions, as the scene takes them.
function applyCyd(net: Net, scene: Scene, words: string[]) {
  const [kind, li, index, y, x, bits, b, asked, answer] = words.map(Number);
  const lay = kind === 0 ? net.convs[li] : kind === 1 ? net.denses[li] : net.readout;
  const ne = lay?.neurons[index];
  if (!ne) return;
  scene.apply({ kind: lay.kind, layer: lay.name, li, index, bits, b, answer: answer === 1, asked: asked === 1, y, x, z: nodeSteps(ne, bits, b) });
}

export default function CnnTab({ source, link, board, speed, frozen, feed, remote, cydNets }: Props) {
  const scene = useRef(new Scene()).current;
  const pace = useRef(new Pace()).current;
  const [index, setIndex] = useState<Entry[]>([]);
  const [netName, setNetName] = useState("");
  const [net, setNet] = useState<Net | null>(null);
  const [strokes, setStrokes] = useState<Stroke[]>([]);
  const [sample, setSample] = useState<{ grid: Uint8Array; label: number } | null>(null);
  const [view, setView] = useState<View>("sums");
  const [corrected, setCorrected] = useState(true);
  const [running, setRunning] = useState(false);
  const [answer, setAnswer] = useState<string>("");
  const [, setTick] = useState(0);
  const [cydReading, setCydReading] = useState(false);
  const started = useRef(0);
  const samples = useRef(new Map<number, Samples>());
  // The CYD's reading: its network, its grid, and what came before the
  // network was loaded here.
  const mirror = useRef<{ name: string; grid: Uint8Array | null; queue: string[][] }>({ name: "", grid: null, queue: [] });

  useEffect(() => {
    getJson<Entry[]>("/models/index.json").then((list) => {
      setIndex(list);
      setNetName((name) => name || list[0].name); // the CYD's, if it got here first
    });
  }, []);

  // A new network: the drawing goes onto its grid.
  useEffect(() => {
    if (!netName) return;
    let live = true;
    getJson<Parameters<typeof parseNet>[1]>(`/models/${netName}.json`).then((json) => {
      if (!live) return;
      const n = parseNet(netName, json);
      setCorrected(!netName.endsWith("_measured"));
      const m = mirror.current;
      if (m.name === netName && m.grid) {
        // the CYD's reading, from its first question
        scene.reset(n, m.grid);
        for (const [tag, ...words] of m.queue) {
          if (tag === "C") applyCyd(n, scene, words);
          else if (Number(words[0]) >= 0) scene.finish(Number(words[0])); // E: the digit
        }
        m.queue = [];
      } else {
        setSample(null);
        scene.reset(n, strokes.length ? gridOf(strokes, n.grid) : new Uint8Array(n.grid * n.grid));
        setAnswer("");
      }
      setNet(n);
    });
    return () => {
      live = false;
    };
    // the strokes are read once, when the network changes
  }, [netName, scene]);

  useEffect(() => {
    pace.speed = speed;
  }, [pace, speed]);

  // Frozen: the reading holds between questions, the relays as they are.
  useEffect(() => {
    pace.held = frozen;
    if (link) link.held = frozen;
  }, [pace, link, frozen]);

  // The numbers under the answer, a few times a second while it reads.
  useEffect(() => {
    if (!running && !cydReading) return;
    const t = setInterval(() => setTick((v) => v + 1), 150);
    return () => clearInterval(t);
  }, [running, cydReading]);

  const entry = index.find((e) => e.name === netName);

  const onStroke = useCallback(
    (s: Stroke[]) => {
      if (!net) return;
      setStrokes(s);
      setSample(null);
      setAnswer("");
      scene.reset(net, gridOf(s, net.grid));
    },
    [net, scene],
  );

  const clear = () => {
    if (!net) return;
    setStrokes([]);
    setSample(null);
    setAnswer("");
    scene.reset(net, new Uint8Array(net.grid * net.grid));
  };

  const mnist = async () => {
    if (!net) return;
    let set = samples.current.get(net.grid);
    if (!set) {
      set = await getJson<Samples>(`/mnist_${net.grid}.json`);
      samples.current.set(net.grid, set);
    }
    const pick = set.digits[Math.floor(Math.random() * set.digits.length)];
    const grid = gridFromRows(pick.rows, net.grid);
    setStrokes([]);
    setSample({ grid, label: pick.label });
    setAnswer("");
    scene.reset(net, grid);
  };

  // A reading of what is on the pad. One drawn on the CYD (`cyd`) has the
  // CYD's screen follow it: how many questions so far, then the digit.
  const readGrid = async (cyd: RelayLink | null) => {
    if (!net || running || !scene.grid.some((v) => v) || (source === "relay" && !link)) {
      cyd?.tell("A -1");
      return;
    }
    const grid = scene.grid;
    scene.reset(net, grid);
    setAnswer("");
    setRunning(true);
    started.current = performance.now();
    cyd?.tell("P 0");
    const progress = cyd ? setInterval(() => cyd.tell(`P ${scene.asked}`), 1000) : undefined;
    let digit = -1;
    try {
      let ask: Ask;
      if (source === "relay" && link) {
        const ok = await link.begin(10_000);
        if (!ok) throw new Error("the CYD has no relay board");
        link.stopped = false;
        link.asked = link.disagreed = 0; // counted for this reading
        ask = link.ask(corrected ? board : null);
      } else {
        pace.stopped = false;
        ask = source === "sim" && board ? simulatedBoard(board, pace, corrected) : modelBoard(pace);
      }
      const r = await run(net, grid, ask, (q) => scene.apply(q));
      scene.finish(r.digit);
      setAnswer(String(r.digit));
      digit = r.digit;
    } catch (e) {
      setAnswer(e instanceof Stopped ? "stopped" : `error: ${(e as Error).message}`);
    } finally {
      clearInterval(progress);
      cyd?.tell(`P ${scene.asked}`);
      // Every reading on the relays ends with ?A, so the CYD parks the board;
      // only one drawn there shows on its screen.
      (cyd ?? (source === "relay" ? link : null))?.tell(`A ${digit}`);
      setRunning(false);
    }
  };
  const read = () => readGrid(null);

  // The CYD reading on its own CNN screen: !N its network and grid, !C
  // each question, !E the digit.
  const take = (tag: string, words: string[]) => {
    const m = mirror.current;
    if (tag === "N") {
      const [name, , cells] = words;
      m.name = name;
      m.grid = Uint8Array.from(cells ?? "", (c) => (c === "1" ? 1 : 0));
      m.queue = [];
      setStrokes([]);
      setSample({ grid: m.grid, label: -1 });
      setCydReading(true);
      started.current = performance.now();
      if (index.length && !index.some((e) => e.name === name)) {
        setAnswer(`error: the CYD runs ${name}, which this page doesn't have (cnn/web_export.py)`);
      } else if (net?.name === name) {
        scene.reset(net, m.grid);
        setAnswer("");
      } else {
        setAnswer("");
        setNetName(name); // its reading starts once the network is here
      }
    } else if (!net || net.name !== m.name) {
      m.queue.push([tag, ...words]); // until its network is here
    } else if (tag === "C") {
      applyCyd(net, scene, words);
    } else if (tag === "E" && Number(words[0]) >= 0) {
      scene.finish(Number(words[0]));
    }
    if (tag === "E") {
      const digit = Number(words[0]);
      setAnswer(digit >= 0 ? String(digit) : "stopped");
      setCydReading(false);
    }
  };
  const linkNow = useRef(link);
  useEffect(() => {
    feed.current.take = take;
    linkNow.current = link;
  });
  useEffect(() => {
    const f = feed.current;
    for (const [tag, words] of f.waiting.splice(0)) f.take?.(tag, words);
    return () => {
      f.take = null;
      pace.stopped = true; // leaving the tab ends a reading
      if (linkNow.current) linkNow.current.stopped = true;
    };
  }, [feed, pace]);

  const stop = () => {
    pace.stopped = true;
    if (link) link.stopped = true;
  };

  const cur = scene.cursor;
  const where = !net || !cur ? "" : cur.kind === "conv"
    ? `${net.convs[cur.li].name}: pass ${cur.index + 1} of ${net.convs[cur.li].neurons.length}`
    : cur.kind === "dense"
      ? `${net.denses[cur.li].name}: neuron ${cur.index + 1} of ${net.denses[cur.li].neurons.length}`
      : "readout: raising the bar";
  const seconds = source === "relay" && (running || answer)
    ? (performance.now() - started.current) / 1000
    : scene.clock.ms / 1000;
  const hasInk = scene.grid.some((v) => v);
  const cydHas = !cydNets || cydNets.names.includes(netName);
  const waiting = cydReading ? (frozen ? "frozen, on the CYD" : "the CYD is reading...") : running ? (frozen ? "frozen" : "reading...")
    : !hasInk ? "draw a digit" : source === "relay" && !link ? "connect the CYD" : "press Read";

  return (
    <>
      <aside className="side">
        <p className="lede">Every cell is one question to one relay neuron.</p>
        <DrawPad size={236} strokes={strokes} sample={sample?.grid ?? null} grid={net?.grid ?? 24}
          disabled={running} onStroke={onStroke} />
        <div className="buttons">
          {running ? (
            <button className="primary" onClick={stop}>Stop</button>
          ) : (
            <button className="primary" onClick={read} disabled={!hasInk || (source === "relay" && !link)}>Read</button>
          )}
          <button onClick={clear} disabled={running}>Clear</button>
          <button onClick={mnist} disabled={running}>MNIST digit</button>
        </div>
        {remote && (
          <div className="buttons">
            <span className="note">On the CYD:</span>
            <button disabled={!cydHas}
              title={cydHas ? "GO on the CYD's CNN screen: it reads its own drawing with this network"
                : `the CYD carries ${cydNets?.names.join(", ") || "its own networks"}, not this one`}
              onClick={() => {
                link?.tell(`N ${netName}`); // the CYD runs the network chosen here
                remote("g");
              }}>GO</button>
            <button onClick={() => remote("n")} title="CLR on the CYD">CLR</button>
            {!cydHas && <span className="note">the CYD doesn&apos;t carry this network</span>}
          </div>
        )}

        <div className="answer">
          {/^\d$/.test(answer) ? <>it&apos;s a <b>{answer}</b></> : answer.startsWith("error")
            ? <span className="err">{answer}</span>
            : answer || waiting}
          {sample && sample.label >= 0 && <small>drawn: {sample.label}</small>}
        </div>
        <p className="stats">
          {where && <>{where}<br /></>}
          {scene.asked.toLocaleString()} questions, {seconds.toFixed(1)} s {source === "relay" ? "on the relays" : "of board time"}
          {link && source === "relay" && link.asked > 0 && <><br />{link.disagreed} of {link.asked} answers off the model</>}
        </p>
        {entry && (
          <p className="note">
            {(entry.accuracy * 100).toFixed(1)}% of MNIST, about {Math.round(entry.seconds)} s a digit on the
            board. {entry.note}.
          </p>
        )}
      </aside>

      <section className="main">
        <div className="toolbar">
          <label className="field">
            <span>Network</span>
            <select value={netName} disabled={running || cydReading} onChange={(e) => {
              setNetName(e.target.value);
              if (remote && cydNets?.names.includes(e.target.value)) link?.tell(`N ${e.target.value}`);
            }}>
              {index.map((e) => (
                <option key={e.name} value={e.name}>
                  {e.title}
                </option>
              ))}
            </select>
          </label>
          <div className="field">
            <span>Cells show</span>
            <div className="toggle" role="group" aria-label="What the cells show">
              <button className={view === "sums" ? "on" : ""} title="the node each question summed"
                onClick={() => setView("sums")}>sums</button>
              <button className={view === "answers" ? "on" : ""} title="MATCH, pooled"
                onClick={() => setView("answers")}>answers</button>
            </div>
          </div>
          {source !== "model" && (
            <label className="drift">
              <input type="checkbox" checked={corrected} disabled={running}
                onChange={(e) => setCorrected(e.target.checked)} /> correct the board&apos;s drift
            </label>
          )}
        </div>

        <div className="views">
          {net && <Stack key={net.name} scene={scene} view={view} />}
          <Maps scene={scene} view={view} />
        </div>
      </section>
    </>
  );
}
