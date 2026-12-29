"""The settings search and the deck on the Plot page (real Qt, off screen):
the open tab's search box sits at the bottom of the deck, open or folded, and
follows a change of tab (a tab built then too); the deck folds and opens only
by hand, the boxes staying where they were on screen; Map and Overlays show
their padlock with no data loaded; To top at the right of the search, open
or folded; past two rows of tabs, "+N more"."""
from __future__ import annotations

import os
import sys
import time

import pytest

pytest.importorskip("PySide6")
xr = pytest.importorskip("xarray")
pytest.importorskip("cartopy")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))


def _settle(app, seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


@pytest.fixture
def page(tmp_path, request):
    import copy

    import numpy as np
    from PySide6.QtWidgets import QApplication
    from esdtools.app import window
    from esdtools.render.defaults import DEFAULTS
    kept = copy.deepcopy(DEFAULTS)            # (the page's tabs change the defaults they show)
    app = QApplication.instance() or QApplication([])
    lat, lon = np.linspace(-80, 80, 9), np.arange(0, 360, 30.0)
    path = str(tmp_path / "t.nc")
    xr.Dataset({"tas": (("lat", "lon"), np.ones((9, 12)), {"units": "K"})},
               coords={"lat": ("lat", lat, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(path)
    w = window.MainWindow()
    w.resize(1400, 800)
    w.store.open(path)
    layer = w.layers[0]
    layer.path, layer.variable, layer.plot_type = path, "tas", "gridded"
    extra = int(getattr(request, "param", 0) or 0)       # (more layers: the same data)
    for k in range(extra):
        more = copy.deepcopy(layer)
        more.name = f"Layer {k + 2}"
        w._add_layer(more, select=False)
    w.show()
    w.go_to_plot()
    _settle(app, 0.6)
    try:
        yield app, w.plot_page, layer
    finally:
        w.hide()
        DEFAULTS.clear()
        DEFAULTS.update(kept)


def test_search_sits_in_the_deck_open_or_folded(page):
    app, page, layer = page
    found = dict(page._finders())
    assert page.map_panel in found and page.overlay_panel in found
    page.tabs.setCurrentWidget(page.map_panel)
    _settle(app)
    mine = found[page.map_panel]
    assert page._deck_find.indexOf(mine.box) >= 0, "deck open: at its bottom"
    assert mine.bar.isHidden(), "the deck is the dark part alone: no bar under it"
    head_box = page.map_panel._head_row.parentWidget()
    assert head_box is page._settings_scroll().parentWidget().parentWidget().widget(), \
        "the tab's top row (Show, Lock) scrolls with its boxes"

    page.set_deck_folded(True)
    _settle(app)
    assert page._deck_find.indexOf(mine.box) >= 0, "folded: still in the deck"
    assert mine.bar.isHidden()

    page.tabs.setCurrentWidget(page.overlay_panel)
    _settle(app)
    theirs = found[page.overlay_panel]
    assert page._deck_find.indexOf(theirs.box) >= 0 and page._deck_find.count() == 1
    assert mine.bar_layout.indexOf(mine.box) >= 0, "the Map tab's back in its own tab"

    layer_tab = next(p for p in page._panels if p.layer is layer)
    page.tabs.setCurrentWidget(layer_tab)      # (built now, the deck folded)
    _settle(app, 0.5)
    built = dict(page._finders()).get(layer_tab)
    assert built is not None and page._deck_find.indexOf(built.box) >= 0
    assert page._deck_find.count() == 1

    page.set_deck_folded(False)
    _settle(app)
    assert page._deck_find.indexOf(built.box) >= 0 and built.bar.isHidden()


def test_folding_by_hand_leaves_the_boxes_in_place(page):
    from PySide6.QtCore import QPoint
    app, page, layer = page
    layer_tab = next(p for p in page._panels if p.layer is layer)
    page.tabs.setCurrentWidget(layer_tab)
    _settle(app, 0.5)
    bar = page._settings_scroll()
    if bar.maximum() <= 400:
        pytest.skip("the settings are too short to scroll here")
    bar.setValue(300)
    _settle(app)
    assert not page.deck_folded(), "scrolling doesn't fold the deck"
    card = layer_tab.folds.cards[2]
    before = card.mapTo(page, QPoint(0, 0)).y()
    page.toggle_deck_fold()
    _settle(app)
    assert page.deck_folded()
    assert abs(card.mapTo(page, QPoint(0, 0)).y() - before) <= 2, "folding: nothing jumped"
    bar.setValue(0)
    _settle(app)
    assert page.deck_folded(), "back at the top: still folded"
    bar.setValue(300)
    _settle(app)
    before = card.mapTo(page, QPoint(0, 0)).y()
    page.toggle_deck_fold()
    _settle(app)
    assert not page.deck_folded()
    assert abs(card.mapTo(page, QPoint(0, 0)).y() - before) <= 2, "opening: nothing jumped"


def test_map_and_overlays_show_their_padlock_with_no_data():
    import copy

    from PySide6.QtWidgets import QApplication
    from esdtools.app import window
    from esdtools.render.defaults import DEFAULTS
    kept = copy.deepcopy(DEFAULTS)            # (the page's tabs change the defaults they show)
    app = QApplication.instance() or QApplication([])
    try:
        w = window.MainWindow()
        w.go_to_plot()
        _settle(app, 0.5)
        corners = {b.text(): getattr(b, "_corner_name", None)
                   for b in w.plot_page.tabs.buttons()}
        assert corners.get("Map") == "lock_open" and corners.get("Overlays") == "lock_open"
    finally:
        DEFAULTS.clear()
        DEFAULTS.update(kept)


def test_the_top_rows_line_up_and_a_layer_shows_its_type_in_a_word(page):
    from PySide6.QtCore import QPoint
    app, page, layer = page
    layer_tab = next(p for p in page._panels if p.layer is layer)
    layer_tab.ensure_built()
    where = {}
    for tab in (page.map_panel, page.overlay_panel, layer_tab):
        page.tabs.setCurrentWidget(tab)
        _settle(app, 0.4)
        where[tab] = [(b.mapTo(page, QPoint(0, 0)).x(), b.width())
                      for b in (tab.show_chip, tab.lock_chip)]
    first = where[page.map_panel]
    assert all(v == first for v in where.values()), where
    note = layer_tab.head_note
    assert note.full_text().startswith("tas"), note.full_text()
    title = layer_tab._head_row.itemAt(0).widget()
    assert title.full_text() == "Filled" or title.full_text() == "Gridded", title.full_text()
    assert title.x() + title.width() <= layer_tab.show_chip.x(), "the title clear of Show"


def test_no_tab_is_wider_than_its_view(page):
    """Nothing in a tab (a heading with buttons and "2 changed", a long label)
    makes it wider than the room it has (there is no scrolling sideways)."""
    app, page, layer = page
    layer_tab = next(p for p in page._panels if p.layer is layer)
    for tab in (page.map_panel, page.overlay_panel, layer_tab):
        page.tabs.setCurrentWidget(tab)
        _settle(app, 0.4)
        page.show_tab_changes()
        _settle(app, 0.4)
        area = page._settings_scroll().parentWidget().parentWidget()
        assert area.widget().width() <= area.viewport().width(), type(tab).__name__


def test_to_top_beside_the_search_open_or_folded(page):
    from PySide6.QtCore import QPoint
    app, page, layer = page
    top = page._strip_top
    box = dict(page._finders())[page.tabs.currentWidget()].box
    right = lambda: top.mapTo(page, QPoint(0, 0)).x()             # noqa: E731
    beside = lambda: (abs(top.mapTo(page, QPoint(0, 0)).y()       # noqa: E731
                          - box.mapTo(page, QPoint(0, 0)).y()) <= 4
                      and top.mapTo(page, QPoint(0, 0)).x() > box.mapTo(page, QPoint(0, 0)).x())
    assert top.isVisible() and beside(), "open: To top at the right of the search"
    assert page._deck_head.isVisible() and not page._strip_open.isVisible(), \
        "open: All, None and the detail in the first row, no tab menu"
    assert page._deck_head.parentWidget() is page._title_bar
    at = right()
    page.set_deck_folded(True)
    _settle(app)
    assert top.isVisible() and beside() and right() == at, "folded: To top in the same place"
    assert page._strip_open.isVisible() and not page._deck_head.isVisible()
    page.set_deck_folded(False)
    _settle(app)
    assert right() == at and page._deck_head.isVisible()


@pytest.mark.parametrize("page", [7], indirect=True)
def test_past_two_rows_of_tabs_the_rest_are_in_more(page):
    from esdtools.tools.map_workspace.deck import DECK_COLS
    app, page, layer = page
    tabs = page.tabs
    shown = [i for i in range(tabs.count()) if tabs.tab_shown(i)]
    assert len(shown) > 2 * DECK_COLS
    assert len(tabs.buttons()) == 2 * DECK_COLS - 1 and tabs.more_btn is not None
    rest = len(shown) - len(tabs.buttons())
    assert tabs.more_btn.text().startswith(f"+{rest} more")
    last = shown[-1]
    assert last not in [i for _b, i in tabs._buttons]
    tabs._pick(last)                           # (as from the "+N more" menu)
    _settle(app)
    assert tabs.currentIndex() == last and last in [i for _b, i in tabs._buttons], \
        "the open tab gets a button of its own"
    assert len(tabs.buttons()) == 2 * DECK_COLS - 1
