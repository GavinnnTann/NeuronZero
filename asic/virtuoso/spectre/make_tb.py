#!/usr/bin/env python3
"""Spectre testbench for the neuron at transistor level (Python 3.6, stdlib).

Drives the si netlist (../netlist/netlist: every CORELIB cell down to its
modn/modp transistors, AMS C35 BSIM3v3 models) the way tb_nz_neuron.sv drives
the RTL: reset, write the ladder's "0" through the write port, read the six
bytes back, then present all 512 frames, one per clock.

    python3 make_tb.py [--corner cmostm|cmosws|cmoswp] [--period 20] [--launch rise|fall]
                       [--dspf ../pex/nz_neuron_rc.dspf]

With --dspf, the neuron is the post-layout netlist Quantus extracted - the
same transistors with every wire's resistance and coupling capacitance -
instead of the schematic's.

Writes tb_nz_neuron.scs and checks.json (when to sample which output, and
what it must read), which check.py uses on the results.
"""
import argparse
import json

AMS = "/home/usr/cad_tools/PDK/AMS410/spectre/c35"
VDD = 3.3
EDGE = 0.2                      # ns, input rise/fall
LAUNCH_NS = 1.0                 # ns after the rising edge, like a register's clk->q
SETTLE_NS = 0.3                 # ns before the next edge, when outputs are read
LADDER = ([1, 1, 1, 1, -2, 1, 1, 1, 1], -7)

INPUTS = (["rstn_i", "we_i"] + ["addr_i_%d" % i for i in range(3)]
          + ["data_i_%d" % i for i in range(8)] + ["pixel_i_%d" % i for i in range(9)])
OUTPUTS = (["fire_o"] + ["node_o_%d" % i for i in range(9)]
           + ["rdata_o_%d" % i for i in range(8)])


def program_bytes(a, k):
    n = [w & 0xF for w in a]
    return [n[0] | n[1] << 4, n[2] | n[3] << 4, n[4] | n[5] << 4,
            n[6] | n[7] << 4, n[8], k & 0xFF]


def cycles():
    """One dict of input values per clock cycle, and what to check after it.

    Each cycle's inputs are launched once per clock (see main's --launch);
    a registered output is checked one edge after its frame was captured.
    """
    a, k = LADDER
    state = {n: 0 for n in INPUTS}
    out = []

    def step(check=None, **kv):
        state.update(kv)
        out.append((dict(state), check))

    step(rstn_i=0)
    step(rstn_i=0)
    step(rstn_i=1)
    for i, b in enumerate(program_bytes(a, k)):
        bits = {"data_i_%d" % j: (b >> j) & 1 for j in range(8)}
        addr = {"addr_i_%d" % j: (i >> j) & 1 for j in range(3)}
        step(we_i=1, **addr, **bits)
        step(we_i=0)
    for i, b in enumerate(program_bytes(a, k)):
        addr = {"addr_i_%d" % j: (i >> j) & 1 for j in range(3)}
        step(check={"rdata": b, "label": "read byte %d" % i}, **addr)
    for f in range(512):
        px = {"pixel_i_%d" % j: (f >> j) & 1 for j in range(9)}
        node = k + sum(a[j] for j in range(9) if (f >> j) & 1)
        step(**px)
        out[-1] = (out[-1][0], {"frame": f, "node": node, "fire": int(node >= 0),
                                "label": "frame %03x" % f, "registered": True})
    step()
    step()
    return out


def dspf_netlist(path, out):
    """Quantus's DSPF -> a SPICE include Spectre can run, and its port order.

    The extracted transistors carry LVS's generic names nmos4/pmos4: point
    them at the AMS models modn/modp. The ten p_nwd devices are the n-well
    to substrate diodes, reverse-biased between 0 V and 3.3 V: left out.
    """
    lines, ports, skip, in_sub = [], [], False, False
    for line in open(path):
        if line.upper().startswith(".SUBCKT"):
            in_sub = True
            ports += line.split()[2:]
        elif in_sub and line.startswith("+"):
            ports += line[1:].split()
        elif in_sub:
            in_sub = False
        if line.startswith("D"):
            skip = True
            continue
        if skip and line.startswith("+"):
            continue
        skip = False
        lines.append(line.replace("\tnmos4", "\tmodn").replace("\tpmos4", "\tmodp"))
    open(out, "w").write("".join(lines))
    return ports


def tb_net(port):
    """The testbench's name for a port of the extracted subcircuit."""
    if port == "VDD":
        return "vdd!"
    if port == "VSS":
        return "0"
    return port.replace("<", "_").replace(">", "")


def pwl(times_values):
    pts = []
    for t, v in times_values:                 # t in ns, written in seconds
        pts.append("%.6e %g" % (t * 1e-9, v))
    return " ".join(pts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corner", default="cmostm")
    ap.add_argument("--period", type=float, default=20.0, help="ns")
    ap.add_argument("--netlist", default="../netlist/netlist", help="si's transistor netlist")
    ap.add_argument("--dspf", help="simulate Quantus's post-layout netlist instead")
    ap.add_argument("--launch", choices=("rise", "fall"), default="rise",
                    help="rise: inputs change 1 ns after the rising edge, as from a "
                         "register, so a frame has a full cycle to reach the node "
                         "register; fall: at mid-cycle, as the Xcelium bench (half)")
    args = ap.parse_args()
    T = args.period
    seq = cycles()
    if args.dspf:
        # Post-layout: Quantus's subcircuit, wired up by its own port order.
        ports = dspf_netlist(args.dspf, "nz_neuron_rc.sp")
        dut = ["simulator lang=spice", '.include "nz_neuron_rc.sp"', "simulator lang=spectre",
               "XNZ (%s) nz_neuron" % " ".join(tb_net(p) for p in ports)]
    else:
        # si names its output plain "netlist", and Spectre reads an include
        # without the .scs extension as SPICE: copy it, in Spectre language.
        body = open(args.netlist).read()
        open("nz_neuron_netlist.scs", "w").write("simulator lang=spectre\n" + body)
        dut = ['include "nz_neuron_netlist.scs"']
    # Rising clock edges at k*T; inputs change at k*T + L.
    L = LAUNCH_NS if args.launch == "rise" else T / 2
    lines = ["// tb_nz_neuron.scs - generated by make_tb.py (corner %s, %g ns clock, %s)"
             % (args.corner, T, "post-layout" if args.dspf else "schematic"),
             "simulator lang=spectre",
             "global 0 vdd!",
             # The AMS models pick their devices by process-option flags
             # (modn, modp, ...): the process, the C35B3C0 option, then the
             # MOS corner section.
             'include "%s/process.scs"' % AMS,
             'include "%s/processOption/C35B3C0.scs"' % AMS,
             'include "%s/cmos53.scs" section=%s' % (AMS, args.corner),
             ] + dut + [
             "VDD (vdd! 0) vsource dc=%g" % VDD,
             "VCLK (clk_i 0) vsource type=pulse val0=0 val1=%g delay=0 rise=%gn fall=%gn "
             "width=%gn period=%gn" % (VDD, EDGE, EDGE, T / 2 - EDGE, T)]
    for name in INPUTS:
        pts, prev = [(0, seq[0][0][name] * VDD)], seq[0][0][name]
        for i, (vals, _) in enumerate(seq):
            v = vals[name]
            if v != prev:
                t = i * T + L
                pts += [(t, prev * VDD), (t + EDGE, v * VDD)]
                prev = v
        lines.append("V_%s (%s 0) vsource type=pwl wave=[%s]" % (name, name, pwl(pts)))
    # The cell drives 50 fF, as constrain.sdc assumes.
    for name in OUTPUTS:
        lines.append("C_%s (%s 0) capacitor c=50f" % (name, name))
    stop = len(seq) * T
    lines += ["simOptions options temp=27 tnom=27 rawfmt=psfascii save=selected",
              "tran tran stop=%gn errpreset=moderate" % stop,
              "save clk_i " + " ".join(INPUTS + OUTPUTS) + " VDD:p"]
    open("tb_nz_neuron.scs", "w").write("\n".join(lines) + "\n")

    checks = []
    for i, (_, chk) in enumerate(seq):
        if chk is None:
            continue
        # Inputs launched at iT + L are captured at (i+1)T. A registered
        # output then holds until (i+2)T: read it just before that edge (or,
        # launching at the fall, just before the next fall). rdata_o is
        # combinational: read it just before the inputs change again.
        c = dict(chk)
        if "rdata" in c:
            c["t_sample_ns"] = (i + 1) * T + L - SETTLE_NS
        elif args.launch == "rise":
            c["t_sample_ns"] = (i + 2) * T - SETTLE_NS
        else:
            c["t_sample_ns"] = (i + 1) * T + T / 2 - SETTLE_NS
        c["t_edge_ns"] = (i + 1) * T
        checks.append(c)
    json.dump({"period_ns": T, "vdd": VDD, "corner": args.corner, "launch": args.launch,
               "netlist": "post-layout (Quantus RC)" if args.dspf else "schematic",
               "stop_ns": stop, "checks": checks}, open("checks.json", "w"))
    print("tb_nz_neuron.scs: %d cycles, %d checks, %.0f ns" % (len(seq), len(checks), stop))


if __name__ == "__main__":
    main()
