"""Round 37 (headless): a quicker start. Only Load Data is made with the
window; the other pages when first needed. Importing the window pulls in
neither matplotlib nor Cartopy. The libraries warm up on a thread."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

# -- importing the window: none of the heavy libraries (a fresh Python) ------------------
probe = (
    "import sys; sys.path[:0] = [%r, %r];"
    "import fake_pyside6 as F; F.install();"
    "import esdtools.app.window;"
    "print(sorted(m for m in ('matplotlib', 'cartopy', 'xarray', 'scipy', 'netCDF4')"
    " if sys.modules.get(m) is not None))" % (HERE, os.path.join(ROOT, "src")))
out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, cwd=ROOT)
assert out.returncode == 0, out.stderr[-2000:]
assert out.stdout.strip().splitlines()[-1] == "[]", out.stdout
print("ok importing the window imports no heavy library")

sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)
import matplotlib  # noqa: E402
matplotlib.use("Agg")
from esdtools.ui import theme; theme.apply_theme("light")  # noqa: E402,E702
from esdtools.core import map_bridge as mb  # noqa: E402
mb.available = lambda: (True, "")
from esdtools.app import window  # noqa: E402
from esdtools.core import cli  # noqa: E402

# -- only Load Data with the window ----------------------------------------------------------
cw = window.MainWindow(cli.parse([]))
for key in ("plot", "preprocess", "settings", "figure", "movie", "export", "howto", "about",
            "cite"):
    assert not cw.built(key), f"{key} made with the window"
assert cw.built("load")
assert cw.detail_bar.value() == (True, 1)
cw.detail_bar.set_value(False, 3)
cw._on_load_detail(False, 3)                    # before the Plot page exists: kept
cw._on_preference("map_style", "dark")          # likewise: no page made for it
assert not cw.built("plot")
page = cw.plot_page                             # asked for: made now
assert cw.built("plot") and page is cw.plot_page
assert page.detail() == (False, 3), "it takes the Detail set meanwhile"
assert cw.show_tool("settings") and cw.built("settings")
try:
    cw.no_such_attribute
    raise SystemExit("an unknown attribute must still raise AttributeError")
except AttributeError:
    pass
print("ok pages made when first needed")

# -- a file on the command line: the window first, the file opened after -------------------
from esdtools.core import data_model as dm  # noqa: E402
opened = []
stub = dm.DatasetInfo(path="/data/x.nc", dataset=None, format="NetCDF")
stub.variables["thk"] = dm.VarInfo("thk", dims=("y", "x"), shape=(4, 5), plottable=True,
                                   lat_name="y", lon_name="x", y_dim="y", x_dim="x")
req = cli.parse(["/data/x.nc", "-v", "thk"])
real_open, real_resolve = dm.DatasetStore.open, cli.resolve_layer


def fake_open(store, path):
    opened.append(path)
    store._open[path] = stub
    return stub


dm.DatasetStore.open = fake_open
try:
    sw = window.MainWindow(req)
    assert opened == [], "nothing opened before the window shows"
    ed = sw.editors[0]
    assert ed.path_edit.text() == "/data/x.nc" and ed.busy_note.isVisible()
    assert sw.layers[0].path == "" and not ed.var_combo.isEnabled()
    loaded = []
    ed.load_file = lambda path, wait=True: loaded.append(path)   # (no real dataset here)
    sw._open_request(req, wait=True)
    assert loaded == ["/data/x.nc"], "the layer shows the open file"
    assert set(opened) == {"/data/x.nc"}
    assert sw.layers[0].path == "/data/x.nc" and sw.layers[0].variable == "thk"
    assert sw.layers[0].name == "Layer 1", "its number kept (not the bare 'Layer')"
    assert not ed.busy_note.isVisible() or "Loading" not in ed.busy_note.text()
finally:
    dm.DatasetStore.open = real_open
print("ok a file on the command line opens after the window")

# -- the warm-up ------------------------------------------------------------------------------------
from esdtools.app import startup  # noqa: E402
t = startup.warm_up(["json", "no_such_module_xyz"])
t.join(10)
assert "json" in startup.warmed() and "no_such_module_xyz" in startup._state["failed"]
assert startup.warm_up() is t, "once"
os.environ["ESDTOOLS_T0"] = "0"
assert startup.started_at() == 0.0
os.environ["ESDTOOLS_T0"] = "nonsense"
assert startup.started_at() > 1e9
print("ok warm-up")
print("STARTUP OK")
os._exit(0)
