"""Climate Analysis: Code… > Everything that runs (code_trace.py), and every
result described (compute/metadata.py)."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))
from esdtools.tools.analysis import code_trace as CT  # noqa: E402
from esdtools.tools.analysis.compute import space_time as S  # noqa: E402


def _traced():
    lat = np.arange(-88.5, 90, 3.0)
    lon = np.arange(0, 360, 3.0)
    return CT.run_traced(S.sph_power, np.random.default_rng(0).random((2, lat.size,
                                                                       lon.size)), lat, lon)


def test_every_function_in_order_in_full():
    (n, E), trace = _traced()
    assert E.shape == (2, n.size)
    names = [e.name for e in CT.entries(trace)]
    assert names[0] == "sph_power" and "legendre" in names and "is_periodic" in names
    text = CT.render(trace, "test")
    compile(text, "listing", "exec")              # comments added, nothing else
    src = text[text.index("def legendre("):]
    import inspect
    assert inspect.getsource(S.legendre).strip() in src, "the function, word for word"
    assert "space_time.py, lines" in text and "called 1×" in text


def test_branches_not_taken_are_marked():
    _r, trace = _traced()
    text = CT.render(trace)
    body = text[text.index("def sph_power("):text.index("# 2.")]
    lines = body.splitlines()
    k = next(i for i, ln in enumerate(lines) if "if vals.ndim == 2:" in ln)
    assert lines[k + 1].strip() == CT.NOT_RUN and "vals = vals[None]" in lines[k + 2]
    k = next(i for i, ln in enumerate(lines) if "order = np.argsort(lat)" in ln)
    assert CT.NOT_RUN not in lines[k - 1]


def test_library_calls_by_their_public_names():
    _r, trace = _traced()
    text = CT.render(trace)
    head = text[text.index("# 1. sph_power"):text.index("def sph_power(")]
    for name in ("numpy.fft.rfft", "numpy.einsum", "numpy.argsort"):
        assert name in head, name
    assert "_dispatcher" not in head and "importlib" not in head
    assert CT.public_name("numpy._core.fromnumeric.argsort") == "numpy.argsort"
    assert CT.public_name("not_a_module.x.y") == "not_a_module.x.y"


def test_hooks_put_back():
    before = sys.gettrace(), sys.getprofile()
    _traced()
    assert (sys.gettrace(), sys.getprofile()) == before


def test_metadata_fills_in_what_is_missing():
    import fake_xr
    from esdtools.tools.analysis.compute import metadata
    ds = fake_xr.Dataset({"x": fake_xr.DataArray(np.zeros((3, 2)), ("member", "mode"),
                                                 {"units": "K"})},
                         coords={"mode": fake_xr.DataArray(np.array([1, 2]), ("mode",))})
    ds = metadata.complete(ds)
    assert ds.attrs["Conventions"] == "CF-1.8"
    assert list(ds.variables["member"].values) == [1, 2, 3]
    assert ds.variables["member"].attrs == {"long_name": "member number", "units": "1"}
    assert ds.variables["mode"].attrs["units"] == "1"
    assert ds.variables["x"].attrs["long_name"] == "x" and ds.variables["x"].attrs["units"] == "K"
    assert metadata.complete(None) is None
