"""The colorbar's label and numbers moved (Colorbar window › Place): further
from the bar (Gap) and along it (Along), in points."""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_speed as TS  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402


def _bar(**s):
    from esdtools.render.figure import build_figure
    lon = np.arange(0.0, 360.0, 10.0)
    lat = np.arange(-85.0, 90.0, 10.0)
    z = np.sin(np.deg2rad(lat))[:, None] + 0 * lon[None, :]
    d = mr.LayerData(0, "filled", "T", lon, lat, z=z, label="Temperature",
                     settings=mr.settings_for("filled", s))
    fig = build_figure(TS.STATE, [d], 600, 400, 100.0, {"thin": False})
    fig.canvas.draw()
    cax = [a for a in fig.axes if getattr(a, "_cp_colorbar", False)][0]
    bottom = cax.get_window_extent().y0
    label = cax.xaxis.label.get_window_extent()
    ticks = [t.get_window_extent() for t in cax.get_xticklabels() if t.get_text()]
    # (Heights measured from the bar's lower edge: the room under it grows too.)
    return label.translated(0, -bottom), [t.translated(0, -bottom) for t in ticks]


@TS.with_fakes
def test_label_and_numbers_moved():
    label, ticks = _bar()
    label2, ticks2 = _bar(cbar_label_gap=10.0, cbar_label_shift=20.0,
                          cbar_tick_gap=6.0, cbar_tick_shift=-10.0)
    # Further down (a horizontal bar's label is under it), and to the right.
    assert label2.y0 < label.y0 - 5 and label2.x0 > label.x0 + 15, (label, label2)
    assert ticks2[0].y0 < ticks[0].y0 - 3 and ticks2[0].x0 < ticks[0].x0 - 5
