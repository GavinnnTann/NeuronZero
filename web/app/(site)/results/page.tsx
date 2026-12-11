import type { Metadata } from "next";
import Link from "next/link";
import { ChapterHead, ChapterNav, Section, Split } from "@/components/site/Chapter";
import SubstrateChart from "@/components/site/charts/SubstrateChart";
import { Table } from "@/components/site/charts/SmallCharts";
import { Figure } from "@/components/site/Figure";
import { READING } from "@/lib/site/data";
import { repoFile } from "@/lib/site/chapters";

export const metadata: Metadata = {
  title: "Five builds, compared",
  description: "The same neuron in software, on an FPGA, on a CMOS chip and on relays: time and energy a decision, how each was verified, and what the relays' flaws say about chips.",
};

export default function Results() {
  return (
    <>
      <ChapterHead
        title="Five builds, compared"
        lede={
          <>
            The same decision, <strong>w · x + b &gt; 0</strong> on nine bits, runs on five substrates here. Each gives the model&apos;s answer on all
            512 inputs. The relay board is the exception: 2-4% of its answers differ, because its threshold drifts.
          </>
        }
        stats={[
          { value: "1.8 million×", label: "as long for a relay decision as for the chip's", from: "35 ms measured, against 20 ns" },
          { value: "2 billion×", label: "the energy: 49 mJ against 26 pJ", from: "worked out from currents; Spectre" },
          { value: "3,000×", label: "longer to load the chip's CNN programs over I²C than to run them", from: "worked out" },
        ]}
      />

      <Section id="decision" title="One decision" wide>
        <SubstrateChart />
        <div style={{ marginTop: 40 }}>
          <Split even aside={<Table caption="One CNN reading, the 24 × 24 network" head={["One CNN reading", "Time", "Energy", "From"]} rows={READING.map((r) => [...r])} />}>
            <h3>What the comparison shows</h3>
            <ul>
              <li>
                <strong>Relays against silicon.</strong> Almost none of the relays&apos; energy computes anything: it holds coils in, about 0.31 W
                for each lit input whatever the weights are, so the cost follows the inputs, not the arithmetic.
              </li>
              <li>
                <strong>An FPGA&apos;s energy is mostly static.</strong> The neuron uses 1% of the device, and the device&apos;s 72 mW of static
                power is paid whatever it holds.
              </li>
              <li>
                <strong>The interface sets the pace.</strong> The FPGA answers in 83 ns, but a classification takes 1.77 ms over its UART. The chip
                would compute a CNN reading in 60 µs and wait about 3,000 times as long for its programs over I²C. Only on the relays is the
                computation itself the bottleneck.
              </li>
              <li>
                <strong>Slow on purpose.</strong> The relays lose on every measure an accelerator is judged by, and that is the point: at 35 ms a
                decision, every weighted sum of a CNN can be seen and heard.
              </li>
            </ul>
          </Split>
        </div>
      </Section>

      <Section
        id="verified"
        title="Verified, top to bottom"
        intro={<p>Every level implements the same weights, and each is checked against the level above it. Each result is the output of a command in the repository.</p>}
      >
        <Table
          caption="How each build was verified"
          head={["Build", "Checked by", "Coverage", "Result"]}
          rows={[
            ["PyTorch neuron", "python main.py --self-test", "all 512 inputs", "512 / 512"],
            ["Digit programs on the pots", "python main.py --self-test", "20 programs × 512 inputs", "512 / 512 each, 8 steps from the threshold"],
            ["LTspice, analog core", "digipot_export.py --simulate", "20 programs × 512 inputs", "20 / 20; worst margin 7.45 mV"],
            ["Relay board", "cnn/board.py, cnn/repeat.py", "4 × 100 MNIST digits; 20 digits read 5 times each", "368 / 400 digits; 99.7% of repeated answers the same"],
            ["FPGA, the neuron", "fpga_link.py --sweep", "all 512 inputs, booted from flash", "512 / 512, verdict and accumulator"],
            ["FPGA, the relay-board emulator", "Icarus testbench", "23 programs × 512 frames over I2C", "11,776 / 11,776"],
            ["Chip, the neuron macro", "Xcelium, PVS, Spectre", "101 programs × 512 frames; every transistor", "PASS; LVS MATCH; 518 / 518 in Spectre"],
            ["Chip, ten neurons", "Xcelium over I2C, PVS", "20 programs, 512 frames on the pins", "1,622 checks PASS; LVS MATCH"],
            ["The lab, against the Python", "npm run check", "1,500 MNIST readings, five networks", "identical, question for question"],
          ]}
        />
      </Section>

      <Section
        id="lessons"
        title="What the relays teach about chips"
        intro={
          <p>
            The relay neuron is a standard cell big and slow enough to watch, and its flaws are part of that: each is a flaw an IC has too, at a scale
            that is hard to see on a chip.
          </p>
        }
      >
        <Table
          caption="Each flaw of the relay board, and its counterpart on an IC"
          head={["On the relay board", "On an IC"]}
          rows={[
            [
              "The answer settles late when many inputs switch at once: up to 534 mA of coil current moves the analog rail",
              "Simultaneous switching noise and IR drop: the clock, or the sense time, has to cover the worst pattern, not the typical one",
            ],
            ["The error is one-sided: a slow node only ever reads as no", "Unequal rise and fall delays; in domino logic and sense amplifiers only one transition is slow"],
            ["The fix: trust a yes, read a no again later", "Timing-error detection by sampling twice, as in Razor flip-flops: only the rare late case pays for the wait"],
            ["The threshold drifts with the inputs lit, and moves between days", "Offset that drifts with operating point, temperature and age: analog and in-memory compute calibrate at power-up and as they run"],
            ["A network trained for the board as it is", "Hardware-aware training: the model learns the circuit's real behaviour instead of the ideal"],
            ["A joint that seems to touch the summing node now and then", "An intermittent bridging fault, which shows only statistically: repeatability is measured, not assumed"],
          ]}
        />
        <p className="small" style={{ marginTop: 20, color: "var(--dim)" }}>
          From <a className="inline" href={repoFile("docs/repeatability_report.md")}>Is the physical computation repeatable?</a>
        </p>
      </Section>

      <Section id="drawn" title="One neuron, drawn three times">
        <Split aside={<Figure name="schematics-compared" tone="plate" />}>
          <p>
            The same circuit three ways: in LTspice, to simulate it; in Altium, to build it; and in Cadence Virtuoso, as the chip&apos;s schematic,
            every cell sorted into its block. Inputs and weights become relay contacts and potentiometer wipers, then registers and an adder; the
            threshold becomes a comparator, then a sign bit.
          </p>
          <p>
            Ready to see it run? <Link href="/lab">Open the lab</Link>, or start from <Link href="/">the overview</Link>.
          </p>
        </Split>
      </Section>

      <ChapterNav href="/results" />
    </>
  );
}
