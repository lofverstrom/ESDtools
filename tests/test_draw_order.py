"""A layer's place among the others (render/fields.draw_order): Automatic
(by kind), On top, At the bottom; drawn so, and written so in the scripts."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

from esdtools.render import map_render as mr  # noqa: E402


def _layers(**orders):
    lon, lat = np.arange(0.0, 360.0, 10.0), np.arange(-80.0, 81.0, 10.0)
    z = np.cos(np.deg2rad(lat))[:, None] + 0 * lon
    out = []
    for i, kind in enumerate(("filled", "contour", "vector")):
        s = mr.settings_for(kind, {"draw_order": orders.get(kind, "auto")})
        if kind == "vector":
            out.append(mr.LayerData(i, kind, kind, lon, lat, u=z, v=z, settings=s))
        else:
            out.append(mr.LayerData(i, kind, kind, lon, lat, z=z, settings=s))
    return out


def _z(layers):
    return [mr.layer_zorder(d.kind, d.settings) for d in layers]


def test_automatic_order_is_by_kind_and_left_alone():
    layers = _layers()
    assert mr.draw_order(layers) == layers                      # the same objects
    assert _z(layers) == [1.5, 2.6, 4.0]


def test_on_top_and_at_the_bottom():
    layers = _layers(filled="top")
    z = _z(mr.draw_order(layers))
    assert z[0] > max(z[1:]), "shading over the contour lines and the arrows"
    assert "_zorder" not in layers[0].settings, "the layers given stay as they are"
    z = _z(mr.draw_order(_layers(vector="bottom")))
    assert z[2] < min(z[:2])
    # Shading on top with only contour lines: still under the coastlines (3).
    two = _layers(filled="top")[:2]
    assert 2.6 < _z(mr.draw_order(two))[0] < 3.0
    # Two on top: in the list's order; never lower than their kind's place.
    many = _layers(filled="top", contour="top")
    z = _z(mr.draw_order(many))
    assert z[2] < z[0] < z[1]
    assert _z(mr.draw_order(_layers(vector="top")))[2] == 4.0
    # Again: the same places (a figure drawn from layers already placed).
    once = mr.draw_order(_layers(contour="bottom"))
    assert _z(mr.draw_order(once)) == _z(once)


def test_drawn_in_that_order():
    import test_speed as TS
    from matplotlib.axes import Axes

    @TS.with_fakes
    def go():
        drawn = []
        saved = {name: Axes.__dict__[name] for name in ("contourf", "contour")}

        def spying(name):
            def spy(self, *a, **k):
                drawn.append((name, k.get("zorder")))
                return saved[name](self, *a, **k)
            return spy
        for name in saved:
            setattr(Axes, name, spying(name))
        try:
            filled, contour, _v = _layers(filled="top")
            mr.build_figure(TS.STATE, [filled, contour], 400, 300, 100.0, {})
        finally:
            for name, f in saved.items():
                setattr(Axes, name, f)
        z = dict(drawn)
        assert z["contourf"] > z["contour"] == 2.6, drawn          # shading over the lines
    go()


def test_written_in_the_simple_script():
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.colors import Normalize
    import test_figure_code as TF
    import test_speed as TS
    from esdtools.core import data_model as dm
    from esdtools.core import map_bridge as mb
    from esdtools.export import simple_code

    @TS.with_fakes
    def go():
        pj, cg = mb._modules
        cg.script = TF._fake_map_script
        a, b, _v = mr.draw_order(_layers(filled="top"))
        log = [{"call": "filled", "layer": a, "levels": np.linspace(0, 1, 11),
                "cmap": matplotlib.colormaps["viridis"], "norm": Normalize(0, 1),
                "extend": "max", "alpha": 1.0, "cyclic": False, "bar": None},
               {"call": "contour", "layer": b, "levels": np.linspace(0, 1, 6),
                "style": {"colors": "#000000", "linewidths": 1.0, "linestyles": ["-"],
                          "alpha": 1.0}, "labels": False},
               {"call": "figure", "size": (8.0, 5.0), "facecolor": "white",
                "ax_rect": [0.1, 0.2, 0.8, 0.7], "xlim": None, "ylim": None,
                "state": TS.STATE}]
        real = mr.record_figure
        mr.record_figure = lambda *a_, **k_: log
        try:
            specs = [dm.LayerSpec(name=n, plot_type=k, path="/d.nc", variable="tas")
                     for n, k in (("T", "filled"), ("P", "contour"))]
            text = simple_code.script({}, specs, [a, b], {}, TF._store(), 8, 5, "t")
        finally:
            mr.record_figure = real
        compile(text, "<simple>", "exec")
        z = a.settings["_zorder"]
        assert f"extend='max', zorder={z}" in text, text
        contour = [line for line in text.splitlines() if "ax.contour(" in line][0]
        assert "zorder" not in contour, "Automatic: matplotlib's own order"
    go()



def test_manual_order_the_stack_and_moving_a_layer():
    """Manual (the Drawing order card's ▲ / ▼): each layer at its own place,
    handed out from the places they have, so the shading can go over the
    contour lines and the arrows, and back, staying near its kind's place."""
    layers = _layers()
    assert mr.stack(layers) == [2, 1, 0], "top down: arrows, contour lines, shading"
    # The shading moved up past the contour lines: arrows, shading, contours.
    order = [2, 0, 1]
    places = mr.manual_places(layers, order)
    for k, z in places.items():
        layers[k].settings = dict(layers[k].settings, draw_order="manual", draw_z=z)
    assert mr.stack(layers) == order
    z = _z(mr.draw_order(layers))
    assert z[1] < z[0] < z[2]
    assert z[1] == 1.5 and z[2] == 4.0, "the places they had, handed out again"
    # Manual without a place yet: where its kind goes.
    plain = _layers(filled="manual")
    assert _z(mr.draw_order(plain)) == [1.5, 2.6, 4.0]
    # Equal places (two shadings): the later drawn over; moving keeps them apart.
    a = _layers()[0]
    b = mr.LayerData(1, "filled", "f2", a.lon, a.lat, z=a.z,
                     settings=mr.settings_for("filled", {}))
    two = [a, b]
    assert mr.stack(two) == [1, 0], "equal places: the later one on top"
    places = mr.manual_places(two, [0, 1])
    from esdtools.render.fields import MANUAL_GAP
    assert places[0] - places[1] >= MANUAL_GAP - 1e-9
    # A manual layer's place survives in the settings (they aren't dropped).
    s = mr.settings_for("contour", {"draw_order": "manual", "draw_z": 1.7})
    assert s["draw_z"] == 1.7
