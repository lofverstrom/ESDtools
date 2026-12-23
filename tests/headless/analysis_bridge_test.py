"""Plot Studio and Climate Analysis hand data to each other (core/bridge.py),
and Climate Analysis's EOF page runs (compute/eof.py)."""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
import numpy as np  # noqa: E402
import test_slicing as TS  # noqa: E402
from esdtools.core import bridge  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402

# -- the plain parts -----------------------------------------------------------------
args, received = bridge.pop_receive_arg(["a.nc", "--receive", "/tmp/x.json", "-v", "tas"])
assert args == ["a.nc", "-v", "tas"] and received == "/tmp/x.json"
assert bridge.pop_receive_arg(["--receive=/tmp/y.json"]) == ([], "/tmp/y.json")
msg = bridge.layer_message([{"path": "/r/eof.nc", "variable": "eof", "name": "EOF of tas"}])
assert bridge.decode(bridge.encode(msg)) == json.loads(json.dumps(msg))
assert bridge.decode(b"{\"kind\": \"nonsense\"}\n") is None and bridge.decode(b"junk") is None
path = bridge.write_payload(msg)
assert bridge.read_payload(path) == msg and not os.path.exists(path), "read once, then gone"
cmd = bridge.launch_command(bridge.ANALYSIS, "/tmp/p.json")
assert cmd[0] == sys.executable and cmd[-2:] == ["--receive", "/tmp/p.json"]
assert "esdtools.tools.analysis.app" in cmd[2] and bridge.SRC in cmd[2]
assert "esdtools-plotter-" in bridge.server_name(bridge.PLOTTER)


# -- Plot Studio → Climate Analysis: what a layer says -------------------------------
@TS.with_xr
def dataset_side():
    store = TS._Store(TS._years3())
    spec = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14, processing={
        "unit_to": "degC", "region_on": True, "region_lat0": -30.0, "region_lat1": 60.0,
        "region_lon0": 0.0, "region_lon1": 120.0, "time_mean": "range",
        "time_mean_start": 12, "time_mean_stop": 35, "anomaly": "monthly",
        "time_shift_days": -15})
    store.info.set_time_shift(-15)
    m = bridge.dataset_message(spec, store)
    assert m["kind"] == "dataset" and m["variable"] == "tas" and m["name"] == "T"
    assert m["unit_to"] == "degC" and m["region"] == [0.0, 120.0, -30.0, 60.0]
    assert (m["time_mode"], m["time_start"], m["time_stop"]) == ("range", 12, None)
    assert m["time_shift_days"] == -15 and m["sync_time"] is False
    note = m["note"]
    assert "Sent from Plot Studio: layer “T”" in note and "File: f.nc" in note
    assert "showed step 15" in note and "the dates moved by -15 days" in note
    assert "Not carried over" in note and "the anomaly" in note
    return m


sent = dataset_side()

# -- Climate Analysis: the dataset arrives on the Data page --------------------------------
from esdtools.tools.analysis import app as A  # noqa: E402
from esdtools.tools.analysis.session import Input  # noqa: E402


@TS.with_xr
def analysis_side():
    w = A.ClimateAnalysis()
    w.show_tool("data")
    store = w.session.store
    ds = TS._years3()
    info = dm.DatasetInfo(path="f.nc", dataset=ds, format="NetCDF")
    for name in ("tas",):
        info.variables[name] = dm.describe_variable(ds, name)
    info.raw_dataset = ds
    store._open[dm.normalize_path("f.nc")] = info
    sent["path"] = dm.normalize_path("f.nc")
    assert len(w.data_page.editors) == 1 and not w.data_page.editors[0].item.path
    editor = w.receive_message(sent)
    assert editor is not None and len(w.data_page.editors) == 1, "in place of the empty one"
    item = editor.item
    assert item.path == sent["path"] and item.variable == "tas" and item.name == "T"
    assert item.unit_to == "degC" and item.region == (0.0, 120.0, -30.0, 60.0)
    assert (item.time_mode, item.time_start) == ("range", 12)
    assert editor.origin.isVisible() and "Sent from Plot Studio" in editor.origin.text.text()
    assert info.time_shift_days == -15 and editor.shift_box.value() == -15
    assert editor.shift_row.isVisible()
    assert w.current_tool() == "home", "Home, to pick an analysis for it"
    assert w._pending_dataset == "T"
    assert Input.from_message({"kind": "dataset", "path": "x"}).name == "From Plot Studio"
    w.show_tool("data")
    assert w.receive_message(bridge.message("open")) is None and w.current_tool() == "home"

    # -- EOF analysis: Run, then the result ------------------------------------------------
    rng = np.random.default_rng(0)
    nt = 36
    pattern = np.array([[1.0, 0.5, -0.2], [0.8, 0.4, -0.1]])
    pc = rng.normal(0, 1, nt)
    ds.variables["tas"].values[...] = (pc[:, None, None] * pattern
                                       + 0.01 * rng.normal(size=(nt, 2, 3)))
    item.unit_to, item.region, item.time_mode = "", None, "all"
    w.show_tool("eof")
    assert w._pending_dataset == "", "the analysis picked starts with it"
    page = w.page("eof")
    # The domain picker shows on the EOF page (its own domain); folded when the
    # dataset's region is used.
    assert not page.use_dataset_region.isChecked() and page.region.isVisible()
    page.use_dataset_region.setChecked(True)
    assert not page.region.isVisible()
    page.use_dataset_region.setChecked(False)
    assert page.region.isVisible()
    assert all(b._props.get("pos") == "single"
               for b in page.options.controls["matrix"]._buttons.values()), "spaced"
    page.refresh_inputs()
    page.select_input(item.name)
    assert page.run_btn.isEnabled(), "EOF analysis is ready"
    page.options.set_values({"modes": 2, "anomalies": "mean", "global_regression": True})
    page.region.set_value((80.0, 100.0, -90.0, 90.0), "Box")    # lon 90 only
    page.output_name.setText("EOF of T")
    page.run(wait=True)
    assert len(w.session.results) == 1, page.run_note.text()
    result = w.session.results[0]
    assert result.analysis == "eof" and result.main == "eof" and result.name == "EOF of T"
    assert "Done in" in page.run_note.text() and page.results_btn.isVisible()
    assert result.arrays.fraction[0] > 0.99, result.arrays.fraction
    ds_out = result.data
    assert set(ds_out.variables) >= {"eof", "pc", "variance_fraction", "mode", "lat", "lon",
                                     "time"}
    assert ds_out["eof"].dims == ("mode", "lat", "lon") and ds_out["pc"].dims == ("mode", "time")
    # The EOF over its domain (longitude 90), on the whole grid; the whole field
    # regressed on the PCs everywhere.
    eofs = ds_out["eof"].values[0]
    assert eofs.shape == (2, 3) and np.isnan(eofs[:, [0, 2]]).all()
    assert np.isfinite(eofs[:, 1]).all()
    glob = ds_out["eof_global"].values[0]
    assert abs(np.corrcoef(glob.ravel(), pattern.ravel())[0, 1]) > 0.99
    assert np.allclose(glob[:, 1], eofs[:, 1])
    assert "EOF1" in result.summary and result.arrays.time_labels[0].startswith("1999-12-31"), \
        result.arrays.time_labels[:2]  # the dates moved by -15 days

    # The Results page: the picture, Save as NetCDF, Open in Plot Studio.
    from esdtools.tools.analysis import preview, results_io
    png = preview.render_result(result, 600, 420)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert preview.result_plots(result) == 2
    one = preview.render_result(result, 600, 420, index=1)
    assert one[:4] == b"\x89PNG"
    w.show_tool("results")
    rp = w.results_page
    assert type(rp.remove_btn).__name__ == "DangerButton", "Remove in the danger red"
    rp._on_row(0)
    assert rp.view_row.isVisible() and rp.side_by_side.isChecked()
    assert not rp.prev_btn.isVisible(), "side by side: nothing to step through"
    rp.side_by_side.setChecked(False)
    assert rp.next_btn.isVisible() and rp.plot_label.text() == "Mode 1 of 2"
    rp.step_plot(1)
    assert rp.plot_label.text() == "Mode 2 of 2"
    rp.step_plot(1)
    assert rp.plot_label.text() == "Mode 1 of 2", "round again"
    rp.side_by_side.setChecked(True)
    assert rp.plot_btn.isEnabled() and rp.save_btn.isEnabled()
    folder = tempfile.mkdtemp()
    saved = rp.save_as(os.path.join(folder, "eof.nc"))
    assert saved and os.path.exists(saved) and result.path == saved
    calls = []
    bridge.deliver, real = (lambda app, m: calls.append((app, m)) or "sent"), bridge.deliver
    try:
        assert rp.open_in_plotter() == "sent"
    finally:
        bridge.deliver = real
    app, m = calls[0]
    assert app == bridge.PLOTTER and m["kind"] == "layer"
    assert m["layers"] == [{"path": saved, "variable": "eof", "name": "EOF of T",
                            "temporary": False}], "the user's own file"
    # Not saved: a temporary hand-over copy, not a file of the user's.
    result.path = ""
    m2 = results_io.plotter_message(result)
    tmp = m2["layers"][0]["path"]
    assert m2["layers"][0]["temporary"] and "ClimateAnalysis-handover" in tmp
    assert os.path.exists(tmp) and result.path == "", "not remembered as its own file"
    assert "temporary copy" in m2["note"]
    result.path = saved
    # The EOF page's own Send to Plot Studio: its last result.
    assert page.plotter_btn.isEnabled() and page.last_result is result
    asked = []
    page.plotterRequested.connect(asked.append)
    calls.clear()
    bridge.deliver = lambda app, m: calls.append((app, m)) or "sent"
    try:
        page.plotter_btn.clicked.emit()            # (the window sends it, too)
        assert asked == [result] and calls[-1][1]["kind"] == "layer"
        calls.clear()
        assert w.send_result_to_plotter(result) == "sent"
        assert w.open_plotter() == "sent"
    finally:
        bridge.deliver = real
    assert calls[0][1]["kind"] == "layer" and calls[1][1]["kind"] == "open"
    # Home: the Plot Studio button, top right (Home only); Reset is red everywhere.
    w.show_tool("home")
    assert w.plotter_btn.isVisible() and not w.home_btn.isVisible()
    w.show_tool("data")
    assert not w.plotter_btn.isVisible() and w.reset_btn.isVisible()
    assert type(w.reset_btn).__name__ == "DangerButton"
    # Settings: as Plot Studio's (rows, Theme Builder, Restart now, Reset everything).
    w.show_tool("settings")
    sp = w.settings_page
    assert type(sp.reset_all_btn).__name__ == "DangerButton"
    assert sp.restart_btn.text() == "Restart now" and not sp.remember.isChecked()
    sp.remember.setChecked(True)
    assert sp.remember.isChecked()
    sp.reset_settings()
    assert not sp.remember.isChecked()
    # Buttons' text: the segmented choices at the body size in Climate Analysis.
    from esdtools.ui import theme as T
    assert T.SEGMENT_FS == A.BUTTON_FS >= 14
    assert results_io.file_name(result) == "EOF_of_T.nc"
    return m


to_plotter = analysis_side()

# -- Plot Studio: the result arrives as a new layer --------------------------------------
from esdtools.app import window  # noqa: E402
from esdtools.tools import studio_link  # noqa: E402

# Studios (and Climate Analysis) in their own window: the bridge, as here.
# Inside Plot Studio's window: analysis_embed_test.py.
studio_link.in_window = lambda: False
cp = window.MainWindow()
assert len(cp.layers) == 1 and cp.layers[0].is_empty()
added = cp.receive_message(to_plotter)
assert added == [0] and len(cp.layers) == 1, "in place of the empty Layer 1"
spec = cp.layers[0]
assert (spec.name, spec.path, spec.variable) == ("EOF of T", to_plotter["layers"][0]["path"],
                                                 "eof")
assert not spec.auto_named
assert cp.receive_message({"kind": "dataset"}) == [], "not for Plot Studio"
assert cp.receive_message(bridge.message("open")) == [], "just the window forward"
# Pre-process: Analyze opens Climate Analysis (Home), with the layer when it's ready.
calls = []
bridge.deliver, real = (lambda app, m: calls.append((app, m)) or "started"), bridge.deliver
try:
    assert cp.open_analysis(-1) == "started"
finally:
    bridge.deliver = real
assert calls[0][0] == bridge.ANALYSIS and calls[0][1]["kind"] == "open"
# The other way: a layer's Analyse button.
assert hasattr(cp.editors[0], "analyse_btn")
calls = []
bridge.deliver, real = (lambda app, m: calls.append((app, m)) or "started"), bridge.deliver
try:
    cp.layers.append(dm.LayerSpec(name="X"))
    assert cp.send_to_analysis(5) == ""
finally:
    bridge.deliver = real
    cp.layers.pop()
print("ANALYSIS BRIDGE OK")
