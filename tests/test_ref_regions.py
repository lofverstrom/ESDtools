"""Standard regions (core/ref_regions.py and their uses): the 58 IPCC AR6
reference regions read from the file shipped (46 land, 15 ocean, three
both) and the CMIP7 domains; found by key, acronym, name or their words;
a point inside by the region's own outline, across the date line too;
their boxes; their edges without the date line's seams (but with the real
stretch of one); and used for the area means (a region series, a region
line layer's reading, Data Studio's table, the map's area mean), the
Pre-process mask (and its script lines), and drawn on a map (and in a
script)."""
from __future__ import annotations

import os

import numpy as np
import pytest

os.environ.setdefault("MPLBACKEND", "Agg")

from esdtools.core import ref_regions as RR  # noqa: E402
from esdtools.core import regions as R  # noqa: E402


def test_the_regions():
    ar6 = RR.ar6()
    assert len(ar6) == 58
    assert sum(r.land for r in ar6) == 46 and sum(r.ocean for r in ar6) == 15
    assert {r.acronym for r in ar6 if r.land and r.ocean} == {"CAR", "MED", "SEA"}
    med = RR.find("MED")
    assert med.key == "ar6:MED" and med.name == "Mediterranean"
    assert med.words == "Mediterranean (AR6 MED)"
    for text in ("ar6:MED", "med", "Mediterranean", "Mediterranean (AR6 MED)"):
        assert RR.find(text) is med, text
    assert RR.find("West & Central Europe").acronym == "WCE"
    assert RR.find("Equatorial Pacific Ocean").acronym == "EPO"
    assert RR.find("nowhere") is None and RR.find("") is None
    assert [r.acronym for r in RR.cmip7()] == ["glb", "nh", "sh", "30S-90S", "antarctica",
                                              "greenland"]
    assert "Iceland" in RR.find("cmip7:greenland").name, "said, not hidden"
    assert len(RR.picks("land")) == 46 and len(RR.picks("cmip7")) == 6
    assert [r.acronym for r in RR.chosen("list", ["MED", "nope", "ar6:WCE"])] == ["MED", "WCE"]
    assert len(RR.chosen("all")) == 58 and RR.chosen("none") == []


def test_inside_and_boxes():
    assert RR.inside([15, 0, 100], [40, 60, 40], ["ar6:MED"]).tolist() == [True, False, False]
    # N. Pacific: two parts either side of 180°; 180° and -180° are one place.
    lon = [179.5, -179.5, 180.0, -180.0, -150.0, 160.0, -125.0]
    assert RR.inside(lon, [30] * 7, ["ar6:NPO"]).all()
    assert not RR.inside([0.0], [30.0], ["ar6:NPO"])[0]
    assert not RR.inside([-100.0], [30.0], ["ar6:NPO"])[0], "Mexico: land"
    assert RR.inside([200.0], [30.0], ["ar6:NPO"])[0], "longitudes 0-360 too"
    assert RR.find("NPO").box == (132.0, -91.7, 7.6, 65.0), "across the date line, east"
    assert RR.box_of(["ar6:MED", "ar6:SAS"])[:2] == (-180.0, 180.0)
    assert RR.inside([0, 0], [10, -10], ["cmip7:nh"]).tolist() == [True, False]
    assert RR.inside([0, 0], [-80, -50], ["cmip7:antarctica"]).tolist() == [True, False]
    assert RR.inside([0], [0], ["ar6:MED", "ar6:EAO"])[0], "in any of them"
    grid = np.meshgrid(np.arange(-179.5, 180, 2.0), np.arange(-89.5, 90, 2.0))
    hits = sum(RR.inside_region(r, *grid).astype(int) for r in RR.ar6())
    assert (hits > 0).mean() > 0.999, "the regions cover the globe"
    assert RR.words_of(["ar6:MED", "ar6:WCE"]) == "MED and WCE (AR6)"


def test_edges():
    runs = RR.edge_runs(RR.find("NPO"))
    pts = np.concatenate(runs)
    # Its halves meet from 7.6°N to 59.9°N on the date line: not drawn there;
    # from 59.9°N to 65°N it borders the Russian Far East: drawn.
    on_seam = pts[np.abs(np.abs(pts[:, 0]) - 180) < 1e-9]
    assert on_seam[:, 1].max() == pytest.approx(65.0)
    assert len(runs) == 2
    assert [r.tolist() for r in RR.edge_runs(RR.find("nh"))] == [[[-180.0, 0.0], [180.0, 0.0]]]
    assert RR.edge_runs(RR.find("glb")) == []
    assert len(RR.edge_runs(RR.find("MED"))) == 1, "a closed outline"
    line = RR.outline(RR.find("MED"))[0]
    assert np.hypot(*np.diff(line, axis=0).T).max() <= RR.DRAW_STEP + 1e-9
    x, y = RR.label_point(RR.find("MED"))
    assert (x, y) == pytest.approx((15.0, 37.5))


def test_names_lead_to_outlines():
    assert R.find_named("SAS")[0] == "S. Asia (AR6 SAS)"
    assert R.shapes_of("S. Asia (AR6 SAS)") == ["ar6:SAS"]
    assert R.shapes_of("Mediterranean") == [], "the map's own box stays a box"
    assert R.shapes_of("Niño 3.4") == [] and R.shapes_of("") == []
    names = [n for n, _b in R.area_mean_boxes()]
    assert "Mediterranean (AR6 MED)" in names and "Global (CMIP7 glb)" in names
    assert "Mediterranean (AR6 MED)" not in [n for n, _b in R.area_mean_boxes(standard=False)]


def _grid_file(tmp_path, xr):
    lat = np.arange(-89.0, 90.0, 2.0)
    lon = np.arange(0.0, 360.0, 2.0)
    LON, LAT = np.meshgrid(lon, lat)
    t = np.arange(4)
    # The value is the longitude east of 0 (so a mean over a polygon and over
    # its box differ), plus the step.
    z = (np.where(LON > 180, LON - 360, LON))[None] + t[:, None, None] + 0 * LAT
    path = str(tmp_path / "g.nc")
    import pandas as pd
    xr.Dataset({"v": (("time", "lat", "lon"), z, {"units": "1"})},
               coords={"time": pd.date_range("2000-01-01", periods=4, freq="MS"),
                       "lat": ("lat", lat, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(path)
    return path, lon, lat


def _expected(lon, lat, key, step=0):
    LON, LAT = np.meshgrid(lon, lat)
    ins = RR.inside(LON, LAT, [key])
    w = np.cos(np.deg2rad(LAT)) * ins
    z = np.where(LON > 180, LON - 360, LON) + step
    return float((z * w).sum() / w.sum()), int(ins.sum())


def test_area_means(tmp_path):
    xr = pytest.importorskip("xarray")
    from esdtools.core import data_model as dm
    from esdtools.core import nc_subset as S
    from esdtools.core import region_series as RS
    from esdtools.render import layer_data as LD
    path, lon, lat = _grid_file(tmp_path, xr)
    store = dm.DatasetStore()
    store.open(path)
    spec = dm.LayerSpec(path=path, variable="v", plot_type="filled")
    for code in ("SAS", "NPO"):
        name, box = R.find_named(code)
        want, n = _expected(lon, lat, f"ar6:{code}")
        s = RS.region_series(spec, store, box, name=name)
        assert s.points == n and float(s.values[0]) == pytest.approx(want, abs=1e-6), code
        plain = RS.region_series(spec, store, box, name="")
        assert plain.points > n, "the box alone holds more"
        line = dm.LayerSpec.from_dict(spec.to_dict())
        line.view, line.axes, line.plot_type = "hovmoller", {"y": ""}, "line"
        line.where = {"mode": "region", "lon0": box[0], "lon1": box[1], "lat0": box[2],
                      "lat1": box[3], "shapes": [f"ar6:{code}"]}
        out, problems = LD.prepare_layers([line], store)
        assert not problems
        assert float(np.asarray(out[0].z)[0]) == pytest.approx(want, abs=1e-5), code
        ds = xr.open_dataset(path)
        table, words = S.region_table(ds, "v", box, [f"ar6:{code}"])
        assert float(table.iloc[0, 1]) == pytest.approx(want, abs=1e-5)
        assert RR.find(code).words in words
        ds.close()


def test_map_area_mean_and_mask(tmp_path):
    xr = pytest.importorskip("xarray")
    from esdtools.core import area_mean as AM
    from esdtools.core import data_model as dm
    from esdtools.core import preprocess as P
    from esdtools.render import layer_data as LD
    path, lon, lat = _grid_file(tmp_path, xr)
    store = dm.DatasetStore()
    store.open(path)
    spec = dm.LayerSpec(path=path, variable="v", plot_type="filled")
    (d,), _p = LD.prepare_layers([spec], store)
    want, _n = _expected(lon, lat, "ar6:SAS")
    m = AM.area_mean(d, RR.find("SAS").box, ["ar6:SAS"])
    assert m.value == pytest.approx(want, abs=1e-4) and "AR6 SAS" in m.region
    # Pre-process › Mask › Standard regions: only SAS kept.
    spec.processing = {"region_on": True, "region_shapes": ["ar6:SAS"]}
    (d2,), problems = LD.prepare_layers([spec], store)
    assert not problems
    z = np.asarray(d2.z, float)
    LON, LAT = np.meshgrid(lon, lat)
    assert np.isfinite(z).sum() == RR.inside(LON, LAT, ["ar6:SAS"]).sum()
    p = P.settings(spec.processing)
    assert P.mask_words(p) == ["inside S. Asia (AR6 SAS)"]
    # ... and keep outside.
    spec.processing = {"region_on": True, "region_shapes": ["ar6:SAS"],
                       "region_keep": "outside"}
    (d3,), _p = LD.prepare_layers([spec], store)
    assert np.isfinite(np.asarray(d3.z, float)).sum() == z.size - np.isfinite(z).sum()


def test_mask_script_lines_run():
    from esdtools.core.steps import CodeContext
    from esdtools.core.steps import masks
    p = {"region_on": True, "region_keep": "inside", "region_shapes": ["ar6:NPO"],
         "region_lat0": -90, "region_lat1": 90, "region_lon0": -180, "region_lon1": 180}
    ctx = CodeContext(spec=None, var=None, store=None, targets=["z"], vector=False,
                      sel_nt={}, scale=1.0, offset=0.0, label="", needs=set(),
                      num=lambda v: f"{float(v):g}", affine=lambda *a: a[0],
                      open_line=lambda s: s)
    lines = masks._region_code(ctx, p)
    lon = np.array([170.0, 0.0])
    lat = np.array([30.0, 31.0])
    z = np.ones((2, 2))
    ns = {"np": np}
    exec("def f(lon, lat, z):\n" + "\n".join(lines) + "\n    return z\n", ns)
    out = ns["f"](lon, lat, z)
    assert np.isfinite(out[:, 0]).all() and np.isnan(out[:, 1]).all(), "170°E in, 0° out"


def test_drawn_and_its_script():
    pytest.importorskip("cartopy")
    import cartopy.crs as ccrs
    import matplotlib.pyplot as plt
    from esdtools.render import region_outlines as RO
    fig = plt.figure()
    ax = fig.add_subplot(projection=ccrs.Robinson())
    ax.set_global()
    assert RO.draw(ax, {"show": "list", "codes": ["ar6:MED", "ar6:NPO"], "labels": True}) == 2
    assert sorted(t.get_text() for t in ax.texts) == ["MED", "NPO"]
    assert len(ax.lines) == 3, "MED's outline; NPO's two halves"
    assert RO.draw(ax, {"show": "none"}) == 0
    lines = RO.code_lines({"show": "list", "codes": ["ar6:MED", "ar6:NPO"]})
    import matplotlib.patheffects as patheffects
    fig2 = plt.figure()
    ax2 = fig2.add_subplot(projection=ccrs.Robinson())
    exec("\n".join(lines), {"np": np, "ax": ax2, "ccrs": ccrs, "patheffects": patheffects})
    assert len(ax2.lines) == 3 and len(ax2.texts) == 2
    plt.close(fig)
    plt.close(fig2)


# -- long names, continents and oceans, the date line joined ---------------------------
@pytest.mark.parametrize("typed, acronym", [
    ("Northwestern North America", "NWN"), ("north-western north america", "NWN"),
    ("N.W. North America", "NWN"), ("Western and Central Europe", "WCE"),
    ("Eastern Europe", "EEU"), ("Southeast Asia", "SEA"), ("the Mediterranean", "MED"),
    ("North Atlantic", "NAO"), ("Bay of Bengal", "BOB"), ("Western Southern Africa", "WSAF"),
    ("East Antarctica", "EAN"), ("Northern Hemisphere", "nh")])
def test_regions_found_by_their_long_names(typed, acronym):
    assert RR.find(typed).acronym == acronym


def test_a_continent_or_an_ocean_is_its_regions():
    assert [r.acronym for r in RR.resolve("Europe")] == ["NEU", "WCE", "EEU", "MED"]
    assert "MED" in [r.acronym for r in RR.resolve("Africa")]
    assert [r.acronym for r in RR.resolve("Pacific")] == ["NPO", "EPO", "SPO"]
    assert [r.acronym for r in RR.resolve("MED")] == ["MED"]
    assert RR.resolve("Atlantis") == []
    every_ar6 = {r.key for _n, rs in RR.groups() for r in rs}
    assert every_ar6 == {r.key for r in RR.ar6()}, "each AR6 region in a group"


def test_regions_cut_at_the_date_line_are_joined_again():
    for acronym in ("RAR", "NPO", "EPO", "SPO"):
        r = RR.find(acronym)
        parts = RR.joined_parts(r)
        assert len(r.parts) == 2 and len(parts) == 1
        lon = parts[0][:, 0]
        assert lon.max() > 180.0 and lon.min() > -180.0, "on beyond 180°"
    assert len(RR.joined_parts(RR.find("MED"))) == 1
