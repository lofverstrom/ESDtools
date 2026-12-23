"""Formulas (core/formula.py): a variable made from a typed expression over a
file's variables; checked, worked out lazily, its units worked out, kept with
the layers, in the exported scripts."""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import formula as F  # noqa: E402


# -- reading and checking -----------------------------------------------------------------
def test_formulas_are_checked():
    p = F.check("sqrt(u^2 + v**2)", ["u", "v", "w"])
    assert p.names == ["u", "v"] and p.expr == "sqrt(u**2 + v**2)"
    assert F.code(p, lambda n: f"ds[{n!r}]") == "np.sqrt(ds['u'] ** 2 + ds['v'] ** 2)"
    for bad, words in (("__import__('os')", "functions"), ("u.real", "no other x.y"),
                       ("ta - 273", "did you mean"), ("u +", "Can't read"),
                       ("'a' * 2", "Only numbers"), ("3 * 4", "no variable"),
                       ("sqrt", "is a function"), ("u if v else w", "A formula is"),
                       ("where(u > 1, u)", "takes 3")):
        with pytest.raises(F.FormulaError, match=words):
            F.check(bad, ["u", "v", "w", "tas"])


def test_evaluate_with_missing_values():
    p = F.check("where(t > 0, sqrt(t), nan) * 2", ["t"])
    out = F.evaluate(p, {"t": np.array([4.0, -1.0, np.nan])})
    assert out[0] == 4.0 and np.isnan(out[1]) and np.isnan(out[2])


def test_units_worked_out():
    def units(expr, have, hints=None):
        return F.units_for(F.check(expr, list(have)), have, hints)[0]
    assert units("tas - 273.15", {"tas": "K"}) == "degC"
    assert units("pr * 86400", {"pr": "kg m-2 s-1"}, {"pr": "precipitation"}) == "mm/day"
    assert units("ps / 100", {"ps": "Pa"}) == "hPa"
    assert units("sqrt(u**2 + v**2)", {"u": "m s-1", "v": "m/s"}) == "m s-1"
    assert units("hypot(u, v)", {"u": "m s-1", "v": "m s-1"}) == "m s-1"
    assert units("u * v", {"u": "m s-1", "v": "m s-1"}) == "m2 s-2"
    assert units("q * 1000", {"q": "kg kg-1"}) in ("g/kg", "kg kg-1")
    assert units("u + T", {"u": "m s-1", "T": "K"}) == ""          # can't add those
    assert units("log(p)", {"p": "Pa"}) == ""
    assert units("2 * t", {"t": "K"}) == "K"


def test_parse_and_format_units():
    assert F.parse_units("kg m-2 s-1") == {"kg": 1, "m": -2, "s": -1}
    assert F.parse_units("W/m2") == {"W": 1, "m": -2}
    assert F.parse_units("m**2 s**-2") == {"m": 2, "s": -2}
    assert F.parse_units("1") == {}
    assert F.format_units({"m": 1.0, "s": -1.0}) == "m s-1"


# -- a formula as a variable of a file ----------------------------------------------------
def _store(ds):
    store = dm.DatasetStore()
    info = dm.DatasetInfo("f.nc", ds, "netcdf")
    for name in ds.variables:
        info.variables[name] = dm.describe_variable(ds, name)
    store._open[dm.normalize_path("f.nc")] = info
    return store, info


def test_formula_variable_in_a_file():
    import test_slicing as SL
    from esdtools.render import map_render as mr

    @SL.with_xr
    def go():
        store, info = _store(SL._years3())
        units, how = store.define_formula("f.nc", "tasC", "tas - 273.15")
        assert units == "degC" and "°C" in how
        var = info.variables["tasC"]
        assert var.plottable and var.time_dim == "time" and var.units == "degC"
        spec = dm.LayerSpec(name="T", path="f.nc", variable="tasC", time_index=14)
        (d,), problems = mr.prepare_layers([spec], store)
        assert not problems, problems
        raw = np.asarray(info.dataset["tas"].values)[14]
        assert np.allclose(d.z, raw - 273.15)
        # Made from a formula: changed, and the one made from it follows.
        store.define_formula("f.nc", "tasF", "tasC * 1.8 + 32")
        assert info.variables["tasF"].units == "degF"
        store.define_formula("f.nc", "tasC", "tas - 273")
        assert np.allclose(np.asarray(info.dataset["tasF"].values)[14],
                           (raw - 273) * 1.8 + 32)
        with pytest.raises(F.FormulaError, match="itself"):
            store.define_formula("f.nc", "tasC", "tasF - 1")
        with pytest.raises(F.FormulaError, match="already has"):
            store.define_formula("f.nc", "tas", "tas * 2")
        assert store.remove_formula("f.nc", "tasC") == ["tasC", "tasF"]
        assert "tasF" not in info.variables
        # Kept with a layer: made again when the plot opens.
        store2, info2 = _store(SL._years3())
        spec.formulas = {"tasC": {"expr": "tas - 273.15", "units": "degC"}}
        (d,), problems = mr.prepare_layers([spec], store2)
        assert not problems and np.allclose(d.z, raw - 273.15)
    go()


def _with(SL, extra):
    """test_slicing's three years of data, with `extra` variables beside tas."""
    base = SL._years3()
    variables = {k: SL.DA(np.asarray(base[k].values), tuple(base[k].dims),
                          dict(getattr(base[k], "attrs", {}) or {}))
                 for k in ("time", "lat", "lon", "tas")}
    variables.update(extra)
    return SL.DS(variables)


def test_formula_needs_the_same_dimensions():
    import test_slicing as SL

    @SL.with_xr
    def go():
        ds = _with(SL, {"depth_v": SL.DA(np.array([1.0, 2.0]), ("depth",), {})})
        store, _info = _store(ds)
        with pytest.raises(F.FormulaError, match="same"):
            store.define_formula("f.nc", "bad", "tas + depth_v")
    go()


def test_formula_spreads_a_variable_over_missing_dimensions():
    """A mask on (lat, lon) times ice on (time, lat, lon): the mask is used
    for every time step."""
    import test_slicing as SL
    from esdtools.render import map_render as mr

    @SL.with_xr
    def go():
        mask = np.array([[1.0, 0.0, 1.0], [0.0, 1.0, 1.0]])
        ds = _with(SL, {"mask": SL.DA(mask, ("lat", "lon"), {})})
        store, info = _store(ds)
        store.define_formula("f.nc", "masked", "tas * mask")
        assert info.variables["masked"].time_dim == "time"
        spec = dm.LayerSpec(name="M", path="f.nc", variable="masked", time_index=14)
        (d,), problems = mr.prepare_layers([spec], store)
        assert not problems, problems
        raw = np.asarray(ds["tas"].values)[14]
        assert np.allclose(d.z, raw * mask)
        # The other way round (the smaller one first) too.
        store.define_formula("f.nc", "masked2", "mask * tas")
        assert info.variables["masked2"].time_dim == "time"
    go()
    # The lazily read piece: a step, and a block of steps.
    arr = np.arange(24.0).reshape(2, 3, 4)
    assert F._spread(np.ones((3, 4)), ("lat", "lon"), ("time", "lat", "lon")).shape == (1, 3, 4)
    assert F._spread(np.ones((4, 3)), ("lon", "lat"), ("time", "lat", "lon")).shape == (1, 3, 4)
    assert (arr * F._spread(np.ones((3, 4)), ("lat", "lon"), ("time", "lat", "lon"))).shape \
        == (2, 3, 4)


# -- a layer made from other layers ---------------------------------------------------------
def test_formula_of_layers():
    import test_slicing as SL
    from esdtools.render import map_render as mr

    @SL.with_xr
    def go():
        store, info = _store(SL._years3())
        a = dm.LayerSpec(name="Late", path="f.nc", variable="tas", time_index=26)
        b = dm.LayerSpec(name="Early", path="f.nc", variable="tas", time_index=2,
                         processing={"unit_to": "degC"})
        c = dm.LayerSpec(name="Change", plot_type="filled",
                         combine={"expr": "A - (B + 273.15)", "refs": {"A": a.uid, "B": b.uid}})
        assert c.is_formula() and not c.is_empty() and c.summary().startswith("A - (B")
        assert dm.layer_problems(c, store) == []
        data, problems = mr.prepare_layers([c, a, b], store)
        assert not problems, problems
        assert [d.index for d in data] == [0, 1, 2]
        raw = np.asarray(info.dataset["tas"].values)
        assert np.allclose(data[0].z, raw[26] - raw[2])          # 20 K warmer
        # K minus °C: units not worked out (the label says the formula).
        assert data[0].units == "" and "(Late) − ((Early) + 273.15)" in data[0].label
        b.processing = {}
        c.combine["expr"] = "A - B"
        data, problems = mr.prepare_layers([c, a, b], store)
        assert data[0].units == "K" and data[0].label.startswith("(Late) − (Early)")
        # A layer gone, or on another grid: said, the others drawn.
        c.combine["refs"]["B"] = "gone"
        data, problems = mr.prepare_layers([c, a, b], store)
        assert len(data) == 2 and "isn't there" in problems[0]
        assert dm.layer_problems(dm.LayerSpec(combine={"expr": " ", "refs": {}}), store)
        # Copied and back: the uid stays.
        back = dm.LayerSpec.from_dict(c.to_dict())
        assert back.uid == c.uid and back.combine == c.combine
    go()


# -- in the exported scripts --------------------------------------------------------------
def test_formulas_in_exported_scripts():
    import json
    import test_figure_code as TF
    import test_slicing as SL
    import test_speed as TS
    from esdtools.core import map_bridge as mb
    from esdtools.export import export_code, notebook_code, simple_code
    from esdtools.render import map_render as mr

    @SL.with_xr
    def go():
        store, _info = _store(SL._years3())
        store.define_formula("f.nc", "tasC", "tas - 273.15")
        store.define_formula("f.nc", "warm", "where(tasC > 0, tasC, nan)")
        a = dm.LayerSpec(name="Late", path="f.nc", variable="warm", time_index=26,
                         visible=False)
        b = dm.LayerSpec(name="Early", path="f.nc", variable="tas", time_index=2)
        c = dm.LayerSpec(name="Change", combine={"expr": "A - (B - 273.15)",
                                                 "refs": {"A": a.uid, "B": b.uid}})
        specs = [a, b, c]
        data, problems = mr.prepare_layers(specs, store)
        assert not problems, problems
        shown = [d for d in data if d.index == 2]            # only the formula drawn

        @TS.with_fakes
        def inner():
            pj, cg = mb._modules
            cg.script = TF._fake_map_script
            simple = simple_code.script(dict(TS.STATE), specs, shown, {"thin": False}, store,
                                        8, 5, "t")
            nb = notebook_code.notebook(dict(TS.STATE), specs, shown, {"thin": False}, store,
                                        8, 5, "t")
            return simple, nb
        simple, nb = inner()
        compile(simple, "<simple>", "exec")
        assert "ds['tasC'] = (ds['tas'] - 273.15).assign_attrs(units='degC')" in simple
        assert "ds['warm'] = (xr.where(ds['tasC'] > 0, ds['tasC'], np.nan))" in simple
        assert simple.index("ds['tasC'] =") < simple.index("ds['warm'] =")
        # The formula of layers reads its layers (drawn or not), then works it out.
        assert "lon, lat, A = load_layer_1()   # A: Late" in simple
        assert "_, _, B = load_layer_2()   # B: Early" in simple
        assert "z = A - (B - 273.15)" in simple
        assert simple.index("def load_layer_3") > simple.index("def load_layer_1")
        cells = json.loads(nb)["cells"]
        text = "\n".join("".join(c["source"]) for c in cells)
        assert "**Formula** (made on the Load page)" in text
        assert "**A formula of layers**: `A - (B - 273.15)`" in text
        for c in cells:
            if c["cell_type"] == "code":
                compile("".join(c["source"]), "<cell>", "exec")
        assert export_code.plan_loaders(shown, specs) == {0: 1, 1: 2, 2: 3}
    go()


def test_numpy_names_and_conditions():
    """np.where as where, numpy.sqrt as sqrt; & | ~ and chained comparisons;
    each comparison beside & or | in brackets."""
    m = np.array([0.0, 1, 2, 3, 4, np.nan])
    names = ["mask_topg", "u", "v"]

    def ev(e):
        return F.evaluate(F.check(e, names), {"mask_topg": m, "u": m, "v": m})

    want = [0, 1, 1, 1, 0, 0]
    for e in ("where((0 < mask_topg) & (mask_topg < 4), 1., 0.)",
              "np.where((mask_topg > 0) & (mask_topg < 4), 1.0, 0.0)",
              "where(0 < mask_topg < 4, 1, 0)",
              "where(mask_topg > 0 and mask_topg < 4, 1, 0)",
              "numpy.where(np.logical_and(u > 0, u < 4), 1, 0)"):
        assert list(ev(e)) == want, e
    assert np.allclose(ev("np.sqrt(u**2 + v**2)"), np.sqrt(2) * m, equal_nan=True)
    assert list(ev("~np.isnan(u)")) == [1, 1, 1, 1, 1, 0]
    assert np.allclose(ev("np.clip(u, 1, 3)"), [1, 1, 2, 3, 3, np.nan], equal_nan=True)
    assert np.isnan(ev("where(u > 2, u, np.nan)")[0])
    for bad in ("0 < u & u < 4", "np.mean(u)", "u.max()", "np.where(u > 1, 1)"):
        with pytest.raises(F.FormulaError):
            F.check(bad, names)
    # Units: a condition has none; np.power and np.square as powers.
    assert F.units_for(F.check("np.isnan(u)", ["u"]), {"u": "m s-1"})[0] == ""
    assert F.units_for(F.check("np.power(u, 2)", ["u"]), {"u": "m s-1"})[0] == "m2 s-2"
    assert F.units_for(F.check("np.square(u)", ["u"]), {"u": "m s-1"})[0] == "m2 s-2"
    # Scripts: numpy's names, the condition kept.
    code = F.code(F.check("where(0 < u < 4, 1, 0)", ["u"]), lambda n: f"ds[{n!r}]")
    assert code == "np.where((0 < ds['u']) & (ds['u'] < 4), 1, 0)"
    assert sorted(F._inputs({"expr": "np.where(u > 0, v, np.nan)"})) == ["u", "v"]


# -- variables on grids a little apart (staggered) ------------------------------------------
def test_stagger_pairs_and_regrid():
    from esdtools.core import stagger as ST
    x1 = np.arange(0.0, 100.0, 10.0)          # cell centres
    x0 = x1[:-1] + 5.0                        # cell edges between them (one fewer)
    assert ST.same_axis(x0, x1) and not ST.same_axis(x0, x1 + 500.0)
    plan = ST.pairs(("time", "y0", "x0"), {"y0": x0, "x0": x0},
                    ("time", "y1", "x1"), {"y1": x1, "x1": x1})
    assert plan == {"y0": "y1", "x0": "x1"}
    assert ST.pairs(("y0",), {"y0": x0}, ("y1",), {"y1": x1 + 1e4}) is None
    assert ST.pairs(("time", "y1"), {}, ("time", "y1", "x1"), {}) == {}
    # Linear between neighbours; the outer half cell takes the end value.
    got = ST.regrid(x0, {0: (x0, x1)})
    assert np.allclose(got, [5.0, 10, 20, 30, 40, 50, 60, 70, 80, 85.0])
    # Categories: the nearest point, never averaged.
    cats = np.array([1, 1, 2, 2, 2, 3, 3, 3, 3])
    near = ST.regrid(cats, {0: (x0, x1)}, nearest=True)
    assert set(np.unique(near)) <= {1.0, 2.0, 3.0}
    # Beyond a cell's reach: missing.
    far = ST.regrid(np.ones(3), {0: (np.array([0.0, 1.0, 2.0]), np.array([1.5, 4.0]))})
    assert far[0] == 1.0 and np.isnan(far[1])
    # Descending coordinates (latitudes north to south) too.
    assert np.allclose(ST.regrid(x0[::-1], {0: (x0[::-1], x1[::-1])})[::-1],
                       ST.regrid(x0, {0: (x0, x1)}))
    assert ST.categorical(np.int32) and ST.categorical(np.float32, {"flag_values": "0b, 1b"})
    assert ST.categorical(np.float32, {"interpolation": "nearest neighbor"})
    assert not ST.categorical(np.float32, {"interpolation": "bilinear"})


def test_formula_over_staggered_grids():
    """usfc on (time, y0, x0) and thk on (time, y1, x1) (ISMIP6): a formula of
    both is on thk's grid (it has the latitudes and longitudes), usfc put on
    it linearly; an integer mask by the nearest point."""
    import test_slicing as SL

    @SL.with_xr
    def go():
        base = SL._years3()
        lat0 = np.array([-40.0, 40.0])
        lon0 = np.array([10.0, 100.0, 190.0])
        u0 = np.broadcast_to(lon0[None, None, :], (36, 2, 3)).copy()
        cat = np.array([[1, 2, 2], [3, 3, 4]], dtype=np.int32)
        ds = _with(SL, {"lat0": SL.DA(lat0, ("lat0",), {}),
                        "lon0": SL.DA(lon0, ("lon0",), {}),
                        "u0": SL.DA(u0, ("time", "lat0", "lon0"), {"units": "m/yr"}),
                        "cat0": SL.DA(cat, ("lat0", "lon0"),
                                      {"interpolation": "nearest neighbor"})})
        store, info = _store(ds)
        store.define_formula("f.nc", "both", "tas + u0")
        got = np.asarray(info.dataset["both"].values)
        tas = np.asarray(base["tas"].values)
        assert got.shape == tas.shape, "on tas's grid (its latitudes and longitudes)"
        assert np.allclose(got[14], tas[14] + np.array([10.0, 90.0, 180.0])[None, :])
        assert "u0: lat0 -> lat, lon0 -> lon (linear)" in \
            info.dataset["both"].attrs.get("regridded", "")
        store.define_formula("f.nc", "kept", "where(cat0 >= 3, tas, nan)")
        kept = np.asarray(info.dataset["kept"].values)[0]
        assert np.isnan(kept[0]).all() and np.isfinite(kept[1]).all()
    go()


def test_mask_on_a_staggered_grid():
    """A mask (a basin number on y0, x0) for data on y1, x1: put on the
    data's grid by the nearest point (a category), not left out."""
    import types
    from esdtools.render import layer_data as LD
    x1, y1 = np.arange(0.0, 50.0, 10.0), np.arange(0.0, 40.0, 10.0)
    x0, y0 = x1[:-1] + 5.0, y1[:-1] + 5.0
    basin = np.arange(12.0).reshape(3, 4)

    class Da:
        dtype, attrs = np.dtype(np.int32), {}

        def __getitem__(self, d):
            return types.SimpleNamespace(values={"y0": y0, "x0": x0}[d])
    ds = {"y1": types.SimpleNamespace(values=y1), "x1": types.SimpleNamespace(values=x1)}
    info = types.SimpleNamespace(dataset=ds)
    mvar = types.SimpleNamespace(y_dim="y0", x_dim="x0")
    var = types.SimpleNamespace(y_dim="y1", x_dim="x1")
    got = LD.on_staggered_grid(basin, Da(), mvar, info, var, (4, 5))
    assert got is not None and got.shape == (4, 5)
    assert set(np.unique(got)) <= set(basin.ravel()), "the nearest point's, never averaged"
    far = types.SimpleNamespace(y_dim="y1", x_dim="x1")
    ds_far = {"y1": types.SimpleNamespace(values=y1 + 1e5),
              "x1": types.SimpleNamespace(values=x1)}
    assert LD.on_staggered_grid(basin, Da(), mvar, types.SimpleNamespace(dataset=ds_far),
                                far, (4, 5)) is None, "another grid altogether: not this"


def test_staggered_formula_in_scripts():
    """Written into a script as Plot Studio works it out: interp onto the
    other grid (nearest for categories), renamed to its dimensions."""
    from esdtools.export import export_code as X
    line = X._on_grid_code("usfc", {"y0": "y1", "x0": "x1"}, False)
    assert line.startswith("ds['usfc'].interp(y0=ds['y1'].values, method='linear'")
    assert ".rename(x0='x1')" in line and line.endswith("assign_coords(y1=ds['y1'], x1=ds['x1'])")
    assert "method='nearest'" in X._on_grid_code("basin", {"y0": "y1"}, True)
    assert X._on_grid_code("thk", {}, False) == "ds['thk']"


# -- a variable cut by position: u[1, 1:, :-1] --------------------------------------------
def test_cut_by_position_is_read_and_checked():
    p = F.check("thk[:, 1:] - thk[:, :-1]", ["thk", "u"], pieces=True)
    assert p.names == ["thk[:, 1:]", "thk[:, :-1]"]
    assert p.subs["thk[:, 1:]"].key == (slice(None), slice(1, None))
    q = F.check("u[1, 1:, :-1] * 2", ["u"], pieces=True)
    assert q.subs["u[1, 1:, :-1]"].key == (1, slice(1, None), slice(None, -1))
    assert F.check("v[::2] + v[-1]", ["v"], pieces=True).names == ["v[::2]", "v[-1]"]
    with pytest.raises(F.FormulaError, match="Load Data"):
        F.check("u[0]", ["u"])                 # (a layer made from layers: not here)
    for bad, words in (("u[0.5]", "whole numbers"), ("u[::0]", "step"),
                       ("sqrt(u)[0]", "Only a variable"), ("u[v]", "whole numbers")):
        with pytest.raises(F.FormulaError, match=words):
            F.check(bad, ["u", "v"], pieces=True)
    info = dm.VarInfo("u", dims=("time", "y", "x"), shape=(2, 4, 5), time_dim="time",
                      y_dim="y", x_dim="x")
    got = F.resolve(q, {"u": info})["u[1, 1:, :-1]"]
    assert got.dims == ("y", "x") and got.shape == (3, 4) and got.time_dim is None
    for expr, words in (("u[2]", "beyond time"), ("u[0, 4:]", "picks nothing"),
                        ("u[0, 0, 0, 0]", "brackets pick 4")):
        with pytest.raises(F.FormulaError, match=words):
            F.resolve(F.check(expr, ["u"], pieces=True), {"u": info})
    with pytest.raises(F.FormulaError, match="different lengths along y"):
        r = F.check("u[:, 1:] - u", ["u"], pieces=True)
        F._full_dims(F.resolve(r, {"u": info}), r.names)


def test_cut_by_position_in_a_file():
    """thk[:, 1:] - thk[:, :-1]: a difference along the rows, on a dimension
    of its own (<name>_<dim>, its coordinate cut alike); a step of one with
    the other's every step; in the script as on the Load Data page."""
    import test_slicing as SL

    @SL.with_xr
    def go():
        base = SL._years3()
        tas = np.asarray(base["tas"].values)
        store, info = _store(_with(SL, {}))
        store.define_formula("f.nc", "dlat", "tas[:, 1:] - tas[:, :-1]")
        got = info.dataset["dlat"]
        assert tuple(got.dims) == ("time", "dlat_lat", "lon")
        assert np.allclose(np.asarray(got.values), tas[:, 1:] - tas[:, :-1])
        assert np.allclose(np.asarray(info.dataset["dlat_lat"].values), [45.0])
        assert info.variables["dlat"].shape == (36, 1, 3)
        store.define_formula("f.nc", "anom", "tas - tas[0]")
        assert tuple(info.dataset["anom"].dims) == ("time", "lat", "lon")
        assert np.allclose(np.asarray(info.dataset["anom"].values), tas - tas[0])
        store.remove_formula("f.nc", "dlat")
        assert "dlat_lat" not in info.dataset.variables
        # The exported script cuts it alike (Variables: matched by name).
        store.define_formula("f.nc", "dlat", "tas[:, 1:] - tas[:, :-1]")
        from esdtools.export import export_code as X
        spec = dm.LayerSpec(name="D", path="f.nc", variable="dlat")
        text = "\n".join(X.formula_lines(spec, store))
        assert "ds['tas'].variable[:, 1:] - ds['tas'].variable[:, :-1]" in text
        assert "dims=('time', 'dlat_lat', 'lon')" in text
        assert "'dlat_lat': ds['lat'].values[1:]" in text
    go()
