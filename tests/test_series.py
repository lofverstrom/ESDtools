"""Figures in bulk (core/series.py): members made from a template (each
month of a monthly climatology, the seasons and the annual mean, steps,
files, levels), their panels, one color range for all, and a series kept
with a project. On the stand-in xarray (tests/fake_xr.py) when the real one
isn't installed."""
from __future__ import annotations

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

from test_slicing import DA, DS, with_xr  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import series as SR  # noqa: E402
from esdtools.core import slicing, timeline  # noqa: E402
from esdtools.render import composer as cp  # noqa: E402


class _Store:
    def __init__(self, ds, path="f.nc"):
        self.info = dm.DatasetInfo(path, ds, "netcdf")
        for name in ds.variables:
            self.info.variables[name] = dm.describe_variable(ds, name)

    def open(self, path):
        return self.info

    get = open


def _monthly(years=3, offset=0.0, levels=False):
    """tas: each step's value = its month (1-12) + 10 x its year (0, 1, 2)."""
    t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(years) for m in range(1, 13)],
                 dtype="datetime64[ns]")
    lat, lon = np.linspace(-60, 60, 5), np.arange(0, 360, 45.0)
    n = len(t)
    vals = np.zeros((n, 5, 8))
    for i in range(n):
        vals[i] = (i % 12 + 1) + 10 * (i // 12) + offset
    variables = {"time": DA(t, ("time",)), "lat": DA(lat, ("lat",), {"units": "degrees_north"}),
                 "lon": DA(lon, ("lon",), {"units": "degrees_east"}),
                 "tas": DA(vals, ("time", "lat", "lon"), {"units": "K"})}
    if levels:
        plev = np.array([850.0, 500.0, 200.0])
        variables["plev"] = DA(plev, ("plev",), {"units": "hPa"})
        variables["ta"] = DA(np.repeat(vals[:, None], 3, axis=1) + np.arange(3)[None, :, None, None],
                             ("time", "plev", "lat", "lon"), {"units": "K"})
    return _Store(DS(variables))


def _template(processing=None, titles=None):
    spec = dm.LayerSpec(path="f.nc", variable="tas", plot_type="filled",
                        processing=dict(processing or {}))
    return cp.make_panel("Temperature", [spec], {}, {"titles": dict(titles or {"left": "Temp"})},
                         held={0: (0.0, 1.0)}, screen_in=(10, 5))


def _field(series, member, store):
    datas, problems = cp.panel_layers(SR.member_panel(series, member), store)
    assert not problems, problems
    return datas[0]


@with_xr
def test_what_a_plot_allows():
    store = _monthly()
    got = SR.available(_template({"time_mean": "monthly", "time_mean_months": list(range(1, 13))}), store)
    assert got["months"] == got["seasons"] == got["steps"] == got["files"] == ""
    assert "vertical" in got["levels"]
    plain = SR.available(_template(), store)
    assert "monthly climatology" in plain["months"] and plain["seasons"] == ""


@with_xr
def test_each_month_of_the_climatology():
    store = _monthly()
    tpl = _template({"time_mean": "monthly", "time_mean_months": list(range(1, 13))})
    members = SR.month_members(tpl, store)
    assert [m["label"] for m in members] == list(SR.MONTH_ABBR), "January first"
    assert members[0]["change"] == {"0": {"time_index": 0}}
    assert members[0]["words"] == {"member": "Jan", "month": "January", "mon": "Jan"}
    series = SR.make_series(tpl, "months", members, colors="each")
    # Each member shows its month's mean over the three years: m + 10.
    for m, member in ((1, members[0]), (7, members[6]), (12, members[11])):
        d = _field(series, member, store)
        assert np.allclose(d.z, m + 10.0), (m, float(np.mean(d.z)))
    # Only some months.
    assert [m["label"] for m in SR.month_members(tpl, store, [12, 1, 2])] == ["Dec", "Jan", "Feb"]
    try:
        SR.month_members(_template(), store)
    except SR.SeriesError as exc:
        assert "monthly climatology" in str(exc)
    else:
        raise AssertionError("refused without a monthly climatology")


@with_xr
def test_seasons_and_the_annual_mean():
    store = _monthly()
    tpl = _template({"time_mean": "monthly", "time_mean_months": list(range(1, 13)),
                     "time_mean_start": 12, "time_mean_stop": 35})
    members = SR.season_members(tpl, store)
    assert [m["label"] for m in members] == ["DJF", "MAM", "JJA", "SON", "Annual"]
    assert members[0]["words"]["season"] == "DJF"
    series = SR.make_series(tpl, "seasons", members, colors="each")
    # Within the template's base period (its 2nd and 3rd years): MAM = 4 + 15.
    d = _field(series, members[1], store)
    assert np.allclose(d.z, 4.0 + 15.0), float(np.mean(d.z))
    # The steps averaged: only those years.
    spec = dm.LayerSpec.from_dict(SR.member_panel(series, members[1])["layers"][0])
    var = store.info.variables["tas"]
    idx, words = slicing.time_steps(spec, var, store.info)
    assert idx == [14, 15, 16, 26, 27, 28] and "2001–2002" in words, (idx, words)
    # Annual: every month of those years.
    d = _field(series, members[4], store)
    assert abs(float(np.mean(d.z)) - (6.5 + 15.0)) < 0.1


@with_xr
def test_steps_files_and_levels(tmp_path):
    store = _monthly(levels=True)
    tpl = _template()
    steps = SR.step_members(tpl, store, [0, 5, 99])
    assert [m["change"] for m in steps] == [{"0": {"time_index": 0}}, {"0": {"time_index": 5}}]
    assert steps[1]["label"].startswith("2000-06")
    files = SR.file_members(tpl, ["/runs/a.nc", "/runs/b.nc"], ["Control", ""])
    assert [m["label"] for m in files] == ["Control", "b"]
    assert files[1]["change"] == {"0": {"path": "/runs/b.nc"}}
    spec = dm.LayerSpec(path="f.nc", variable="ta", plot_type="filled", level_index=0)
    ltpl = cp.make_panel("T", [spec], {}, {})
    levels = SR.level_members(ltpl, store, [0, 2])
    assert [m["change"] for m in levels] == [{"0": {"level_index": 0}}, {"0": {"level_index": 2}}]
    assert "850" in levels[0]["label"] and "200" in levels[1]["label"]


def test_member_panels_inherit_the_template():
    tpl = _template(titles={"left": "Temp", "right": ""})
    tpl["options"]["frame"] = {"date": "2000-01-15"}
    tpl["held_vectors"] = {"1": {"arrow_scale": 40.0}}
    members = [SR._member("djf", "DJF", {0: {"processing": {"time_mean": "months",
                                                             "time_mean_months": [12, 1, 2]}}},
                          {"season": "DJF"})]
    series = SR.make_series(tpl, "seasons", members)
    p = SR.member_panel(series, members[0])
    assert p["id"] == f"{series['id']}-djf" and p["series"] == series["id"] and p["member"] == "djf"
    assert p["layers"][0]["processing"]["time_mean_months"] == [12, 1, 2]
    assert p["options"]["titles"]["left"] == "Temp", "the template's own title"
    assert p["options"]["titles"]["right"] == "{member}", "the member's name"
    assert "frame" not in p["options"], "the template's date isn't the member's"
    assert p["options"]["series_words"] == {"member": "DJF", "season": "DJF"}
    # Colors: the template's until the span is worked out, then the span.
    assert p["held"] == {"0": [0.0, 1.0]}
    assert SR.member_panel(dict(series, colors="each"), members[0])["held"] == {}
    spanned = SR.with_shared(series, {"0": (2.0, 9.0)}, {"1": {"arrow_scale": 60.0}})
    q = SR.member_panel(spanned, members[0])
    assert q["held"] == {"0": [2.0, 9.0]} and q["held_vectors"]["1"]["arrow_scale"] == 60.0
    # The name beside the letter instead of in a title.
    r = SR.member_panel(dict(series, label="letter"), members[0])
    assert r["letter_label"] == "DJF" and r["options"]["titles"]["right"] == ""
    # A changed template: same ids; the span to be worked out again.
    new = dict(tpl, map={"projection": "Robinson"})
    again = SR.rebuild(spanned, new)
    assert again["id"] == series["id"] and again["held"] == {}
    assert SR.member_panel(again, members[0])["map"] == {"projection": "Robinson"}
    # The words in titles; empty outside a series.
    assert timeline.fill("{season} mean, {member}", p["options"]["series_words"]) == \
        "DJF mean, DJF"
    assert timeline.fill("T {member}", {}) == "T "
    # The grid for n members.
    assert SR.grid_for(12) == (3, 4) and SR.grid_for(5) == (2, 3) and SR.grid_for(2) == (1, 2)


@with_xr
def test_one_range_for_all():
    store = _monthly()
    tpl = _template({"time_mean": "monthly", "time_mean_months": list(range(1, 13))})
    series = SR.make_series(tpl, "months", SR.month_members(tpl, store))
    calls = []
    held, arrows = SR.shared_ranges(series, store, progress=lambda n, t, w: calls.append(n))
    lo, hi = held["0"]
    assert lo == 11.0 and hi >= 22.0, held                # January to December
    assert calls == list(range(1, 13)) and arrows == {}
    spanned = SR.with_shared(series, held, arrows)
    for member in spanned["members"]:
        assert SR.member_panel(spanned, member)["held"]["0"] == [lo, hi]


@with_xr
def test_kept_with_a_project(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "f.nc").write_bytes(b"x")
    (data / "run2.nc").write_bytes(b"x")
    spec = dm.LayerSpec(path=str(data / "f.nc"), variable="tas", plot_type="filled")
    tpl = cp.make_panel("T", [spec], {}, {})
    series = SR.make_series(tpl, "files", SR.file_members(
        tpl, [str(data / "f.nc"), str(data / "run2.nc")]), label="letter")
    panels = SR.build_panels(series)
    lay = cp.Layout(rows=1, cols=2, cells=[p["id"] for p in panels])
    path = tmp_path / "fig.esdfig"
    doc = cp.project_doc(panels, lay, str(path), series=[series])
    cp.write_project(str(path), json.loads(json.dumps(doc)))
    # Moved, with its data, somewhere else: found again.
    moved = tmp_path / "moved"
    os.rename(tmp_path / "data", tmp_path / "keep")
    (moved / "data").mkdir(parents=True)
    for name in ("f.nc", "run2.nc"):
        (moved / "data" / name).write_bytes(b"x")
    os.replace(path, moved / "fig.esdfig")
    found = []
    got, _lay, _notes = cp.read_project(str(moved / "fig.esdfig"), series_out=found)
    assert len(found) == 1 and found[0]["id"] == series["id"] and found[0]["label"] == "letter"
    assert found[0]["template"]["layers"][0]["path"] == str(moved / "data" / "f.nc")
    assert found[0]["members"][1]["change"]["0"]["path"] == str(moved / "data" / "run2.nc")
    assert got[1]["series"] == series["id"] and got[1]["member"] == "f1"
    assert got[1]["letter_label"] == "run2"
    assert SR.normalize_series({"kind": "nope"}) is None
    assert SR.normalize_series(dict(series, members=[])) is None


def test_titles_and_letters_use_the_member():
    from esdtools.render import figure
    from esdtools.render.defaults import options_for
    opts = options_for({"series_words": {"member": "JJA", "season": "JJA"}})
    words = figure._frame_words(opts, [])
    assert words["member"] == "JJA" and words["season"] == "JJA"
    lay = cp.Layout(rows=1, cols=1, cells=["p"], letter_style="paren")
    item = {"n": 0, "pid": "p"}
    assert cp.letter_text(item, {"p": {"letter_label": "JJA"}}, lay) == "(a) JJA"
    assert cp.letter_text(item, {"p": {}}, lay) == "(a)"
    keep = cp.normalize_panel({"layers": [], "series": "s1", "member": "jja",
                               "letter_label": "JJA", "own": True})
    assert (keep["series"], keep["member"], keep["letter_label"], keep["own"]) == \
        ("s1", "jja", "JJA", True)


# ---------------------------------------------------------------------------
# Phase 2: a file per member, other members, names, the estimate
# ---------------------------------------------------------------------------
@with_xr
def test_a_file_per_member(tmp_path):
    from esdtools.render import draw
    store = _monthly()
    tpl = _template({"time_mean": "monthly", "time_mean_months": list(range(1, 13))})
    series = SR.make_series(tpl, "seasons", SR.season_members(tpl, store), name="tas DJF")
    saved = []

    def fake_save(path, state, layers, w, h, dpi, opts, fmt=""):
        saved.append((os.path.basename(path), w, h, dpi, fmt, opts["series_words"]["member"]))
        open(path, "wb").write(b"x")

    real = draw.save
    draw.save = fake_save
    try:
        _files_saved(series, store, tmp_path, saved)
    finally:
        draw.save = real


def _files_saved(series, store, tmp_path, saved):
    steps = []
    out = SR.save_members(series, store, str(tmp_path / "out"), "{var}_{member}", "png", 100,
                          progress=lambda n, t, w: steps.append((n, t)))
    names = [os.path.basename(p) for p in out]
    assert names == ["tas_DJF.png", "tas_MAM.png", "tas_JJA.png", "tas_SON.png",
                     "tas_Annual.png"], names
    assert all(os.path.exists(p) for p in out)
    # Drawn at the Plot page's size (10 x 5 in), a picture 10 in wide at 100 dpi.
    assert saved[0][1:5] == (10.0, 5.0, 100, "png"), saved[0]
    assert saved[2][5] == "JJA"
    assert steps[0] == (0, 5) and steps[-1] == (5, 5)
    # Cancelled after two: two files.
    seen = []
    out = SR.save_members(series, store, str(tmp_path / "two"), fmt="pdf",
                          progress=lambda n, t, w: seen.append(n),
                          cancelled=lambda: len(seen) >= 2)
    assert len(out) == 2 and out[0].endswith(".pdf")
    assert SR.member_file_name(series, series["members"][0], "{series}-{season}", "svg") \
        == "tas_DJF-DJF.svg"


def test_other_members_and_names():
    spec = dm.LayerSpec(path="f.nc", variable="tas", plot_type="filled")
    tpl = cp.make_panel("T", [spec], {}, {})
    members = [SR._member(k, k, {0: {"time_index": i}}) for i, k in enumerate("abc")]
    series = SR.make_series(tpl, "steps", members, colors="held")
    assert SR.default_name(tpl, "seasons") == "tas (seasons)"
    named = dm.LayerSpec(path="f.nc", variable="tas", name="Air", auto_named=False)
    assert SR.default_name(cp.make_panel("T", [named], {}, {}), "months") == "Air (months)"
    assert not SR.needs_shared(series)
    assert SR.needs_shared(dict(series, colors="span"))
    vec = cp.make_panel("V", [dm.LayerSpec(path="f.nc", variable="u", plot_type="vector")], {}, {})
    assert SR.needs_shared(SR.make_series(vec, "steps", members, colors="each"))
    assert not SR.needs_shared(SR.make_series(vec, "steps", members, colors="each",
                                              arrows="held"))
    fewer = SR.with_members(dict(series, held={"0": [0, 1]}), members[:2], colors="each",
                            label="letter")
    assert [m["key"] for m in fewer["members"]] == ["a", "b"] and fewer["id"] == series["id"]
    assert fewer["colors"] == "each" and fewer["label"] == "letter" and fewer["held"] == {}
    assert SR.panel_id(fewer, members[0]) == SR.panel_id(series, members[0])
    for bad in ([], [members[0], members[0]]):
        try:
            SR.with_members(series, bad)
        except SR.SeriesError:
            pass
        else:
            raise AssertionError("refused")
    text = SR.estimate(members, "steps", "span", files=True)
    assert text.startswith("3 panels") and "9 times" in text and "one color range" in text
    assert SR.estimate([], "steps") == "No members chosen."
    assert "3 times" in SR.estimate(series)


# ---------------------------------------------------------------------------
# Phase 3: two ways at once, differences, following the template again
# ---------------------------------------------------------------------------
def _two(kind="seasons", row_kind="files", **kw):
    spec = dm.LayerSpec(path="f.nc", variable="tas", plot_type="filled",
                        settings={"cmap": "viridis"})
    tpl = cp.make_panel("T", [spec], {}, {"titles": {"left": "Temp"}})
    cols = [SR._member(k.lower(), k, {0: {"processing": {"time_mean": "months"}}},
                       {"season": k}) for k in ("DJF", "JJA", "ANN")]
    rows = [SR._member(f"f{i}", n, {0: {"path": f"{n}.nc"}}) for i, n in enumerate(("obs", "run"))]
    return SR.make_series(tpl, kind, cols, rows=rows, row_kind=row_kind, **kw), cols, rows


def test_two_way_cells():
    series, cols, rows = _two(label="edges")
    got = SR.cells(series)
    assert [c["label"] for c in got] == ["DJF · obs", "JJA · obs", "ANN · obs",
                                         "DJF · run", "JJA · run", "ANN · run"]
    assert SR.grid_of(series) == (2, 3)
    c = got[4]
    assert c["change"] == {"0": {"processing": {"time_mean": "months"}, "path": "run.nc"}}
    assert c["words"]["row"] == "run" and c["words"]["column"] == "JJA"
    assert c["words"]["season"] == "JJA"
    p = SR.member_panel(series, got[0])
    assert p["options"]["titles"]["center"] == "{column}", "the column's name over the top row"
    assert p["options"]["titles"]["left"] == "Temp  {row}", "the row's in the first column"
    p = SR.member_panel(series, got[4])
    assert "center" not in p["options"]["titles"] and p["options"]["titles"]["left"] == "Temp"
    assert SR.panel_id(series, got[4]) == f"{series['id']}-f1_jja"
    for bad in (("seasons", "seasons"), ("months", "steps")):
        try:
            SR.check_kinds(*bad)
        except SR.SeriesError:
            pass
        else:
            raise AssertionError(bad)
    SR.check_kinds("months", "files")
    # Read back.
    again = SR.normalize_series(json.loads(json.dumps(series)))
    assert [c["key"] for c in SR.cells(again)] == [c["key"] for c in got]
    assert again["row_kind"] == "files"
    # Rows taken away: one way again.
    one = SR.with_members(series, cols, rows=[])
    assert len(SR.cells(one)) == 3 and one["row_kind"] == ""


def test_differences():
    series, cols, rows = _two(minus={"axis": "rows", "key": "f0"})
    got = SR.cells(series)
    assert [c.get("reference", False) for c in got] == [True] * 3 + [False] * 3
    run_jja = got[4]
    assert run_jja["label"] == "JJA · run − obs" and run_jja["words"]["minus"] == "obs"
    p = SR.member_panel(series, run_jja)
    assert p["minus"]["label"] == "obs"
    assert p["minus"]["layers"][0]["path"] == "obs.nc"
    assert p["minus"]["layers"][0]["processing"] == {"time_mean": "months"}
    st = p["layers"][0]["settings"]
    assert st["range"] == "symmetric" and st["cmap"] == SR.DIFF_CMAP
    ref = SR.member_panel(series, got[0])
    assert "minus" not in ref and ref["layers"][0]["settings"]["cmap"] == "viridis"
    # Left out: only the differences, a 1 x 3 grid.
    lean = SR.with_members(series, cols, show_reference=False)
    assert len(SR.cells(lean)) == 3 and SR.grid_of(lean) == (1, 3)
    # A season minus the annual mean (one way): ANN shown as it is.
    one = SR.make_series(series["template"], "seasons", cols, minus={"key": "ann"},
                         diff_colors="template")
    labels = [c["label"] for c in SR.cells(one)]
    assert labels == ["DJF − ANN", "JJA − ANN", "ANN"], labels
    p = SR.member_panel(one, SR.cells(one)[0])
    assert p["layers"][0]["settings"]["cmap"] == "viridis", "the template's colors kept"
    # Its reference taken out of the members: no differences any more.
    assert SR.with_members(one, cols[:2])["minus"] == {}
    try:
        SR.make_series(series["template"], "seasons", cols, minus={"key": "nope"})
    except SR.SeriesError:
        pass
    else:
        raise AssertionError("an unknown reference refused")
    assert "difference" in SR.estimate(one)


@with_xr
def test_difference_values():
    store = _monthly()
    tpl = _template({"time_mean": "monthly", "time_mean_months": list(range(1, 13))})
    members = SR.season_members(tpl, store)
    series = SR.make_series(tpl, "seasons", members, minus={"key": "ann"})
    got = {c["key"]: c for c in SR.cells(series)}
    d = _field(series, got["jja"], store)
    assert np.allclose(d.z, 7.0 - 6.5, atol=0.02), float(np.mean(d.z))   # JJA minus the year (days weighed)
    assert "minus Annual" in d.steps
    held, _ = SR.shared_ranges(series, store)
    assert held["diff:0"][0] == -held["diff:0"][1], "differences: symmetric about zero"
    assert held["0"][0] >= 10.0, "the annual mean's own range"
    spanned = SR.with_shared(series, held, {})
    p = SR.member_panel(spanned, got["djf"])
    assert p["held"] == {"0": held["diff:0"]}
    assert SR.member_panel(spanned, got["ann"])["held"] == {"0": held["0"]}


def test_follow_the_template_again():
    series, cols, rows = _two()
    cell = SR.cells(series)[1]
    p = SR.follow_template(series, cell["key"])
    assert p["id"] == SR.panel_id(series, cell) and p["member"] == cell["key"]
    assert SR.follow_template(series, "nope") is None


def test_subtract_fields_on_other_grids():
    from esdtools.render import difference as D
    lon, lat = np.arange(0, 360, 90.0), np.array([-45.0, 45.0])
    z = np.ones((2, 4))
    rlon, rlat = np.arange(-180, 180, 45.0), np.array([-60.0, 0.0, 60.0])
    rz = np.arange(24, dtype=float).reshape(3, 8)
    _lon, _lat, out = D.subtract_fields((lon, lat, z), (rlon, rlat, rz))
    # lon 0 -> rlon 0 (index 4); lat -45 -> -60 (row 0), 45 -> 60 (row 2).
    assert out[0, 0] == 1 - rz[0, 4] and out[1, 2] == 1 - rz[2, 0]
    same = D.subtract_fields((lon, lat, z), (lon, lat, z * 3))
    assert np.allclose(same[2], -2.0)
    try:
        D.subtract_fields((lon, lat, z), (rlon, rlat, rz[:2]))
    except ValueError:
        pass
    else:
        raise AssertionError("a grid that can't be matched")
