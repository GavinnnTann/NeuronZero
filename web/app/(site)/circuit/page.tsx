import type { Metadata } from "next";
import { ChapterHead, ChapterNav, LabLink, LabLinks, Section, Split } from "@/components/site/Chapter";
import CircuitChart from "@/components/site/charts/CircuitChart";
import { Table } from "@/components/site/charts/SmallCharts";
import { Figure, Gallery } from "@/components/site/Figure";
import { DC_MARGIN_MV } from "@/lib/site/data";
import { repoFile } from "@/lib/site/chapters";

export const metadata: Metadata = {
  title: "The circuit, in LTspice",
  description: "The reprogrammable relay neuron simulated coil by coil in LTspice before a part was bought: 20 programs right on all 512 inputs, a worst margin of 7.45 mV.",
};

export default function Circuit() {
  return (
    <>
      <ChapterHead
        title="The circuit, in LTspice"
        lede={
          <>
            Before the board was built, it was simulated coil by coil: digital pots for the weights, a summing node, a
            comparator for the threshold, and nineteen relays in three ranks. The schematic, the netlist and the parts list are all generated from
            one component list, so they cannot drift apart.
          </>
        }
        stats={[
          { value: "20 / 20", label: "programs give the neuron's answer on all 512 inputs", from: "LTspice DC, both input modes" },
          { value: "7.45 mV", label: "the tightest margin at the summing node: the 8 with every pixel lit", from: "LTspice DC" },
          { value: "12.18 ms", label: "input to output, through three relay ranks of about 4 ms each", from: "LTspice transient" },
        ]}
      />

      <Section id="weights" title="How a weight becomes a voltage">
        <Split aside={<Figure name="ltspice-weights" priority />}>
          <p>
            Each weight is one channel of an 8-bit digital potentiometer set across 0 to 5 V, with 2.5 V as zero, so one channel carries either
            sign. When an input is lit its relay joins that wiper to a summing node through 1 MΩ, and a comparator against 2.5 V takes the sign.
          </p>
          <p>
            The node sits at 2.5 V plus the sum, divided by the lit channels plus eleven. The divisor is always positive, so the sign is exactly the
            neuron&apos;s. The bias needs up to nine weights&apos; worth of range, so it takes three channels: coarse, medium and fine.
          </p>
          <p>Nine weights and three bias channels make twelve: three quad MCP4461s, written over I²C.</p>
        </Split>
      </Section>

      <Section
        id="frames"
        title="Every program, on its own digit and its rival"
        intro={
          <p>
            Each digit&apos;s program, run through the whole simulated board on three frames. All 30 verdicts are the program&apos;s own, with no
            glitch on the lamp as the relays release between frames.
          </p>
        }
      >
        <CircuitChart />
      </Section>

      <Section
        id="changed"
        title="What the simulation changed"
        intro={<p>Four things the board would have got wrong, caught before any of it was built.</p>}
      >
        <Split
          aside={
            <Table
              caption="The worst margin at the node over all 512 inputs, for each digit"
              head={["Digit", "Agrees", "Worst margin"]}
              rows={DC_MARGIN_MV.map((mv, d) => [d, "512 / 512", `${mv.toFixed(2)} mV`])}
              numeric={[false, true, true]}
            />
          }
        >
          <ul>
            <li>
              <strong>1 MΩ summing resistors.</strong> A pot&apos;s wiper has up to 1.25 kΩ of its own resistance, which changes with the code. With
              100 kΩ, up to 32 of 512 inputs flipped; with 1 MΩ, none.
            </li>
            <li>
              <strong>A buffer on the coarse bias.</strong> Its R/8 resistor made the same error about 1%, most of the 8-step margin. One op-amp on
              that one wiper took the worst margin from 5.22 to 7.58 mV.
            </li>
            <li>
              <strong>Contacts off at 1 GΩ.</strong> A closed channel carries about 2.5 µA, so the usual 100 MΩ model would leak 1% through every
              open contact. The relay&apos;s datasheet gives 1 GΩ.
            </li>
            <li>
              <strong>A blank canvas is not a digit.</strong> The first full run lit the lamp between frames for the &ldquo;1&rdquo; and
              &ldquo;4&rdquo;: their bias had trained positive. Training now holds every bias below zero.
            </li>
          </ul>
        </Split>
      </Section>

      <Section id="screens" title="In LTspice">
        <Gallery
          label="LTspice and the build schematic"
          columns={2}
          crop
          items={[
            { name: "ltspice-wave-0" },
            { name: "ltspice-wave-7" },
            { name: "ltspice-schematic" },
            { name: "build-weights", tone: "plate" },
          ]}
        />
        <LabLinks>
          <LabLink tab="pixels" source="sim" title="Run a 3x3 detector on a simulated board">
            Pick a digit&apos;s program, draw, and watch the relays light and K10 decide, drift and all.
          </LabLink>
          <LabLink tab="features" source="sim" title="Try the nine features">
            The same relays reading loops, openings and densities instead of pixels.
          </LabLink>
        </LabLinks>
        <p className="small" style={{ marginTop: 24, color: "var(--dim)" }}>
          Every result here is in <a className="inline" href={repoFile("docs/simulation_report.md")}>docs/simulation_report.md</a>, with the
          waveforms for all ten digits.
        </p>
      </Section>

      <ChapterNav href="/circuit" />
    </>
  );
}
