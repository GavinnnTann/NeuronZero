"use client";
// The relay neuron as it stands: the nine inputs in the 3x3 the relays sit
// in, lit as the board holds them, each with its weight; the bias, the
// node z, MATCH, and how often the board has agreed with the model.
import { biasOf, type Relay, weightsOf } from "@/lib/cyd/neuron";

const signed = (v: number) => (v > 0 ? `+${v}` : `${v}`);

export default function NeuronPanel({ relay, labels }: { relay: Relay; labels: string[] }) {
  const q = relay.last;
  const w = q ? weightsOf(q.codes) : null;
  return (
    <div className="neuron">
      <div className="neuron-head">
        <span>relay neuron</span>
        <small>{q ? relay.program : "parked: inputs dark, pots at 0"}</small>
      </div>
      <div className="nine">
        {labels.map((name, i) => {
          const on = q ? (q.bits >> i) & 1 : 0;
          return (
            <div key={i} className={on ? "on" : ""}>
              <b>{name || `P${i}`}</b>
              <i className={w && w[i] < 0 ? "neg" : ""}>{w ? signed(w[i]) : ""}</i>
            </div>
          );
        })}
      </div>
      <div className="neuron-out">
        <span>bias {q ? signed(biasOf(q.codes)) : "-"}</span>
        <span>z {q ? signed(q.z) : "-"}</span>
        <span className={`match ${q?.match ? "yes" : ""} ${q && q.match !== q.model ? "off" : ""}`}>
          MATCH {q ? (q.match ? "lit" : "dark") : ""}
        </span>
      </div>
      <p className="neuron-count">
        {relay.asked > 0
          ? `board = model on ${relay.agreed.toLocaleString()} of ${relay.asked.toLocaleString()} answers`
          : "nothing asked yet"}
        {q && q.match !== q.model && <b> - this one differs</b>}
      </p>
    </div>
  );
}
