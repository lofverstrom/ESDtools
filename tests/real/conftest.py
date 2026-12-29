"""Tests on the real libraries: xarray, netCDF4, dask, scipy, matplotlib,
Cartopy and PySide6 (tests/headless and most of tests/test_*.py use
stand-ins instead). Each test skips itself when a library it needs isn't
installed, so `python -m pytest tests/real` runs anywhere; the GitHub
workflow (.github/workflows/tests.yml) installs them all.

    python -m pytest -q tests/real                 # everything but the web
    CP_NETWORK=1 python -m pytest -q tests/real    # and data from the web

The sample file is made here (sample()), in a temporary folder."""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from real_helpers import network, write_sample  # noqa: E402,F401


@pytest.fixture(scope="session")
def sample(tmp_path_factory) -> str:
    pytest.importorskip("xarray")
    pytest.importorskip("netCDF4")
    path = str(tmp_path_factory.mktemp("data") / "sample.nc")
    write_sample(path)
    return path


@pytest.fixture()
def store():
    from esdtools.core import data_model as dm
    s = dm.DatasetStore()
    yield s
    try:
        s.close_all()
    except Exception:                          # noqa: BLE001
        pass


@pytest.fixture(autouse=True)
def _defaults_kept():
    """Each test's Plot page tabs change the defaults they show (render/
    defaults.DEFAULTS): put back after every test, so none leaks into the
    next (a colormap changed by one test showing as a change in another)."""
    import copy
    try:
        from esdtools.render.defaults import DEFAULTS
    except Exception:                          # noqa: BLE001 - (no matplotlib)
        yield
        return
    kept = copy.deepcopy(DEFAULTS)
    try:
        yield
    finally:
        DEFAULTS.clear()
        DEFAULTS.update(kept)
