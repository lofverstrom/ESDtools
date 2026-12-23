"""
thumbnails.py

The little pictures on the plot-type cards, drawn with matplotlib from a
synthetic field — so each card shows what that plot type really looks like,
in the same library that will draw the real thing. No Qt in here: this
returns RGBA arrays, and widgets.py turns them into pixmaps.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure

THUMB_BG = "#EEF4FD"
LINE_BLUE = "#4A86E8"
ARROW_BLUE = "#3B77E0"

#: A light-to-deep blue ramp for the gridded card, echoing the mockup.
_GRID_CMAP = LinearSegmentedColormap.from_list(
    "_thumb_blues", ["#E4F2FF", "#9CD4FF", "#35A8F5", "#1C63D6", "#18329C"])


def _field(n: int = 90):
    y, x = np.mgrid[-1:1:complex(n), -1:1:complex(n)]
    z = (1.25 * np.exp(-((x + 0.15) ** 2 + (y - 0.05) ** 2) * 2.6)
         + 0.55 * np.sin(2.3 * x + 1.2) * np.cos(1.7 * y - 0.4)
         + 0.35 * x)
    return x, y, z


@lru_cache(maxsize=None)
def render(kind: str, px: int = 140) -> np.ndarray:
    """An (px, px, 4) uint8 RGBA picture for plot type `kind`."""
    fig = Figure(figsize=(px / 100, px / 100), dpi=100)
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    x, y, z = _field()

    if kind == "filled":
        ax.contourf(x, y, z, levels=14, cmap="turbo")
    elif kind == "gridded":
        fig.set_facecolor("white")
        n = 6
        edges = np.linspace(-1, 1, n + 1)
        centers = (edges[:-1] + edges[1:]) / 2
        cy, cx = np.meshgrid(centers, centers, indexing="ij")
        coarse = (np.exp(-((cx + 0.1) ** 2 + (cy - 0.1) ** 2) * 2.2)
                  + 0.25 * np.sin(3 * cx) * np.cos(2 * cy))
        ax.pcolormesh(edges, edges, coarse, cmap=_GRID_CMAP,
                      edgecolors="white", linewidth=1.6 * px / 140)
    elif kind == "contour":
        fig.set_facecolor(THUMB_BG)
        ax.set_facecolor(THUMB_BG)
        ax.contour(x, y, z, levels=9, colors=LINE_BLUE, linewidths=1.3 * px / 140,
                   linestyles="solid")
    elif kind == "hatched":
        # A filled or gridded layer as hatching only (the colormap hidden).
        import matplotlib
        fig.set_facecolor(THUMB_BG)
        ax.set_facecolor(THUMB_BG)
        with matplotlib.rc_context({"hatch.color": LINE_BLUE,
                                    "hatch.linewidth": 1.1 * px / 140}):
            ax.contourf(x, y, z, levels=[0.55, float(z.max()) + 1], colors="none",
                        hatches=["///"])
            ax.contour(x, y, z, levels=[0.55], colors=LINE_BLUE,
                       linewidths=1.2 * px / 140)
            ax.set_xlim(-1, 1)
            ax.set_ylim(-1, 1)
            canvas.draw()
        return np.asarray(canvas.buffer_rgba()).copy()
    elif kind == "vector":
        fig.set_facecolor(THUMB_BG)
        ax.set_facecolor(THUMB_BG)
        gy, gx = np.mgrid[-0.72:0.72:4j, -0.8:0.55:4j]
        u = np.ones_like(gx)
        v = 0.18 * np.sin(2.5 * gx + 1.5 * gy)
        ax.quiver(gx, gy, u, v, color=ARROW_BLUE, scale=6.2, width=0.022,
                  headwidth=3.6, headlength=3.8, headaxislength=3.4, pivot="tail")
    else:
        raise ValueError(f"unknown plot type {kind!r}")

    ax.set_xlim(-1, 1)
    ax.set_ylim(-1, 1)
    canvas.draw()
    return np.asarray(canvas.buffer_rgba()).copy()
