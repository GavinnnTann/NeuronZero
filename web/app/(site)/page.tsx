import Link from "next/link";
import { Stats } from "@/components/site/Chapter";
import { Figure } from "@/components/site/Figure";
import Playground from "@/components/site/Playground";
import Video from "@/components/site/Video";
import s from "@/components/site/overview.module.css";
import { pic, type PicName } from "@/lib/site/images";
import { labHref, TABS, type Tab } from "@/lib/screens";

// The five builds, in the order they were made.
// pos aims the thumbnail's crop at the part worth seeing.
const BUILDS: { href: string; name: string; tool: string; pic: PicName; clear?: boolean; pos?: string; result: string }[] = [
  { href: "/software", name: "Software", tool: "PyTorch", pic: "twin-zero", pos: "30% 45%", result: "The reference: ten digit detectors, game pilots and a CNN, trained on MNIST and checked on all 512 inputs." },
  { href: "/circuit", name: "Circuit", tool: "LTspice", pic: "ltspice-wave-0", pos: "40% 55%", result: "Simulated coil by coil before the board was built: 20 programs right on all 512 inputs." },
  { href: "/relays", name: "Relays", tool: "The board", pic: "top", result: "Nineteen relays, reprogrammed over I²C: 93 of 100 MNIST digits through a 12 × 12 CNN." },
  { href: "/fpga", name: "FPGA", tool: "Verilog on a CMOD A7", pic: "twin-fpga", pos: "50% 40%", result: "The neuron's RTL, 512 of 512 on the board; and a stand-in for the whole relay board." },
  { href: "/chip", name: "Chip", tool: "AMS 0.35 µm CMOS", pic: "chip-3d", clear: true, result: "Ten neurons behind I²C, timing met at 50 MHz, LVS clean. Designed to GDS, not fabricated." },
];

// What each of the touchscreen's screens does, in the lab.
const SCREENS: Record<Tab, string> = {
  cnn: "A relay CNN reads your drawing: about 1,100 questions to one neuron",
  scan: "Ten digit programs take turns on the pots, then settle ties head to head",
  pixels: "One digit's detector, on the drawing's 3x3 pixels",
  features: "The same detector, on nine measurements of the drawing",
  snake: "The neuron plays Snake: two questions a move",
  flappy: "The neuron plays Flappy Bird: nine facts a frame, MATCH is a flap",
  life: "Conway's Game of Life, every cell of every generation a question",
  conv: "Four 3x3 edge kernels slid over your drawing",
  learn: "The perceptron rule, learning on the board from its own mistakes",
  xor: "XOR from one neuron run three times, which one neuron alone cannot do",
  ttt: "Noughts and crosses against the neuron",
  four: "Four in a row against the neuron",
  maze: "A maze the neuron floods cell by cell, then walks back",
};

export default function Overview() {
  return (
    <>
      <section className={`wrap ${s.hero}`} aria-labelledby="hero-h">
        <div className={s.heroText}>
          <h1 id="hero-h">One artificial neuron, built five ways</h1>
          <p className="lede">
            From clicking relays to a CMOS chip. NeuronZero takes the smallest piece of a neural network, a single neuron with nine binary inputs,
            nine weights, a bias and a threshold, and builds it in every substrate along the way: a PyTorch model, an LTspice circuit, a board of
            nineteen relays, Verilog on an FPGA, and a ten-neuron CMOS chip.
          </p>
          <div className={s.ctas}>
            <Link href="/lab" className="btn btn-primary">
              Open the lab
            </Link>
            <Link href="/relays" className="btn btn-secondary">
              See the relay board
            </Link>
          </div>
          <p className={s.check}>Each version is checked against the same truth table: all 512 possible inputs.</p>
        </div>
        <div className={s.heroDemo}>
          <Playground />
        </div>
      </section>

      <Video slot="overview" title="We Built a Neuron Out of 19 Relays. It Reads Handwriting" poster="front" className={`wrap ${s.video}`}>
        The project in two minutes: a neuron built from 19 relays, reading handwriting one weighted sum at a time.
      </Video>

      <section className={`wrap ${s.board}`} aria-labelledby="board-h">
        <Figure name="front" priority sizes="(max-width: 860px) 100vw, 700px" className={s.boardPhoto} />
        <div className={`prose ${s.boardText}`}>
          <h2 id="board-h">A deliberate decelerator</h2>
          <p>
            The relay board&apos;s weights sit on digital potentiometers, so a touchscreen host can reprogram it over I²C, and every multiply-and-add
            can be seen in its lamps and heard in its clicks. Asked one weighted sum at a time, the same neuron runs a whole convolutional network.
          </p>
          <p>
            Doing the same work this slowly shows what silicon hides. A relay decision takes about 1.8 million times as long as the chip&apos;s and
            about 2 billion times the energy, and the relays&apos; analog threshold drifts and needs time to settle. The chip&apos;s threshold is a
            digital sign bit, so it does neither. <Link href="/results">Compare the five builds</Link>.
          </p>
        </div>
        <div className={s.boardStats}>
          <Stats
            items={[
              { value: "93 of 100", label: "handwritten digits read on the relays", from: "measured, 3 November" },
              { value: "35 ms", label: "a decision on the relays; 20 ns on the chip", from: "measured; Spectre" },
              { value: "19 relays", label: "three digital pots, a comparator and 113 parts in all", from: "the parts list" },
            ]}
          />
        </div>
      </section>

      <section className={`wrap ${s.builds}`} aria-labelledby="builds-h">
        <div className={s.buildsHead}>
          <h2 id="builds-h">Five builds, one truth table</h2>
          <p>
            The same decision, <span className={s.formula}>w · x + b &gt; 0</span> on nine bits, made five times over. Each build was checked against
            the one before it, down to the extracted transistors.
          </p>
        </div>
        <ol className={s.path}>
          {BUILDS.map((b) => {
            const p = pic(b.pic);
            return (
              <li key={b.href}>
                <Link href={b.href} className={s.build}>
                  <span className={`${s.buildPic} ${b.clear ? s.buildClear : ""}`}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={p.small} width={p.sw} height={p.sh} alt="" loading="lazy" decoding="async" style={b.pos ? { objectPosition: b.pos } : undefined} />
                  </span>
                  <span className={s.buildName}>
                    {b.name} <span>{b.tool}</span>
                  </span>
                  <span className={s.buildResult}>{b.result}</span>
                </Link>
              </li>
            );
          })}
        </ol>
      </section>

      <section className={`wrap ${s.lab}`} aria-labelledby="lab-h">
        <div className={s.labHead}>
          <h2 id="lab-h">Every screen, in your browser</h2>
          <div className="prose">
            <p>
              The board&apos;s touchscreen runs thirteen screens. The lab runs each one as the touchscreen does, question by question, answered by the
              model or by a simulated board whose threshold drifts as the real one&apos;s does.
            </p>
            <p>
              Have the board? Plug its touchscreen in by USB and the lab follows the real relays over Web Serial, in Chrome or Edge.{" "}
              <Link href={labHref(undefined, "relay")}>Connect the board</Link>.
            </p>
          </div>
        </div>
        <ul className={s.screens}>
          {TABS.map(([id, name]) => {
            const shot = pic(`lab-${id}` as PicName);
            return (
              <li key={id}>
                <Link href={labHref(id)} className={s.screen}>
                  <span className={s.screenShot}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={id === "cnn" ? shot.src : shot.small} width={shot.w} height={shot.h} alt="" loading="lazy" decoding="async" />
                  </span>
                  <span className={s.screenName}>{name}</span>
                  <span className={s.screenText}>{SCREENS[id]}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      </section>

    </>
  );
}
