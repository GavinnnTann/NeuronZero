// Figures that need no hover, because every number is printed: how much of
// the FPGA each design uses (a meter list), and where the chip's power goes
// (a segmented bar). Each still offers its numbers as a table.
import { FPGA_USE } from "@/lib/site/data";
import { DataTable } from "./kit";
import s from "./charts.module.css";

const pct = (n: number, of: number) => (n / of) * 100;
const pctText = (n: number, of: number) => {
  const p = pct(n, of);
  return `${p < 10 ? p.toFixed(2) : p.toFixed(1)}%`;
};

export function FpgaMeters() {
  const groups = [
    { key: "neuron" as const, title: "The neuron's RTL", note: "behind a UART, 512 of 512 on the board" },
    { key: "emulator" as const, title: "The relay-board emulator", note: "the whole board: I2C, three pots, nineteen relays' timing" },
  ];
  return (
    <figure className={s.frame} aria-labelledby="fpga-use-t">
      <div className={s.head}>
        <h3 id="fpga-use-t" className={s.title}>
          How much of the FPGA each design uses
        </h3>
        <p className={s.how}>Each bar is the whole XC7A35T on the CMOD A7; the fill is what the design takes of it.</p>
      </div>
      {groups.map((g) => (
        <div key={g.key} className={s.meters} style={{ marginTop: 6 }}>
          <p className={s.how} style={{ color: "var(--text)" }}>
            <strong>{g.title}</strong>, {g.note}
          </p>
          {FPGA_USE.map((u) => (
            <div key={u.what} className={s.meter}>
              <span>{u.what}</span>
              <span className={s.meterTrack} role="img" aria-label={`${u.what}: ${u[g.key].toLocaleString("en-GB")} of ${u.of.toLocaleString("en-GB")}, ${pctText(u[g.key], u.of)}`}>
                <i style={{ width: `${pct(u[g.key], u.of)}%` }} />
              </span>
              <span className={s.meterFigure}>
                {u[g.key].toLocaleString("en-GB")} <small>of {u.of.toLocaleString("en-GB")}, {pctText(u[g.key], u.of)}</small>
              </span>
            </div>
          ))}
        </div>
      ))}
      <div className={s.foot}>
        <p className={s.source}>
          Vivado 2023.1&apos;s utilisation reports (<code>Report/04_fpga_vivado</code>). Both designs draw about 72 mW of the device&apos;s static power
          whatever they use of it.
        </p>
      </div>
    </figure>
  );
}

export function ChipPower() {
  const total = 20.6;
  const parts = [
    { label: "the 27 pads", mw: 10.6, fill: "var(--s2)", ink: "#0b0f24" },
    { label: "ten neurons, I2C and the rest", mw: 10.0, fill: "var(--s1)", ink: "#0b0f24" },
  ];
  return (
    <figure className={s.frame} aria-labelledby="chip-power-t">
      <div className={s.head}>
        <h3 id="chip-power-t" className={s.title}>
          Where the chip&apos;s 20.6 mW goes
        </h3>
        <p className={s.how}>Innovus&apos;s power report at 50 MHz. Driving the pins costs about as much as everything inside the pad ring.</p>
      </div>
      <div className={s.segBar} role="img" aria-label={parts.map((p) => `${p.label}: ${p.mw} mW`).join("; ")}>
        {parts.map((p) => (
          <div key={p.label} style={{ flex: p.mw / total, background: p.fill, color: p.ink }}>
            {p.mw} mW
          </div>
        ))}
      </div>
      <ul className={s.legend}>
        {parts.map((p) => (
          <li key={p.label}>
            <svg width="18" height="12" aria-hidden="true">
              <rect x="2" y="1" width="14" height="10" rx="2" fill={p.fill} />
            </svg>
            {p.label}
          </li>
        ))}
      </ul>
      <div className={s.foot}>
        <p className={s.source}>
          One neuron macro alone: 1.44 mW (Innovus), 1.30 mW in Spectre on its extracted layout. From <code>asic/README.md</code>.
        </p>
      </div>
    </figure>
  );
}

// A chapter's own table, styled as the charts' tables are.
export function Table({ head, rows, numeric, caption }: { head: string[]; rows: React.ReactNode[][]; numeric?: boolean[]; caption: string }) {
  return <DataTable data={{ head, rows, numeric }} caption={caption} />;
}
