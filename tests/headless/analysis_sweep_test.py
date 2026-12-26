"""Every Climate Analysis analysis runs with its defaults on synthetic data
(and the methods added last: spherical harmonics, Wheeler–Kiladis, the
difference of means, numpy's conservative_normed, patch and nearest_d2s), and
every result's quick looks draw; every result is described (compute/
metadata.py): each variable named, numbers with units, each dimension with a
coordinate that labels its entries, as Plot Studio shows them."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
import warnings  # noqa: E402

warnings.simplefilter("ignore")
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import analysis_synthetic as D  # noqa: E402
import test_slicing as TS  # noqa: E402

PLAN = {        # the input, the second input
    "vertical": (("h.nc", "T"), ("p.nc", "ta")),
    "remap": (("g.nc", "tas"), None),
    "kinematics": (("g.nc", "u"), ("g.nc", "v")),
    "streamfunction": (("g.nc", "u"), None),
    "mass_streamfunction": (("p.nc", "va"), None),
    "ep_flux": (("p.nc", "ua"), None),
    "wave_activity": (("p.nc", "zg"), None),
    "statistics": (("g.nc", "tas"), ("g.nc", "pr")),
    "correlation": (("g.nc", "tas"), ("g.nc", "nino")),
    "regression": (("g.nc", "tas"), ("g.nc", "nino")),
    "bootstrap": (("g.nc", "tas"), ("g.nc", "nino")),
    "spectral": (("g.nc", "tas"), ("g.nc", "nino")),
}
EXTRA = [   # (analysis, options, input, second)
    ("climatology", {"period": "seasonal"}, ("g.nc", "tas"), None),
    ("climatology", {"period": "daily"}, ("d.nc", "olr"), None),
    ("climatology", {"period": "annual"}, ("g.nc", "tas"), None),
    ("spectral", {"method": "sph"}, ("g.nc", "tas"), None),
    ("spectral", {"method": "wk"}, ("d.nc", "olr"), None),
    ("bootstrap", {"statistic": "difference", "samples": 100}, ("g.nc", "tas"), ("g.nc", "pr")),
    ("bootstrap", {"statistic": "difference", "samples": 100}, ("g.nc", "tas"),
     ("g.nc", "nino")),
    ("remap", {"method": "conservative_normed", "backend": "numpy"}, ("g.nc", "tas"), None),
    ("remap", {"method": "patch", "backend": "numpy"}, ("g.nc", "tas"), None),
    ("remap", {"method": "nearest_d2s", "backend": "numpy", "resolution": 30.0},
     ("g.nc", "tas"), None),
]


def described(key, options, ds):
    """Every variable named and (numbers) with units; every dimension with a
    coordinate, named; Plot Studio's labels for each entry."""
    import numpy as np

    from esdtools.core import data_model as dm
    where = (key, options)
    assert ds.attrs.get("Conventions") == "CF-1.8", where
    for name, v in ds.variables.items():
        a = v.attrs
        assert a.get("long_name"), (where, name, "long_name")
        kind = np.asarray(v.values).dtype.kind
        if kind in "iuf":                     # numbers (not dates, not text)
            assert "units" in a, (where, name, "units")
        for d in v.dims:
            assert d in ds.variables, (where, name, d, "no coordinate")
    labels = {d: dm.entry_labels(ds, d) for v in ds.variables.values() for d in v.dims}
    for d, lab in labels.items():
        assert len(lab) == int(ds.sizes[d]) and all(lab), (where, d, lab[:4])
    return labels


@TS.with_xr
def main():
    from esdtools.tools.analysis import app as A
    from esdtools.tools.analysis import catalog as cat
    from esdtools.tools.analysis import preview
    w = A.ClimateAnalysis(grouped=True)
    store = w.session.store
    D.register(store, "g.nc", D.global_monthly(), ("tas", "pr", "u", "v", "z", "nino"))
    D.register(store, "p.nc", D.plev(), ("ua", "va", "ta", "wap", "zg"))
    D.register(store, "h.nc", D.hybrid(), ("T", "PS"))
    D.register(store, "d.nc", D.tropics_daily(), ("olr",))
    items = {}
    for path, v in (("g.nc", "tas"), ("g.nc", "pr"), ("g.nc", "u"), ("g.nc", "v"),
                    ("g.nc", "nino"), ("p.nc", "ua"), ("p.nc", "va"), ("p.nc", "zg"),
                    ("p.nc", "ta"), ("h.nc", "T"), ("d.nc", "olr")):
        items[(path, v)] = w.data_page.add_dataset(path, v).item
    jobs = [(a.key, {}, *PLAN.get(a.key, (("g.nc", "tas"), None))) for a in cat.ANALYSES]
    jobs += EXTRA
    assert all(a.ready for a in cat.ANALYSES), "every analysis runs"
    for key, options, inp, second in jobs:
        w.show_tool(key)
        page = w.page(key)
        page.reset_settings()
        page.refresh_inputs()
        page.select_input(items[inp].name)
        page.options.set_values(options)
        if second is not None and hasattr(page, "second_combo"):
            idx = page.second_combo.findData(items[second].name)
            if idx >= 0:
                page.second_combo.setCurrentIndex(idx)
        n = len(w.session.results)
        page.run(wait=True)
        assert len(w.session.results) == n + 1, (key, options, page.run_note.text())
        res = w.session.results[-1]
        for i in [None] + list(range(preview.result_plots(res))):
            png = preview.render_result(res, 360, 260, i)
            assert png[:4] == b"\x89PNG", (key, options, i)
        if options.get("method") == "wk":
            assert "wavenumber +6, 0.125 cycles per day" in res.summary, res.summary
            assert res.main == "ratio_sym" and res.arrays.plots[0].curves
        if options.get("method") == "sph":
            assert "n = 0 to" in res.summary and res.main == "power"
        labels = described(key, options, res.data)
        if options.get("period") == "seasonal":
            assert labels["season"] == ["DJF", "MAM", "JJA", "SON"], labels["season"]
            # Plot Studio's Level list (core/data_model.py) for this result.
            from esdtools.core import data_model as dm
            info = dm.DatasetInfo(path="r.nc", dataset=res.data, format="NetCDF")
            var = dm.describe_variable(res.data, res.main or "tas")
            assert var.level_dim == "season"
            assert dm.dim_labels(info, var, "season") == ["DJF", "MAM", "JJA", "SON"]
        if key == "climatology" and not options:
            assert labels["month"][:2] == ["Jan", "Feb"], labels["month"]
        if key == "eof":
            assert labels["mode"][:2] == ["1", "2"], labels["mode"]
        if options.get("period") == "daily":
            assert labels["dayofyear"][0].startswith("Jan "), labels["dayofyear"][:3]
        print("ok", key, options)
    print("ANALYSIS SWEEP OK")


main()
os._exit(0)
