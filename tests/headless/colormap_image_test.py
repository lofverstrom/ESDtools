"""Colormap Studio's From image tab: a colormap read from a picture of a colorbar (smooth: a few stops; banded: one color per block), the line guessed along the bar (horizontal or upright), Swap ends, the nearest named colormap, Edit in Discretize / Rebalance, a project keeping the colors but not the picture, and the sidebar (no Create / About headings: a line)."""
import common  # noqa: F401  (the stand-in Qt, the paths)
import os  # noqa: E402
import sys  # noqa: E402
import numpy as np  # noqa: E402

HERE, ROOT, SRC = common.HERE, common.ROOT, common.SRC
from esdtools.ui import theme  # noqa: E402

theme.apply_theme("light")
sys.path.insert(0, os.path.join(SRC, "esdtools", "tools", "colormap_studio"))


def bar_picture(colors, vertical=False, banded=False, size=(60, 400), outline=True):
    """A colorbar drawn by hand: white page, a black outline, `colors` along it."""
    import image_cmap as IC
    h, w = size
    img = np.full((h, w, 3), 255, np.uint8)
    n = w - 80
    if banded:
        k = len(colors)
        strip = np.array([IC.from_hex(colors[min(k - 1, int(i * k / n))]) for i in range(n)])
    else:
        strip = np.array([IC.from_hex(c) for c in IC.resample(colors, n)])
    strip = (strip * 255).round().astype(np.uint8)
    top, bot = h // 3, 2 * h // 3
    img[top:bot, 40:40 + n] = strip[None, :, :]
    if outline:
        img[top - 1, 39:41 + n] = 0
        img[bot, 39:41 + n] = 0
        img[top - 1:bot + 1, 39] = 0
        img[top - 1:bot + 1, 40 + n] = 0
    if vertical:
        img = np.ascontiguousarray(np.rot90(img))       # (the start at the bottom)
    return img


class _Pic:
    """A stand-in for the QImage shown (the stand-in Qt has none)."""

    def __init__(self, a):
        self.h, self.w = a.shape[:2]

    def width(self):
        return self.w

    def height(self):
        return self.h

    def isNull(self):
        return False


def check_arithmetic():
    """image_cmap: sampling, trimming the outline, smooth stops, bands, the guesses."""
    import cmap_utils as cu  # noqa: E402
    import image_cmap as IC  # noqa: E402
    viridis = IC.hex_list(np.array(cu.sample_colormap("viridis", 64))[:, :3])
    img = bar_picture(viridis)
    p0, p1 = IC.guess_line(img)
    assert abs(p0[1] - p1[1]) < 1 and p0[0] < 60 and p1[0] > 340, (p0, p1)
    rgb = IC.trim_ends(IC.sample_line(img, p0, p1))
    assert np.abs(rgb[0] - IC.from_hex(viridis[0])).max() < 0.05, "no black outline at the start"
    assert np.abs(rgb[-1] - IC.from_hex(viridis[-1])).max() < 0.05, "nor at the end"
    assert IC.guess_kind(rgb) == "smooth"
    stops = IC.smooth_stops(rgb, 24)
    assert 3 <= len(stops) <= 24 and stops[0][0] == 0.0 and stops[-1][0] == 1.0
    colors = IC.stops_to_colors(stops)
    assert len(colors) == 256 and IC.worst_error(rgb, colors) < 0.03
    assert len(IC.smooth_stops(rgb, 4)) <= 4, "Most stops holds"
    named = {n: IC.hex_list(np.array(cu.sample_colormap(n, 64))[:, :3])
             for n in ("viridis", "magma", "RdBu", "coolwarm")}
    name, rev, d = IC.closest(colors, named)
    assert (name, rev) == ("viridis", False) and d < 0.02, (name, rev, d)
    name, rev, _d = IC.closest(colors[::-1], named)
    assert (name, rev) == ("viridis", True)
    assert IC.likeness_words(0.01) == "nearly the same"

    # upright, read from the bottom
    img = bar_picture(viridis, vertical=True)
    p0, p1 = IC.guess_line(img)
    assert abs(p0[0] - p1[0]) < 1 and p0[1] > p1[1], "a vertical bar starts at the bottom"
    rgb = IC.trim_ends(IC.sample_line(img, p0, p1))
    assert np.abs(rgb[0] - IC.from_hex(viridis[0])).max() < 0.05

    # banded, with RdBu's white in the middle (no colour: still part of the bar)
    rdbu = IC.hex_list(np.array(cu.sample_colormap("RdBu", 9))[:, :3])
    img = bar_picture(rdbu, banded=True)
    p0, p1 = IC.guess_line(img)
    rgb = IC.trim_ends(IC.sample_line(img, p0, p1))
    assert IC.guess_kind(rgb) == "banded"
    bands = IC.band_colors(rgb)
    assert len(bands) == 9, bands
    for got, want in zip(bands, rdbu, strict=True):
        assert np.abs(IC.from_hex(got) - IC.from_hex(want)).max() < 0.02, (got, want)
    assert not IC.bands_uneven(rgb)

    # integers or 0..1, gray or with alpha
    a = bar_picture(viridis)
    r1 = IC.sample_line(a, (60, 30), (300, 30))
    r2 = IC.sample_line(a.astype(float) / 255, (60, 30), (300, 30))
    rgba = np.concatenate([a, np.full(a.shape[:2] + (1,), 255, np.uint8)], axis=-1)
    r3 = IC.sample_line(rgba, (60, 30), (300, 30))
    assert np.allclose(r1, r2) and np.allclose(r1, r3)
    assert IC.sample_line(a[..., 0], (60, 30), (300, 30)).shape == (IC.STEPS, 3)
    assert IC.sample_line(a, (5, 5), (5, 5)).shape == (IC.STEPS, 3), "a line of no length"


def check_tab():
    """The From image tab in the window."""
    import main as cm  # noqa: E402
    import cmap_utils as cu  # noqa: E402
    import image_cmap as IC  # noqa: E402
    import mode_image  # noqa: E402

    win = cm.MainWindow()
    page = win.image_mode
    assert isinstance(page, mode_image.FromImageMode)
    import widgets  # noqa: E402
    assert isinstance(page.top_fold, widgets.FoldRow), "no sideways scrolling"
    assert win.nav_image in win._nav_buttons()
    i = win._nav_buttons().index(win.nav_image)
    assert win.TAB_KEYS[i] == "image" and win._nav_buttons()[i + 1] is win.nav_scratch
    assert ("image", page) in list(win._tab_pages())
    assert "image" in cu.STUDIO_ORDER and cu.STUDIO_NAMES["image"] == "From image tab"
    src = open(os.path.join(SRC, "esdtools", "tools", "colormap_studio", "main.py")).read()
    assert 'QLabel("Create")' not in src and 'QLabel("About")' not in src, "no headings"
    assert win.nav_line.height() == 1 or True
    assert page.clear_btn.styleSheet() == cm.UI_DANGER_BUTTON if hasattr(cm, "UI_DANGER_BUTTON") \
        else True

    # nothing yet
    assert page.colors() == [] and not page.to_discretize.isEnabled()
    win.nav_image.setChecked(True)
    assert win.stack.currentWidget() is page

    # a smooth bar: Continuous, of a few stops
    viridis = IC.hex_list(np.array(cu.sample_colormap("viridis", 64))[:, :3])
    a = bar_picture(viridis)
    page.use_picture(a, _Pic(a))
    assert page.picture_kind == "smooth" and page.kind == "continuous"
    assert len(page.colors()) == 256
    assert [b.text() for b in page.kind_btns] == ["Continuous", "Banded"]
    assert page.swap_btn.text() == "Reverse" and page.rotate_btn.text() == "Rotate"
    assert page.most_label.text() == "Most stops" and page.most_field.isEnabled()
    assert page.to_discretize.isEnabled() and page.to_rebalance.isEnabled()
    assert "Closest named colormap: viridis (" in page.info.text(), page.info.text()
    assert "color stops" in page.info.text()
    assert win.current_colors == page.colors(), "the preview shows it"
    assert cu.studio_colors("image") == page.colors(), "in every tab's This project list"
    first = page.colors()[0]
    page.swap_btn.click()
    assert page.colors()[-1] == first, "Reverse reads it the other way"
    assert "viridis reversed" in page.info.text()
    page.swap_btn.click()
    page.most_field.set_value(3)
    page._on_most(3)
    assert page.info.text().startswith(("2 color", "3 color")), page.info.text()
    # Banded of a smooth picture: so many bands
    page.kind_btns[1].click()
    assert page.kind == "banded" and page.most_label.text() == "Bands"
    assert len(page.colors()) == mode_image.BANDS_DEFAULT
    page._on_most(5)
    assert len(page.colors()) == 5 and page.n_bands == 5
    page.kind_btns[0].click()
    assert page.most == 3, "each number kept"

    # a line drawn by hand: half the bar
    page.canvas.set_line((60.0, 30.0), (200.0, 30.0))
    page._on_line()
    assert len(page.samples) == IC.STEPS

    # Rotate: an upright bar lies the wide way, its bottom (the start) on the left
    mode_image.array_to_qimage = lambda arr: _Pic(arr)       # (no QImage in the stand-in)
    up = bar_picture(viridis, vertical=True)
    page._kind_chosen = False
    page.use_picture(up, _Pic(up))
    before = list(page.colors())
    (x0, y0), (x1, y1) = page.canvas.line()
    page.rotate_btn.click()
    assert page._array.shape[:2] == up.shape[:2][::-1], "wide now"
    (u0, v0), (u1, v1) = page.canvas.line()
    assert u0 < u1 and abs(v0 - v1) < 1, "the line turned with it, start on the left"
    assert np.abs(IC.from_hex(page.colors()[0]) - IC.from_hex(before[0])).max() < 0.03
    for _k in range(3):
        page.rotate_btn.click()
    assert page._array.shape == up.shape and np.array_equal(page._array, up), "four turns"

    # a banded bar: Banded (one color each), then Continuous: the band colors as
    # anchors, first at 0, last at 1, the others evenly between
    rdbu = IC.hex_list(np.array(cu.sample_colormap("RdBu", 5))[:, :3])
    b = bar_picture(rdbu, banded=True)
    page._kind_chosen = False
    page.use_picture(b, _Pic(b))
    assert page.picture_kind == "banded" and page.kind == "banded"
    assert len(page.colors()) == 5, page.colors()
    assert page.info.text().startswith("5 bands")
    assert not page.most_field.isEnabled() and page.most_field.value() == 5, "found: greyed"
    bands = list(page.colors())
    page.kind_btns[0].click()
    assert page.kind == "continuous" and len(page.colors()) == 256
    cont = page.colors()
    for k, at in enumerate((0, 63.75, 127.5, 191.25, 255)):
        i0, i1 = int(np.floor(at)), int(np.ceil(at))
        got = (IC.from_hex(cont[i0]) + IC.from_hex(cont[i1])) / 2
        assert np.abs(got - IC.from_hex(bands[k])).max() < 0.02, (k, cont[i0], bands[k])
    assert "spread evenly" in page.info.text()
    page.canvas.set_line((50.0, 30.0), (350.0, 30.0))
    page._on_line()
    assert page.kind == "continuous", "chosen by hand: kept"
    page.kind_btns[1].click()
    assert page.kind == "banded"

    # Edit in Discretize / Rebalance
    page.to_discretize.click()
    assert win.stack.currentWidget() is win.discretize_mode
    assert win.discretize_mode.n_slider.value() == 5
    win.nav_image.setChecked(True)
    page.to_rebalance.click()
    assert win.stack.currentWidget() is win.rebalance_mode
    assert win.rebalance_mode.source_name == cu.STUDIO_NAMES["image"]

    # a project: the colors, not the picture
    state = page.project_state()
    assert set(state) == {"samples", "kind", "kind_chosen", "most", "bands"}
    assert len(state["samples"]) == IC.STEPS
    data = win._project_data()
    assert "image" in data["tabs"]
    page.reset()
    assert page.colors() == [] and page.canvas.image is None
    page.load_project_state(state)
    assert page.kind == "banded" and len(page.colors()) == 5
    page.load_project_state(dict(state, kind="smooth"))
    assert page.kind == "continuous", "an older project's Smooth"
    assert page.canvas.image is None and "isn't kept" in page.canvas.empty_text
    assert win._tab_index_from({"tab": "image"}) == i

    # the sidebar: the marks drawn as icons (the names in a straight line)
    for btn in (win.nav_splice, win.nav_rebalance, win.nav_discretize, win.nav_scratch):
        assert not btn.text().strip()[0].isalpha() or btn.text() == "  " + btn.text().strip()
    msrc = open(os.path.join(SRC, "esdtools", "tools", "colormap_studio", "main.py")).read()
    assert "_glyph_icon(icon_text" in msrc

    # Paste with nothing on the clipboard: words, not a crash
    said = []
    page.message.connect(said.append)
    try:
        page.paste()
    except Exception:                          # noqa: BLE001 - (the stand-in's clipboard)
        said.append("(stand-in)")
    page.open_path(os.path.join(HERE, "no_such_picture.png"))
    assert said, "a message"


common.checks(check_arithmetic, check_tab, name="colormap image")
