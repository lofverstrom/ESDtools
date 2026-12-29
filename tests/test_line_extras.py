"""Richer line plots (core/line_extras.py, render/section_render.py,
export/section_code.py): typed dates and periods (a period's end counted
whole; backwards; not a time axis; a line that can't be read said); a
trend and its slope in words; and a line plot drawn with a second axis on
the right, a trend (in the legend), shaded periods and marked dates that
don't widen the axis; and the exported script draws them too."""
from __future__ import annotations

import os

import numpy as np
import pytest

os.environ.setdefault("MPLBACKEND", "Agg")

from esdtools.core import line_extras as LE  # noqa: E402


def test_dates():
    assert LE.when("1991") == 1991.0 and LE.when("1991", end=True) == 1992.0
    assert LE.when("1991-07") == pytest.approx(1991 + 181 / 365)
    assert LE.when("1992-12", end=True) == pytest.approx(1993.0)
    assert LE.when("2000-02-29") == pytest.approx(2000 + 59 / 366), "a leap day"
    assert LE.when("1991.46") == pytest.approx(1991.46)
    assert LE.when("1991-13") is None and LE.when("1991-02-30") is None
    assert LE.when("-5", time=False) == -5.0 and LE.when("−5", time=False) == -5.0
    assert LE.when("abc") is None and LE.when("") is None


def test_periods_and_marks():
    spans, bad = LE.periods("1991-2020 Reference period\n1940 to 1945  War years\n"
                            "2020–2019\n# a note\nnonsense")
    assert [(p.start, p.stop, p.label) for p in spans] == [
        (1991.0, 2021.0, "Reference period"), (1940.0, 1946.0, "War years"),
        (2019.0, 2021.0, "")], "ends whole; backwards put right"
    assert len(bad) == 1 and "nonsense" in bad[0]
    spans, _bad = LE.periods("1991-06 to 1993-12 Pinatubo cooling")
    assert spans[0].start == pytest.approx(LE.when("1991-06"))
    assert spans[0].stop == pytest.approx(1994.0)
    spans, _bad = LE.periods("-30 to 30 Tropics", time=False)
    assert (spans[0].start, spans[0].stop, spans[0].label) == (-30.0, 30.0, "Tropics")
    found, bad = LE.marks("1991-06-15 Pinatubo; 1982-04 El Chichón\nsoon")
    assert [m.label for m in found] == ["Pinatubo", "El Chichón"] and len(bad) == 1


def test_trend():
    x = np.arange(1950, 2024) + 0.5
    y = 0.02 * (x - 1950) + 0.1 * np.sin(x)
    y[5] = np.nan
    t = LE.fit(x, y)
    assert t.slope == pytest.approx(0.02, abs=0.002) and t.n == len(x) - 1
    assert LE.words(t, "°C") == "+0.20 °C per decade"
    assert LE.period_words(t) == "1950–2023"
    part = LE.fit(x, y, start=2000.0)
    assert part.start >= 2000 and part.n == 24
    assert LE.fit(x[:2], y[:2]) is None, "fewer than 3 values"
    assert LE.words(LE.fit(x[:10], y[:10]), "K") .endswith("K per year"), "a short span"
    assert LE.words(LE.fit([0, 1, 2, 3], [0, -1, -2, -3]), "m", time=False) == \
        "−1.00 m per unit along the axis"


def _line_layers(tmp_path, xr):
    import pandas as pd
    from esdtools.core import data_model as dm
    from esdtools.render import composer
    t = pd.date_range("1950-01-01", periods=74, freq="YS") + pd.Timedelta(days=182)
    yrs = np.arange(74)
    path = str(tmp_path / "s.nc")
    xr.Dataset({"temp": (("time",), 14 + 0.02 * yrs, {"units": "degC"}),
                "ice": (("time",), 7 - 0.05 * yrs, {"units": "million km2"})},
               coords={"time": t}).to_netcdf(path)
    specs = []
    for var, upd in (("temp", {"trend": "linear", "trend_from": "1980", "color": "#B2182B"}),
                     ("ice", {"y_axis": "right", "color": "#2166AC"})):
        s = dm.LayerSpec(path=path, variable=var, plot_type="filled")
        s.view, s.axes = "section", {"x": "time", "y": ""}
        s.name = var
        s.settings.update(upd)
        specs.append(s)
    store = dm.DatasetStore()
    data, problems = composer.panel_layers({"layers": [s.to_dict() for s in specs]}, store)
    assert not problems and [d.view for d in data] == ["line", "line"]
    return specs, data, store


def test_drawn(tmp_path):
    xr = pytest.importorskip("xarray")
    from esdtools.core import map_bridge
    from esdtools.render import legend
    from esdtools.render import map_render as mr
    from esdtools.render.section_render import build_figure, on_right_axis, trend_of
    specs, data, _store = _line_layers(tmp_path, xr)
    assert on_right_axis(data[1]) and not on_right_axis(data[0])
    t = trend_of(data[0])
    assert t.start >= 1980 and t.slope == pytest.approx(0.02, abs=1e-6)
    _pj, cg = map_bridge.load()
    opts = mr.options_for({"section": {"periods_text": "1991-2020 Normal\n1800-1850 Gone",
                                       "dates_text": "1991-06-15 Pinatubo"},
                           "legend": {"show": "on"}})
    fig = build_figure(cg.normalize({}), data, 1000, 650, 100.0, opts)
    fig.canvas.draw()
    ax, ax2 = fig.axes[0], fig.axes[1]
    assert ax2.get_ylabel().startswith("ice"), "the right axis named after its line"
    assert len(ax.get_lines()) == 3, "temp, its trend, the Pinatubo line"
    assert len(ax2.get_lines()) == 1
    assert ax.get_xlim()[0] > 1900, "a period outside the data doesn't widen the axis"
    words = [t.get_text() for t in ax.texts]
    assert "Normal" in words and any("Pinatubo" in w for w in words)
    assert "Gone" not in words
    labels = [lbl for _d, lbl, _w in legend.entries(data, opts)]
    assert labels[0] == "temp (trend +0.20 °C per decade)" and labels[1] == "ice"


def test_exported_script_runs(tmp_path):
    xr = pytest.importorskip("xarray")
    import subprocess
    import sys
    from esdtools.export import section_code as SC
    from esdtools.render import map_render as mr
    specs, data, store = _line_layers(tmp_path, xr)
    opts = mr.options_for({"section": {"periods_text": "1991-2020 Normal",
                                       "dates_text": "1991-06-15 Pinatubo"}})
    code = SC.script(specs, data, opts, store)
    assert "ax2 = ax.twinx()" in code and "np.polyfit" in code and "ax.axvspan(" in code
    out = tmp_path / "fig.png"
    code = code.replace("    plt.show()", f"    fig.savefig({str(out)!r}, dpi=50)")
    script = tmp_path / "plot.py"
    script.write_text(code)
    run = subprocess.run([sys.executable, str(script)], capture_output=True, text=True,
                         env=dict(os.environ, MPLBACKEND="Agg"), timeout=120)
    assert run.returncode == 0, run.stderr[-2000:]
    assert out.exists()
    import json
    nb = json.loads(SC.notebook(specs, data, opts, store))
    source = "".join("".join(c["source"]) for c in nb["cells"])
    assert "def as_years" in source and "ax2 = ax.twinx()" in source
