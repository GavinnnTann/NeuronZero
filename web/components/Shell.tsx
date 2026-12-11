"use client";
// The page: a tab for every screen the CYD has, in its MODE order, and
// what they share - who answers the questions, the pace, the freeze, and
// the link to the CYD. Each mode runs here as the CYD runs it, asking the
// model or a simulated board. On the relay board the CYD runs its screens
// itself and the page follows it - the tab its MODE is on, every question
// it asks, what each screen is doing - and the tabs' buttons press the
// CYD's; the CNN tab can also drive the relays itself.
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import CnnTab, { type CnnFeed } from "@/components/CnnTab";
import { ClassifyTab, ScanTab } from "@/components/tabs/DigitTabs";
import { ConvTab, LearnTab, LifeTab, TttTab, XorTab } from "@/components/tabs/DemoTabs";
import { FlappyTab, SnakeTab } from "@/components/tabs/GameTabs";
import { FourTab, MazeTab } from "@/components/tabs/SearchTabs";
import { boardAnswers, modelAnswers } from "@/lib/cyd/neuron";
import { ConvEngine, LearnEngine, LifeEngine, TttEngine, XorEngine } from "@/lib/modes/demos";
import { ClassifyEngine, ScanEngine } from "@/lib/modes/digits";
import { FlappyEngine, SnakeEngine } from "@/lib/modes/games";
import { FourEngine, MazeEngine } from "@/lib/modes/search";
import { type Source, type Tab, TABS } from "@/lib/screens";
import { RelayLink } from "@/lib/serial";
import type { BoardModel } from "@/lib/sources";

// The CYD's MODE order, and who answers, live in lib/screens.ts: the
// project's pages link into the lab by them.
export { TABS };
export type { Source, Tab };

const SOURCES: [Source, string, string][] = [
  ["model", "model", "the neuron's arithmetic, as the board should answer"],
  ["sim", "simulated board", "the relay board as measured, drift and all"],
  ["relay", "relay board", "the relays themselves, over USB through the CYD"],
];

const SPEEDS: [string, number][] = [
  ["x1, real time", 1],
  ["x4", 4],
  ["x16", 16],
  ["x64", 64],
  ["flat out", 0],
];

// The board's drift as measured: per count of lit inputs, where its
// threshold sits (mu) and how far it wanders (sigma), in steps.
const BOARDS = [
  ["/board_model.json", "1 Nov: drifting about 8.5 steps a lit input"],
  ["/board_model_2026-11-03.json", "3 Nov: about 2.6 steps a lit input"],
] as const;

interface Note {
  tone: "idle" | "busy" | "ok" | "warn" | "error";
  text: string;
}

const UNPLUGGED: Note = { tone: "idle", text: "Plug the CYD in by USB, then connect and pick its port (USB-SERIAL CH340)." };

const boardNote = (l: RelayLink): Note =>
  l.boardOk
    ? { tone: "ok", text: "Connected: the relays answer, and the page follows the CYD's screens." }
    : { tone: "warn", text: "The CYD answers, but no relay board does: power the board, and the CYD finds it within a few seconds." };

// What went wrong while connecting, said as what to do about it.
function connectError(e: unknown): string {
  const err = e as Error;
  switch (err.name) {
    case "NotFoundError":
      return "No port picked. If the list was empty, the CYD isn't plugged in: unplug the J1 5 V wire, plug the CYD into USB, then connect again.";
    case "SecurityError":
      return "The browser blocked serial ports for this page: allow them in the site settings (left of the address), then connect again.";
    case "NetworkError":
    case "InvalidStateError":
      return "The port wouldn't open: something else has it (the Python viewer, a serial monitor, another tab). Close that, then connect again.";
    default:
      return err.message;
  }
}

function makeEngines() {
  return {
    scan: new ScanEngine(),
    pixels: new ClassifyEngine(0),
    features: new ClassifyEngine(1),
    snake: new SnakeEngine(),
    flappy: new FlappyEngine(),
    life: new LifeEngine(),
    conv: new ConvEngine(),
    learn: new LearnEngine(),
    xor: new XorEngine(),
    ttt: new TttEngine(),
    four: new FourEngine(),
    maze: new MazeEngine(),
  };
}
export type Engines = ReturnType<typeof makeEngines>;

export default function Shell() {
  const [tab, setTab] = useState<Tab>("cnn");
  const [source, setSource] = useState<Source>("model");
  const [speed, setSpeed] = useState(4);
  const [frozen, setFrozen] = useState(false);
  const [boardFile, setBoardFile] = useState<string>(BOARDS[0][0]);
  const [board, setBoard] = useState<BoardModel | null>(null);
  const [link, setLink] = useState<RelayLink | null>(null);
  const [linkNote, setLinkNote] = useState<Note>(UNPLUGGED);
  const [log, setLog] = useState<string[]>([]);
  const [noSerial, setNoSerial] = useState<string | null>(null); // known only in the browser
  const engines = useRef<Engines | null>(null);
  engines.current ??= makeEngines();
  const cydScreen = useRef<Tab>("cnn"); // the screen the CYD shows
  const cnnFeed = useRef<CnnFeed>({ take: null, waiting: [] });
  const [cydNets, setCydNets] = useState<{ names: string[]; chosen: string } | null>(null); // the CYD's own CNNs
  const [cydDrift, setCydDrift] = useState<BoardModel | null>(null); // the drift the CYD measured

  useEffect(() => setNoSerial(RelayLink.unsupported()), []);

  // A link can open a screen and say who answers: /lab?tab=snake&source=sim.
  // The project's pages link here that way.
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const t = q.get("tab");
    if (TABS.some(([id]) => id === t)) setTab(t as Tab);
    const s = q.get("source");
    if (SOURCES.some(([id]) => id === s)) setSource(s as Source);
  }, []);

  // ...and the address keeps up with the tabs picked here, so it can be shared.
  const remember = (key: "tab" | "source", value: string) => {
    const q = new URLSearchParams(window.location.search);
    q.set(key, value);
    window.history.replaceState(window.history.state, "", `${window.location.pathname}?${q}`);
  };
  const pickTab = (id: Tab) => {
    setTab(id);
    remember("tab", id);
  };
  const pickSource = (s: Source) => {
    setSource(s);
    remember("source", s);
  };

  useEffect(() => {
    let live = true;
    fetch(boardFile).then(async (r) => live && setBoard(await r.json()));
    return () => {
      live = false;
    };
  }, [boardFile]);

  // Who answers the modes' questions.
  useEffect(() => {
    const answer = source === "sim" && board ? boardAnswers(board) : modelAnswers;
    for (const e of Object.values(engines.current!)) e.relay.answer = answer;
  }, [source, board]);

  // What the CYD tells the page, to the tabs.
  const follow = (l: RelayLink) => {
    l.onMode = (screen) => {
      if (!TABS.some(([id]) => id === screen)) return;
      cydScreen.current = screen as Tab;
      setTab(screen as Tab);
    };
    l.onFreeze = setFrozen;
    l.onQuestion = (codes, bits, match) => {
      const e = engines.current![cydScreen.current as keyof Engines];
      e?.relay.record(codes, bits, match);
    };
    l.onState = (words) => {
      const e = engines.current!;
      const tag = words[0];
      if (tag === "drift") {
        // !G drift fitted a b c rms: the board flips at a * sum + b * lit + c
        const [a, b, c] = words.slice(2, 5).map(Number);
        if (words[1] === "1") setCydDrift({ mu: Array(10).fill(0), sigma: Array(10).fill(1), gain: { a, b, c } });
        return;
      }
      if (tag === "cnnnets") {
        const names = words.slice(2);
        setCydNets({ names, chosen: names[Number(words[1])] ?? "" });
        return;
      }
      const to = tag === "sensed" ? (cydScreen.current === "scan" ? e.scan : e.features)
        : tag.startsWith("scan") ? e.scan
        : tag === "classify" ? (words[1] === "1" ? e.features : e.pixels)
        : tag.startsWith("life") ? e.life
        : tag.startsWith("conv") ? e.conv
        : tag.startsWith("xor") ? e.xor
        : tag.startsWith("maze") ? e.maze
        : (e as Record<string, Engines[keyof Engines]>)[tag];
      to?.live?.(words);
    };
    l.onCnn = (tag, words) => {
      const feed = cnnFeed.current;
      if (feed.take) feed.take(tag, words);
      else if (feed.waiting.length < 20000) feed.waiting.push([tag, words]);
    };
    l.onGone = () => {
      setLink(null);
      setLinkNote({ tone: "error", text: "The CYD went away (unplugged?): plug it back in and connect again." });
    };
  };

  // Development: window.__cyd() puts a port-less link in, and returns a
  // function that feeds it the CYD's lines - a recorded session, replayed.
  useEffect(() => {
    if (process.env.NODE_ENV === "production") return;
    (window as unknown as { __cyd: () => (line: string) => void }).__cyd = () => {
      const l = RelayLink.fake((line) => setLog((v) => [...v.slice(-5), line]));
      follow(l);
      setLink(l);
      setSource("relay");
      setLinkNote(boardNote(l));
      return (line: string) => l.feed(line);
    };
  });

  const connect = async () => {
    setLinkNote({ tone: "busy", text: "Pick the CYD in the browser's list: USB-SERIAL CH340." });
    try {
      const l = await RelayLink.connect(
        (line) => setLog((v) => [...v.slice(-5), line]),
        (text) => setLinkNote({ tone: "busy", text }),
      );
      follow(l);
      setLink(l);
      setLinkNote(boardNote(l));
    } catch (e) {
      setLinkNote({ tone: "error", text: connectError(e) });
    }
  };

  const disconnect = async () => {
    await link?.close();
    setLink(null);
    setLinkNote(UNPLUGGED);
  };

  // What the CYD runs stops, and the board parks.
  const allStop = () => {
    setFrozen(false);
    link?.allStop();
  };

  // On the relay board FREEZE is the CYD's: it says when it has.
  const freeze = () => {
    if (link && source === "relay") link.freeze(!frozen);
    else setFrozen((f) => !f);
  };
  const remote = link && source === "relay" ? (key: string) => link.key(key) : null;

  const e = engines.current;
  const shared = { speed, frozen, source, remote };
  return (
    <main className="app">
      <nav className="top">
        <h1 title="one relay neuron, every screen the CYD has">
          <Link href="/" title="The project: the neuron built five ways">
            Neuron<span>Zero</span>
          </Link>
        </h1>
        <div className="tabs" role="tablist" aria-label="The CYD's screens">
          {TABS.map(([id, name, title]) => (
            <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "on" : ""} title={title}
              onClick={() => pickTab(id)}>{name}</button>
          ))}
        </div>
        <div className="global">
          <div className="toggle" role="group" aria-label="Who answers">
            {SOURCES.map(([s, label, title]) => (
              <button key={s} className={source === s ? "on" : ""} title={title} onClick={() => pickSource(s)}>{label}</button>
            ))}
          </div>
          <select value={speed} aria-label="Speed" title="the pace, against the board's own"
            disabled={source === "relay"} onChange={(ev) => setSpeed(Number(ev.target.value))}>
            {SPEEDS.map(([label, v]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
          <button className={`freeze ${frozen ? "on" : ""}`} onClick={freeze}
            title="hold everything where it is - the relays as they are - to look at a frame">
            {frozen ? "Resume" : "Freeze"}
          </button>
        </div>
      </nav>

      {source !== "model" && (
        <div className={`linkbar ${source === "relay" ? (noSerial ? "error" : linkNote.tone) : ""}`}>
          {source === "sim" && (
            <>
              <span className="status">The relay board as measured on</span>
              <select value={boardFile} onChange={(ev) => setBoardFile(ev.target.value)} aria-label="Which measurement">
                {BOARDS.map(([file, label]) => (
                  <option key={file} value={file}>
                    {label}
                  </option>
                ))}
              </select>
            </>
          )}
          {source === "relay" && noSerial && <span className="status">{noSerial}</span>}
          {source === "relay" && !noSerial && (
            <>
              {link ? (
                <>
                  <button className="stop" onClick={allStop}
                    title="Stop whatever the CYD runs, and park the relays">All stop</button>
                  <button onClick={disconnect}>Disconnect</button>
                </>
              ) : (
                <button className="primary" onClick={connect} disabled={linkNote.tone === "busy"}>Connect the CYD</button>
              )}
              <span className="status">{linkNote.text}</span>
              {log.length > 0 && <span className="lastlog" title={log.join("\n")}>{log[log.length - 1]}</span>}
            </>
          )}
        </div>
      )}

      <div className="body">
        {tab === "cnn" && <CnnTab source={source} link={link} board={source === "relay" && cydDrift ? cydDrift : board} speed={speed} frozen={frozen} feed={cnnFeed} remote={remote} cydNets={cydNets} />}
        {tab === "scan" && <ScanTab engine={e.scan} {...shared} />}
        {tab === "pixels" && <ClassifyTab engine={e.pixels} {...shared} />}
        {tab === "features" && <ClassifyTab engine={e.features} {...shared} />}
        {tab === "snake" && <SnakeTab engine={e.snake} {...shared} />}
        {tab === "flappy" && <FlappyTab engine={e.flappy} {...shared} />}
        {tab === "life" && <LifeTab engine={e.life} {...shared} />}
        {tab === "conv" && <ConvTab engine={e.conv} {...shared} />}
        {tab === "learn" && <LearnTab engine={e.learn} {...shared} />}
        {tab === "xor" && <XorTab engine={e.xor} {...shared} />}
        {tab === "ttt" && <TttTab engine={e.ttt} {...shared} />}
        {tab === "four" && <FourTab engine={e.four} {...shared} />}
        {tab === "maze" && <MazeTab engine={e.maze} {...shared} />}
      </div>
    </main>
  );
}
