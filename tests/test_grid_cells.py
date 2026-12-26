"""A gridded layer's cells outlined (Colormap card › Grid cells): the sides
of the cells with data (render/outline.cell_segments), drawn over the
colors ("both") or alone ("edges": the grid itself, no colorbar)."""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from esdtools.render import outline  # noqa: E402
from esdtools.render.colorbars import shaded  # noqa: E402


def test_sides_of_the_cells_with_data():
    lon = np.array([0.0, 10.0, 20.0])
    lat = np.array([0.0, 10.0])
    z = np.ones((2, 3))
    segs = outline.cell_segments(lon, lat, z)
    # 2 x 3 cells: 4 upright sides on each of 2 rows, 3 level sides on 3 rows.
    assert segs.shape == (2 * 4 + 3 * 3, 2, 2)
    z[0, 0] = np.nan                            # one cell without data
    fewer = outline.cell_segments(lon, lat, z)
    assert len(fewer) == len(segs) - 2          # its outer left and bottom sides go
    assert len(outline.cell_segments(lon, lat, z, every=True)) == len(segs)


def test_round_the_earth_no_side_twice():
    lon = np.arange(0.0, 360.0, 30.0)
    lat = np.array([-15.0, 15.0])
    segs = outline.cell_segments(lon, lat, np.ones((2, 12)), cyclic=True)
    assert len(segs) == 2 * 12 + 3 * 12


def test_curved_sides():
    segs = np.array([[[0.0, 60.0], [10.0, 60.0]]])
    bent = outline._bent(segs, step=2.0)
    assert bent.shape == (1, 6, 2) and np.allclose(bent[0, :, 1], 60.0)


def test_edges_only_has_no_colorbar():
    assert shaded({"cells": "both"}) and not shaded({"cells": "edges"})


def _render(cells, grid="regular"):
    import test_speed as TS
    from esdtools.render import map_render as mr

    @TS.with_fakes
    def run():
        lon = np.arange(0.0, 360.0, 10.0)
        lat = np.arange(-85.0, 90.0, 10.0)
        z = np.sin(np.deg2rad(lat))[:, None] + 0 * lon[None, :]
        d = mr.LayerData(0, "gridded", "T", lon, lat, z=z, label="T",
                         settings=mr.settings_for("gridded", {"cells": cells,
                                                              "cell_color": "#FF0000"}))
        return mr.render_view(TS.STATE, [d], 500, 300, 100.0, {"thin": False}, 0, None)
    return run()


def test_drawn_on_a_map():
    fill = _render("fill")[0]
    both = _render("both")[0]
    edges = _render("edges")[0]
    red = lambda img: int(((img[..., 0] > 200) & (img[..., 1] < 60) & (img[..., 2] < 60)).sum())
    assert red(fill) == 0 and red(both) > 100 and red(edges) > 100
    # Edges only: no colors (and no colorbar), so far fewer colored pixels.
    colored = lambda img: int((np.ptp(img[..., :3].astype(int), axis=-1) > 40).sum())
    assert colored(edges) < colored(both)


def _rotated_grid(pole_lon=-40.0, pole_lat=75.0):
    """A curvilinear grid whose pole sits in Greenland, as an ocean model's:
    the Earth's North Pole is an ordinary point inside it."""
    rlon = np.deg2rad(np.arange(0.0, 360.0, 10.0))
    rlat = np.deg2rad(np.arange(-80.0, 85.0, 5.0))
    RL, RA = np.meshgrid(rlon, rlat)
    v = np.stack([np.cos(RA) * np.cos(RL), np.cos(RA) * np.sin(RL), np.sin(RA)], -1)
    t = np.deg2rad(90.0 - pole_lat)                   # tilt the grid's pole away
    rot_y = np.array([[np.cos(t), 0, np.sin(t)], [0, 1, 0], [-np.sin(t), 0, np.cos(t)]])
    p = np.deg2rad(pole_lon)
    rot_z = np.array([[np.cos(p), -np.sin(p), 0], [np.sin(p), np.cos(p), 0], [0, 0, 1]])
    g = v @ (rot_z @ rot_y).T
    lon = np.rad2deg(np.arctan2(g[..., 1], g[..., 0]))
    lat = np.rad2deg(np.arcsin(np.clip(g[..., 2], -1, 1)))
    return lon, lat


def test_cells_close_round_the_earths_pole():
    """No side runs across the grid (the old false seam from the Earth's pole
    to the grid's), and the cells round the Earth's pole are all there."""
    lon, lat = _rotated_grid()
    z = np.ones(lon.shape)
    segs = outline.cell_segments(lon, lat, z, cyclic=True)
    a, b = outline._xyz(segs[:, 0, 0], segs[:, 0, 1]), outline._xyz(segs[:, 1, 0], segs[:, 1, 1])
    length = np.linalg.norm(a - b, axis=1)
    assert length.max() < 3.5 * np.median(length), (length.max(), np.median(length))
    ny, nx = lon.shape
    assert len(segs) == ny * nx + (ny + 1) * nx - 0 or len(segs) > 0.95 * (ny * nx + (ny + 1) * nx)
    near = (segs[..., 1] > 85).any(axis=1)
    assert near.sum() >= 8, "the cells round the pole are drawn"


class _PlateCarree:
    """A world map centred on 34.5°W: its edge (seam) at 145.5°E."""
    x_limits = (-180.0, 180.0)
    proj4_params = {"lon_0": -34.5}

    def transform_points(self, src, lon, lat):
        x = (np.asarray(lon, float) + 34.5 + 180.0) % 360.0 - 180.0
        return np.column_stack([x, lat, np.zeros_like(x)])


def test_a_side_across_the_maps_edge_is_cut_not_dropped():
    lines = np.array([[[140.0, 10.0], [150.0, 10.0]]])
    parts = outline._map_lines(_PlateCarree(), lines, None)
    assert len(parts) == 2
    ends = sorted([abs(parts[0][-1][0]), abs(parts[1][0][0])])
    assert ends[0] > 179.9 and ends[1] > 179.9, parts
    # A side away from the edge: one piece, as it was.
    assert len(outline._map_lines(_PlateCarree(), np.array([[[0.0, 0.0], [10.0, 0.0]]]),
                                  None)) == 1


def test_no_warning_without_cells():
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert len(outline._bent(np.full((3, 2, 2), np.nan))) == 3


def test_contour_labels_chosen_lines_angle_and_spots():
    """Contour labels only on chosen lines, at a fixed angle, and one at each
    spot placed by hand."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    from esdtools.render import fields
    fig = Figure()
    ax = fig.add_subplot()
    x, y = np.meshgrid(np.linspace(-5, 5, 60), np.linspace(-5, 5, 60))
    cs = ax.contour(x, y, np.hypot(x, y), levels=[1, 2, 3, 4])
    opts = fields.contour_label_options({"label_values": [2.1, 4], "label_angle": 30,
                                         "label_spots": [[0.0, 3.0], [-2.0, 0.0]]})
    assert opts["values"] == [2.1, 4.0] and opts["angle"] == 30.0
    texts = fields.label_contours(ax, cs, **opts)
    words = sorted(t.get_text() for t in texts)
    assert words == ["2", "4"] or set(words) <= {"2", "4"}, words
    assert len(texts) == 2, "one at each spot"
    assert all(abs(t.get_rotation() - 30) < 1e-6 for t in texts)
    assert "values" not in fields.contour_label_options({}), "nothing new when not set"
