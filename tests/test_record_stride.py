"""Saving a script records the figure from a thinned copy of each layer
(render/figure.record_stride): at most RECORD_POINTS points, the same
thinning along both axes."""
import os
import sys
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.render import figure as F  # noqa: E402


def _layer(shape, vector=False):
    a = np.zeros(shape, dtype=np.float32)
    return SimpleNamespace(z=None if vector else a, u=a if vector else None)


def test_small_layers_are_recorded_whole():
    assert F.record_stride([_layer((180, 360))]) == 1
    assert F.record_stride([]) == 1


def test_a_big_layer_is_thinned_to_the_budget():
    big = _layer((2869, 2869), vector=True)          # the curvilinear arrows' field
    k = F.record_stride([_layer((90, 180)), big])
    assert k > 1
    assert (2869 // k + 1) ** 2 <= F.RECORD_POINTS * 1.05
    assert (2869 // (k - 1)) ** 2 > F.RECORD_POINTS     # not thinned more than needed
