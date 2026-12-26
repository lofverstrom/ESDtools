"""Export > Jupyter notebook (export/notebook_code.py): the simple script as a
notebook, a cell per step with a short explanation, in the app's order
(Load, each Pre-process step, Plot); its drawing cells run one after another
as Jupyter runs them (the figure let go by pyplot after each cell)."""
import json
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import map_bridge as mb  # noqa: E402


def _cells(text):
    nb = json.loads(text)
    assert nb["nbformat"] == 4 and nb["metadata"]["kernelspec"]["name"] == "python3"
    out = []
    for c in nb["cells"]:
        assert c["cell_type"] in ("markdown", "code")
        assert all(isinstance(s, str) for s in c["source"])
        out.append((c["cell_type"], "".join(c["source"])))
    return out


def test_notebook_cells_run_in_turn():
    import test_figure_code as TF
    import test_speed as TS
    from esdtools.export import notebook_code as NB

    @TS.with_fakes
    def go():
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        pj, cg = mb._modules
        cg.script = TF._fake_map_script
        layers = TS._layers()
        specs = [dm.LayerSpec(name=d.name, plot_type=d.kind, path="/data/t.nc",
                              variable="tas") for d in layers]
        cells = _cells(NB.notebook(dict(TS.STATE), specs, layers, {"thin": False},
                                   TF._store(), 8, 5, "t"))
        md = [t for k, t in cells if k == "markdown"]
        code = [t for k, t in cells if k == "code"]
        for t in code:
            compile(t, "<cell>", "exec")
        assert any(t.startswith("# Load and Pre-process") for t in md)
        assert [t.split("\n")[0] for t in md if t.startswith("## Layer")] == \
            ["## Layer 1: T", "## Layer 2: P", "## Layer 3: Q"]
        assert any(t.startswith("### T: filled contours") for t in md)
        assert not any("plt.colorbar(" in t for t in code), "pyplot's would start a new figure"
        assert "import cartopy.feature" not in code[0], "unused imports go"
        # Run: the imports, then (instead of reading files) each layer's data,
        # then the drawing cells, each as a cell of its own.
        feature = types.ModuleType("cartopy.feature")
        saved = {k: sys.modules.get(k) for k in ("cartopy.feature", "xarray")}
        sys.modules["cartopy.feature"] = feature
        sys.modules["cartopy"].feature = feature
        if saved["xarray"] is None:
            sys.modules["xarray"] = types.ModuleType("xarray")
        ns = {"__name__": "notebook"}
        try:
            exec(compile(code[0], "<imports>", "exec"), ns)  # noqa: S102
        finally:
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
        for i, d in enumerate(layers, 1):
            ns[f"layer_{i}"] = (d.lon, d.lat, d.z)
        start = next(i for i, (k, t) in enumerate(cells) if t.startswith("# Plot\n"))
        plot_code = [t for k, t in cells[start:] if k == "code"]
        assert plot_code[0].startswith("fig = plt.figure(")
        # Cartopy's map calls stood in for (as test_script_tidy does).
        crs_cls = TS._PlateCarree
        orig = crs_cls._as_mpl_axes

        def axes(self):
            cls, kw = orig(self)

            class Map(cls):
                def set_global(self):
                    pass

                def coastlines(self, **k):
                    pass

                def add_feature(self, *a, **k):
                    pass

                def gridlines(self, **k):
                    return types.SimpleNamespace()
            return Map, kw
        crs_cls._as_mpl_axes = axes
        try:
            for t in plot_code:
                exec(compile(t, "<cell>", "exec"), ns)  # noqa: S102
                plt.close("all")              # as Jupyter's inline backend does
        finally:
            crs_cls._as_mpl_axes = orig
        fig = ns["fig"]
        assert len(fig.axes) >= 3, "the map and its two colorbars, on the one figure"
        assert sum(len(ax.collections) for ax in fig.axes) >= 3
    go()


def test_notebook_preprocess_steps_in_order():
    import test_figure_code as TF
    import test_slicing as SL
    import test_speed as TS
    from esdtools.export import notebook_code as NB
    from esdtools.render import map_render as mr

    @SL.with_xr
    def go():
        store = SL._Store(SL._years3())
        proc = {"time_mean": "yearly", "time_mean_months": [6, 7, 8], "anomaly": "monthly",
                "unit_to": "degC", "mask_below": -50.0}
        spec = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14,
                            processing=proc)
        (d,), problems = mr.prepare_layers([spec], store)
        assert not problems

        @TS.with_fakes
        def inner():
            pj, cg = mb._modules
            cg.script = TF._fake_map_script
            return _cells(NB.notebook(dict(TS.STATE), [spec], [d], {"thin": False}, store,
                                      8, 5, "t"))
        cells = inner()
        heads = [t.split("\n")[0] for k, t in cells if k == "markdown"
                 and t.startswith("### Pre-process")]
        assert heads == ["### Pre-process › Averages", "### Pre-process › Units",
                         "### Pre-process › Mask: Mask by value",
                         "### Pre-process › Anomaly"], heads
        code = [t for k, t in cells if k == "code"]
        for t in code:
            compile(t, "<cell>", "exec")
        joined = "\n".join(code)
        assert 'times.dt.season == "JJA"' in joined, joined
        assert ".weighted(da['time'].dt.days_in_month).mean('time')" in joined
        assert "z = z - 273.15" in joined
        assert "layer_1 = lon, lat, z" in joined
        assert "def " not in joined, "at the top level: no functions to call"
    go()
