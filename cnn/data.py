"""
data.py
=======

MNIST as the CYD would see it, at any grid size. Each digit is drawn to
fill the 240 px sensor canvas (src/digits.py's ``render``) and cut at 0.5,
the binary ink the touch canvas holds; then cropped to its ink as
src/features.py crops it - a centred square whose side is a multiple of
the grid - and a cell is ink when 30% of it is. At 16 this is exactly the
grid SCAN's features are measured on; a finger's drawing reaches the same
grid through ``features.render_strokes``, wherever and however large it
was drawn.

Rendering 70,000 canvases takes a few minutes, so the grids are cached in
data/ (ignored by git, like the download) for every size at once.

Usage::

    python cnn/data.py          # build the cache, check 16 against SCAN's grids
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

import digits      # noqa: E402  (src/)
import features    # noqa: E402

SIZES = (12, 16, 24, 32)
CACHE = digits.MNIST_ROOT


def crop_cells(ink: np.ndarray, g: int, integral: np.ndarray | None = None) -> np.ndarray:
    """``(N, H, W)`` bool canvases -> ``(N, g, g)`` bool ink cells.

    ``features.crop_box`` and ``cell_counts`` for any grid, batched: the
    square side is the ink's longer side rounded up to a multiple of *g*,
    centred on the ink (rounding down when the slack is odd). Cells are
    counted off the canvases' *integral* image, which every grid size can
    share.
    """
    ink = np.asarray(ink, dtype=bool)
    n, height, width = ink.shape
    if integral is None:
        integral = integral_image(ink)
    rows, cols = ink.any(axis=2), ink.any(axis=1)
    blank = ~rows.any(axis=1)
    top = rows.argmax(axis=1)
    bottom = height - rows[:, ::-1].argmax(axis=1)
    left = cols.argmax(axis=1)
    right = width - cols[:, ::-1].argmax(axis=1)
    h, w = bottom - top, right - left
    k = np.maximum(-(-np.maximum(h, w) // g), 1)
    side = g * k
    row0, col0 = top - (side - h) // 2, left - (side - w) // 2
    edges = np.arange(g + 1) * k[:, None]
    ys = np.clip(row0[:, None] + edges, 0, height)
    xs = np.clip(col0[:, None] + edges, 0, width)
    s = integral[np.arange(n)[:, None, None], ys[:, :, None], xs[:, None, :]]
    counts = s[:, 1:, 1:] - s[:, :-1, 1:] - s[:, 1:, :-1] + s[:, :-1, :-1]
    cells = features.INK_DEN * counts >= features.INK_NUM * (k ** 2)[:, None, None]
    cells[blank] = False
    return cells


def integral_image(ink: np.ndarray) -> np.ndarray:
    """``(N, H+1, W+1)``: ink pixels above and left of each corner."""
    s = np.asarray(ink, dtype=np.int32).cumsum(axis=1).cumsum(axis=2)
    return np.pad(s, ((0, 0), (1, 0), (1, 0)))


def grid_of(canvas: np.ndarray, g: int) -> np.ndarray:
    """One canvas (bool ink, or grey cut at 0.5) as a ``(g, g)`` grid."""
    canvas = np.asarray(canvas)
    ink = canvas if canvas.dtype == bool else features.binarise(canvas)
    return crop_cells(ink[None], g)[0]


def _path(train: bool) -> Path:
    return CACHE / f"cnn_grids_{'train' if train else 'test'}.npz"


def _grids(images: np.ndarray) -> list[np.ndarray]:
    """A batch of MNIST images as packed grids, one per size."""
    ink = features.binarise(digits.render(images))
    integral = integral_image(ink)
    return [np.packbits(crop_cells(ink, g, integral), axis=-1) for g in SIZES]


def build(train: bool, batch: int = 100) -> None:
    from concurrent.futures import ProcessPoolExecutor

    images, labels = digits.load_mnist(train)
    batches = [images[i:i + batch] for i in range(0, len(images), batch)]
    with ProcessPoolExecutor(max_workers=8) as pool:
        parts = list(pool.map(_grids, batches))
    np.savez_compressed(_path(train), labels=labels,
                        **{f"g{g}": np.concatenate([p[i] for p in parts])
                           for i, g in enumerate(SIZES)})


def load(train: bool, g: int) -> tuple[np.ndarray, np.ndarray]:
    """``(grids, labels)``: one MNIST split as ``(N, g, g)`` bool grids."""
    if g not in SIZES:
        raise ValueError(f"grid {g}: cached sizes are {SIZES}")
    if not _path(train).exists():
        print(f"rendering MNIST ({'train' if train else 'test'}) onto the "
              f"sensor canvas, grids {SIZES} - a few minutes, once")
        build(train)
    z = np.load(_path(train))
    return np.unpackbits(z[f"g{g}"], axis=-1, count=g).astype(bool), z["labels"]


def main() -> int:
    for train in (True, False):
        grids, labels = load(train, 16)
        scan, scan_labels = digits.mnist_grids(train)
        same = (grids == scan.ink()).all(axis=(1, 2))
        print(f"{'train' if train else 'test'}: {len(grids)} digits; the 16 x 16 grid "
              f"matches SCAN's on {same.mean():.2%}"
              f"{'' if (labels == scan_labels).all() else ' - labels differ!'}")
        for g in SIZES:
            print(f"  {g:2d} x {g:<2d}  ink {load(train, g)[0].mean():.1%} of cells")
    return 0


if __name__ == "__main__":
    sys.exit(main())
