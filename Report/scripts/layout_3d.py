"""Render the neuron macro's GDS as a 3D layer stack.

    python Report/scripts/layout_3d.py

Reads asic/virtuoso/GDS/nz_neuron.gds (the layout that passed LVS and DRC),
extrudes each AMS C35B3 layer to a height in the process stack, and writes
Report/07_3d/nz_neuron_3d.png (the whole macro) and nz_neuron_3d_zoom.png
(a few standard cells, close enough to see the transistors).
It also writes nz_chip_3d.png: the whole chip (nz_chip.gds), metal layers
only, with the ten nz_neuron instances in one colour and everything else
(pads, I2C target, glue) in another, to show the neuron used as a macro.
Heights are schematic, not to scale: the vertical axis is stretched so the
layers can be told apart.
"""
from __future__ import annotations

from pathlib import Path

import gdstk
import numpy as np
import pyvista as pv

REPO = Path(__file__).resolve().parents[2]
GDS = REPO / "asic/virtuoso/GDS/nz_neuron.gds"
OUT = REPO / "Report/07_3d"

# GDS layer: (name, z bottom, z top, colour, opacity)  -- TECH_C35B3.layermap
STACK = {
    10: ("DIFF",  0.00, 0.10, "#38b000", 1.0),
    20: ("POLY1", 0.12, 0.32, "#e63946", 1.0),
    34: ("CONT",  0.10, 0.60, "#444444", 1.0),
    35: ("MET1",  0.60, 1.00, "#3a86ff", 0.85),
    36: ("VIA1",  1.00, 1.50, "#222222", 1.0),
    37: ("MET2",  1.50, 1.90, "#c77dff", 0.75),
    38: ("VIA2",  1.90, 2.40, "#222222", 1.0),
    39: ("MET3",  2.40, 2.80, "#ffb703", 0.65),
}


def layer_mesh(polys, z0, z1, scale):
    """One mesh for every polygon of a layer, extruded from z0 to z1."""
    pts, faces, off = [], [], 0
    for p in polys:
        n = len(p)
        pts.append(np.column_stack([p, np.full(n, z0 * scale)]))
        faces.append(np.concatenate([[n], np.arange(off, off + n)]))
        off += n
    if not pts:
        return None
    flat = pv.PolyData(np.vstack(pts), faces=np.concatenate(faces)).triangulate()
    return flat.extrude((0, 0, (z1 - z0) * scale), capping=True)


def render(polys_by_layer, path, layers, view, scale, size=(2400, 1500), opacity=None):
    pl = pv.Plotter(off_screen=True, window_size=size)
    pl.set_background("white")
    for layer in layers:
        name, z0, z1, col, op = STACK[layer]
        op = (opacity or {}).get(layer, op)
        m = layer_mesh(polys_by_layer.get(layer, []), z0, z1, scale)
        if m is not None:
            pl.add_mesh(m, color=col, opacity=op, smooth_shading=False,
                        show_edges=False, label=name)
    pl.add_legend(bcolor="white", face="rectangle", size=(0.10, 0.04 * len(layers)),
                  loc="upper left")
    pl.view_isometric()
    pl.camera.azimuth = view[0]
    pl.camera.elevation = view[1]
    pl.reset_camera()
    pl.camera.zoom(view[2])
    pl.enable_anti_aliasing("ssaa")
    pl.screenshot(str(path))
    pl.close()
    print("wrote", path)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cell = gdstk.read_gds(str(GDS)).top_level()[0]
    by_layer: dict[int, list] = {}
    for p in cell.get_polygons():
        if p.layer in STACK and p.datatype == 0:
            by_layer.setdefault(p.layer, []).append(p.points)
    (x0, y0), (x1, y1) = cell.bounding_box()

    # whole macro: 266 x 263 um, heights stretched x6
    render(by_layer, OUT / "nz_neuron_3d.png", list(STACK), (-20, 0, 1.25), scale=6)

    # close-up: the 16 x 13 um window with the most transistors (found by
    # counting DIFF and POLY1 shapes), device layers only
    wx0, wy0, wx1, wy1 = 160, 75, 176, 88
    def inside(pt):
        return (pt[:, 0].max() > wx0 and pt[:, 0].min() < wx1
                and pt[:, 1].max() > wy0 and pt[:, 1].min() < wy1)
    clip = {}
    box = gdstk.rectangle((wx0, wy0), (wx1, wy1))
    for k, ps in by_layer.items():
        for pt in ps:
            if inside(pt):
                for q in gdstk.boolean(gdstk.Polygon(pt), box, "and"):
                    clip.setdefault(k, []).append(q.points)
    render(clip, OUT / "nz_neuron_3d_zoom.png", [10, 20, 34, 35], (-20, 5, 1.3), scale=2.5,
           opacity={35: 0.25})


def chip():
    """The ten-neuron chip: one macro, placed ten times."""
    top = gdstk.read_gds(str(REPO / "asic/virtuoso/GDS/nz_chip.gds")).top_level()[0]
    boxes = [r.bounding_box() for r in top.references if r.cell.name == "nz_neuron"]
    def in_neuron(pt):
        x, y = pt[:, 0].mean(), pt[:, 1].mean()
        return any(b[0][0] <= x <= b[1][0] and b[0][1] <= y <= b[1][1] for b in boxes)
    groups: dict[tuple, list] = {}
    for p in top.get_polygons(layer=None):
        if p.datatype == 0 and p.layer in (35, 37, 39):
            groups.setdefault((p.layer, in_neuron(p.points)), []).append(p.points)
    tint = {  # (layer, inside a neuron) -> colour, opacity
        (35, True): ("#1d6fd6", 1.0), (37, True): ("#5aa0f0", 1.0), (39, True): ("#a9cdf7", 1.0),
        (35, False): ("#8a8a8a", 1.0), (37, False): ("#b0b0b0", 1.0), (39, False): ("#e09f3e", 1.0),
    }
    scale = 25
    pl = pv.Plotter(off_screen=True, window_size=(2600, 1600))
    pl.set_background("white")
    for key, polys in groups.items():
        layer, inside = key
        _, z0, z1, _, _ = STACK[layer]
        m = layer_mesh(polys, z0, z1, scale)
        col, op = tint[key]
        pl.add_mesh(m, color=col, opacity=op)
    pl.add_legend([["nz_neuron macro x10 (MET1-3)", "#1d6fd6"],
                   ["pad ring, I2C target, glue (MET1-2)", "#9a9a9a"],
                   ["top-level MET3 routing", "#e09f3e"]],
                  bcolor="white", face="rectangle", size=(0.30, 0.12), loc="upper left")
    pl.view_isometric()
    pl.camera.azimuth = -25
    pl.camera.elevation = 8
    pl.reset_camera()
    pl.camera.zoom(1.35)
    pl.enable_anti_aliasing("ssaa")
    pl.screenshot(str(OUT / "nz_chip_3d.png"))
    pl.close()
    print("wrote", OUT / "nz_chip_3d.png")


if __name__ == "__main__":
    chip()
    main()
