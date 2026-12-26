"""Load… of a script or notebook made outside ESD tools: its report (what
will be built, the files, what was left out) before anything is built; the
window builds the layers, map and titles from it; nothing in it is run.
And the deck's Aspect ratio: with Auto, the ratio in use shown (grey)."""
import common
import os
import tempfile

from esdtools.core import data_model as dm

SCRIPT = """
import xarray as xr
import matplotlib.pyplot as plt
import cartopy.crs as ccrs
ds = xr.open_dataset("sst.nc")
ax = plt.axes(projection=ccrs.Robinson())
ds.sst.isel(time=0).plot.contourf(ax=ax, cmap="viridis", levels=12)
ax.coastlines()
ax.set_title("SST")
plt.savefig("x.png")
"""


def _script():
    here = tempfile.mkdtemp()
    path = os.path.join(here, "plot.py")
    with open(path, "w") as fh:
        fh.write(SCRIPT)
    return here, path


def check_report():
    from esdtools.app.script_import_dialog import ScriptImportDialog, report_html
    from esdtools.core import script_import as SI
    here, path = _script()
    r = SI.read_file(path)
    text = report_html(r, "plot.py")
    assert "Layer 1" in text and "Filled of sst" in text and "Robinson" in text
    assert "not found" in text, "sst.nc isn't there: said so"
    assert "Left out" in text and "Save figure" in text
    dlg = ScriptImportDialog(r, "plot.py")
    assert dlg.build_btn.isEnabled()
    empty = ScriptImportDialog(SI.read_text("x = 1\n", "a.py"), "a.py")
    assert not empty.build_btn.isEnabled(), "nothing to build"


def check_window_builds_it():
    from PySide6.QtWidgets import QDialog
    from esdtools.app import window
    from esdtools.app import script_import_dialog as SD
    from esdtools.core import cli
    here, path = _script()
    SD.ScriptImportDialog.exec = lambda self: QDialog.Accepted
    seen = []

    def resolve(args, store):
        seen.append(args)
        return dm.LayerSpec(path=args.file, variable="sst", name="Layer"), []

    cli.resolve_layer, before = resolve, cli.resolve_layer
    try:
        w = window.MainWindow()
        built = []
        w._restore_plot = lambda *a, **k: built.append((a, k)) or True
        assert w.load_plot_state(path)
    finally:
        cli.resolve_layer = before
    (args,) = seen
    assert args.file == os.path.join(here, "sst.nc") and args.var == "sst" and args.time == "1"
    (a, k), = built
    layers, map_state, figure = a[1], a[2], a[3]
    assert layers[0].plot_type == "filled" and layers[0].settings["cmap"] == "viridis"
    assert layers[0].settings["n_levels"] == 12
    assert map_state["content"]["coastlines"] is True
    assert figure == {"titles": {"center": "SST"}}
    assert k.get("mark") is False, "built from a script: not a saved plot"


def check_aspect_ratio_shown():
    from esdtools.tools.plotter import plot_page
    page = plot_page.PlotPage()
    page.set_aspect(None)
    page._show_auto_shape()
    w, h = page.shape_fields
    assert w.is_auto() and h.is_auto(), "Auto: the ratio in use, grey"
    ratio = page._auto_shape[0]
    assert ratio > 0 and page._auto_shape[1] == 1.0
    page.shape_auto.toggled.emit(False)               # Auto off: that ratio to start from
    assert page.aspect() == (ratio, 1.0)


common.checks(check_report, check_window_builds_it, check_aspect_ratio_shown,
              name="script import")
