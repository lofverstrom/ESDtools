"""Climate Analysis, Time filtering and Spectral analysis (headless): filters of
every point and of the area mean, each method; the periodogram, Welch,
multitaper, wavelet and cross-spectrum find a known cycle; every point with
its band map; the second card only for the cross-spectrum."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
import numpy as np  # noqa: E402
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import test_slicing as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.tools.analysis import app as A  # noqa: E402
from esdtools.tools.analysis import catalog as cat  # noqa: E402
from esdtools.tools.analysis import preview  # noqa: E402
from esdtools.tools.analysis.compute import filtering as Fl  # noqa: E402

YEARS = 60


def dataset():
    """60 years of monthly data on 2 × 3 points: a seasonal cycle, a 4-year
    cycle (ENSO-like) whose size varies by point, and weak noise."""
    import fake_xr
    rng = np.random.default_rng(7)
    n = 12 * YEARS
    t = np.arange(n) / 12.0
    times = np.array([f"{1950 + i // 12}-{i % 12 + 1:02d}-15" for i in range(n)],
                     dtype="datetime64[ns]")
    amp = np.array([[1.0, 0.5, 0.0], [2.0, 1.0, 0.2]])
    cycle = np.sin(2 * np.pi * t / 4.0)
    season = 5 * np.cos(2 * np.pi * t)
    tas = season[:, None, None] + cycle[:, None, None] * amp + \
        0.3 * rng.normal(size=(n, 2, 3))
    idx = np.sin(2 * np.pi * t / 4.0 - np.pi / 2) + 0.3 * rng.normal(size=n)  # lags 1 yr
    ds = fake_xr.Dataset({
        "tas": TS.DA(tas, ("time", "lat", "lon"), {"units": "K"}),
        "nino": TS.DA(idx, ("time",), {"units": "K"}),
    }, coords={"time": TS.DA(times, ("time",), {"axis": "T"}),
               "lat": TS.DA(np.array([-10.0, 10.0]), ("lat",), {"units": "degrees_north"}),
               "lon": TS.DA(np.array([0.0, 120.0, 240.0]), ("lon",),
                            {"units": "degrees_east"})})
    return ds, amp


@TS.with_xr
def main():
    for k in ("filtering", "spectral"):
        assert cat.ANALYSES_BY_KEY[k].ready, k
    w = A.ClimateAnalysis(grouped=True)
    store = w.session.store
    ds, amp = dataset()
    info = dm.DatasetInfo(path="f.nc", dataset=ds, format="NetCDF")
    for v in ("tas", "nino"):
        info.variables[v] = dm.describe_variable(ds, v)
    info.raw_dataset = ds
    store._open[dm.normalize_path("f.nc")] = info
    ed = w.data_page.editors[0]
    ed.load_file("f.nc")
    ed.select_by_name("tas")
    item = ed.item
    nino = w.data_page.add_dataset("f.nc", "nino").item

    def run(key, options, name, inp=None, second=None):
        w.show_tool(key)
        page = w.page(key)
        page.refresh_inputs()
        page.select_input(inp or item.name)
        page.options.set_values(options)
        if second is not None:
            page.second_combo.setCurrentIndex(page.second_combo.findData(second[0]))
            if second[0] == "__box__":
                page.second_region.set_value(second[1], "Box")
        page.output_name.setText(name)
        n = len(w.session.results)
        page.run(wait=True)
        assert len(w.session.results) == n + 1, (key, name, page.run_note.text(),
                                                 page.options.values())
        res = w.session.results[-1]
        for i in [None] + list(range(preview.result_plots(res))):
            assert preview.render_result(res, 500, 380, i)[:4] == b"\x89PNG", (name, i)
        return res

    topic = None
    # --- Filtering --------------------------------------------------------------
    w.show_tool("filtering")
    topic = w._tool_pages["time_spectral"]
    assert topic.current == "filtering" and "Coming soon" not in topic.about.text()
    fp = w.page("filtering")
    assert not hasattr(fp, "second_card")
    fp.options.set_values({"kind": "lowpass"})
    assert fp.options.is_shown("cutoff") and not fp.options.is_shown("short")
    fp.options.set_values({"kind": "bandpass"})
    assert fp.options.is_shown("short") and not fp.options.is_shown("cutoff")
    t = np.arange(12 * YEARS) / 12.0
    cycle = np.sin(2 * np.pi * t / 4.0)
    mid = slice(60, 12 * YEARS - 60)
    for method in Fl.METHODS:
        if method == "butterworth" and not _have_scipy():
            continue
        res = run("filtering", {"of": "field", "kind": "lowpass", "method": method,
                                "units": "years", "cutoff": 2.0, "weights": 121,
                                "edges": "reflect", "deseason": True}, f"Low {method}")
        lp = res.data["tas_lowpass"].values
        assert lp.shape == (12 * YEARS, 2, 3), method
        # The 4-year cycle kept (times the filter's gain there: the running
        # mean's is sinc(1/2) ≈ 0.64), the seasons and the noise gone.
        o = Fl.FilterOptions(kind="lowpass", method=method, units="years", cutoff=2.0,
                             weights=121)
        flo, fhi, _s, _l = Fl.frequencies(o, 1 / 12)
        f, g = Fl.gain(flo, fhi, o)
        g4 = np.interp(1 / 48, f, g)
        assert (g4 > 0.95) if method != "running" else abs(g4 - np.sinc(0.5)) < 0.02
        err = np.sqrt(np.mean((lp[mid, 1, 0] - 2.0 * g4 * cycle[mid]) ** 2))
        assert err < 0.15, (method, err)
        assert preview.result_plots(res) == 3
    # High-pass: the 4-year cycle removed; band-pass 3–6 years keeps it.
    res = run("filtering", {"kind": "highpass", "method": "lanczos", "cutoff": 2.0,
                            "weights": 121}, "High")
    hp = res.data["tas_highpass"].values
    assert np.std(hp[mid, 1, 0]) < 0.4
    res = run("filtering", {"kind": "bandpass", "method": "lanczos", "short": 3.0,
                            "long": 6.0, "weights": 241}, "Band")
    bp = res.data["tas_bandpass"].values
    assert np.sqrt(np.mean((bp[mid, 1, 0] - 2.0 * cycle[mid]) ** 2)) < 0.15
    # Trim and missing ends; the area mean as one series.
    res = run("filtering", {"kind": "lowpass", "method": "lanczos", "cutoff": 2.0,
                            "weights": 121, "edges": "trim"}, "Trim")
    nt = res.data["tas_lowpass"].shape[0]
    assert nt < 12 * YEARS and "trimmed" in res.summary
    res = run("filtering", {"edges": "nan", "of": "mean"}, "Mean")
    m = res.data["tas_mean_lowpass"].values
    assert m.shape == (12 * YEARS,) and np.isnan(m[0]) and np.isfinite(m[nt // 2])
    # Periods shorter than two steps are refused.
    n = len(w.session.results)
    fp.options.set_values({"units": "months", "cutoff": 1.0, "edges": "reflect"})
    fp.run(wait=True)
    assert len(w.session.results) == n and "two steps" in fp.run_note.text()
    fp.options.set_values({"units": "years", "cutoff": 2.0})

    # --- Spectral -----------------------------------------------------------------
    w.show_tool("spectral")
    spg = w.page("spectral")
    spg.options.set_values({"method": "fft"})
    assert not spg.second_card.isVisible()
    spg.options.set_values({"method": "cross"})
    assert spg.second_card.isVisible()
    spg.options.set_values({"method": "fft"})

    def peak_period(res):
        f = res.data["frequency"].values
        p = res.data["psd"].values
        return 1.0 / f[1:][np.argmax(p[1:])]

    for method, extra in (("fft", {"smooth": 3}), ("welch", {"segment": 240}),
                          ("mtm", {"nw": 3.0, "tapers": 5})):
        res = run("spectral", dict({"method": method, "of": "mean", "units": "years",
                                    "detrend": "linear", "rednoise": True}, **extra),
                  f"Spec {method}")
        assert abs(peak_period(res) - 4.0) < 0.6, (method, peak_period(res))
        assert "rednoise" in res.data.variables and "confidence" in res.data.variables
        f = res.data["frequency"].values
        k = np.argmin(np.abs(f - 0.25))
        assert res.data["psd"].values[k] > res.data["confidence"].values[k], method
        assert preview.result_plots(res) == 2
    # Every point: the band map follows the cycle's size.
    res = run("spectral", {"method": "welch", "of": "field", "band_short": 3.0,
                           "band_long": 6.0}, "Spec field")
    frac = res.data["band_fraction"].values
    assert frac.shape == (2, 3) and frac[1, 0] > 0.8 and frac[0, 2] < 0.3
    assert res.main == "band_fraction" and preview.result_plots(res) == 2
    # The wavelet: its global spectrum peaks near 4 years.
    for wav in ("morlet", "paul", "dog"):
        res = run("spectral", {"method": "wavelet", "of": "mean", "wavelet": wav,
                               "dj": 0.125}, f"Wavelet {wav}")
        gp = res.data["global_power"].values
        per = res.data["period"].values
        assert abs(per[np.argmax(gp)] - 4.0) < 0.8, (wav, per[np.argmax(gp)])
        assert res.data["power"].dims[0] == "period" and preview.result_plots(res) == 3
    # The cross-spectrum with the index (a quarter cycle behind): coherent at
    # 4 years, the field leading by about 90°.
    res = run("spectral", {"method": "cross", "segment": 240}, "Cross", second=(nino.name,))
    f = res.data["frequency"].values
    k = np.argmin(np.abs(f - 0.25))
    coh = res.data["coherence"].values
    assert coh[k] > 0.9 and coh[k] > res.data.attrs["coherence_significant_above"]
    assert abs(res.data["phase"].values[k] - 90) < 20, res.data["phase"].values[k]
    assert preview.result_plots(res) == 3
    # With a region's mean as the second input.
    res = run("spectral", {"method": "cross"}, "Cross box",
              second=("__box__", (-10.0, 10.0, 5.0, 15.0)))
    assert res.data["coherence"].values[k] > 0.9
    # Wheeler–Kiladis on monthly data: said (it needs daily), no result.
    n = len(w.session.results)
    spg.options.set_values({"method": "wk"})
    spg.run(wait=True)
    assert len(w.session.results) == n and ("daily" in spg.run_note.text()
                                            or "all the way round" in spg.run_note.text()), \
        spg.run_note.text()
    # A filtered result goes into the spectrum.
    res = run("spectral", {"method": "fft", "of": "mean", "smooth": 0}, "Spec of band",
              inp="result:Band")
    assert abs(peak_period(res) - 4.0) < 0.6


def _have_scipy():
    try:
        import scipy.signal  # noqa: F401
        return True
    except ImportError:
        return False


main()
print("ANALYSIS SPECTRAL OK")
os._exit(0)
