"""Climate Analysis's "Python code…": the script an analysis page or a result
saves (code_export.py) runs on its own (no Qt) and makes the same result."""
import os
import runpy
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
import warnings  # noqa: E402

import numpy as np  # noqa: E402

warnings.simplefilter("ignore")
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import analysis_synthetic as D  # noqa: E402
import fake_xr  # noqa: E402
import test_slicing as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402

OUT = tempfile.mkdtemp(prefix="ca_code_")


def values_of(ds, var):
    return np.asarray(ds[var].values, dtype=float)


def same(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return a.shape == b.shape and np.allclose(a, b, equal_nan=True)


@TS.with_xr
def main():
    from esdtools.tools.analysis import app as A
    from esdtools.tools.analysis import code_export as CE
    w = A.ClimateAnalysis(grouped=True)
    store = w.session.store
    files = {}
    for path, ds, names in (("g.nc", D.global_monthly(), ("tas", "pr", "u", "v", "z", "nino")),
                            ("d.nc", D.tropics_daily(), ("olr",))):
        D.register(store, path, ds, names)
        files[dm.normalize_path(path)] = store._open[dm.normalize_path(path)]
    items = {}
    for path, v in (("g.nc", "tas"), ("g.nc", "pr"), ("g.nc", "nino"), ("d.nc", "olr")):
        items[v] = w.data_page.add_dataset(path, v).item

    # The script opens files through the store, and NetCDF results with
    # xarray: here, the same stand-ins.
    saved = {}
    real_open = dm.DatasetStore.open
    dm.DatasetStore.open = lambda self, p: self._open.setdefault(
        dm.normalize_path(p), files[dm.normalize_path(p)])
    fake_xr.open_dataset = lambda p: saved[os.path.abspath(p)]

    def run_page(key, inp, options=None, second=None, name=""):
        w.show_tool(key)
        page = w.page(key)
        page.reset_settings()
        page.refresh_inputs()
        page.select_input(inp)
        page.options.set_values(options or {})
        if second is not None:
            idx = page.second_combo.findData(second)
            assert idx >= 0, second
            page.second_combo.setCurrentIndex(idx)
        page.output_name.setText(name)
        n = len(w.session.results)
        page.run(wait=True)
        assert len(w.session.results) == n + 1, (key, page.run_note.text())
        return page, w.session.results[-1]

    def run_script(path):
        ns = runpy.run_path(path, run_name="not_main")
        assert "import PySide6" not in open(path).read()
        return ns["main"]()

    cases = [
        ("regression", items["tas"].name, {}, items["nino"].name, "reg"),
        ("spectral", items["olr"].name, {"method": "wk"}, None, "wk"),
        ("spectral", items["tas"].name, {"method": "sph"}, None, "sph"),
        ("bootstrap", items["tas"].name, {"statistic": "difference", "samples": 200,
                                          "seed": 7}, items["pr"].name, "boot"),
        ("remap", items["tas"].name, {"method": "patch", "backend": "numpy",
                                      "resolution": 10.0}, None, "patch"),
        ("climatology", items["tas"].name, {}, None, "clim"),
    ]
    for key, inp, options, second, tag in cases:
        page, res = run_page(key, inp, options, second, f"{tag} result")
        assert res.inputs and any(i["name"] == inp for i in res.inputs)
        path = page.save_code(os.path.join(OUT, f"{tag}.py"))
        assert path and os.path.exists(path), page.run_note.text()
        assert "Saved the Python code" in page.run_note.text()
        text = open(path).read()
        fname = f"run_{key}"
        assert f"def {fname}(" in text and "borrowed from Plot Studio" in text
        assert "compute/" in text and "OPTIONS = " in text
        compile(text, path, "exec")
        again = run_script(path)
        assert again.summary == res.summary, (again.summary, res.summary)
        for var in res.data.data_vars:
            assert same(values_of(again.data, var), values_of(res.data, var)), (key, var)
        assert os.path.exists(os.path.join(OUT, f"{tag}_result.nc"))
        # From the Results page: the same.
        w.show_tool("results")
        rp = w.results_page
        rp.list.setCurrentRow(w.session.results.index(res))
        p2 = rp.save_code(os.path.join(OUT, f"{tag}_from_results.py"))
        assert p2 and f"def {fname}(" in open(p2).read()
        print("ok", key, options)

    # A result as the second input: an EOF's PC into a regression. The EOF
    # result goes next to the script as NetCDF, and the script reads it back.
    _page, eof = run_page("eof", items["tas"].name, {"modes": 3}, None, "eofs")
    page, res = run_page("regression", items["tas"].name, {}, "result:eofs", "reg on pc")
    script_path = os.path.join(OUT, "reg_pc.py")
    text, to_save = CE.for_page(page, script_path)
    assert [r.name for r, _p in to_save] == ["eofs"]
    for r, p in to_save:
        saved[os.path.abspath(p)] = r.data
    made = CE.write(text, to_save, script_path)
    assert len(made) == 2 and made[1].endswith("reg_pc_input_eofs.nc") and eof.path == ""
    again = run_script(script_path)
    for var in res.data.data_vars:
        assert same(values_of(again.data, var), values_of(res.data, var)), var
    print("ok regression on a result")

    # Code…: the dialog, the script and (expert) everything that runs.
    page, res = run_page("climatology", items["tas"].name, {"period": "seasonal"}, None,
                         "seasons")
    dlg = page.show_code()
    assert dlg is not None and "def run_climatology(" in dlg.texts["script"]
    assert "Everything that runs" in dlg.texts["script"], "the script says where the rest is"
    assert dlg.text.toPlainText() == dlg.texts["script"]
    dlg.view.set_value("full")
    dlg.load_full(wait=True)
    full = dlg.texts["full"]
    assert not dlg.errors["full"], dlg.errors["full"]
    for piece in ("def run_climatology(", "def climatology(", "def monthly_means(",
                  "def _weighted_mean(", "def subset(self, item", "library calls:",
                  "# ✗ not run", "compute/meanstate.py, lines"):
        assert piece in full, piece
    assert "progress.py" not in full.split('"""', 2)[2], "the progress bar left out"
    # The seasonal branch ran, the monthly one didn't: marked.
    clim = full[full.index("def climatology("):]
    clim = clim[:clim.index("# ======")]
    lines = clim.splitlines()
    k = next(i for i, ln in enumerate(lines) if 'if opts.period == "monthly":' in ln)
    assert "# ✗ not run" in lines[k + 1], lines[k:k + 3]
    k = next(i for i, ln in enumerate(lines) if 'if opts.period == "seasonal":' in ln)
    assert "# ✗ not run" not in lines[k + 1], lines[k:k + 3]
    saved_full = dlg.save(os.path.join(OUT, "seasons_everything.py"))
    assert saved_full and open(saved_full, encoding="utf-8").read() == full
    compile(full, saved_full, "exec")        # still Python (comments added, nothing else)
    dlg.view.set_value("script")
    saved_script = dlg.save(os.path.join(OUT, "seasons.py"))
    assert saved_script and "def run_climatology(" in open(saved_script).read()
    # The same from the Results page.
    w.show_tool("results")
    w.results_page.list.setCurrentRow(w.session.results.index(res))
    d2 = w.results_page.show_code()
    d2.load_full(wait=True)
    assert "def climatology(" in d2.texts["full"]
    print("ok code dialog")

    dm.DatasetStore.open = real_open
    print("ANALYSIS CODE OK")


main()
os._exit(0)
