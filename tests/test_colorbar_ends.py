"""Levels › Ends (render/levels.py): the colorbar from the data's minimum to
its maximum, or from the 2nd to the 98th (5th to the 95th) percentile, so a
few extreme values don't stretch it; with Symmetric, the percentile of the
size of the values (for anomalies)."""
from __future__ import annotations

import numpy as np
import pytest

from esdtools.render import levels as L


def test_ends_from_percentiles():
    z = np.arange(101.0)
    assert L.value_range(z, {"range": "auto"}) == (0.0, 100.0)
    assert L.value_range(z, {"range": "auto", "tails": 5}) == pytest.approx((5.0, 95.0))
    assert L.value_range(z, {"range": "auto", "tails": 2}) == pytest.approx((2.0, 98.0))


def test_one_outlier_no_longer_stretches_the_levels():
    z = np.random.default_rng(0).normal(280.0, 10.0, 10000)
    z[0] = 400.0
    wide, _ = L.levels_and_ticks(z, {"range": "auto"})
    tight, _ = L.levels_and_ticks(z, {"range": "auto", "tails": 2})
    assert wide[-1] >= 400.0 and tight[-1] < 320.0


def test_symmetric_from_the_size_of_the_values():
    z = np.concatenate([np.linspace(-2, 2, 1000), [-40.0]])
    lo, hi = L.value_range(z, {"range": "symmetric", "tails": 5})
    assert lo == -hi and 1.8 < hi < 2.0, "the 95th percentile of |z|, not the outlier"
    assert L.value_range(z, {"range": "symmetric"}) == (-40.0, 40.0)
    assert L.value_range(z, {"range": "symmetric", "sym_mode": "value", "sym_value": 3,
                             "tails": 5}) == (-3.0, 3.0), "a typed value wins"


def test_masked_and_missing_values_are_left_out():
    z = np.ma.masked_greater(np.arange(101.0), 90.0)
    assert L.value_range(z, {"range": "auto", "tails": 5}) == pytest.approx((4.5, 85.5))
    z = np.arange(101.0)
    z[50] = np.nan
    lo, hi = L.value_range(z, {"range": "auto", "tails": 5})
    assert np.isfinite(lo) and np.isfinite(hi)
    assert L.value_range(z, {"range": "manual", "levels_text": "0, 10", "tails": 5}) == (0.0, 10.0)
