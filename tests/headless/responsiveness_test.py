"""Responsiveness work (headless): files opened on a thread, projected grid
points and relief crops remembered between redraws, on-screen detail per
screen pixel, sections' time means kept, the next time step read ahead,
playing stopped when the Plot page is left."""
import os
import sys
import threading
import time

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
from esdtools.ui import theme; theme.apply_theme("light")  # noqa: E402,E702
from esdtools.core import map_bridge as mb  # noqa: E402
mb.available = lambda: (True, "")
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.render import grids  # noqa: E402
from esdtools.render import defaults  # noqa: E402
from esdtools.render import layer_data  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402
from esdtools.ui import background  # noqa: E402


# -- background.run: the job on a thread, the answer handed back -------------------
got = {}
th = background.run(lambda: (time.sleep(0.05), 42)[1], lambda r, e: got.update(r=r, e=e))
th.join(5)
assert got == {"r": 42, "e": None}, got
th = background.run(lambda: 1 / 0, lambda r, e: got.update(r=r, e=e))
th.join(5)
assert got["r"] is None and isinstance(got["e"], ZeroDivisionError)
assert not background._pending, "nothing left waiting"
print("ok background.run")


# -- DatasetStore: one open at a time, a file asked for twice is opened once ---------
class SlowStore(dm.DatasetStore):
    def __init__(self, info, delay=0.15):
        super().__init__()
        self.made, self.delay, self.calls = info, delay, 0

    def _open_locked(self, key):
        if key in self._open:
            return self._open[key]
        self.calls += 1
        time.sleep(self.delay)
        self._open[key] = self.made
        return self.made


@TS.with_xr
def opening():
    from esdtools.app import load_page
    t = np.array(["2000-01-16", "2000-02-15"], dtype="datetime64[ns]")
    dset = TS.DS({"time": TS.DA(t, ("time",), {"axis": "T"}),
                  "lat": TS.DA(np.array([0.0, 10.0]), ("lat",), {"units": "degrees_north"}),
                  "lon": TS.DA(np.array([0.0, 10.0, 20.0]), ("lon",),
                               {"units": "degrees_east"}),
                  "tas": TS.DA(np.zeros((2, 2, 3)), ("time", "lat", "lon"), {"units": "K"})})
    info = TS._Store(dset).info
    store = SlowStore(info)
    threads = [threading.Thread(target=store.open, args=("/data/f.nc",)) for _ in range(3)]
    for t_ in threads:
        t_.start()
    for t_ in threads:
        t_.join(5)
    assert store.calls == 1, store.calls

    # The Load Data page: a file picked or typed opens on a thread.
    started = []
    real_run = background.run

    def spy(fn, done, name="background"):
        th = real_run(fn, done, name)
        started.append(th)
        return th
    background.run = spy
    try:
        store = SlowStore(info)
        spec = dm.LayerSpec(name="L", plot_type="filled")
        ed = load_page.LayerEditor(spec, store)
        ed.load_file("/data/f.nc", wait=False)
        assert started, "opened on a thread"
        assert "Opening f.nc" in ed.file_info.text.text() and ed.info is None
        assert ed.opening == "/data/f.nc"
        ed.load_file("/data/f.nc", wait=False)          # Enter, then leaving the box
        assert len(started) == 1, "asked twice, opened once"
        started[0].join(5)
        assert ed.info is info and ed.opening == "", "done: shown as before"
        assert spec.path == "/data/f.nc"
        # Opened already: no thread, at once.
        ed.load_file("/data/f.nc", wait=False)
        assert len(started) == 1 and ed.info is info
        # Another file asked for while one opens: the first answer is dropped.
        store2 = SlowStore(info, delay=0.3)
        ed2 = load_page.LayerEditor(dm.LayerSpec(name="M", plot_type="filled"), store2)
        ed2.load_file("/data/a.nc", wait=False)
        ed2._attempted_path = "/data/b.nc"               # (as load_file("/data/b.nc") sets)
        started[-1].join(5)
        assert ed2.info is None, "a stale open isn't shown"
        # A file that isn't there: said, as before.
        ed3 = load_page.LayerEditor(dm.LayerSpec(name="N", plot_type="filled"),
                                    dm.DatasetStore())
        ed3.load_file("/no/such/file.nc", wait=False)
        started[-1].join(5)
        assert ed3.info is None and "File not found" in ed3.file_info.text.text()
    finally:
        background.run = real_run
    print("ok files opened on a thread")


opening()


# -- Projected grid points remembered ---------------------------------------------------
class Crs:
    """A stand-in map projection that counts its transform_points calls."""
    x_limits, y_limits = (-180.0, 180.0), (-90.0, 90.0)
    calls = 0

    def __init__(self, lon_0=0.0):
        self.proj4_params = {"lon_0": lon_0}
        self.proj4_init = f"+proj=eqc +lon_0={lon_0}"

    def transform_points(self, src, x, y):
        Crs.calls += 1
        x, y = np.asarray(x, float), np.asarray(y, float)
        return np.stack([x * 1.0, y * 1.0, 0 * x], axis=-1)


class Ax:
    def __init__(self, crs):
        self.projection = crs


grids.forget_projected()
lon = np.arange(-170.0, 180.0, 20.0)
lat = np.arange(-80.0, 81.0, 20.0)
f1 = np.random.rand(lat.size, lon.size)
f2 = np.random.rand(lat.size, lon.size)
src = Crs()
g1 = grids._projected_grid(Ax(Crs()), src, lon, lat, f1, False)
assert g1 is not None and Crs.calls == 1
g2 = grids._projected_grid(Ax(Crs()), src, lon, lat, f2, False)   # a new step, a new CRS
assert Crs.calls == 1, "the same grid on the same projection: not projected again"
assert g2[0] is g1[0] and np.array_equal(g2[2], f2), "the points kept, the values new"
assert not g2[0].flags.writeable, "shared: read-only"
grids._projected_grid(Ax(Crs(lon_0=30.0)), src, lon, lat, f1, False)
assert Crs.calls == 2, "another projection: projected"
grids._projected_grid(Ax(Crs()), src, lon, lat[1:], f1[1:], False)
assert Crs.calls == 3, "another grid: projected"
for k in range(grids.PROJECTED_KEEP + 2):                   # only the newest few kept
    grids._projected_grid(Ax(Crs(lon_0=float(k))), src, lon, lat, f1, False)
assert len(grids._projected) == grids.PROJECTED_KEEP

# Meshes (curvilinear and unstructured grids): their vertices, per mesh.
class Mesh:
    pass


m = Mesh()
before = Crs.calls
p = grids._mesh_projector(m, Crs(), src)
x1, y1 = p(np.array([0.0, 10.0]), np.array([0.0, 5.0]))
x2, y2 = grids._mesh_projector(m, Crs(), src)(np.array([0.0, 10.0]), np.array([0.0, 5.0]))
assert Crs.calls == before + 1 and x1 is x2
grids._mesh_projector(Mesh(), Crs(), src)(np.array([0.0]), np.array([0.0]))
assert Crs.calls == before + 2, "another mesh: projected"
print("ok projected points remembered")


# -- Relief / night-lights crops remembered ----------------------------------------------
import tempfile  # noqa: E402

from esdtools.maps import nightlights, relief  # noqa: E402

folder = tempfile.mkdtemp(prefix="cp_relief_")
world = os.path.join(folder, "w.npy")
np.save(world, (np.random.rand(90, 180, 3) * 255).astype(np.uint8))
relief.forget_crops()
a = relief.crop_world_image(world, (-20, 40, 0, 50), 0, 5000, "full")
b = relief.crop_world_image(world, (-20, 40, 0, 50), 0, 5000, "full")
assert a[0] is b[0] and not a[0].flags.writeable
c = relief.crop_world_image(world, (-20, 41, 0, 50), 0, 5000, "full")
assert c[0] is not a[0], "another box: cut again"
assert relief._ns["crop_world_image"] is relief.crop_world_image, "relief_image uses it"
assert nightlights._ns["crop_world_image"].__name__ == "cached"
relief.remove_files(world)
assert not relief._crops, "removed images are forgotten"
print("ok relief crops remembered")


# -- On-screen detail: per screen pixel ---------------------------------------------------
assert defaults.detail_scale_for(1.0) == \
    defaults.SCREEN_POINTS_PER_PIXEL / defaults.POINTS_PER_PIXEL
assert abs(defaults.detail_scale_for(2.0) - 1.0 / 3.0) < 1e-9, "Retina: per point, not device pixel"
assert defaults.detail_scale_for(2.0, fine=True) == 1.0
assert defaults.options_for({})["detail_scale"] == 1.0, "saved figures: as before"
assert abs(defaults.options_for({"detail_scale": 0.5})["detail_scale"] - 0.5) < 1e-12
from esdtools.core import settings as app_settings  # noqa: E402
assert app_settings.DEFAULTS["screen_fine"] is False
print("ok on-screen detail")


# -- Sections' time means kept --------------------------------------------------------
reads = []


class _Sl:
    def __init__(self, v):
        self.data = type("D", (), {"values": v})()


real_read = layer_data.slicing.read
layer_data.slicing.read = lambda layer, store, *a, **k: (reads.append(k), _Sl(np.ones(4)))[1]
try:
    layer_data._SECTION_MEANS.clear()
    spec = dm.LayerSpec(name="S", path="/data/s.nc", variable="T", plot_type="filled")
    spec.view = "section"
    m1 = layer_data._section_time_mean(spec, None)
    spec.time_index = 5
    m2 = layer_data._section_time_mean(spec, None)
    assert len(reads) == 1 and np.array_equal(m1, m2), "another step: the same mean"
    m2[:] = 7
    assert np.array_equal(layer_data._section_time_mean(spec, None), np.ones(4)), \
        "handed out as a copy"
    spec.variable = "S"
    layer_data._section_time_mean(spec, None)
    assert len(reads) == 2, "another variable: read"
finally:
    layer_data.slicing.read = real_read
print("ok section time means kept")


# -- The Plot page: steps read ahead; playing stops when the page is left ------------
from esdtools.tools.plotter import plot_page  # noqa: E402

page = plot_page.PlotPage()
spec = dm.LayerSpec(name="L", path="/data/f.nc", variable="tas", plot_type="filled")
key = mr._prepare_key(spec)
d = mr.LayerData(index=0, kind="filled", name="L", lon=lon, lat=lat, z=f1)
page.ahead._have[key] = d                             # (as if read ahead)
page._adopt_ahead([spec])
assert page._prepared.get(key) is d, "a step read ahead is used"
assert page.has_data(spec)
page._read_ahead(0)                                   # nothing to do: no error
assert page.time_bar is not None
if True:
    page._play_timer.start()
    page.time_bar.set_playing(True)
    page.hideEvent(None)
    assert not page._play_timer.isActive(), "left the page: playing stops"
print("ok read ahead, playing stops")

print("RESPONSIVENESS OK")
os._exit(0)
