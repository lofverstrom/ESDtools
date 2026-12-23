#!/usr/bin/env python3
"""
selfcheck.py

Checks Projection Studio against the Cartopy you have installed, without
opening a window:

  1. every projection in the catalog builds, renders, and fits a region;
  2. the exported script for each one compiles and draws, including country
     fills, cities, day and night, and every kind of shape;
  3. the country list, populated places and NASA's night lights load, and
     figures save;
  4. maps drawn in layers look the same as maps drawn in one piece, and the
     map keeps its size with or without labels;
  5. (with --gui) the main window starts off-screen and a screenshot is
     saved to selfcheck_window.png.

Usage:
    python selfcheck.py            # projections + export
    python selfcheck.py --gui      # ...and the window
    python selfcheck.py --relief   # ...and Medium-detail shaded relief (84 MB download, stored at half size)
    python selfcheck.py --speed    # ...and how fast the drag previews and full maps are

The first run downloads Natural Earth data, so it needs a connection.
"""
from __future__ import annotations

import argparse
import io
import os
import sys
import time
import traceback

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _kit  # noqa: E402,F401  (finds the esdtools package)

from esdtools.maps import codegen as cg  # noqa: E402
from esdtools.maps import projections as pj  # noqa: E402

GREEN, RED, DIM, END = "\033[32m", "\033[31m", "\033[2m", "\033[0m"


def _shapes():
    from esdtools.maps import shapes as shp
    return [
        shp.new_shape("rect", [(-30, 10), (20, 60)]),
        shp.new_shape("rect", [(160, -20), (200, 10)]),                  # across the date line
        shp.new_shape("ellipse", [(100, 30)], (25, 12)),
        shp.new_shape("circle", [(-100, 40)], (1500,)),
        shp.new_shape("circle", [(0, 85)], (900,)),                       # around the North Pole
        shp.new_shape("polygon", [(-60, -20), (-20, -40), (-40, 0)]),
        shp.new_shape("line", [(-74, 40.7), (-0.1, 51.5), (139.7, 35.7)]),     # NY-London-Tokyo
        shp.new_shape("line", [(150, -30), (-150, -20)]),                       # across the date line
        shp.new_shape("polygon", [(0, 70), (90, 70), (180, 70), (270, 70)]),  # around the pole
        dict(shp.new_shape("polygon", [(0, 0), (10, 10), (10, 0), (0, 10)]),
             fill="none", style="--"),                                    # crosses itself
    ]


SHAPES = _shapes()


def check_projection(key: str) -> str:
    state = cg.default_state(key)
    variants = [
        dict(cg.DEFAULT_CONTENT),
        dict(cg.DEFAULT_CONTENT, background="relief", style="light",
             grid={"mode": "manual", "lons": cg.preset_lons(30), "lats": cg.preset_lats(30)},
             label_style=dict(cg.DEFAULT_CONTENT["label_style"], size=11, weight="bold",
                              family="serif", color="#AA3300",
                              sides={"left": True, "right": False, "top": False,
                                     "bottom": True})),
        dict(cg.DEFAULT_CONTENT, fill={"land": "none", "ocean": "#224466", "lakes": None},
             lakes=True,
             grid={"mode": "manual", "lons": [-150, -45, 0, 100], "lats": [-23.5, 0, 23.5]}),
        # Country fills, lake fill and cities, all at once.
        dict(cg.DEFAULT_CONTENT, lakes=True, capitals=True, cities=True, style="light",
             fill={"land": None, "ocean": None, "lakes": "#88BBEE"},
             countries={"mode": "distinct", "colors": {"SWE": "#D0342C"},
                        "names": {"SWE": "Sweden"}},
             city_style=dict(cg.DEFAULT_CONTENT["city_style"], scale=True, labels=True,
                             marker="*", edge="none"),
             daynight=True, night=dict(cg.DEFAULT_CONTENT["night"], when="2026-06-21T06:00")),
        # Shapes of every kind, cities by name, and name backgrounds.
        dict(cg.DEFAULT_CONTENT, named_cities=True, capitals=True,
             city_style=dict(cg.DEFAULT_CONTENT["city_style"], labels=True, label_bg="halo",
                             names=["New York", "S\u00E3o Paulo", "Washington, D.C."]),
             shapes=SHAPES, shapes_great_circle=True),
        dict(cg.DEFAULT_CONTENT, cities=True,
             city_style=dict(cg.DEFAULT_CONTENT["city_style"], labels=True, label_bg="box")),
    ]
    for content in variants:
        state["content"] = content
        for zoom, ox, oy in ((1.0, 0.0, 0.0), (2.5, 0.05, -0.05)):
            state.update(zoom=zoom, ox=ox, oy=oy)
            code = cg.script([state])
            ns = {"__name__": "selfcheck"}
            exec(compile(code, f"<export {key}>", "exec"), ns)
            proj = next(v for k, v in ns.items() if k.endswith("_PROJ"))
            draw = next(v for k, v in ns.items() if k.startswith("draw_"))
            fig = plt.figure(figsize=(6, 4))
            ax = fig.add_subplot(1, 1, 1, projection=proj)
            draw(ax)
            fig.savefig(io.BytesIO(), format="png", dpi=60)
            plt.close(fig)
    # Every numeric parameter at both ends of the range its slider allows.
    spec = pj.spec_for(key)
    for p in spec.params:
        if p.kind == "choice":
            continue
        for end in (p.lo, p.hi):
            params = spec.defaults()
            params[p.key] = end * p.scale
            try:
                pj.build(key, params)
            except Exception as exc:
                raise RuntimeError(f"{p.label} = {end:g}{p.suffix} is rejected: "
                                   f"{str(exc).splitlines()[0][:120]}") from None
    # The fast preview draws this projection, and puts the map where the
    # full-quality map goes (otherwise the picture would jump when it lands).
    from esdtools.maps import quick_render
    from esdtools.maps import render_core
    for zoom in (1.0, 3.0):
        state.update(zoom=zoom, ox=0.0, oy=0.0)
        state["content"] = dict(cg.DEFAULT_CONTENT, labels=False)
        try:
            _img, q_axes, q_limits = quick_render.render(state, 1, 600, 400, 1.0)
        except quick_render.Unavailable as exc:
            print(f"      {DIM}(no fast preview for {key}: {exc}){END}")
            break
        _img, f_axes, f_limits = render_core.draw_exported(state, 0, 600, 400, 1.0)
        if max(abs(a - b) for a, b in zip(q_axes, f_axes, strict=True)) > 1.0:
            raise RuntimeError(f"preview map at {q_axes}, full map at {f_axes}")
    # Every shape on its own, so a failure names the shape.
    from esdtools.maps import shapes as shp
    crs = pj.build(key, pj.spec_for(key).defaults())
    for shape in SHAPES:
        fig = plt.figure(figsize=(4, 3))
        ax = fig.add_subplot(1, 1, 1, projection=crs)
        ax.set_global()
        try:
            for great in (False, True):
                geom, shape_crs = shp.shape_geometry(shape["kind"], shape["points"],
                                                     shape["size"], great)
                face = "none" if shape["kind"] == "line" else "#FF000040"
                ax.add_geometries([geom], shape_crs, facecolor=face, edgecolor="#FF0000")
            fig.savefig(io.BytesIO(), format="png", dpi=40)
        except Exception as exc:
            raise RuntimeError(f"shape {shape['name']} ({shp.describe(shape)}): "
                               f"{str(exc).splitlines()[0][:120]}") from None
        finally:
            plt.close(fig)
    for region in ("Europe", "Arctic", "Antarctica", "Australia",
                   "North Pacific", "Southern Ocean", "GIN Seas"):
        params, zoom, _ox, _oy = pj.fit_region(key, pj.spec_for(key).defaults(), region)
        pj.build(key, params)
    return "ok"


def check_shapes() -> None:
    """The country list and the populated places the window reads."""
    from esdtools.maps import naturalearth as ne
    t0 = time.perf_counter()
    countries = ne.load_countries()
    codes = {c["code"] for c in countries}
    missing = {"SWE", "USA", "BRA", "CHN", "FRA", "NOR"} - codes
    if len(countries) < 150 or missing:
        raise RuntimeError(f"{len(countries)} countries; missing {sorted(missing)}")
    print(f"  {GREEN}\u2713{END} country list: {len(countries)} countries"
          f"{DIM}{time.perf_counter() - t0:8.2f} s{END}")
    path = ne.natural_earth("50m", "cultural", "admin_0_countries")
    rec = next(ne.Reader(path).records())
    info = ne.attributes(rec)
    for key in ("adm0_a3", "mapcolor7"):
        if key not in info:
            raise RuntimeError(f"admin_0_countries has no {key.upper()} attribute")
    path = ne.natural_earth("50m", "cultural", "populated_places")
    places = [ne.attributes(r) for r in ne.Reader(path).records()]
    capitals = sum(str(p.get("featurecla") or "").startswith("Admin-0 capital") for p in places)
    big = sum(float(p.get("pop_max") or 0) >= 1e6 for p in places)
    if capitals < 150 or big < 100:
        raise RuntimeError(f"populated places: {capitals} capitals, {big} over 1 M")
    print(f"  {GREEN}\u2713{END} populated places: {len(places)} places, "
          f"{capitals} capitals, {big} over 1 million")


def check_night() -> None:
    """Day and night with NASA's night lights (downloads the small image once)."""
    from esdtools.maps import nightlights as nl
    cases = [("Orthographic", 1.0, "2026-03-20T00:00"), ("Robinson", 1.0, "2026-06-21T18:00"),
             ("PlateCarree", 3.0, "2026-12-21T12:00")]
    for key, zoom, when in cases:
        state = cg.default_state(key)
        state["content"].update(daynight=True)
        state["content"]["night"].update(when=when, lights=True)
        state["zoom"] = zoom
        t0 = time.perf_counter()
        ns = {"__name__": "selfcheck"}
        exec(compile(cg.script([state]), "<night>", "exec"), ns)
        proj = next(v for k, v in ns.items() if k.endswith("_PROJ"))
        draw = next(v for k, v in ns.items() if k.startswith("draw_"))
        fig = plt.figure(figsize=(6, 4))
        ax = fig.add_subplot(1, 1, 1, projection=proj)
        draw(ax)
        fig.savefig(io.BytesIO(), format="png", dpi=80)
        plt.close(fig)
        print(f"  {GREEN}\u2713{END} night lights  {key} {when}"
              f"{DIM}{time.perf_counter() - t0:8.2f} s{END}")
    lat, lon = nl.sun_position(cg.parse_night_time("2026-06-21T12:00"))
    if not (23.3 < lat < 23.5 and -2.5 < lon < 2.5):
        raise RuntimeError(f"sun position looks wrong: {lat:.2f}, {lon:.2f}")


def _layered_state(key: str) -> dict:
    """A view with something in every layer."""
    state = cg.default_state(key)
    c = state["content"]
    c.update(borders=True, lakes=True, rivers=True, capitals=True)
    c["city_style"]["labels"] = True
    c["shapes"] = [{"kind": "rect", "points": [[-20, 10], [40, 45]], "size": [],
                    "fill": "#3080FF", "fill_alpha": 0.4}]
    return cg.normalize(state)


def check_layers() -> None:
    """Layered maps match one-piece maps; labels don't move the map."""
    import copy
    import numpy as np
    from esdtools.maps import render_core as rc
    for key in ("Robinson", "Orthographic", "LambertConformal"):
        state = _layered_state(key)
        t0 = time.perf_counter()
        one, axes, limits = rc.draw_exported(state, 0, 900, 600, 1.0)
        stack = []
        for layer, _key in rc.layer_plan(state, 900, 600, 1.0):
            rgba, offset, l_axes, _l = rc.draw_layer(state, layer, 900, 600, 1.0)
            if not np.allclose(l_axes, axes):
                raise RuntimeError(f"{key}: the {layer} layer sits elsewhere ({l_axes} vs {axes})")
            stack.append((rgba, offset))
        comp = rc.composite(stack)
        diff = np.abs(comp.astype(int) - one.astype(int))
        mean, off = diff.mean(), (diff.max(axis=2) > 24).mean()
        if mean > 1.5 or off > 0.01:
            raise RuntimeError(f"{key}: layered map differs (mean {mean:.2f}, "
                               f"{off * 100:.2f}% of pixels)")
        bare = copy.deepcopy(state)
        bare["content"]["labels"] = False
        if not np.allclose(rc.draw_exported(bare, 0, 900, 600, 1.0)[1], axes):
            raise RuntimeError(f"{key}: the map moves when labels are turned off")
        print(f"  {GREEN}✓{END} layers  {key:17s}{DIM} {len(stack)} layers, "
              f"mean difference {mean:.2f}{time.perf_counter() - t0:8.2f} s{END}")


def check_speed() -> None:
    """How long previews and full maps take (the previews run while you drag)."""
    from esdtools.maps import render_core
    from esdtools.maps import quick_render
    cases = [("PlateCarree", "fill"), ("Robinson", "fill"), ("Orthographic", "fill"),
             ("Orthographic", "relief"), ("LambertConformal", "fill")]
    for key, background in cases:
        state = cg.default_state(key)
        state["content"]["background"] = background
        spec = pj.spec_for(key)
        times = {"old": [], "new": [], "full": []}
        for i in range(4):
            if spec.lon:
                state["params"][spec.lon] = float(i * 7)
            for name, fn in (("old", lambda: render_core.draw_exported(state, 1, 1200, 800, 1.0)),
                             ("new", lambda: quick_render.render(state, 1, 1200, 800, 1.0)),
                             ("full", lambda: render_core.draw_exported(state, 0, 1200, 800, 2.0))):
                t0 = time.perf_counter()
                fn()
                if i:                           # the first round loads data
                    times[name].append(time.perf_counter() - t0)
        ms = {k: 1000 * sum(v) / len(v) for k, v in times.items()}
        print(f"  {key:17s} {background:6s}  drag preview {ms['old']:6.0f} ms -> "
              f"{ms['new']:5.0f} ms   full map {ms['full']:6.0f} ms")
    # A slow background: the stand-in that is shown until it is drawn.
    for key in ("Robinson", "Orthographic"):
        state = _layered_state(key)
        state["content"].update(background="relief", scale="50m")
        if not render_core.slow_background(state):
            continue
        t0 = time.perf_counter()
        render_core.background_stand_in(state, 1200, 800, 2.0)
        stand_in = time.perf_counter() - t0
        t0 = time.perf_counter()
        render_core.draw_layer(state, "background", 1200, 800, 2.0)
        real = time.perf_counter() - t0
        print(f"  {key:17s} relief  stand-in {1000 * stand_in:6.0f} ms   "
              f"real background {1000 * real:6.0f} ms")
    # Changing an overlay redraws only its layer.
    import copy
    for key, background in (("Robinson", "fill"), ("Orthographic", "relief")):
        state = _layered_state(key)
        state["content"]["background"] = background
        render_core.draw_exported(state, 0, 1200, 800, 2.0)          # data loaded
        t0 = time.perf_counter()
        render_core.draw_exported(state, 0, 1200, 800, 2.0)
        whole = time.perf_counter() - t0
        bare = copy.deepcopy(state)
        bare["content"]["labels"] = False
        t0 = time.perf_counter()
        render_core.draw_layer(bare, "grid", 1200, 800, 2.0)
        grid = time.perf_counter() - t0
        print(f"  {key:17s} {background:6s}  labels off: whole map {1000 * whole:6.0f} ms -> "
              f"grid layer only {1000 * grid:5.0f} ms")


def check_save() -> None:
    """Save the default view in every format, at the promised size."""
    import tempfile
    from esdtools.maps import figure_export as fx
    from PIL import Image
    state = cg.default_state("Robinson")
    with tempfile.TemporaryDirectory() as tmp:
        for fmt in fx.FORMATS:
            opts = fx.normalize_options({"format": fmt, "dpi": 150, "width": 6})
            path = os.path.join(tmp, "map." + fx.FORMATS[fmt][1])
            fx.save_figure(state, path, opts)
            size = os.path.getsize(path)
            if fx.FORMATS[fmt][2]:
                got = Image.open(path).size
                want = fx.pixel_size(state, opts)
                if got != want:
                    raise RuntimeError(f"{fmt}: {got} pixels, expected {want}")
            print(f"  {GREEN}\u2713{END} save {fx.FORMATS[fmt][0]:5s}{DIM}{size / 1024:8.0f} KB{END}")


def check_relief() -> None:
    """Medium-detail shaded relief: download, shrink, crop, and draw a few views."""
    from esdtools.maps import image_store
    from esdtools.maps import relief
    image_store.set_detail(os.environ.get("PROJSTUDIO_IMAGE_DETAIL", relief.DEFAULT_DETAIL))
    cases = [("Orthographic", 1.0, 0.0), ("Orthographic", 4.0, 0.1),
             ("PlateCarree", 3.0, 0.0), ("LambertConformal", 1.0, 0.0)]
    for key, zoom, ox in cases:
        state = cg.default_state(key)
        state["content"].update(background="relief", scale="50m")
        state.update(zoom=zoom, ox=ox)
        t0 = time.perf_counter()
        ns = {"__name__": "selfcheck"}
        exec(compile(cg.script([state]), "<relief>", "exec"), ns)
        proj = next(v for k, v in ns.items() if k.endswith("_PROJ"))
        draw = next(v for k, v in ns.items() if k.startswith("draw_"))
        fig = plt.figure(figsize=(6, 4))
        ax = fig.add_subplot(1, 1, 1, projection=proj)
        draw(ax)
        fig.savefig(io.BytesIO(), format="png", dpi=80)
        plt.close(fig)
        print(f"  {GREEN}\u2713{END} relief  {key} {zoom:g}x"
              f"{DIM}{time.perf_counter() - t0:8.2f} s{END}")
    path = relief.relief_cache_path("50m")
    size = relief.image_size(path)
    files = relief.size_files(path)
    mb = sum(os.path.getsize(f) for f in files) / 1e6
    if size is None or size[0] < 10800 or len(files) < 2:
        raise RuntimeError(f"stored relief is {size} in {len(files)} files")
    drawn = relief.drawn_pixels(size[0], size[1], image_store.detail())
    print(f"  {GREEN}\u2713{END} relief stored whole: {size[0]:,} \u00D7 {size[1]:,}, "
          f"{len(files) - 1} overviews, {mb:.0f} MB; drawn from up to "
          f"{drawn[0]:,} \u00D7 {drawn[1]:,} at {image_store.detail()} detail")
    # Each detail step should read a quarter of the pixels, and only the box asked for.
    box = (-20.0, 20.0, 0.0, 20.0)
    counts = {}
    for name in relief.DETAILS:
        t0 = time.perf_counter()
        img, _ext = relief.relief_image("50m", box, detail=name, max_pixels=10_000_000)
        counts[name] = img.shape[0] * img.shape[1]
        print(f"      {name:8s}{img.shape[1]:6,} \u00D7 {img.shape[0]:<6,}"
              f"{DIM}{1000 * (time.perf_counter() - t0):7.0f} ms{END}")
    whole = size[0] * size[1]
    if not counts["full"] < whole / 50:
        raise RuntimeError(f"a 40x20 degree crop read {counts['full']:,} of {whole:,} pixels")
    for coarse, fine in (("half", "full"), ("quarter", "half")):
        if not 0.2 < counts[coarse] / max(1, counts[fine]) < 0.3:
            raise RuntimeError(f"{coarse} read {counts[coarse]:,} pixels, "
                               f"{fine} read {counts[fine]:,}")


def check_gui() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer

    from esdtools.tools.projection_studio import app as studio_app
    from esdtools.ui.shell import prepare_application

    app = QApplication.instance() or QApplication(sys.argv)
    prepare_application(app)
    check_qt_layers()
    win = studio_app.ProjectionStudio()
    win.resize(1560, 940)
    win.show()

    shot = {"done": False}

    def shoot(*_):
        if shot["done"]:
            return
        shot["done"] = True
        path = os.path.join(HERE, "selfcheck_window.png")
        win.grab().save(path)
        ok = win.workspace.view.canvas.crs is not None
        print(f"  window {'drew a map' if ok else 'did NOT draw a map'}; "
              f"screenshot: {path}")
        win.close()
        app.quit()

    # Take the picture once the first full-detail map arrives (or give up).
    win.workspace.view.canvas.rendered.connect(lambda _s, preview: None if preview else
                                QTimer.singleShot(300, shoot))
    QTimer.singleShot(90_000, shoot)

    # The UI thread must stay responsive while the map draws in the background.
    ticks = {"n": 0}
    beat = QTimer()
    beat.timeout.connect(lambda: ticks.__setitem__("n", ticks["n"] + 1))
    beat.start(50)
    t0 = time.perf_counter()
    app.exec()
    elapsed = time.perf_counter() - t0
    expected = elapsed / 0.05
    print(f"  UI thread stayed responsive: {ticks['n']} of ~{expected:.0f} "
          f"heartbeats in {elapsed:.1f} s")


def check_qt_layers() -> None:
    """The window stacks layers with Qt: it must match the reference stacking."""
    import numpy as np
    from esdtools.ui.maps import map_canvas as mc
    from esdtools.maps import render_core as rc
    from PySide6.QtGui import QImage
    state = _layered_state("Robinson")
    layers, ref = [], []
    for layer, _key in rc.layer_plan(state, 600, 400, 1.0):
        rgba, offset, axes, limits = rc.draw_layer(state, layer, 600, 400, 1.0)
        ref.append((rgba, offset))
        layers.append(mc.Layer(mc._layer_image(rgba), offset, axes, limits))
    want = rc.composite(ref)
    img = mc._compose(layers, 1.0).convertToFormat(QImage.Format.Format_RGBA8888)
    got = np.frombuffer(bytes(img.constBits()), np.uint8).reshape(
        img.height(), img.bytesPerLine() // 4, 4)[:, :img.width()]
    diff = np.abs(got.astype(int) - want.astype(int)).mean()
    if got.shape != want.shape or diff > 1.0:
        raise RuntimeError(f"Qt layer stacking differs: {got.shape} vs {want.shape}, "
                           f"mean {diff:.2f}")
    print(f"  {GREEN}\u2713{END} Qt layer stacking matches{DIM} (mean difference {diff:.2f}){END}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gui", action="store_true", help="also start the window off-screen")
    ap.add_argument("--only", help="check a single projection by class name")
    ap.add_argument("--speed", action="store_true",
                    help="also time the drag previews against full-quality maps")
    ap.add_argument("--relief", action="store_true",
                    help="also check Medium-detail shaded relief (downloads 84 MB once)")
    args = ap.parse_args()

    import cartopy
    print(f"cartopy {cartopy.__version__}, matplotlib {matplotlib.__version__}")
    print(f"{len(pj.SPECS)} projections available\n")
    failed = []
    for spec in pj.SPECS:
        if args.only and spec.key != args.only:
            continue
        t0 = time.perf_counter()
        try:
            check_projection(spec.key)
            print(f"  {GREEN}✓{END} {spec.label:30s}{DIM}{time.perf_counter() - t0:6.2f} s{END}")
        except Exception as exc:  # noqa: BLE001
            failed.append(spec.key)
            print(f"  {RED}✗ {spec.label:30s}{exc}{END}")
            traceback.print_exc(limit=3)

    # A multi-view export, both layouts.
    states = [cg.default_state(k) for k in ("Robinson", "Orthographic", "LambertConformal")]
    for layout in ("separate", "grid"):
        code = cg.script(states, layout)
        compile(code, "<multi>", "exec")
    print("\n  multi-view export compiles")
    try:
        check_shapes()
    except Exception as exc:  # noqa: BLE001
        failed.append("countries/cities")
        print(f"  {RED}\u2717 countries/cities: {exc}{END}")
        traceback.print_exc(limit=4)
    try:
        check_night()
    except Exception as exc:  # noqa: BLE001
        failed.append("night lights")
        print(f"  {RED}\u2717 night lights: {exc}{END}")
        traceback.print_exc(limit=4)
    try:
        check_layers()
    except Exception as exc:  # noqa: BLE001
        failed.append("layers")
        print(f"  {RED}\u2717 layers: {exc}{END}")
        traceback.print_exc(limit=4)
    try:
        check_save()
    except Exception as exc:  # noqa: BLE001
        failed.append("save")
        print(f"  {RED}\u2717 save figure: {exc}{END}")
        traceback.print_exc(limit=4)

    if args.relief:
        print()
        try:
            check_relief()
        except Exception as exc:  # noqa: BLE001
            failed.append("relief")
            print(f"  {RED}\u2717 relief: {exc}{END}")
            traceback.print_exc(limit=4)

    if args.speed:
        print()
        try:
            check_speed()
        except Exception as exc:  # noqa: BLE001
            failed.append("speed")
            print(f"  {RED}\u2717 speed: {exc}{END}")
            traceback.print_exc(limit=4)

    if args.gui:
        check_gui()

    print()
    if failed:
        print(f"{RED}{len(failed)} failed:{END} {', '.join(failed)}")
        return 1
    print(f"{GREEN}All checks passed.{END}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
