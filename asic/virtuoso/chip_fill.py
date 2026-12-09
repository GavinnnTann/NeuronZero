"""Dummy fill for the chip's GDS - what the AMS C35B3 rules ask a designer
to add before tape-out, and the kit has no generator for.

    python asic/virtuoso/chip_fill.py nz_chip.gds nz_chip_filled.gds [drc.db]

Two passes make the shipped fill: the lattice alone, PVS DRC on it, then
again with that run's AMTS1 results (drc_chip/nz_chip_filled_pass1.amts1.db).

  MET3   2 x 5 um blocks: the top metal's assembly stress buffer. AMTS1
         (mandatory) wants such blocks - exactly 2 x 5 um, isolated -
         wherever top metal is otherwise more than 10 um away; the
         guidelines AMTS2-4 (_REC) want them >= 2 um from other MET3, exactly
         2 um or >= 5 um from one another, and not 6-10 um from metal with
         nothing between. So they sit on one lattice, 4 x 7 um pitch (2 um
         apart both ways), wherever they clear metal by 2.05 um: AMTS1, AMTS2
         and AMTS4 hold everywhere; an edge block facing metal 6-10 um away
         is left to the AMTS3 guideline.
         The lattice leaves a few odd corners the AMTS1 check still finds
         (it floods out from thin top metal and stops at blocks grown by
         3 um); given a PVS DRC results file of an earlier fill, the areas it
         flagged get extra blocks - either way round, >= 2 um from the rest,
         and allowed 10 um into the pad row, clear of its NOFILL.
  MET2   2 x 5 um rectangles, 1 um apart, >= 1.5 um from any MET2 (the
         rule is 0.6)  (M2_R_1: MET2 >= 30 % of the die)
  POLY1  2 x 5 um rectangles, 1 um apart, >= 1 um from any poly, diffusion,
         contact or n+/p+ implant edge (the rules are 0.45 and 0.2), so no
         rectangle forms a gate  (PO_R_1: POLY1 >= 14 % of the die)

Every fill shape is exactly 2 x 5 um because that is how the deck knows fill:
its floating-poly/-metal ERC rules drop such rectangles (rect_chk -eq 2 -by
eq 5) and flag any other isolated shape.

Fill goes only inside the pad ring. The layout is flattened onto a 0.25 um
grid (obstacles by their bounding boxes, grown by the keep-out), and a shape
is placed only where its whole footprint is free. The fill is one cell,
NZ_FILL, placed in the top cell: the design is untouched, and LVS runs on
the unfilled GDS.
"""
from __future__ import annotations

import sys

import gdstk
import numpy as np

GRID = 0.25                       # um per raster cell
PAD_RING = 340.4                  # IOLIB_3M pad height: fill stays inside
L = {"POLY1": (20, 0), "DIFF": (10, 0), "CONT": (34, 0), "MET2": (37, 0), "MET3": (39, 0),
     "NPLUS": (23, 0), "PPLUS": (24, 0), "NOFILL": (62, 5)}
GRID_FILLS = {                    # shape (w, h), pitch (x, y), keep-out, blockers
    "MET2":  ((2.0, 5.0), (3.0, 6.0), 1.5, ["MET2"]),
    "POLY1": ((2.0, 5.0), (3.0, 6.0), 1.0, ["POLY1", "DIFF", "CONT", "NPLUS", "PPLUS"]),
}
BLOCK = (2.0, 5.0)                # MET3 stress-buffer block
BLOCK_KEEP, BLOCK_GAP = 2.05, 2.0    # AMTS2: >= 2 um from MET3


def rasterise(polys, shape, grow):
    """Occupancy of the grid by the polygons' bounding boxes, grown by `grow`
    (polygons, or (x0, y0, x1, y1) boxes)."""
    ny, nx = shape
    acc = np.zeros((ny + 1, nx + 1), dtype=np.int32)
    if len(polys):
        bb = np.array([p if isinstance(p, tuple) else p.bounding_box() for p in polys]).reshape(-1, 4)
        x0 = np.clip(np.floor((bb[:, 0] - grow) / GRID), 0, nx).astype(int)
        y0 = np.clip(np.floor((bb[:, 1] - grow) / GRID), 0, ny).astype(int)
        x1 = np.clip(np.ceil((bb[:, 2] + grow) / GRID), 0, nx).astype(int)
        y1 = np.clip(np.ceil((bb[:, 3] + grow) / GRID), 0, ny).astype(int)
        np.add.at(acc, (y0, x0), 1)
        np.add.at(acc, (y0, x1), -1)
        np.add.at(acc, (y1, x0), -1)
        np.add.at(acc, (y1, x1), 1)
    return acc.cumsum(0).cumsum(1)[:ny, :nx] > 0


def prefix(mask):
    ps = np.zeros((mask.shape[0] + 1, mask.shape[1] + 1), dtype=np.int32)
    ps[1:, 1:] = mask.cumsum(0).cumsum(1)
    return ps


def free(ps, i, j, fh, fw):
    return ps[i + fh, j + fw] - ps[i, j + fw] - ps[i + fh, j] + ps[i, j] == 0


def met3_blocks(polys, shape, W, H):
    """Columns 4 um apart; in each, every free stretch is stacked from 3 um
    above the metal below, 7 um pitch (2 um gaps) - with one wider gap, still
    >= 5 um, in the middle when the stretch has 3 um or more to spare - so
    its top block also ends 3-6 um below the metal above."""
    busy = rasterise(polys, shape, BLOCK_KEEP)
    fw, fh = int(BLOCK[0] / GRID), int(BLOCK[1] / GRID)
    pitch = int((BLOCK[1] + BLOCK_GAP) / GRID)
    lo, hi_y = int(np.ceil(PAD_RING / GRID)), int((H - PAD_RING) / GRID)
    out = []
    x = PAD_RING
    while x + BLOCK[0] <= W - PAD_RING:
        j = int(round(x / GRID))
        col = busy[:, j:j + fw].any(axis=1)
        col[:lo] = True
        col[hi_y:] = True
        # start i is valid when rows i .. i+fh-1 are all free
        ps = np.concatenate([[0], np.cumsum(col)])
        valid = (ps[fh:] - ps[:-fh]) == 0
        i = 0
        n = len(valid)
        while i < n:
            if not valid[i]:
                i += 1
                continue
            a = i
            while i < n and valid[i]:
                i += 1
            b = i - 1                         # last valid start of this stretch
            k = (b - a) // pitch + 1          # blocks at 7 um pitch
            spare = (b - a) - (k - 1) * pitch
            starts = [a + m * pitch for m in range(k)]
            if spare >= int(3.0 / GRID) and k >= 2:
                half = k // 2                 # widen the middle gap by `spare`
                starts = starts[:half] + [s + spare for s in starts[half:]]
            out += [(x, s * GRID) for s in starts]
        x += BLOCK[0] + BLOCK_GAP
    return out


def amts1_areas(db):
    """Boxes (um) of the ILL_MISS_MET3BLOCK_AMTS1 results in a PVS ASCII DRC
    results file."""
    lines = open(db).read().splitlines()
    unit = float(lines[0].split()[1])
    out, i = [], lines.index("ILL_MISS_MET3BLOCK_AMTS1") + 1
    while i < len(lines) and not (lines[i].replace("_", "").isalnum() and lines[i].isupper()):
        f = lines[i].split()
        if len(f) == 3 and f[0] == "p":
            xy = np.array([[float(v) for v in ln.split()] for ln in lines[i + 1:i + 1 + int(f[2])]]) / unit
            out.append((*xy.min(0), *xy.max(0)))
            i += int(f[2])
        i += 1
    return out


def met3_repair(targets, polys, nofill, blocks, shape, W, H):
    """Blocks for the areas AMTS1 flagged: each area, in 2 um tiles, gets a
    block whose 3 um halo covers the tile - the nearest one that fits."""
    forbid = rasterise(polys, shape, BLOCK_KEEP) | rasterise(nofill, shape, 0.0)
    forbid |= rasterise([(x, y, x + BLOCK[0], y + BLOCK[1]) for x, y in blocks], shape, BLOCK_GAP)
    edge = int((PAD_RING - 10.0) / GRID)
    forbid[:edge], forbid[-edge:], forbid[:, :edge], forbid[:, -edge:] = True, True, True, True
    halo = np.zeros(shape, dtype=bool)
    added, missed = [], 0
    g = lambda v: int(round(v / GRID))
    for tx0, ty0, tx1, ty1 in targets:
        for sx in np.arange(tx0, tx1, 2.0):
            for sy in np.arange(ty0, ty1, 2.0):
                sx1, sy1 = min(sx + 2.0, tx1), min(sy + 2.0, ty1)
                if halo[g(sy):max(g(sy1), g(sy) + 1), g(sx):max(g(sx1), g(sx) + 1)].all():
                    continue
                best = None
                for bw, bh in (BLOCK, BLOCK[::-1]):
                    # lower-left corners whose 3 um halo holds the whole tile
                    i0, i1 = g(sy1 - 3.0 - bh), g(sy + 3.0)
                    j0, j1 = g(sx1 - 3.0 - bw), g(sx + 3.0)
                    fh, fw = g(bh), g(bw)
                    win = forbid[i0:i1 + fh + 1, j0:j1 + fw + 1]
                    ps = prefix(win)
                    ok = (ps[fh:, fw:] - ps[:-fh, fw:] - ps[fh:, :-fw] + ps[:-fh, :-fw]) == 0
                    ii, jj = np.nonzero(ok)
                    if not len(ii):
                        continue
                    d = (ii + i0 + fh / 2 - g((sy + sy1) / 2)) ** 2 + (jj + j0 + fw / 2 - g((sx + sx1) / 2)) ** 2
                    k = int(np.argmin(d))
                    if best is None or d[k] < best[0]:
                        best = (d[k], ii[k] + i0, jj[k] + j0, fh, fw)
                if best is None:
                    missed += 1
                    continue
                _, i, j, fh, fw = best
                gap, hal = g(BLOCK_GAP), g(3.0)
                forbid[max(i - gap, 0):i + fh + gap, max(j - gap, 0):j + fw + gap] = True
                halo[max(i - hal, 0):i + fh + hal, max(j - hal, 0):j + fw + hal] = True
                added.append((j * GRID, i * GRID, (j + fw) * GRID, (i + fh) * GRID))
    return added, missed


def main() -> int:
    src, dst = sys.argv[1:3]
    drc_db = sys.argv[3] if len(sys.argv) > 3 else None
    lib = gdstk.read_gds(src)
    top = lib.top_level()[0]
    (dx0, dy0), (dx1, dy1) = top.bounding_box()
    W, H = dx1 - dx0, dy1 - dy0
    shape = (int(np.ceil(H / GRID)), int(np.ceil(W / GRID)))
    flat = {k: top.get_polygons(layer=l, datatype=d) for k, (l, d) in L.items()}
    fill = gdstk.Cell("NZ_FILL")
    print(f"die {W:.1f} x {H:.1f} um, fill inside the pad ring ({PAD_RING} um)")

    blocks = met3_blocks(flat["MET3"], shape, W, H)
    for x, y in blocks:
        fill.add(gdstk.rectangle((x, y), (x + BLOCK[0], y + BLOCK[1]), layer=39, datatype=0))
    print(f"MET3   {len(blocks):7d} blocks of 2 x 5 um")
    if drc_db:
        targets = amts1_areas(drc_db)
        added, missed = met3_repair(targets, flat["MET3"], flat["NOFILL"], blocks, shape, W, H)
        for box in added:
            fill.add(gdstk.rectangle(box[:2], box[2:], layer=39, datatype=0))
        print(f"MET3   {len(added):7d} more for {len(targets)} AMTS1 areas in {drc_db}"
              f" ({missed} tiles without room)")

    for name, ((w, h), (px, py), keep, blockers) in GRID_FILLS.items():
        busy = np.zeros(shape, dtype=bool)
        for b in blockers:
            busy |= rasterise(flat[b], shape, keep)
        ps = prefix(busy)
        fw, fh = int(round(w / GRID)), int(round(h / GRID))
        layer, dtype = L[name]
        n, y = 0, PAD_RING
        while y + h <= H - PAD_RING:
            x = PAD_RING
            while x + w <= W - PAD_RING:
                if free(ps, int(round(y / GRID)), int(round(x / GRID)), fh, fw):
                    fill.add(gdstk.rectangle((x, y), (x + w, y + h), layer=layer, datatype=dtype))
                    n += 1
                x += px
            y += py
        print(f"{name:6} {n:7d} rectangles, {n * w * h / 1e6:.4f} mm2 = "
              f"{100 * n * w * h / (W * H):.2f} % of the die")
    lib.add(fill)
    top.add(gdstk.Reference(fill))
    lib.write_gds(dst)
    print(f"wrote {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
