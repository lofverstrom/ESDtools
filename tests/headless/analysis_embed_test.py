"""Climate Analysis inside Plot Studio's window (tools/analysis_tool.py):
Analyze and a layer's data open it as a page, Plot Studio's sidebar makes
way for its own, results come back as layers straight away, Back returns;
with Studios open "In their own window" it is the program of its own again."""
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
from esdtools.core import bridge  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.tools import analysis_tool, registry, studio_link  # noqa: E402
from esdtools.ui import theme as T  # noqa: E402


@TS.with_xr
def main():
    from esdtools.app import window
    calls = []
    real_deliver = bridge.deliver
    bridge.deliver = lambda app, m: calls.append((app, m)) or "started"
    files = {}
    real_open = dm.DatasetStore.open
    dm.DatasetStore.open = lambda self, p: self._open.setdefault(
        dm.normalize_path(p), files[dm.normalize_path(p)])
    seg_fs = getattr(T, "SEGMENT_FS", None)
    try:
        cp = window.MainWindow()
        assert registry.get(analysis_tool.KEY) is not None, "discovered"
        tool = registry.get(analysis_tool.KEY)
        assert tool.hidden and tool.hide_sidebar and tool.own_shortcuts
        assert analysis_tool.KEY not in cp.nav or not cp.nav[analysis_tool.KEY].isVisible()
        assert studio_link.in_window() and analysis_tool.embedded()

        # Pre-process: Analyze → the page, on Climate Analysis's Home; one sidebar.
        cp.show_tool("plot")
        assert cp.open_analysis(-1) == "sent" and not calls, "no second program"
        assert cp.current_tool() == analysis_tool.KEY
        assert not cp.sidebar.isVisible(), "Plot Studio's sidebar makes way"
        page = cp.page(analysis_tool.KEY)
        ca = page.window
        assert ca is not None and ca.embedded and ca.bridge is None
        assert ca.current_tool() == "home" and ca.sidebar.isVisible(), "its own sidebar"
        assert getattr(T, "SEGMENT_FS", None) == seg_fs, "Plot Studio's buttons as they were"
        assert ca.plotter_btn.isVisible() and ca.plotter_btn.text() == "Back to Plot Studio"
        marker = object()
        cp.statusBar = lambda: marker
        assert ca.statusBar() is marker, "one status bar: Plot Studio's"
        del cp.statusBar
        assert not ca.settings_page or not ca.settings_page.restart_btn.isVisible()

        # A layer's data: onto its Data page, then Home to pick an analysis.
        ds = D.global_monthly()
        D.register(ca.session.store, "g.nc", ds, ("tas", "nino"))
        files[dm.normalize_path("g.nc")] = ca.session.store._open[dm.normalize_path("g.nc")]
        msg = bridge.message("dataset", path=dm.normalize_path("g.nc"), variable="tas",
                             name="T layer")
        assert cp._to_analysis(msg) == "sent" and not calls
        assert cp.current_tool() == analysis_tool.KEY
        item = ca.session.find("T layer")
        assert item is not None and item.variable == "tas"
        assert ca.current_tool() == "home"

        # Run one there; Send to Plot Studio: a new layer, straight away.
        ca.show_tool("timeseries")
        tp = ca.page("timeseries")
        tp.refresh_inputs()
        tp.select_input("T layer")
        tp.run(wait=True)
        result = ca.session.results[-1]
        n = len(cp.layers)
        assert ca.send_result_to_plotter(result) == "sent" and not calls
        assert len(cp.layers) >= n and any(s.name == result.name for s in cp.layers)
        assert cp.current_tool() == "load" and cp.sidebar.isVisible(), \
            "Plot Studio's Load Data, with its sidebar back"

        # Back again; the Results page's Open in Plot Studio goes the same way.
        assert cp.open_analysis(-1) == "sent"
        ca.show_tool("results")
        assert ca.plotter_btn.isVisible(), "Back on every page inside Plot Studio"
        rp = ca.results_page
        rp.list.setCurrentRow(len(ca.session.results) - 1)
        assert rp.open_in_plotter() == "sent" and not calls
        assert cp.current_tool() == "load"

        # Back to Plot Studio: the page that was showing before.
        assert cp.show_tool("settings")
        assert cp.open_analysis(-1) == "sent"
        ca.plotter_btn.clicked.emit()
        assert cp.current_tool() == "settings" and cp.sidebar.isVisible(), cp.current_tool()

        # In their own window: the program of its own, as before.
        studio_link.in_window, real_in_window = (lambda: False), studio_link.in_window
        try:
            assert cp.open_analysis(-1) == "started"
            assert calls[-1][0] == bridge.ANALYSIS and calls[-1][1]["kind"] == "open"
        finally:
            studio_link.in_window = real_in_window

        # Plot Studio closing: Climate Analysis keeps what it keeps, and stops.
        closed = []
        ca.session.close = lambda: closed.append(1)
        cp.close_tools()
        assert closed == [1]
        ca.shutdown()
        assert closed == [1], "once"
    finally:
        bridge.deliver = real_deliver
        dm.DatasetStore.open = real_open
    print("ANALYSIS EMBED OK")


main()
os._exit(0)
