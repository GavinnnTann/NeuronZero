import type { Metadata } from "next";
import { ChapterHead, ChapterNav, Section, Split } from "@/components/site/Chapter";
import { FpgaMeters, Table } from "@/components/site/charts/SmallCharts";
import { Figure, Gallery } from "@/components/site/Figure";
import { repoFile } from "@/lib/site/chapters";

export const metadata: Metadata = {
  title: "The neuron on an FPGA",
  description: "The neuron as Verilog on a Digilent CMOD A7: 512 of 512 inputs right on the board, its accumulator checked too, and a stand-in for the whole relay board.",
};

export default function Fpga() {
  return (
    <>
      <ChapterHead
        title="The neuron on an FPGA"
        lede={
          <>
            A Digilent CMOD A7 has two jobs here, with a design for each. One is the neuron in Verilog, the &ldquo;0&rdquo; detector, behind a
            UART. The other stands in for
            the whole relay board behind the touchscreen&apos;s connector, so the firmware could be written, and its timing checked, before the
            relays were built.
          </>
        }
        stats={[
          { value: "512 / 512", label: "inputs right on the board, the verdict and the 21-bit accumulator, booted from flash", from: "fpga_link.py --sweep" },
          { value: "10.2 ns", label: "for the logic to settle; it runs on one 12 MHz clock, 83.3 ns", from: "Vivado timing" },
          { value: "11,776", label: "frames the emulator's testbench passes over I2C, every wiper read back", from: "Icarus Verilog" },
        ]}
      />

      <Section id="rtl" title="The neuron's RTL">
        <Split aside={<Figure name="twin-fpga" priority />}>
          <p>
            <code>fpga_export.py</code> writes the neuron out as synthesisable Verilog, its weights in fixed point, as a complete Vivado project;
            the desktop twin shows the same datapath. On the board it answers over a UART: the PC sends a 3x3 frame and reads back the verdict and
            the sum.
          </p>
          <p>
            The check that matters most is the one easiest to fake. The sweep compares the board&apos;s 21-bit accumulator on all 512 inputs, not
            just its yes or no, so a wrong constant baked into the fabric cannot pass it, and it runs on a board that has booted from its own flash.
          </p>
          <p>
            The logic settles in 10.2 ns, so it could run near 98 MHz; one 12 MHz clock is all that slows it down. Over the UART a classification
            takes 1.77 ms: the interface, not the neuron, sets the pace.
          </p>
        </Split>
      </Section>

      <Section
        id="use"
        title="One percent of a small FPGA"
        intro={
          <p>
            The neuron fills about 1% of the device. An FPGA pays its static power, about 72 mW here, whatever it holds, so the neuron&apos;s energy
            a decision is nearly all the device&apos;s idle cost: an FPGA is only efficient when it is full.
          </p>
        }
      >
        <FpgaMeters />
      </Section>

      <Section
        id="emulator"
        title="A stand-in for the relay board"
        intro={
          <p>
            Before the relays existed, the CMOD A7 emulated the whole board behind the same connector, and it is still the reference board: it
            answers exactly as the model does, so a difference on the real relays points at the relays.
          </p>
        }
      >
        <Split
          aside={
            <Table
              caption="The two FPGA designs after place and route"
              head={["", "The neuron's RTL", "The emulator"]}
              rows={[
                ["Slice LUTs", "212", "2,203"],
                ["Setup slack, 83.33 ns clock", "+73.1 ns", "+48.6 ns"],
                ["On-chip power", "0.072 W", "0.073 W"],
                ["DRC", "0 violations", "0 violations"],
                ["Routing", "402 nets, 0 errors", "3,831 nets, 0 errors"],
              ]}
              numeric={[false, true, true]}
            />
          }
        >
          <ul>
            <li>An I2C target that answers as the MCP23017 and the three MCP4461 pots, register for register.</li>
            <li>Nineteen relays with the LTspice coil model&apos;s operate and release times, so MATCH arrives 12.18 ms after a frame.</li>
            <li>The summing node and the comparator.</li>
            <li>The pots&apos; real end errors on every channel, so the touchscreen&apos;s calibration has real errors to remove.</li>
          </ul>
          <p>
            Its testbench drives the FPGA&apos;s pins as the touchscreen does: ten digits in each input mode and the three Flappy Bird programs, all
            512 inputs each, with every wiper read back.
          </p>
        </Split>
        <div style={{ marginTop: 40 }}>
          <Gallery
            label="The FPGA designs in Vivado"
            columns={3}
            crop
            items={[{ name: "fpga-neuron" }, { name: "fpga-emulator" }, { name: "fpga-relay-timing", tone: "plate" }]}
          />
        </div>
        <p className="small" style={{ marginTop: 24, color: "var(--dim)" }}>
          More in <a className="inline" href={repoFile("fpga/README.md")}>fpga/README.md</a> and{" "}
          <a className="inline" href={repoFile("fpga_cyd/README.md")}>fpga_cyd/README.md</a>.
        </p>
      </Section>

      <ChapterNav href="/fpga" />
    </>
  );
}
