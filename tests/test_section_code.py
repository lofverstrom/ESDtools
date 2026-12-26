"""A Section, Hovmöller or line plot as a plain script (export/section_code.py):
the data read and reduced to the plot's axes with xarray (one step, a mean
over a dimension), drawn with matplotlib with the layer's levels and
colormap and the Figure tab's axes; the script runs, and its notebook is
one too."""
import json
import os
import tempfile
import types

import numpy as np
import pytest

xr = pytest.importorskip("xarray")
pytest.importorskip("scipy")

from esdtools.core import data_model as dm
from esdtools.core import slicing
from esdtools.export import section_code as SC


def _file():
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "ocean.nc")
    lat = np.linspace(-80, 80, 9)
    lev = np.array([0.0, 100.0, 500.0, 1000.0])
    lon = np.linspace(0, 350, 8)
    temp = 20 - lev[None, :, None, None] / 100 + 0 * lat[None, None, :, None] \
        + 0 * lon[None, None, None, :] + np.arange(3)[:, None, None, None]
    ds = xr.Dataset({"temp": (("time", "lev", "lat", "lon"), temp, {"units": "degC"})},
                    coords={"time": [0, 1, 2], "lev": ("lev", lev, {"units": "m",
                                                                   "positive": "down"}),
                            "lat": ("lat", lat, {"units": "degrees_north"}),
                            "lon": ("lon", lon, {"units": "degrees_east"})})
    ds.to_netcdf(path, engine="scipy")
    return path


def test_a_section_script_runs():
    import matplotlib
    matplotlib.use("Agg")
    path = _file()
    store = dm.DatasetStore()
    spec = dm.LayerSpec(name="Temperature", path=path, variable="temp", plot_type="filled",
                        view="section", axes={"x": "lat", "y": "lev"}, time_index=2,
                        picks={"lon": {"how": "all"}})
    store.open(path)
    z = np.random.default_rng(0).normal(10, 5, (4, 9))
    d = types.SimpleNamespace(
        index=0, kind="filled", name="Temperature", view="section", z=z, label="temp [degC]",
        settings={"cmap": "viridis", "reverse": True, "range": "auto", "n_levels": 10,
                  "colorbar": True},
        xaxis=slicing.Axis("lat", np.linspace(-80, 80, 9), "Latitude"),
        yaxis=slicing.Axis("lev", np.array([0.0, 100, 500, 1000]), "Depth (m)", down=True))
    opts = {"titles": {"left": "Ocean temperature"}, "section": {"y_invert": "auto"}}
    text = SC.script([spec], [d], opts, store, "1.0")
    assert "da.isel({'time': 2})" in text and "da.mean('lon')" in text
    assert "plt.get_cmap('viridis_r')" in text and "ax.invert_yaxis()" in text
    assert "ax.set_title('Ocean temperature', loc='left')" in text
    ns = {"__name__": "section_script"}
    exec(compile(text.replace("plt.show()", "pass"), "<section>", "exec"), ns)
    ns["main"]()
    import matplotlib.pyplot as plt
    fig = plt.gcf()
    ax = fig.axes[0]
    assert ax.get_ylim()[0] > ax.get_ylim()[1], "depth downwards"
    assert len(fig.axes) == 2, "the plot and its colorbar"
    plt.close("all")
    nb = json.loads(SC.notebook([spec], [d], opts, store, "1.0"))
    assert nb["nbformat"] == 4 and any(c["cell_type"] == "code" for c in nb["cells"])


def test_a_line_plot_script():
    import matplotlib
    matplotlib.use("Agg")
    path = _file()
    store = dm.DatasetStore()
    spec = dm.LayerSpec(name="Profile", path=path, variable="temp", plot_type="filled",
                        view="line", axes={"x": "lev"},
                        picks={"lat": {"how": "one", "index": 4}, "lon": {"how": "all"}})
    d = types.SimpleNamespace(index=0, kind="line", name="Profile", view="line", z=None,
                              label="temp", settings={"color": "#FF0000", "linewidth": 2.0},
                              xaxis=slicing.Axis("lev", np.zeros(4), "Depth"), yaxis=None)
    text = SC.script([spec], [d], {}, store, "1.0")
    assert "ax.plot(x, z, color='#FF0000'" in text
    ns = {"__name__": "line_script"}
    exec(compile(text.replace("plt.show()", "pass"), "<line>", "exec"), ns)
    ns["main"]()
    import matplotlib.pyplot as plt
    assert len(plt.gcf().axes[0].lines) == 1
    plt.close("all")
