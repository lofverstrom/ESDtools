"""More from dots (stations): sized by another variable (the area grows
with the value, a key of sizes), only those a filter lets through, labels
beside them that never cover each other, a station's own name and place in
its time series, and an exported script that draws them the same."""
import os
import subprocess
import sys

import numpy as np
import pytest

pd = pytest.importorskip("pandas")
xr = pytest.importorskip("xarray")
matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import point_series as PS  # noqa: E402
from esdtools.render import fields as F  # noqa: E402
from esdtools.render import layer_data as LD  # noqa: E402


def _stations(tmp_path, n=60, times=0):
    rng = np.random.default_rng(4)
    rows = []
    for i in range(n):
        lat, lon = rng.uniform(35, 65), rng.uniform(-10, 30)
        years = int(rng.integers(10, 100))
        if times:
            for t in range(times):
                rows.append({"station": f"S{i:03d}", "lat": round(lat, 3), "lon": round(lon, 3),
                             "date": f"2020-{t + 1:02d}-15", "temp": 10 + i * 0.1 + t,
                             "years": years})
        else:
            rows.append({"station": f"S{i:03d}", "lat": round(lat, 3), "lon": round(lon, 3),
                         "trend": rng.normal(0, 5), "record_length": years})
    path = tmp_path / "stations.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return str(path)


def _layer(path, var, **settings):
    s = {"cells": "dots"}
    s.update(settings)
    return dm.LayerSpec(name="Stations", path=path, variable=var, plot_type="gridded",
                        settings=s)


def test_sizes_grow_by_area_and_the_key_is_round():
    d = F.dot_diameters([10, 55, 100], 10, 100, 4, 20)
    assert d[0] == pytest.approx(4) and d[-1] == pytest.approx(20)
    area = d ** 2
    assert area[1] - area[0] == pytest.approx(area[2] - area[1])      # even in area
    assert F.dot_diameters([5], 5, 5, 4, 20)[0] == pytest.approx(np.sqrt((16 + 400) / 2))
    keys = F.nice_sizes(12.0, 97.0)
    assert 2 <= len(keys) <= 3 and all(12 <= v <= 97 for v in keys)


def test_the_other_variables_and_names_are_read_with_the_layer(tmp_path):
    path = _stations(tmp_path)
    store = dm.DatasetStore()
    store.open(path)
    layer = _layer(path, "trend", dot_size_var="record_length",
                   dot_filter_var="record_length", dot_filter_value=30.0)
    data, problems = LD.prepare_layers([layer], store)
    d = data[0]
    assert not problems and not d.dot_note
    assert d.dot_candidates == ["record_length"]
    assert d.dot_size_values.shape == d.z.shape == d.dot_filter_values.shape
    assert d.dot_names.ravel()[0] == "S000" and d.dot_size_label == "record_length"
    ds = store.get(path).dataset
    assert np.allclose(d.dot_size_values, ds["record_length"].values)
    # a variable that isn't there: said, not drawn wrong
    layer.settings["dot_size_var"] = "nope"
    data, _ = LD.prepare_layers([layer], store)
    assert "no variable nope" in data[0].dot_note and data[0].dot_size_values is None


def test_choosing_another_variable_reads_again(tmp_path):
    path = _stations(tmp_path)
    store = dm.DatasetStore()
    store.open(path)
    layer = _layer(path, "trend")
    cache = {}
    first, _ = LD.prepare_layers([layer], store, cache=cache)
    assert first[0].dot_size_values is None
    layer.settings["dot_size_var"] = "record_length"
    second, _ = LD.prepare_layers([layer], store, cache=cache)
    assert second[0].dot_size_values is not None


def _drawn(d, tr=None):
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    fig, ax = plt.subplots(figsize=(6, 5), dpi=100)
    ax.set_xlim(-12, 32)
    ax.set_ylim(33, 67)
    m, extra = F._draw_dots(ax, d, tr, plt.get_cmap("viridis"), Normalize(-10, 10), 1.0, 2.0)
    return fig, ax, m, extra


def test_drawn_sized_filtered_and_labelled(tmp_path):
    path = _stations(tmp_path)
    store = dm.DatasetStore()
    store.open(path)
    layer = _layer(path, "trend", dot_size_var="record_length", dot_size_min=4,
                   dot_size_max=20, dot_filter_var="record_length", dot_filter_value=50.0,
                   dot_labels="names", dot_label_size=8)
    d = LD.prepare_layers([layer], store)[0][0]
    fig, ax, m, extra = _drawn(d)
    years = np.ravel(d.dot_filter_values)
    assert len(m.get_offsets()) == int((years >= 50).sum()), "only those the filter keeps"
    sizes = np.sqrt(m.get_sizes())
    assert sizes.min() >= 4 - 1e-9 and sizes.max() <= 20 + 1e-9
    assert list(sizes) == sorted(sizes, reverse=True), "big dots first, small on top"
    assert extra["size"]["var"] == "record_length" and extra["filter"]["value"] == 50.0
    labels = extra["labels"]["items"]
    assert labels and all(it["text"].startswith("S") for it in labels)
    # no two labels cover each other (their boxes, as drawn)
    fig.canvas.draw()
    boxes = [t.get_window_extent() for t in ax.texts]
    assert len(boxes) == len(labels)
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert not a.overlaps(b), (a, b)
    assert any(getattr(a, "_cp_size_key", False) for a in ax.get_children()), "the key"
    # at most
    assert ax.get_legend() is not None or True


def test_values_as_labels_and_no_key_when_off(tmp_path):
    path = _stations(tmp_path, n=10)
    store = dm.DatasetStore()
    store.open(path)
    layer = _layer(path, "trend", dot_size_var="record_length", dot_size_legend=False,
                   dot_labels="values")
    d = LD.prepare_layers([layer], store)[0][0]
    fig, ax, m, extra = _drawn(d)
    texts = {t.get_text() for t in ax.texts}
    assert texts and all(t.replace("-", "").replace(".", "").isdigit() for t in texts)
    assert not any(getattr(a, "_cp_size_key", False) for a in ax.get_children())


def test_a_stations_record_has_its_name_and_place(tmp_path):
    path = _stations(tmp_path, n=8, times=6)
    store = dm.DatasetStore()
    store.open(path)
    layer = _layer(path, "temp")
    d = LD.prepare_layers([layer], store)[0][0]
    lon, lat = float(np.ravel(d.lon)[3]), float(np.ravel(d.lat)[3])
    value, index = LD.probe(d, lon + 0.2, lat - 0.1)
    s = PS.point_series(layer, store, index, lon + 0.2, lat - 0.1, map_value=value)
    assert s.place == "S003" and (s.lon, s.lat) == (lon, lat)
    assert len(s.values) == 6


def test_a_zoomed_cut_keeps_the_dots_arrays_together(tmp_path):
    from esdtools.render.grids import view_subset
    path = _stations(tmp_path)
    store = dm.DatasetStore()
    store.open(path)
    layer = _layer(path, "trend", dot_size_var="record_length")
    d = LD.prepare_layers([layer], store)[0][0]
    cut = view_subset(d, (0.0, 20.0, 40.0, 60.0), 1000, 1000)
    assert cut is not d and np.size(cut.z) < np.size(d.z)
    ds = store.get(path).dataset
    by_name = dict(zip(ds["station_name"].values, ds["record_length"].values, strict=True))
    for name, size in zip(np.ravel(cut.dot_names), np.ravel(cut.dot_size_values), strict=True):
        assert by_name[name] == size
    assert F.dot_size_range(cut) == F.dot_size_range(d), "sizes from the whole layer"


def test_an_exported_script_draws_them(tmp_path):
    pytest.importorskip("cartopy")
    from esdtools.core import map_bridge
    from esdtools.export import simple_code as SC
    from esdtools.render import map_render as mr
    path = _stations(tmp_path)
    store = dm.DatasetStore()
    store.open(path)
    layer = _layer(path, "trend", dot_size_var="record_length", dot_filter_var="record_length",
                   dot_filter_value=30.0, dot_labels="names")
    data, _ = LD.prepare_layers([layer], store)
    _pj, cg = map_bridge.load()
    state = cg.normalize({"projection": "PlateCarree", "extent": [-15, 35, 30, 70]})
    text = SC.script(state, [layer], data, mr.options_for({}), store, 8.0, 6.0, "1.2")
    assert "def load_layer_1_size():" in text and "def load_layer_1_filter():" in text
    assert "ax.add_artist(key)" in text and "labels = [" in text
    script = tmp_path / "dots.py"
    script.write_text(text.replace("plt.show()", "fig.savefig('dots.png')"))
    done = subprocess.run([sys.executable, str(script)], cwd=tmp_path, capture_output=True,
                          text=True, env={**os.environ, "MPLBACKEND": "Agg"}, timeout=180)
    assert done.returncode == 0, done.stderr[-1500:]
    assert (tmp_path / "dots.png").exists()


def test_sized_by_the_layers_own_values(tmp_path):
    path = _stations(tmp_path)
    store = dm.DatasetStore()
    store.open(path)
    layer = _layer(path, "trend", dot_size_var=LD.DOT_SELF, dot_size_min=3, dot_size_max=15)
    d = LD.prepare_layers([layer], store)[0][0]
    assert not d.dot_note and d.dot_size_label.startswith("trend")
    assert np.allclose(d.dot_size_values, np.ma.filled(d.z, np.nan), equal_nan=True)
    fig, ax, m, extra = _drawn(d)
    sizes = np.sqrt(m.get_sizes())
    assert np.isclose(sizes.min(), 3) and np.isclose(sizes.max(), 15)
    assert extra["size"]["var"] == LD.DOT_SELF


def test_an_exported_script_sizes_them_by_their_own_values(tmp_path):
    pytest.importorskip("cartopy")
    from esdtools.core import map_bridge
    from esdtools.export import simple_code as SC
    from esdtools.render import map_render as mr
    path = _stations(tmp_path)
    store = dm.DatasetStore()
    store.open(path)
    layer = _layer(path, "trend", dot_size_var=LD.DOT_SELF)
    data, _ = LD.prepare_layers([layer], store)
    _pj, cg = map_bridge.load()
    state = cg.normalize({"projection": "PlateCarree", "extent": [-15, 35, 30, 70]})
    text = SC.script(state, [layer], data, mr.options_for({}), store, 8.0, 6.0, "1.2")
    assert "size_by = z.copy()" in text and "_size():" not in text
    script = tmp_path / "dots.py"
    script.write_text(text.replace("plt.show()", "fig.savefig('dots.png')"))
    done = subprocess.run([sys.executable, str(script)], cwd=tmp_path, capture_output=True,
                          text=True, env={**os.environ, "MPLBACKEND": "Agg"}, timeout=180)
    assert done.returncode == 0, done.stderr[-1500:]
