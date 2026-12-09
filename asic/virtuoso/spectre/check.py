#!/usr/bin/env python3
"""Check the transistor-level Spectre run of the neuron (Python 3.6, stdlib).

Reads Spectre's psfascii transient (tb_nz_neuron.raw/tran.tran.tran) and
checks.json from make_tb.py, then:

  * reads every output at each check instant and turns it into a logic level
    (>= 2.0 V is 1, <= 1.3 V is 0, anything between is a failure);
  * compares rdata_o with the bytes written, and node_o / fire_o with
    a . x + k for every one of the 512 frames;
  * measures clock-to-output delay (clk_i at 50% to each output that changes
    at 50%) and the average supply power over the frames;
  * writes results.json, and window_*.csv - short stretches of the waveforms
    for asic/plot_spectre.py to draw.

Prints "SPECTRE PASS" or "SPECTRE FAIL".
"""
import bisect
import json
import sys

HI, LO = 2.0, 1.3
RAW = "tb_nz_neuron.raw/tran.tran.tran"


def read_psfascii(path):
    names, data, in_values, t = [], {}, False, None
    with open(path) as f:
        for line in f:
            s = line.strip()
            if not in_values:
                if s == "VALUE":
                    in_values = True
                continue
            if s == "END":
                break
            if not s.startswith('"'):
                continue
            q = s.index('"', 1)
            name, val = s[1:q], s[q + 1:].split()
            if not val:
                continue
            v = float(val[0])
            if name == "time":
                data.setdefault("time", []).append(v)
            else:
                data.setdefault(name, []).append(v)
    return data


def at(data, name, t):
    ts, vs = data["time"], data[name]
    i = bisect.bisect_left(ts, t)
    if i <= 0:
        return vs[0]
    if i >= len(ts):
        return vs[-1]
    t0, t1 = ts[i - 1], ts[i]
    return vs[i - 1] + (vs[i] - vs[i - 1]) * (t - t0) / (t1 - t0)


def level(v):
    return 1 if v >= HI else 0 if v <= LO else None


def crossing(data, name, t0, t1, vth):
    """First time in (t0, t1) the signal crosses vth, or None."""
    ts, vs = data["time"], data[name]
    i = bisect.bisect_left(ts, t0)
    while i + 1 < len(ts) and ts[i] < t1:
        a, b = vs[i] - vth, vs[i + 1] - vth
        if a == 0 or (a < 0) != (b < 0):
            return ts[i] + (ts[i + 1] - ts[i]) * (-a) / (b - a) if b != a else ts[i]
        i += 1
    return None


def bus(data, prefix, n, t):
    bits = [level(at(data, "%s_%d" % (prefix, j), t)) for j in range(n)]
    if None in bits:
        return None
    return sum(b << j for j, b in enumerate(bits))


def write_window(data, path, t0, t1, step, names):
    with open(path, "w") as f:
        f.write(",".join(["t_ns"] + names) + "\n")
        t = t0
        while t <= t1:
            f.write(",".join(["%.3f" % (t * 1e9)] +
                             ["%.4f" % at(data, n, t) for n in names]) + "\n")
            t += step


def main():
    cfg = json.load(open("checks.json"))
    data = read_psfascii(RAW)
    vdd, T = cfg["vdd"], cfg["period_ns"] * 1e-9
    errors, n_checks, prev = [], 0, None
    delays = []
    for c in cfg["checks"]:
        ts = c["t_sample_ns"] * 1e-9
        n_checks += 1
        if "rdata" in c:
            got = bus(data, "rdata_o", 8, ts)
            if got != c["rdata"]:
                errors.append("%s: rdata %s, want %02x" % (c["label"], got, c["rdata"]))
            continue
        node = bus(data, "node_o", 9, ts)
        fire = level(at(data, "fire_o", ts))
        want = c["node"] & 0x1FF
        if node != want or fire != c["fire"]:
            errors.append("%s: node %s fire %s, want %03x / %d"
                          % (c["label"], node, fire, want, c["fire"]))
        # Clock-to-output: from clk_i at 50% to every output that switched.
        te = c["t_edge_ns"] * 1e-9
        tc = crossing(data, "clk_i", te - 0.3 * T, te + 0.3 * T, vdd / 2)
        if prev is not None and tc is not None:
            for name in ["fire_o"] + ["node_o_%d" % j for j in range(9)]:
                was = level(at(data, name, prev))
                now = level(at(data, name, ts))
                if was is not None and now is not None and was != now:
                    tx = crossing(data, name, tc, ts, vdd / 2)
                    if tx is not None:
                        delays.append((tx - tc, name, c["label"]))
        prev = ts

    # Average power while the frames run: VDD:p is the current into the
    # source's + terminal, negative while it supplies the circuit.
    frames = [c for c in cfg["checks"] if "frame" in c]
    t0, t1 = frames[0]["t_edge_ns"] * 1e-9, frames[-1]["t_sample_ns"] * 1e-9
    ts, ip = data["time"], data["VDD:p"]
    i0, i1 = bisect.bisect_left(ts, t0), bisect.bisect_left(ts, t1)
    charge = sum(-(ip[i] + ip[i + 1]) / 2 * (ts[i + 1] - ts[i]) for i in range(i0, i1))
    p_avg = vdd * charge / (ts[i1] - ts[i0])
    peak = max(-ip[i] for i in range(i0, i1)) * vdd

    delays.sort()
    res = {
        "corner": cfg["corner"], "period_ns": cfg["period_ns"],
        "checks": n_checks, "errors": len(errors), "first_errors": errors[:20],
        "clk_to_q_ns": {"min": round(delays[0][0] * 1e9, 3) if delays else None,
                        "max": round(delays[-1][0] * 1e9, 3) if delays else None,
                        "slowest": [delays[-1][1], delays[-1][2]] if delays else None,
                        "transitions": len(delays)},
        "power_mw": {"average": round(p_avg * 1e3, 3), "peak": round(peak * 1e3, 2)},
        "timepoints": len(ts),
    }
    json.dump(res, open("results.json", "w"), indent=1)

    # Two windows to draw: the program going in, and frames 0x1E8-0x1FF.
    sig = (["clk_i", "rstn_i", "we_i", "fire_o"] + ["node_o_%d" % j for j in range(9)]
           + ["pixel_i_%d" % j for j in range(9)] + ["addr_i_%d" % j for j in range(3)]
           + ["data_i_%d" % j for j in range(8)] + ["rdata_o_%d" % j for j in range(8)])
    data["I_VDD_mA"] = [-v * 1e3 for v in ip]
    sig.append("I_VDD_mA")
    write_window(data, "window_load.csv", 0, 22 * T, T / 400, sig)
    f0 = [c for c in frames if c["frame"] == 0x1E8][0]["t_edge_ns"] * 1e-9 - 1.5 * T
    write_window(data, "window_frames.csv", f0, f0 + 26 * T, T / 400, sig)

    for e in errors[:20]:
        print("[ERROR]", e)
    print(json.dumps(res["clk_to_q_ns"]), json.dumps(res["power_mw"]))
    print("%d checks, %d errors" % (n_checks, len(errors)))
    print("SPECTRE PASS" if not errors else "SPECTRE FAIL")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
