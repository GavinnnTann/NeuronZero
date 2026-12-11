import type { Metadata } from "next";
import { ChapterNav, LabLink, LabLinks, Section, Split, Stats } from "@/components/site/Chapter";
import { ChipPower, Table } from "@/components/site/charts/SmallCharts";
import { Figure, Gallery } from "@/components/site/Figure";
import s from "@/components/site/chip.module.css";
import { pic } from "@/lib/site/images";
import { SPECTRE } from "@/lib/site/data";
import { repoFile } from "@/lib/site/chapters";

export const metadata: Metadata = {
  title: "Ten neurons on a CMOS chip",
  description: "The neuron as a hard macro in AMS 0.35 µm CMOS, verified to its extracted transistors, then ten of them on a 2.29 × 1.58 mm chip behind I²C. Designed to GDS, not fabricated.",
};

export default function Chip() {
  const render = pic("chip-3d");
  return (
    <>
      <header className={`wrap ${s.head}`}>
        <div className={s.headText}>
          <h1>Ten neurons on a CMOS chip</h1>
          <p className="lede">
            The same neuron in AMS 0.35 µm CMOS, built with the Cadence tools: laid out once as a hard macro, verified down to its extracted
            transistors, then placed ten times on a chip that loads its programs over I²C. Designed to GDS; it has not been fabricated.
          </p>
        </div>
        <figure className={s.render}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={render.small}
            srcSet={`${render.small} ${render.sw}w, ${render.src} ${render.w}w`}
            sizes="(max-width: 960px) 100vw, 640px"
            width={render.w}
            height={render.h}
            alt={render.alt}
            fetchPriority="high"
          />
          <figcaption>
            <ul className={s.layers}>
              <li>
                <i style={{ background: "#2f6fd6" }} /> ten neuron macros, metal 1 to 3
              </li>
              <li>
                <i style={{ background: "#9aa3b8" }} /> pad ring, I²C target and glue
              </li>
              <li>
                <i style={{ background: "#d98b2b" }} /> top-level routing in metal 3
              </li>
            </ul>
          </figcaption>
        </figure>
        <div className={s.headStats}>
          <Stats
            items={[
              { value: "50 MHz", label: "timing met: +6.19 ns of setup slack on the macro, +5.83 ns on the chip", from: "Innovus" },
              { value: "3,652", label: "transistors matched one for one by LVS on the macro; 24,955 devices on the chip", from: "PVS LVS" },
              { value: "2.29 × 1.58 mm", label: "the chip: ten neurons, an I²C target and 27 pads", from: "the layout" },
            ]}
          />
        </div>
      </header>

      <Section id="macro" title="One neuron, small enough to copy">
        <Split aside={<Figure name="neuron-3d" tone="clear" />}>
          <p>
            Every program the project ships is already an integer neuron. Reduced to its smallest exact form, each of the 69 fits nine{" "}
            <strong>4-bit signed weights</strong> and an 8-bit bias, and agrees with the original on all 512 inputs.
          </p>
          <p>
            So the cell holds nine 4-bit weights and a bias in six byte registers behind a write port. Its node is a 9-bit sum, and the sum&apos;s
            sign bit is the verdict: no comparator, no threshold to drift.
          </p>
          <p>
            Genus maps it to <strong>237 cells</strong>, and Innovus places and routes them into a 266.0 × 262.6 µm block with power pins a chip can
            reach.
          </p>
        </Split>
        <div className={s.pair}>
          <Figure name="neuron-blocks" caption="The macro's 237 cells, coloured by the block of the schematic they belong to: registers, bias, adder, gating, readback, decode." />
          <Figure name="weight-study" tone="plate" />
        </div>
      </Section>

      <Section
        id="signoff"
        title="Checked down to the transistors"
        intro={
          <p>
            The macro&apos;s 512-frame testbench passes 101 programs at RTL, on Genus&apos;s gates and on Innovus&apos;s layout with its delays: 52,319
            checks a run. Then the layout is streamed to GDS from every standard cell&apos;s real transistors, extracted, and simulated again.
          </p>
        }
      >
        <Split
          even
          aside={
            <Table
              caption="The neuron macro's sign-off"
              head={["Check", "Result"]}
              rows={[
                ["Testbench, RTL, gates and layout", "PASS: 101 programs × 512 frames"],
                ["Innovus at 50 MHz", "setup +6.19 ns, hold +0.60 ns; DRC, connectivity, antenna clean"],
                ["LVS (PVS)", "MATCH: 3,652 devices, 1,085 nets, 43 pins"],
                ["Extraction (Quantus)", "18,693 R, 124,888 C (6.55 pF)"],
                ["Spectre, extracted layout", "518 checks, 0 errors at 50 MHz"],
                ["Spectre speed sweep", "passes 200 MHz typical, 125 MHz worst-speed"],
              ]}
            />
          }
        >
          <h3>What the wiring costs</h3>
          <p>
            Spectre runs the same program load and all 512 frames twice: on the schematic, and on the layout with its extracted wiring. The
            difference is the wiring: 18,693 resistors and 6.55 pF of capacitance that the schematic leaves out.
          </p>
          <Table
            caption="The neuron in Spectre, schematic against extracted layout"
            head={["At 50 MHz", "Schematic", "Extracted layout"]}
            rows={SPECTRE.map((r) => [r.what, `${r.schematic} ${r.unit}`, `${r.layout} ${r.unit}`])}
            numeric={[false, true, true]}
          />
        </Split>
        <div className={s.gallery}>
          <Gallery
            label="The macro in Virtuoso and Spectre"
            columns={3}
            crop
            items={[{ name: "neuron-virtuoso" }, { name: "neuron-3d-zoom", tone: "clear" }, { name: "spectre", tone: "plate" }]}
          />
        </div>
      </Section>

      <Section
        id="chip"
        title="Ten of them on a chip"
        intro={
          <>
            <p>
              Ten copies of the macro share one 3x3 frame, so ten programs, one detector per digit, answer in the same clock. The chip loads its
              programs and reads its verdicts over I²C at address 0x30, through the same I²C target the FPGA emulator uses, and a frame on the pixel
              pins reaches the ten fire pins three clock edges later.
            </p>
          </>
        }
      >
        <Split aside={<Figure name="chip-virtuoso" />}>
          <ul>
            <li>A testbench plays the touchscreen over I²C, loads the twenty digit programs and runs all 512 frames: 1,622 checks, passing at RTL, on the gates and on the routed layout.</li>
            <li>Setup +5.83 ns and hold +0.04 ns at 50 MHz.</li>
            <li>LVS matches all 24,955 devices, pads included.</li>
            <li>After a dummy fill of metal and poly, the DRC reports nothing from the design itself: only guidelines, notes, quirks of the pad cells and five sub-micron slivers.</li>
          </ul>
          <ChipPower />
        </Split>
        <div className={s.gallery}>
          <Gallery
            label="The chip"
            columns={3}
            crop
            items={[{ name: "chip-virtuoso-zoom" }, { name: "chip-pinout", tone: "plate" }, { name: "chip-wave", tone: "plate" }]}
          />
        </div>
        <LabLinks>
          <LabLink tab="scan" title="Run SCAN, the slow way">
            The relay board asks the ten digit programs one after another. This chip would ask all ten in one 20 ns clock.
          </LabLink>
        </LabLinks>
        <p className="small" style={{ marginTop: 24, color: "var(--dim)" }}>
          The whole flow, its scripts and every report: <a className="inline" href={repoFile("asic/README.md")}>asic/README.md</a>.
        </p>
      </Section>

      <ChapterNav href="/chip" />
    </>
  );
}
