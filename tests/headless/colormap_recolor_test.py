"""Colormap Studio's Recolor tab: in the sidebar after Rebalance, RdBu with its
own colors to start (Two sides guessed, ↺ greyed), a new end color, Lightness
like the original or like my colors, Match the other side, Swap the ends, One
way for viridis, starting from Nothing, the live preview following it, and a
project keeping it all."""
import common  # noqa: F401  (the stand-in Qt, the paths)
import os  # noqa: E402
import sys  # noqa: E402

HERE, ROOT, SRC = common.HERE, common.ROOT, common.SRC
from esdtools.ui import theme  # noqa: E402

theme.apply_theme("light")
sys.path.insert(0, os.path.join(SRC, "esdtools", "tools", "colormap_studio"))


def check_tab():
    import cmap_utils as cu  # noqa: E402
    import main as cm  # noqa: E402
    import mode_recolor  # noqa: E402
    import widgets  # noqa: E402
    from esdtools.core import recolor as RC  # noqa: E402

    win = cm.MainWindow()
    page = win.recolor_mode
    assert isinstance(page, mode_recolor.RecolorMode)
    assert isinstance(page.source_fold, widgets.FoldRow), "no sideways scrolling"
    navs = win._nav_buttons()
    i = navs.index(win.nav_recolor)
    assert navs[i - 1] is win.nav_rebalance and win.TAB_KEYS[i] == "recolor"
    assert ("recolor", page) in list(win._tab_pages())
    assert cu.STUDIO_NAMES["recolor"] == "Recolor tab" and "recolor" in cu.STUDIO_ORDER

    # -- RdBu with its own colors -----------------------------------------------------
    assert page.picker.name == "RdBu" and page.two and page.keep_lightness
    base = page._base
    start, middle, end = RC.ends(base, True)
    assert [page.slots[n].color() for n in ("start", "middle", "end")] == \
        [start, middle, end]
    assert not any(page.slots[n].back.isEnabled() for n in page.slots), "nothing to undo"
    assert len(page._result) == RC.N

    # -- a yellow end -----------------------------------------------------------------
    win.nav_recolor.setChecked(True)
    page.slots["end"].set_color("#F2C200")
    assert page.slots["end"].back.isEnabled()
    assert win.current_colors == page._result, "the preview follows the tab"
    assert "darker than #F2C200" in page.note.text()
    L_base = RC.lightness_of(base)
    L_new = RC.lightness_of(page._result)
    assert max(abs(a - b) for a, b in zip(L_base, L_new, strict=True)) < 0.01
    page.set_keep_lightness(False)
    assert page._result[-1] == "#F2C200" and "exactly" in page.note.text()
    page.set_keep_lightness(True)
    page.slots["end"].restore()
    assert page.slots["end"].color() == end and not page.slots["end"].back.isEnabled()

    # -- typed colors, Match the other side, Swap ---------------------------------------
    page.slots["end"].edit.setText("teal")
    page.slots["end"]._typed()
    assert page.slots["end"].color() == "#008080"
    page.slots["end"].edit.setText("not a color")
    page.slots["end"]._typed()
    assert page.slots["end"].color() == "#008080" and page.slots["end"].edit.text() == "#008080"
    page._match_other_side()
    assert page.slots["start"].color() == RC.other_side("#008080")
    a, b = page.slots["start"].color(), page.slots["end"].color()
    page._swap()
    assert (page.slots["start"].color(), page.slots["end"].color()) == (b, a)

    # -- the project keeps it -------------------------------------------------------------
    state = page.project_state()
    assert state["colors"]["end"] == a and state["two_sided"] and state["from_colormap"]
    data = win._project_data()
    assert data["tabs"]["recolor"] == state
    other = cm.MainWindow()
    other.recolor_mode.load_project_state(state)
    assert other.recolor_mode._result == page._result

    # -- viridis: one way ---------------------------------------------------------------
    page.picker._on_name("viridis")
    assert not page.two and not page.slots["middle"].isVisibleTo(page)
    assert page._result == RC.recolor(page._base, *RC.ends(page._base, False)[::2])

    # -- from nothing -------------------------------------------------------------------
    page.set_from_colormap(False)
    assert page._base == [] and not page.picker.source_combo.isEnabled()
    assert page._result[0] == mode_recolor.SMOOTH_DEFAULTS[0]
    assert page._result[-1] == mode_recolor.SMOOTH_DEFAULTS[2]
    assert "smooth" in page.note.text().lower()
    page.set_from_colormap(True)
    assert page._base and page.picker.source_combo.isEnabled()


common.checks(check_tab, name="colormap recolor")
