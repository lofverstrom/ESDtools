"""The family color grids: even lightness steps, vivid and muted."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.ui import colors as cl  # noqa: E402


def _L(hex_color):
    import matplotlib.colors as mcolors
    return float(cl._linear_to_oklab(cl._srgb_to_linear(mcolors.to_rgb(hex_color)))[0])


def test_every_grid_is_full_and_ordered():
    for family, _base in cl.shade_families():
        for variant in cl.SHADE_VARIANTS:
            g = cl.shade_grid_for(family, variant=variant)
            assert len(g) == cl.SHADE_GRID_ROWS and all(len(r) == cl.SHADE_GRID_COLS for r in g)
            L = np.array([[_L(c) for c in row] for row in g])
            # Brightest bottom-left, darkest top-right; lighter going down,
            # darker going right.
            assert L[-1, 0] == L.max() or abs(L[-1, 0] - L.max()) < 0.02, (family, variant)
            assert L[0, -1] == L.min() or abs(L[0, -1] - L.min()) < 0.02, (family, variant)
            assert np.all(np.diff(L, axis=1) <= 0.01), (family, variant)


def test_no_column_runs_to_black():
    """The complaint: the old right column was five near-blacks."""
    for family, _base in cl.shade_families():
        if family == cl.GRAYSCALE_FAMILY:
            continue
        g = cl.shade_grid_for(family)
        right = [_L(row[-1]) for row in g]
        assert max(right) - min(right) > 0.2, (family, right)


def test_red_vivid_runs_coral_to_wine():
    g = cl.shade_grid_for("Red")
    assert g[4][0].upper().startswith("#F") and _L(g[0][4]) < 0.35
    assert cl.shade_grid_for("Red", variant="muted") != g
