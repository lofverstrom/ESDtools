"""render/scaled.py: a SubFigure drawn smaller as a whole, like a picture.
Drawn at half size, it must look exactly like the full-size figure drawn
at half the resolution (text, line widths, dashes, markers, scatter sizes,
pads, annotation offsets, colorbars), and its SVG must have every font size
and line width halved."""
from __future__ import annotations

import io
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.gridspec import GridSpec  # noqa: E402
import matplotlib.patheffects as pe  # noqa: E402

from esdtools.render.scaled import add_scaled_subfigure  # noqa: E402


def _draw(f):
    ax = f.add_axes([0.12, 0.15, 0.75, 0.7])
    ax.plot([0, 1, 2], [0, 1, 0], lw=4, ls="--", marker="o", ms=10)
    ax.scatter([0.5, 1.5], [0.5, 0.5], s=200)
    ax.set_title("Title", fontsize=20, pad=15)
    ax.set_xlabel("x label", fontsize=14, labelpad=10)
    ax.tick_params(length=8, width=2, pad=6, labelsize=12)
    ax.text(1, 0.2, "halo", fontsize=16, path_effects=[pe.withStroke(linewidth=4, foreground="w")])
    ax.annotate("ann", (1, 0.5), xytext=(20, 10), textcoords="offset points", fontsize=12,
                arrowprops=dict(arrowstyle="->", lw=2))
    c = ax.contourf(np.linspace(0, 2, 20), np.linspace(0, 1, 10),
                    np.random.RandomState(0).rand(10, 20), alpha=0.3)
    cax = f.add_axes([0.9, 0.15, 0.02, 0.7])
    f.colorbar(c, cax=cax).set_label("units", fontsize=12)


def _pair():
    full = Figure(figsize=(10, 5), dpi=50)
    FigureCanvasAgg(full)
    full.set_facecolor("white")
    _draw(full)
    half = Figure(figsize=(5, 2.5), dpi=100)
    FigureCanvasAgg(half)
    half.set_facecolor("white")
    gs = GridSpec(1, 1, figure=half, left=0, right=1, bottom=0, top=1)
    sub = add_scaled_subfigure(half, gs[0, 0], 0.5)
    _draw(sub)
    return full, half, sub


def _png(fig):
    from PIL import Image
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=fig.dpi)
    buf.seek(0)
    return np.asarray(Image.open(buf).convert("L")).astype(int)


def test_scaled_subfigure_is_the_figure_made_smaller():
    full, half, sub = _pair()
    a, b = _png(full), _png(half)
    assert a.shape == b.shape
    assert np.abs(a - b).mean() < 0.05, np.abs(a - b).mean()
    # Laid out as the full-size figure: its size in inches as that one's.
    assert abs(sub.bbox.width / sub.dpi - 10.0) < 1e-6
    # And the scale is only while drawing: the figure's dpi is as it was.
    assert half.dpi == 100


def test_vector_files_are_scaled_too():
    full, half, _sub = _pair()
    with matplotlib.rc_context({"svg.fonttype": "none"}):
        texts = []
        for fig in (full, half):
            buf = io.StringIO()
            fig.savefig(buf, format="svg")
            texts.append(buf.getvalue())
    fonts = [sorted({float(v) for v in re.findall(r"font-size: ?([\d.]+)px", t)})
             for t in texts]
    assert fonts[1] == [v / 2 for v in fonts[0]], fonts
    widths = [sorted({round(float(v), 3) for v in re.findall(r"stroke-width: ?([\d.]+)", t)})
              for t in texts]
    assert 4.0 in widths[0] and 2.0 in widths[1] and 0.4 in widths[1], widths
    for fmt in ("pdf", "eps"):
        buf = io.BytesIO()
        half.savefig(buf, format=fmt)
        assert len(buf.getvalue()) > 1000
    buf = io.BytesIO()
    half.savefig(buf, format="png", bbox_inches="tight")
