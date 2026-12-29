"""Stepping through time, movies and data export: the parts without Qt.

The data layer is replaced by a small stand-in store and a stand-in reader,
so these run without files (and without xarray, except the NetCDF test,
which needs it).
"""
from __future__ import annotations

import os
import sys
import types

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.export import data_export  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402
from esdtools.export import movie  # noqa: E402
from esdtools.core import timeline  # noqa: E402


# --------------------------------------------------------------------------
# A stand-in store: two files, one with 10 steps, one with 4, one without time
# --------------------------------------------------------------------------
class _Var:
    def __init__(self, name, n):
        self.name, self.time_dim = name, ("time" if n else "")
        self.level_dim, self.y_dim, self.x_dim = "", "lat", "lon"
        self.standard_name, self.long_name = "", name
        self._n = n

    def size_of(self, dim):
        return {"time": self._n, "lat": 3, "lon": 4}.get(dim, 1)


class _Info:
    def __init__(self, variables, n):
        self.variables = variables
        self.n = n
        self.dataset = types.SimpleNamespace(variables={})

    def time_labels(self, dim):
        return [dm.TimeLabel(f"2000-01-{i + 1:02d} 00:00") for i in range(self.n)]

    def level_labels(self, dim):
        return []


class _Store:
    def __init__(self):
        self.files = {"a.nc": _Info({"tas": _Var("tas", 10), "lsm": _Var("lsm", 10)}, 10),
                      "b.nc": _Info({"pr": _Var("pr", 4)}, 4),
                      "c.nc": _Info({"orog": _Var("orog", 0)}, 0)}

    def open(self, path):
        return self.files[path]

    get = open


def _layers():
    return [dm.LayerSpec(name="T", path="a.nc", variable="tas", time_index=5),
            dm.LayerSpec(name="P", path="b.nc", variable="pr", time_index=1),
            dm.LayerSpec(name="Z", path="c.nc", variable="orog")]


class _patched:
    """dm.layer_problems says every stand-in layer is ready."""

    def __enter__(self):
        self.saved = dm.layer_problems
        dm.layer_problems = lambda spec, store: []
        return self

    def __exit__(self, *exc):
        dm.layer_problems = self.saved


# --------------------------------------------------------------------------
def test_steps_move_every_layer_with_time_by_the_same_amount():
    with _patched():
        layers, store = _layers(), _Store()
        times = timeline.layer_times(layers, store)
        assert [t.count for t in times] == [10, 4, 0]
        # T at 5 of 10, P at 1 of 4: P limits it to 1 back and 2 forward.
        assert timeline.step_range(times) == (-1, 2)
        moved = timeline.apply_delta(layers, times, 5)
        assert moved == 2
        assert [s.time_index for s in layers] == [7, 3, 0]      # the static layer stays
        copies = timeline.shifted(layers, timeline.layer_times(layers, store), -1)
        assert [s.time_index for s in copies] == [6, 2, 0]
        assert [s.time_index for s in layers] == [7, 3, 0]      # originals untouched


def test_frame_names_and_titles():
    with _patched():
        layers, store = _layers(), _Store()
        times = timeline.layer_times(layers, store)
        words = timeline.frame_tokens(layers, times, 1, n=3)
        assert words["date"] == "2000-01-07" and words["time"] == "00:00"
        assert words["datetime"] == "2000-01-07 00:00" and words["step"] == "007"
        assert words["var"] == "tas" and words["n"] == "0003"
        name = timeline.frame_file_name(timeline.DEFAULT_PATTERN, words, "png")
        assert name == "tas_2000-01-07T00-00_step007.png"
        assert timeline.fill("{var} at {datetime} ({other})", words) == \
            "tas at 2000-01-07 00:00 ({other})"
        assert timeline.fill("$var on $date ($time)", words) == "tas on 2000-01-07 (00:00)"
        assert timeline.fill("{date} ({time})", {"date": "2000-01-07", "time": ""}) == \
            "2000-01-07"
        assert timeline.fill("$\\alpha$ {date}", words) == "$\\alpha$ 2000-01-07"
        assert timeline.dates_differ(times)                       # a.nc and b.nc disagree


def test_describe_explains_each_layer_and_the_mask():
    with _patched():
        layers, store = _layers(), _Store()
        layers[0].processing = {"mask_var": "lsm", "mask_sync": True, "anomaly": "time"}
        lines = timeline.describe(layers, store)
        text = "\n".join(lines)
        assert "same number of steps" in text
        assert "Z (orog): no time axis" in text
        assert "Mask lsm: Sync is on" in text
        assert "time mean" in text
        layers[0].processing = {"mask_var": "lsm", "mask_sync": False, "mask_time": 2}
        assert "stays at its own step 3" in "\n".join(timeline.describe(layers, store))


def test_movie_deltas():
    assert movie.deltas_for(5, 5, 9, 2) == [0, 2, 4]
    assert movie.deltas_for(5, 7, 3, 2) == [2, 0, -2]


def test_gif_writer(tmp_path):
    path = str(tmp_path / "m.gif")
    w = movie.GifWriter(path, 5, 20, 10)
    for k in range(3):
        frame = np.zeros((10, 20, 3), np.uint8)
        frame[:, k * 5:(k + 1) * 5] = 255
        w.write(frame)
    w.close()
    from PIL import Image
    img = Image.open(path)
    assert img.n_frames == 3 and img.size == (20, 10)


def test_mp4_writer(tmp_path):
    if movie.ffmpeg_path() is None:
        return                                  # no ffmpeg here: nothing to test
    path = str(tmp_path / "m.mp4")
    w = movie.Mp4Writer(path, 4, 33, 21)        # odd sizes are padded
    for k in range(4):
        w.write(np.full((21, 33, 3), k * 60, np.uint8))
    w.close()
    assert os.path.getsize(path) > 0


def test_make_movie_reads_each_step(tmp_path):
    """Frames are read at each step, drawn, and written; held colors reach the drawing."""
    with _patched():
        layers, store = _layers(), _Store()
        seen, drawn = [], []

        def fake_prepare(specs, store_, **_kw):
            seen.append([s.time_index for s in specs])
            d = mr.LayerData(0, "filled", "T", np.arange(4.0), np.arange(3.0),
                             z=np.full((3, 4), float(specs[0].time_index)),
                             settings=mr.settings_for("filled", {}))
            return [d], []

        def fake_render(state, datas, w, h, dpi, opts):
            drawn.append((datas[0].settings.get("_held_range"), opts["frame"]["datetime"]))
            return np.zeros((h, w, 4), np.uint8)

        saved = mr.prepare_layers, mr.render
        mr.prepare_layers, mr.render = fake_prepare, fake_render
        try:
            job = movie.MovieJob(layers=layers, store=store, state={}, opts={},
                                 deltas=[0, 1, 2], path=str(tmp_path / "x.gif"), fmt="gif",
                                 width_px=16, height_px=8, held={0: (0.0, 9.0)},
                                 frames_dir=str(tmp_path / "frames"))
            result = movie.make_movie(job)
        finally:
            mr.prepare_layers, mr.render = saved
        assert [s[:2] for s in seen] == [[5, 1], [6, 2], [7, 3]]
        assert drawn[0] == ((0.0, 9.0), "2000-01-06 00:00")
        assert os.path.exists(result["path"]) and len(result["frames"]) == 3
        assert os.path.basename(result["frames"][0]) == "tas_2000-01-06T00-00_step006.png"


def test_make_movie_keeps_a_poster_frame(tmp_path):
    """Movie › Poster frame: the chosen frame as a PNG beside the movie."""
    with _patched():
        layers, store = _layers(), _Store()

        def fake_prepare(specs, store_, **_kw):
            d = mr.LayerData(0, "filled", "T", np.arange(4.0), np.arange(3.0),
                             z=np.full((3, 4), float(specs[0].time_index)),
                             settings=mr.settings_for("filled", {}))
            return [d], []

        def fake_render(state, datas, w, h, dpi, opts):
            out = np.zeros((h, w, 4), np.uint8)
            out[..., 0] = 40 * int(datas[0].z[0, 0] % 5)       # (each frame its own red)
            return out

        saved = mr.prepare_layers, mr.render
        mr.prepare_layers, mr.render = fake_prepare, fake_render
        try:
            job = movie.MovieJob(layers=layers, store=store, state={}, opts={},
                                 deltas=[0, 1, 2], path=str(tmp_path / "x.gif"), fmt="gif",
                                 width_px=16, height_px=8, poster="last")
            result = movie.make_movie(job)
        finally:
            mr.prepare_layers, mr.render = saved
        from PIL import Image
        assert result["poster"] == str(tmp_path / "x_poster.png")
        with Image.open(result["poster"]) as im:
            assert im.size == (16, 8) and im.getpixel((0, 0))[0] == 40 * (7 % 5)


def test_held_range_is_used_for_levels():
    s = mr.settings_for("filled", {})
    z = np.linspace(0, 1, 12).reshape(3, 4)
    s["_held_range"] = (-5.0, 5.0)
    assert mr.value_range(z, s) == (-5.0, 5.0)
    s["range"] = "manual"
    s["levels_text"] = "0, 0.5, 1"
    assert mr.value_range(z, s) == (0.0, 1.0)              # a Manual range wins


def test_export_collects_each_step():
    with _patched():
        layers, store = _layers(), _Store()

        def fake_prepare(specs, store_, **_kw):
            out = []
            for i, spec in enumerate(specs):
                out.append(mr.LayerData(i, "filled", spec.name, np.arange(4.0), np.arange(3.0),
                                        z=np.full((3, 4), float(spec.time_index)),
                                        units="K", label=f"{spec.variable} [K]",
                                        steps="in degC"))
            return out, []

        saved = mr.prepare_layers
        mr.prepare_layers = fake_prepare
        try:
            got, problems, stopped = data_export.collect(layers, store, [0, 2], [0, 1, 2])
        finally:
            mr.prepare_layers = saved
        assert not stopped and not problems
        by_name = {c.name: c for c in got}
        assert set(by_name) == {"tas", "orog"}
        assert len(by_name["tas"].frames) == 3 and by_name["tas"].moves
        assert [float(f[0, 0]) for f in by_name["tas"].frames] == [5.0, 6.0, 7.0]
        assert len(by_name["orog"].frames) == 1 and not by_name["orog"].moves
        assert by_name["tas"].attrs["preprocessing"] == "in degC"
        try:
            import xarray  # noqa: F401
        except ImportError:
            return
        ds = data_export.build_dataset(got)
        assert ds["tas"].dims == ("time", "lat", "lon") and ds["orog"].dims == ("lat", "lon")



_H = 3600.0


def _lineup(mode):
    """A 3-hourly and a 6-hourly layer stepped 0..3 times in `mode`."""
    a = timeline.LayerTime(0, 0, 8, [f"a{i}" for i in range(8)], "",
                           [i * 3 * _H for i in range(8)])
    b = timeline.LayerTime(1, 0, 4, [f"b{i}" for i in range(4)], "",
                           [i * 6 * _H for i in range(4)])
    times = [b, a]
    saved = timeline.ALIGN
    timeline.ALIGN = mode
    try:
        specs = [dm.LayerSpec(name="a"), dm.LayerSpec(name="b")]
        return (timeline.lead(times).pos, timeline.step_range(times),
                [[(s.time_index, s.time_blend) for s in timeline.shifted(specs, times, k)]
                 for k in range(4)])
    finally:
        timeline.ALIGN = saved


def test_lineup_hold():
    lead, rng, steps = _lineup("hold")
    assert lead == 0 and rng == (0, 6)
    assert [s[1][0] for s in steps] == [0, 0, 1, 1]          # 6-hourly held twice
    assert all(s[1][1] is None for s in steps)


def test_lineup_interpolate():
    _lead, _rng, steps = _lineup("interp")
    assert steps[1][1] == (0, [0, 1, 0.5, "a1"])
    assert steps[2][1] == (1, None)


def test_lineup_step_by_step():
    lead, _rng, steps = _lineup("step")
    assert lead == 1                                           # the first moving layer
    assert [s[0][0] for s in steps] == [0, 1, 2, 3]


def test_time_numbers():
    nums = dm.time_numbers(np.array(["1970-01-02T03:00"], dtype="datetime64[ns]"))
    assert nums == [97200.0]


def test_file_patterns(tmp_path=None):
    import tempfile
    folder = tempfile.mkdtemp()
    for name in ("tas_1990.nc", "tas_1991.nc", "tas_1992.nc", "pr_1990.nc", "tasmax_1990.nc"):
        open(os.path.join(folder, name), "w").close()
    base = lambda fs: [os.path.basename(f) for f in fs]      # noqa: E731
    assert base(dm.expand_pattern(os.path.join(folder, "tas_*.nc"))) == \
        ["tas_1990.nc", "tas_1991.nc", "tas_1992.nc"]
    assert base(dm.expand_pattern(os.path.join(folder, "tas_{1990..1991}.nc"))) == \
        ["tas_1990.nc", "tas_1991.nc"]
    assert base(dm.expand_pattern(os.path.join(folder, r"re:tas_\d{4}\.nc"))) == \
        ["tas_1990.nc", "tas_1991.nc", "tas_1992.nc"]
    assert dm.is_pattern(os.path.join(folder, "re:x")) and not dm.is_pattern(folder + "/a.nc")
    text, names = dm.complete_path(os.path.join(folder, "tas_"))
    assert text.endswith("tas_199") and len(names) == 3
    text, names = dm.complete_path(os.path.join(folder, "p"))
    assert text.endswith("pr_1990.nc") and names == ["pr_1990.nc"]


def test_layers_put_apart_in_time_stay_apart():
    # One field's January and July as two layers, lined up by date: the time bar
    # moves both, half a year apart, rather than putting July on January's date.
    labels = [f"m{i}" for i in range(24)]
    times = [timeline.LayerTime(pos=0, index=0, count=24, labels=labels, values=list(range(24))),
             timeline.LayerTime(pos=1, index=6, count=24, labels=labels, values=list(range(24)))]
    at = timeline.aligned(times, 3)
    assert at[0][0] == 3 and at[1][0] == 9
    times[1].index = 0                                     # lined up: as before
    assert timeline.aligned(times, 3)[1][0] == 3
