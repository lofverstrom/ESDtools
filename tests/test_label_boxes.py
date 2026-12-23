"""Boxes behind labels (render/label_box.py): behind the reference arrow and
its text (a vector layer's Box behind it), and behind a marker's label (the
Overlays, e.g. the extremes' values): fill, edge, edge width and padding.
And the extremes' values with tidy units (m/s, °C)."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from esdtools.render import label_box as LB  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402


def _key(box=True, pad=4.0):
    fig = Figure(figsize=(6, 4), dpi=100)
    ax = fig.add_subplot()
    x, y = np.meshgrid(np.arange(5), np.arange(5))
    q = ax.quiver(x, y, np.ones_like(x), np.ones_like(x))
    key = ax.quiverkey(q, 0.8, 1.05, 2, "2 m/s", labelpos="W", coordinates="axes",
                       zorder=50)
    if box:
        LB.box_behind_key(ax, key, "#FFFF00", "#FF0000", 1.5, pad)
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    return np.asarray(canvas.buffer_rgba()), key, canvas.get_renderer()


def test_box_behind_the_reference_arrow():
    rgba, key, renderer = _key()
    yellow = (rgba[..., 0] > 240) & (rgba[..., 1] > 240) & (rgba[..., 2] < 30)
    red = (rgba[..., 0] > 240) & (rgba[..., 1] < 30) & (rgba[..., 2] < 30)
    assert yellow.sum() > 500 and red.sum() > 100, "filled, with an edge"
    ys, xs = np.nonzero(yellow | red)
    h = rgba.shape[0]
    t = key.text.get_window_extent(renderer)
    # The label inside, with the padding (4 pt = 5.6 px at 100 dpi) round it.
    assert xs.min() <= t.x0 - 4 and h - ys.min() >= t.y1 + 4 and h - ys.max() <= t.y0 - 4
    # The arrow (to the right of its label) inside too.
    assert xs.max() > t.x1 + 20
    plain, _k, _r = _key(box=False)
    assert not ((plain[..., 0] > 240) & (plain[..., 1] > 240) & (plain[..., 2] < 30)).any()


def test_box_settings():
    s = mr.settings_for("vector", {})
    assert s["key_box"] is False and LB.box_style(s, "key") is None, "off to start with"
    s = mr.settings_for("vector", {"key_box": True, "key_box_color": None,
                                   "key_box_pad": 6.0})
    assert LB.box_style(s, "key") == {"facecolor": None, "edgecolor": "#444444",
                                      "linewidth": 0.8, "pad": 6.0}
    b = LB.text_box("#FFFFFF", None, 1.0, 5.0, 10.0)
    assert b["boxstyle"] == "square,pad=0.500" and b["edgecolor"] == "none"
    assert b["linewidth"] == 0.0


def test_marker_label_box():
    from esdtools.render import overlays as ov
    item = ov.normalize({"kind": "marker", "points": [[10.0, 20.0]], "label": "35 m/s",
                         "label_box": True, "label_box_color": "none",
                         "label_box_edge": "#112233", "label_box_edge_width": 1.5,
                         "label_box_pad": 4.0})
    assert item["label_box"] and item["label_box_color"] == "none"
    box = ov._label_box(item)
    assert box["facecolor"] == "none" and box["edgecolor"] == "#112233"
    assert box["linewidth"] == 1.5 and box["boxstyle"] == "square,pad=0.400"
    assert ov._label_box(ov.normalize({"kind": "marker", "points": [[0, 0]],
                                       "label": "x"})) is None, "none by default"
    fig = Figure()
    ax = fig.add_subplot()
    ax.set_xlim(0, 40)
    ax.set_ylim(0, 40)
    real = ov._xy
    ov._xy = lambda a, lon, lat: (lon, lat)            # (a plain axes stands in)
    try:
        ov.draw(ax, item, 10.0)
    finally:
        ov._xy = real
    text = [t for t in ax.texts if t.get_text() == "35 m/s"][0]
    patch = text.get_bbox_patch()
    assert patch is not None
    assert tuple(np.round(patch.get_edgecolor()[:3], 3)) == tuple(
        np.round((0x11 / 255, 0x22 / 255, 0x33 / 255), 3))
    # In the exported scripts too.
    code = "\n".join(ov.code_lines([item]))
    assert "bbox=" in code and "square,pad=0.400" in code, code


def test_extremes_values_with_tidy_units():
    from esdtools.core import extremes as X
    assert X.fmt(12.345, "m s-1") == "12.3 m/s"
    assert X.fmt(-3.21, "degC") == "-3.21 °C"
    assert X.fmt(12.345, "K") == "12.3 K"
    assert X.fmt(5.0) == "5"
