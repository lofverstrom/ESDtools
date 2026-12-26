"""A colormap from Colormap Studio drawn as the Studio showed it: its boxes
(discrete colors) one per level band, not the smooth ramp sampled at the
bands' middles; and a saved project loaded as Apply would send it."""
from __future__ import annotations

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

BOXES = ["#FF0000", "#FFFF00", "#00FF00", "#0000FF", "#000000"]


def _spec():
    from matplotlib.colors import LinearSegmentedColormap, to_hex
    ramp = LinearSegmentedColormap.from_list("r", BOXES, N=256)
    return {"name": "five", "colors": [to_hex(c) for c in ramp(np.linspace(0, 1, 256))],
            "discrete": list(BOXES), "project": {"colors": list(BOXES), "tabs": {}}}


def _band_colors(cmap, norm, levels):
    from matplotlib.colors import to_hex
    mids = (np.asarray(levels[:-1]) + np.asarray(levels[1:])) / 2
    return [to_hex(c).upper() for c in cmap(norm(mids))]


def test_each_band_is_its_box():
    from matplotlib.colors import BoundaryNorm, to_hex
    from esdtools.render.fields import studio_boxes
    levels = np.linspace(0, 10, 6)                  # 5 bands
    cmap = studio_boxes(_spec(), False, 5)
    norm = BoundaryNorm(levels, ncolors=cmap.N)
    assert _band_colors(cmap, norm, levels) == BOXES
    # Below and above: the first and last box (the colorbar's arrows).
    assert to_hex(cmap(norm(-1.0))).upper() == BOXES[0]
    assert to_hex(cmap(norm(11.0))).upper() == BOXES[-1]
    # Reversed: the boxes the other way round.
    rev = studio_boxes(_spec(), True, 5)
    assert _band_colors(rev, BoundaryNorm(levels, ncolors=rev.N), levels) == BOXES[::-1]
    # Another number of bands: no boxes, the smooth ramp (see below).
    assert studio_boxes(_spec(), False, 3) is None
    assert studio_boxes(_spec(), False, 30) is None
    # Not a Studio colormap, or one without boxes: nothing.
    assert studio_boxes("viridis", False, 5) is None
    assert studio_boxes({"colors": BOXES}, False, 5) is None


def test_more_bands_than_boxes_get_more_colors():
    """14 boxes in the Studio, 30 bands here: 30 colors from the smooth
    ramp (before, never more than the 14 boxes). And a Studio colormap
    sent at a low resolution is still continuous (256), not a staircase."""
    from matplotlib.colors import BoundaryNorm, LinearSegmentedColormap, to_hex
    from esdtools.render.levels import make_cmap
    boxes = [to_hex(c) for c in LinearSegmentedColormap.from_list(
        "b", BOXES, N=14)(np.linspace(0, 1, 14))]
    spec = {"name": "fourteen", "colors": list(boxes), "discrete": boxes,
            "project": {"colors": boxes, "tabs": {}}}
    cmap = make_cmap(spec)
    assert cmap.N == 256
    levels = np.linspace(0, 30, 31)                 # 30 bands
    got = _band_colors(cmap, BoundaryNorm(levels, ncolors=cmap.N), levels)
    assert len(set(got)) == 30, len(set(got))
    # And so in an exported script: from_list(..., N=256).
    from esdtools.export.script_tidy import colormap_code
    assert "N=256" in colormap_code("fourteen", boxes, n_colors=256)


def test_drawn_filled_layer_uses_the_boxes():
    import test_speed as TS
    from esdtools.render import map_render as mr

    @TS.with_fakes
    def run():
        d = TS._layers()[0]
        d.settings = dict(d.settings, cmap=_spec(), range="manual",
                          levels_text="-30, -18, -6, 6, 18, 30", alpha=1.0)
        log = mr.record_figure(TS.STATE, [d], 600, 300, 100.0, {"thin": False})
        r = next(x for x in log if x["call"] == "filled")
        got = _band_colors(r["cmap"], r["norm"], r["levels"])
        assert got == BOXES, got
        # And in an exported script: written out as those colors.
        from esdtools.export.export_code import _cmap_code
        code = _cmap_code(r["cmap"], d)
        assert code.startswith("banded_cmap(") and all(b.lower() in code.lower() for b in BOXES)
    run()


def test_project_file_loads_as_apply_sends(tmp_path):
    from esdtools.core import colormap_files as cf
    path = tmp_path / "five.json"
    path.write_text(json.dumps({"name": "five", "colors": BOXES, "n_levels": 5,
                                "resolution": 256, "tabs": {"discretize": {}}}))
    got = cf.read_colormap(str(path))
    assert len(got["colors"]) == 256, "the smooth ramp, as Apply sends it"
    assert got["colors"][0] == BOXES[0] and got["colors"][-1] == BOXES[-1]
    assert got["discrete"] == BOXES and got["n_levels"] == 5
    assert got["project"]["name"] == "five"
