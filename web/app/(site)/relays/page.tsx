import type { Metadata } from "next";
import { ChapterHead, ChapterNav, LabLink, LabLinks, Section, Split } from "@/components/site/Chapter";
import { ConfusionChart, DriftChart, SettleChart } from "@/components/site/charts/RelayCharts";
import { Table } from "@/components/site/charts/SmallCharts";
import { Figure, Gallery } from "@/components/site/Figure";
import Video from "@/components/site/Video";
import { RUNS } from "@/lib/site/data";
import { repoFile } from "@/lib/site/chapters";

export const metadata: Metadata = {
  title: "The relay board",
  description: "Nineteen relays, three digital pots and a comparator, reprogrammed over I²C by a touchscreen: the neuron you can watch and hear, and what its flaws say about chips.",
};

export default function Relays() {
  return (
    <>
      <ChapterHead
        title="The relay board"
        lede={
          <>
            The relay board is a deliberate decelerator. Its weights sit on digital potentiometers, so a touchscreen host can reprogram it over I²C,
            and every multiply-and-add can be seen in its lamps and heard in its clicks.
          </>
        }
        stats={[
          { value: "93 of 100", label: "handwritten MNIST digits read by a 12 × 12 CNN on the relays; 92% over four runs", from: "measured, 3 November" },
          { value: "35 ms", label: "a question, 38 ms with a new program, steady over 96,088 questions", from: "measured through the touchscreen" },
          { value: "99.7%", label: "of repeated questions answered the same way in a session", from: "22,218 repeats, measured" },
        ]}
      />

      <section className="wrap" style={{ marginTop: 48 }} aria-label="The board, photographed">
        <Gallery
          label="The relay board, photographed"
          columns={2}
          items={[{ name: "top" }, { name: "side" }, { name: "board" }, { name: "power" }]}
        />
      </section>

      <Video slot="relays" title="NeuronZero CNN digit recognition full run" poster="side" className="wrap gap-top">
        The CNN reading a handwritten digit, uncut: every question to the neuron, start to finish.
      </Video>

      <Section id="how" title="How it is wired">
        <Split aside={<Figure name="pcb-3d" priority />}>
          <p>
            Nineteen Omron G6S-2 relays in three ranks. The touchscreen energises the nine <strong>input relays</strong> through an MCP23017; their
            contacts switch the nine <strong>weight relays</strong>, which join each weight&apos;s potentiometer wiper to the summing node. An LT1716
            comparator against 2.5 V takes the sign, and the <strong>output relay, K10</strong>, lights the lamp and reports MATCH.
          </p>
          <p>
            The touchscreen is a CYD, an ESP32-2432S028R board. You draw a digit, and it walks a CNN through the relays layer by layer,
            drawing each layer as the board answers. It also has screens for games and puzzles, each one decided by the neuron.
          </p>
          <p>
            Bringing the board up found what the simulation could not: two potentiometer channels wired the other way round, which the firmware now
            mirrors, and a threshold that moves.
          </p>
        </Split>
        <div style={{ marginTop: 40 }}>
          <Gallery
            label="The board in Altium"
            columns={2}
            items={[{ name: "altium-schematic", tone: "plate" }, { name: "altium-pcb" }]}
          />
        </div>
      </Section>

      <Section
        id="runs"
        title="A hundred digits, four times"
        intro={
          <p>
            The same 100 MNIST test digits, read by the 12 × 12 CNN on the relays: twice in the afternoon and twice in the evening, after the board
            had been moved and recalibrated. Each reading is about 1,060 questions and 51 seconds. The model alone reads 95 of the 100.
          </p>
        }
      >
        <Split
          even
          aside={<ConfusionChart />}
        >
          <Table
            caption="Four runs of the relay CNN on the same 100 digits"
            head={["Run", "Network", "Read right", "Answers off the model"]}
            rows={RUNS.map((r) => [r.run, r.network, r.right, `${r.off}%`])}
            numeric={[false, false, true, true]}
          />
          <p>
            Correcting for the threshold&apos;s drift took a quarter to a third of the answers off the model back. In the third run the uncorrected
            network lost five digits it had read in the first, from about the same share of answers off the model: which answers go wrong matters
            more than how many.
          </p>
          <p>
            Within a session the board is deterministic: twenty digits read five times each, in shuffled order, read the same every time.
          </p>
        </Split>
      </Section>

      <Section
        id="settling"
        title="What made it wrong was time"
        intro={
          <>
            <p>
              The board never said yes far below its threshold. It said no far above it, on the same questions again and again, when many inputs had
              just switched: with seven to nine lit, up to 534 mA of coil current disturbs the analog side, and the board is still settling when the
              touchscreen reads MATCH.
            </p>
            <p>
              Waiting longer for every question fixes it, at a price. Trusting a yes at once and reading a no again later fixes it for less: the
              same trade a chip makes when it samples a slow path twice.
            </p>
          </>
        }
      >
        <SettleChart />
      </Section>

      <Section
        id="drift"
        title="And the threshold drifts"
        intro={
          <p>
            Even with the inputs held still, the point where the board starts saying yes rises with the number of inputs lit, and it moved between
            days: about 8.5 steps an input on 1 November, 2.6 on 3 November. The touchscreen now measures it at boot, in about 410 questions, and the
            CNN corrects each question&apos;s bias by it.
          </p>
        }
      >
        <DriftChart />
        <LabLinks>
          <LabLink tab="cnn" source="sim" title="Run the CNN on a simulated board">
            The lab&apos;s simulated board draws its answers from these drift measurements, so it misses the way the relays do.
          </LabLink>
          <LabLink source="relay" title="Have the board? Connect it">
            Plug the touchscreen in by USB and open the lab in Chrome or Edge: the page follows the real relays over Web Serial.
          </LabLink>
        </LabLinks>
        <p className="small" style={{ marginTop: 24, color: "var(--dim)" }}>
          The whole study: <a className="inline" href={repoFile("docs/repeatability_report.md")}>Is the physical computation repeatable?</a>
        </p>
      </Section>

      <Section id="nameplate" title="Built by hand">
        <Split flip aside={<Figure name="nameplate" />}>
          <p>
            The board is hand-wired on protoboard in a clear acrylic case, with the touchscreen mounted at its side. The schematic and a PCB
            layout were drawn by hand in Altium; the board on the bench is the protoboard.
          </p>
          <p>
            Every program it runs is twelve wiper codes: nine weights and three bias channels. The touchscreen writes them, presents the inputs, waits
            for the relays and reads MATCH, then moves the answer on to the next question.
          </p>
        </Split>
      </Section>

      <ChapterNav href="/relays" />
    </>
  );
}
