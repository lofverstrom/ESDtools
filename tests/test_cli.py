"""Command-line parsing (no Qt, no files needed). Run with:  python -m pytest tests"""
from __future__ import annotations

import os
import shlex
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.core import cli  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402


def parse(text):
    return cli.parse(shlex.split(text))


def test_file_only():
    r = parse("atm.nc")
    assert [layer.file for layer in r.layers] == ["atm.nc"]


def test_no_arguments_means_no_layers():
    assert parse("").layers == []
    assert parse("--plot").layers == []


def test_layers_and_globals():
    r = parse("atm.nc -v tas -t 1995-06 -p gridded + -v psl -p contour "
              "+ other.nc -v u10,v10 -s arrows --plot --projection Robinson "
              "--region 'North Atlantic'")
    assert [(l.file, l.var, l.plot_type) for l in r.layers] == [
        ("atm.nc", "tas", "gridded"), ("atm.nc", "psl", "contour"),
        ("other.nc", "u10,v10", "vector")]
    assert r.layers[2].vector_style == "quiver"
    assert r.go_to_plot and r.projection == "Robinson" and r.region == "North Atlantic"


def test_plot_type_aliases():
    assert parse("a.nc -p quiver").layers[0].plot_type == "vector"
    assert parse("a.nc -p quiver").layers[0].vector_style == "quiver"
    assert parse("a.nc -p pcolormesh").layers[0].plot_type == "gridded"


def test_negative_step():
    assert parse("a.nc -v tas -t -1").layers[0].time == "-1"


def test_resolve_time():
    labels = [dm.TimeLabel(f"{1995 + m // 12}-{m % 12 + 1:02d}-15") for m in range(24)]
    assert cli.resolve_time("15", labels) == (14, "")
    assert cli.resolve_time("-1", labels) == (23, "")
    assert cli.resolve_time("1995-06", labels) == (5, "")
    assert cli.resolve_time("1996", labels) == (12, "")
    assert cli.resolve_time("99", labels)[0] is None


def test_resolve_level():
    values = np.array([3.6, 250.0, 500.0, 750.0, 992.0])
    labels = [f"{v} hPa" for v in values]
    assert cli.resolve_level("2", values, labels) == (1, "")
    assert cli.resolve_level("@480", values, labels) == (2, "")
    assert cli.resolve_level("9", values, labels)[0] is None
