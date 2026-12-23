"""Typed input: numpy levels, {unit} and {length}, several files at once."""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.core import cli  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402


def test_numpy_levels():
    assert mr.parse_levels("np.linspace(1, 10, 10)")[0] == [float(i) for i in range(1, 11)]
    assert mr.parse_levels("np.arange(1, 11, 1)")[0] == [float(i) for i in range(1, 11)]
    assert mr.parse_levels("-5, np.arange(0, 30, 10), 100")[0] == [-5, 0, 10, 20, 100]
    assert mr.parse_levels("np.logspace(-1, 1, 3)")[0] == [0.1, 1.0, 10.0]
    assert mr.parse_levels("0:5:10")[0] == [0, 5, 10]


def test_numpy_levels_refused():
    for bad in ('__import__("os")', 'np.load("x")', "np.arange(0, 1e9)",
                "np.linspace(0, 1, 10**9)", "(1).__class__", "open('x')"):
        levels, error = mr.parse_levels(bad)
        assert levels == [] and error, bad


def test_units_and_length():
    assert mr.fill_units("Temperature [{unit}]", "degC") == "Temperature [degC]"
    assert mr.fill_units("Speed [{units}]", "") == "Speed"
    assert mr.key_label(5, "m/s", {}) == "5 m/s"
    assert mr.key_label(2.5, "m/s", {"key_label": "{length} {unit} wind"}) == "2.5 m/s wind"
    assert mr.key_label(5, "m/s", {"key_label": "{value} {units}"}) == "5 m/s"


def test_colorbar_defaults():
    assert mr.CBAR_DEFAULTS["horizontal"][0] == 0.9 and mr.CBAR_DEFAULTS["horizontal"][2] == 0.01


def test_command_line_several_files():
    folder = tempfile.mkdtemp()
    names = ["tas_1991.nc", "tas_1990.nc", "tas_1992.nc"]
    for n in names:
        open(os.path.join(folder, n), "w").close()
    r = cli.parse([os.path.join(folder, n) for n in names] + ["-v", "tas", "+", "-v", "pr"])
    path = r.layers[0].file
    assert dm.is_pattern(path) and r.layers[1].file == path
    assert [os.path.basename(f) for f in dm.expand_pattern(path)] == sorted(names)
    assert cli.parse(["a.nc"]).layers[0].file == "a.nc"
