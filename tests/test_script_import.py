"""Load… of a script or notebook made outside ESD tools (core/script_import.py):
read, never run; the files, variables, time, level and averages; how each
layer is drawn, with its colormap, levels and colorbar; the projection,
extent, coastlines, borders, gridlines and titles; what was left out, with
its line; a notebook's cells; and the settings put on a layer."""
import json
import os
import tempfile
import types

from esdtools.core import data_model as dm
from esdtools.core import script_import as SI

SCRIPT = '''
import numpy as np
import xarray as xr
import matplotlib.pyplot as plt
import cartopy.crs as ccrs
import cartopy.feature as cfeature

ds = xr.open_dataset("data/era5.nc")
msl = ds["msl"].sel(time="2013-04").mean("time") / 100
u = ds.u10.isel(time=3)
v = ds["v10"].isel(time=3)
proj = ccrs.Robinson(central_longitude=180)
fig, ax = plt.subplots(subplot_kw={"projection": proj})
ax.set_extent([-80, 0, 55, 85], crs=ccrs.PlateCarree())
cf = ax.contourf(ds.longitude, ds.latitude, msl, levels=np.arange(980, 1045, 5),
                 cmap=plt.cm.RdBu_r, extend="both", transform=ccrs.PlateCarree())
ax.contour(ds.longitude, ds.latitude, msl, levels=10, colors="k", linewidths=0.5)
ax.quiver(ds.longitude, ds.latitude, u, v)
ax.coastlines()
ax.add_feature(cfeature.BORDERS)
ax.gridlines(draw_labels=True)
cb = plt.colorbar(cf, orientation="vertical")
cb.set_label("hPa")
ax.set_title("Pressure", loc="left")
for i in range(3):
    print(i)
plt.savefig("out.png")
import os; os.system("echo never run")
'''


def test_a_script_is_read_not_run():
    here = tempfile.mkdtemp()
    flag = os.path.join(here, "ran")
    r = SI.read_text(SCRIPT + f'\nopen({flag!r}, "w").write("x")\n',
                     os.path.join(here, "plot.py"))
    assert not os.path.exists(flag), "nothing in the script is run"
    fill, lines, arrows = r.layers
    assert fill.file == os.path.join(here, "data", "era5.nc")
    assert (fill.kind, fill.variable, fill.time, fill.means) == ("filled", "msl", "2013-04",
                                                                 ["time"])
    assert fill.settings["cmap"] == "RdBu_r" and fill.settings["range"] == "manual"
    assert fill.settings["levels_text"].startswith("980, 985") \
        and fill.settings["levels_text"].endswith("1040")
    assert fill.settings["extend"] == "both" and fill.settings["colorbar"] is True
    assert fill.settings["cbar_orientation"] == "vertical"
    assert fill.settings["cbar_label"] == "hPa"
    assert (lines.kind, lines.settings["n_levels"], lines.settings["color"],
            lines.settings["linewidth"]) == ("contour", 10, "#000000", 0.5)
    assert (arrows.kind, arrows.variable, arrows.v_variable, arrows.time) == \
        ("vector", "u10", "v10", "4"), "isel(time=3): the 4th step, as -t 4"
    assert r.projection == "Robinson" and r.projection_args == {"central_longitude": 180}
    assert r.extent == (-80.0, 0.0, 55.0, 85.0)
    assert r.content == {"coastlines": True, "borders": True, "gridlines": True,
                         "labels": True}
    assert r.titles == {"left": "Pressure"}
    left = " | ".join(f"{n.line}: {n.text}" for n in r.left_out)
    assert "for loop" in left and "Save figure" in left and "÷ 100" in left, left
    assert any(n.line == "28" for n in r.left_out), "with its line"


def test_a_notebook_and_xarray_plot():
    cells = [{"cell_type": "markdown", "source": ["# A map"]},
             {"cell_type": "code", "source": ["%matplotlib inline\n",
                                              "import xarray as xr\n",
                                              "ds = xr.open_dataset('/d/sst.nc')"]},
             {"cell_type": "code", "source": "da = ds.sst.sel(lev=500, method='nearest')\n"
                                             "da.plot(cmap='viridis', vmin=0, vmax=30)"},
             {"cell_type": "code", "source": "def f(:\n  pass"}]
    r = SI.read_text(json.dumps({"cells": cells}), "/d/map.ipynb")
    (layer,) = r.layers
    assert (layer.kind, layer.file, layer.variable, layer.level) == \
        ("gridded", "/d/sst.nc", "sst", "@500")
    assert layer.settings["cmap"] == "viridis" and layer.settings["range"] == "manual"
    assert layer.settings["levels_text"].split(", ")[0] == "0" \
        and layer.settings["levels_text"].split(", ")[-1] == "30"
    assert any(n.line.startswith("cell 3") and "can't read" in n.text for n in r.left_out)


def test_nothing_to_draw_and_layer_settings():
    r = SI.read_text("import numpy as np\nx = np.zeros(3)\nprint(x)\n", "/d/a.py")
    assert not r.layers
    layer = SI.LayerRead(kind="filled", file="/d/f.nc", variable="tas", time="2000",
                         means=["time"], settings={"cmap": "magma"})
    spec = dm.LayerSpec(variable="tas")
    var = types.SimpleNamespace(dims=("time", "lat", "lon"), time_dim="time")
    labels = [types.SimpleNamespace(text=t) for t in
              ("1999-12-01", "2000-01-01", "2000-02-01", "2001-01-01")]
    info = types.SimpleNamespace(variables={"tas": var}, time_labels=lambda d: labels)
    assert SI.apply_to_spec(spec, layer, info) == []
    assert spec.plot_type == "filled" and spec.settings["cmap"] == "magma"
    assert spec.picks["time"] == {"how": "range", "start": 1, "stop": 2}, \
        "sel(time='2000').mean('time'): the year's steps only"
    args = SI.layer_args(SI.LayerRead(kind="vector", file="/d/f.nc", variable="u",
                                      v_variable="v", vector_style="barbs", level="@850"))
    assert (args.var, args.plot_type, args.vector_style, args.level) == \
        ("u,v", "vector", "barbs", "@850")
    assert SI.figure_options(SI.Reading(titles={"center": "T"})) == {"titles": {"center": "T"}}


EXPORTED = '''
import numpy as np
import xarray as xr
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import cartopy.crs as ccrs
from shapely.geometry import LineString


def main():
    fig = plt.figure(figsize=(10.0, 8.1))
    ax = fig.add_axes([0.1, 0.0, 0.8, 0.98],
                      projection=ccrs.Orthographic(central_longitude=-42.5, central_latitude=71))
    ax.set_xlim(-1030639, 1522670)
    ax.set_ylim(-1460763, 1092546)
    ax.coastlines(resolution='50m', color='#2F2F2F', linewidth=0.7)
    gl = ax.gridlines(draw_labels=False, color='#555555', linewidth=0.6)
    ax.spines['geo'].set_edgecolor('#000000')
    ax.spines['geo'].set_linewidth(2.0)
    ax.add_geometries([LineString([(x, 66.56) for x in range(-180, 181)])], ccrs.PlateCarree())
    lon, lat, z = load_layer_1()
    cmap = mcolors.LinearSegmentedColormap.from_list('my_colormap', [(0.0, '#FFFFFF'),
                                                                     (1.0, '#000000')])
    norm = mcolors.BoundaryNorm(np.linspace(14.5, 45.5, 32), ncolors=256, extend='both')
    shading = ax.pcolormesh(lon, lat, z, shading='auto', cmap=cmap, norm=norm,
                            transform=ccrs.PlateCarree())
    plt.show()


def load_layer_1():
    """Layer 1."""
    ds = xr.open_dataset('/d/CARRA.nc')
    da = ds['sfcWind'].isel(time=12)
    z = np.asarray(da.transpose('y', 'x').values, dtype=float)
    lat = np.asarray(da['latitude'].values, dtype=float)
    lon = np.asarray(da['longitude'].values, dtype=float)
    if da['latitude'].dims == ('x', 'y'):
        lat, lon = lat.T, lon.T
    hide = (z < 15.0)
    z = np.where(hide, np.nan, z)
    return lon, lat, z


if __name__ == "__main__":
    main()
'''


def test_functions_are_followed_as_plot_studio_exports_them():
    r = SI.read_text(EXPORTED, "/d/plot_simple.py")
    (layer,) = r.layers
    assert (layer.kind, layer.file, layer.variable, layer.time) == \
        ("gridded", "/d/CARRA.nc", "sfcWind", "13"), "main() and load_layer_1() read through"
    assert layer.processing == {"mask_below": 15.0}, "np.where(z < 15, nan, z): Mask by value"
    levels = layer.settings["levels_text"].split(", ")
    assert levels[0] == "14.5" and levels[-1] == "45.5" and len(levels) == 32, "BoundaryNorm"
    assert r.projection == "Orthographic" and r.projection_args == {
        "central_longitude": -42.5, "central_latitude": 71}
    assert r.xlim == (-1030639.0, 1522670.0) and r.ylim == (-1460763.0, 1092546.0)
    assert r.content["coastlines"] and r.content["scale"] == "50m"
    assert r.content["gridlines"] and not r.content["labels"]
    assert r.content["edge"] == {"outline_color": "#000000", "outline_width": 2.0}
    left = " | ".join(n.text for n in r.left_out)
    assert "my_colormap" in left and "add_geometries" in left and "LineString" not in left
    spec = dm.LayerSpec(variable="sfcWind")
    SI.apply_to_spec(spec, layer)
    assert spec.processing["mask_below"] == 15.0 and spec.plot_type == "gridded"
