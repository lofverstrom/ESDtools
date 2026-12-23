"""Foldable cards (Settings › Plot page › Cards: Foldable): a click on a
box's heading folds it to the heading and a summary (its buttons hidden);
Fold all / Unfold all (one button, where Reset was; Reset in the deck);
what is folded remembered for each kind of tab; the Map and Overlays tabs'
own headings are the cards' headings; Open (the default) leaves every box
as it was; switching a layer's type rebuilds only its own tab."""
import types

import common  # noqa: F401

from esdtools.core import data_model as dm
from esdtools.tools.plotter import layer_panel as lp
from esdtools.ui import controls as UC
from esdtools.ui import folding


def _fold_mode(on: bool):
    folding.mode = (lambda: folding.FOLD) if on else (lambda: folding.OPEN)
    folding.foldable = lambda: on
    folding.set_mode("fold" if on else "open")


def check_card_folds():
    card = UC.Card("Colorbar")
    chip = UC.ToggleChip("Show", True)
    card.add_head_widget(chip)
    card.body.addWidget(UC.label("inside"))
    card.body.setContentsMargins(14, 12, 14, 12)   # (the card's own, as before)
    card.body.setSpacing(8)
    assert not card.is_foldable()
    card.toggle_fold()
    assert not card.is_folded(), "not foldable: a click does nothing"
    card.set_foldable(True)
    card.summary_fn = lambda: "Horizontal"
    seen = []
    card.foldToggled.connect(seen.append)
    card.toggle_fold()
    assert card.is_folded() and not card.content.isVisible() and seen == [True]
    assert card.summary_text() == "Horizontal"
    assert not card.head_tools.isVisible(), "Show (Reset ...) hidden while folded"
    card.toggle_fold()
    assert not card.is_folded() and card.content.isVisible() and card.head_tools.isVisible()
    card.set_folded(True)
    card.set_foldable(False)
    assert not card.is_folded() and card.content.isVisible(), "Open: every box open"


def check_head_rows_adopted():
    from esdtools.tools.map_workspace import map_panel as MP
    from esdtools.tools.map_workspace.overlay_panel import OverlaysPanel
    titles = [c.title() for c in MP.MapPanel().folds.cards]
    assert {"PROJECTION", "PARAMETERS", "VIEW", "MAP CONTENT", "TITLES"} <= set(titles), titles
    titles = [c.title() for c in OverlaysPanel().folds.cards]
    assert {"ADD TO THE MAP", "LEGEND", "DAY & NIGHT", "SELECTED"} <= set(titles), titles


def _forget_folds():
    """No folds kept from an earlier run (the settings are kept between runs:
    a run stopped half-way left the contour tab's cards folded)."""
    folding._MEMORY.clear()
    try:
        folding._qs().remove("cards_folded")
    except Exception:                          # noqa: BLE001 - (the stand-in Qt)
        pass


def check_layer_tab():
    _forget_folds()
    _fold_mode(False)
    layer = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
    p = lp.LayerPanel(layer, "T", data=None)
    cards = {c.title(): c for c in p.folds.cards}
    assert {"COLORMAP", "LEVELS & RANGE", "COLORBAR"} <= set(cards), list(cards)
    assert not p.folds.bar.isVisible() and not cards["COLORMAP"].is_foldable(), "Open"
    _fold_mode(True)
    assert p.folds.bar.isVisible() and cards["COLORMAP"].is_foldable()
    cards["COLORMAP"].toggle_fold()
    assert cards["COLORMAP"].is_folded() and "viridis" in cards["COLORMAP"].summary_text()
    cards["COLORBAR"].toggle_fold()
    assert cards["COLORBAR"].summary_text() == "Horizontal"
    p.cbar_show_chip.clicked[bool].emit(False)               # the summary follows
    assert cards["COLORBAR"].summary_text() == "Hidden"
    # A new tab of the same kind opens as this one was left; another kind doesn't.
    q = lp.LayerPanel(dm.LayerSpec(name="U", variable="tas", plot_type="filled"), "U")
    folded = {c.title() for c in q.folds.cards if c.is_folded()}
    assert folded == {"COLORMAP", "COLORBAR"}, folded
    r = lp.LayerPanel(dm.LayerSpec(name="V", variable="tas", plot_type="contour"), "V")
    assert not any(c.is_folded() for c in r.folds.cards)
    q.folds.fold_all(True)
    assert all(c.is_folded() for c in q.folds.cards)
    q.folds.fold_all(False)
    assert not any(c.is_folded() for c in q.folds.cards)
    _fold_mode(False)
    assert not any(c.is_folded() or c.is_foldable() for c in p.folds.cards)


def check_one_toggle_in_the_top_row():
    _fold_mode(True)
    p = lp.LayerPanel(dm.LayerSpec(name="W", variable="tas", plot_type="gridded"), "W")
    btn = p.folds.toggle
    assert p._head_row.indexOf(btn) > p._head_row.indexOf(p.delete_btn), "where Reset was"
    p.folds.fold_all(False)
    assert btn.text() == "Fold all"
    btn.clicked[bool].emit(False)
    assert btn.text() == "Unfold all" and all(c.is_folded() for c in p.folds.cards)
    p.folds.cards[0].toggle_fold()                     # one open again
    assert btn.text() == "Fold all"
    btn.clicked[bool].emit(False)
    btn.clicked[bool].emit(False)
    assert not any(c.is_folded() for c in p.folds.cards)
    _fold_mode(False)
    assert not btn.isVisible(), "Open: no Fold all"


def check_deck_reset_and_kept_tabs():
    import numpy as np
    from esdtools.render import map_render as mr
    from esdtools.tools.plotter import plot_page
    lat, lon = np.linspace(-80, 80, 9), np.linspace(0, 350, 12)

    def layer(i, kind, name):
        spec = dm.LayerSpec(name=name, variable="tas", plot_type=kind)
        d = mr.LayerData(index=i, kind=kind, name=name, lon=lon, lat=lat,
                         z=np.ma.masked_array(np.ones((9, 12))), units="K", label=name,
                         when="", settings=mr.settings_for(kind, spec.settings))
        return spec, d

    page = plot_page.PlotPage()
    s1, d1 = layer(0, "filled", "Layer 1")
    s2, d2 = layer(1, "contour", "Layer 2")
    page._show_layers([s1, s2], None, [d1, d2], [])
    one, two = page._panels
    btn = page.tab_reset_btn
    page.tabs.setCurrentWidget(page.map_panel)
    page.update_tab_reset()
    assert btn.text() == "Reset map" and btn.isEnabled()
    page.tabs.setCurrentWidget(page.overlay_panel)
    page.update_tab_reset()
    assert btn.text() == "Reset overlays"
    page.tabs.setCurrentWidget(two)
    page.update_tab_reset()
    assert btn.text() == "Reset Layer 2"
    asked = []
    two.reset_all = lambda: asked.append("two")
    btn.clicked[bool].emit(False)
    assert asked == ["two"]
    # Layer 1 drawn as Gridded: its tab built anew, Layer 2's kept as it was.
    s1.plot_type = "gridded"
    _s, g1 = layer(0, "gridded", "Layer 1")
    page._show_layers([s1, s2], None, [g1, d2], [])
    assert page._panels[0] is not one and page._panels[1] is two
    assert page._panels[0].kind == "gridded"


def check_tabs_built_when_opened():
    """A layer's tab builds its cards the first time it is opened (building
    them is the slow part); what the page told it meanwhile is kept, and a
    control asked for before builds them."""
    import numpy as np
    from esdtools.render import map_render as mr
    from esdtools.tools.plotter import plot_page
    lat, lon = np.linspace(-80, 80, 9), np.linspace(0, 350, 12)
    specs, datas = [], []
    for i, kind in enumerate(("filled", "contour", "gridded")):
        spec = dm.LayerSpec(name=f"Layer {i + 1}", variable="tas", plot_type=kind)
        specs.append(spec)
        datas.append(mr.LayerData(index=i, kind=kind, name=spec.name, lon=lon, lat=lat,
                                  z=np.ma.masked_array(np.arange(108.0).reshape(9, 12)),
                                  units="K", label=spec.name, when="",
                                  settings=mr.settings_for(kind, spec.settings)))
    page = plot_page.PlotPage()
    page._show_layers(specs, None, datas, [])
    one, two, three = page._panels
    assert not two.is_built() and not three.is_built(), \
        f"the other tabs: later (built: {getattr(two, 'built_by', '')!r}, " \
        f"{getattr(three, 'built_by', '')!r})"
    assert "show_stack" in two._pending, "the stack of layers, kept for later"
    # Hidden by the tab stack (as the real Qt does to the tabs not shown): not built.
    if common.REAL_QT:
        from PySide6.QtGui import QHideEvent
        hidden = QHideEvent()
    else:
        hidden = types.SimpleNamespace(spontaneous=lambda: False)
    two.hideEvent(hidden)
    three.hideEvent(hidden)
    assert not two.is_built() and not three.is_built(), "hidden: still later"
    assert callable(two.__dict__.get("cvd_beneath")), "the page's hooks set before"
    page.tabs.setCurrentWidget(two)
    page._build_shown_tab()
    assert two.is_built() and not two._pending
    assert two.cvd_beneath.__name__ == "<lambda>" and two.cvd_beneath() is not None
    assert two.stack_list.count() == 3, "the stack shown once built"
    names = [two.copy_levels_combo.itemText(k) for k in range(two.copy_levels_combo.count())]
    assert names == ["Layer 1", "Layer 3"], names
    assert three.cmap_combo is not None and three.is_built(), "asked for: built then"
    # Another time step: the tabs kept, the unbuilt ones only given the data.
    page._panels[2]._built = False
    page._show_layers(specs, None, datas, [])
    assert page._panels[1] is two and two.is_built()



def check_heading_band_and_round_arrow():
    """The heading on a band (a wash of the accent across the card's top,
    the words dark and bold) and the fold arrow a round button of its own,
    a drawn chevron: down when open, right when folded."""
    from esdtools.ui import studio_theme as ST
    card = UC.Card("Projection")
    assert card.band is not None and card.band.objectName() == "cardHead"
    assert card.heading.styleSheet() == ST.CARD_TITLE
    assert "border-bottom" in ST.card_head_qss(False) and "border-radius: 9px" in \
        ST.card_head_qss(True), "folded: the band is the whole card"
    assert ST.CARD_HEAD != ST.CARD
    # Steel blue on the Plot page's white card and blue accent.
    if ST.CARD.upper() == "#FFFFFF" and ST.ACCENT.upper() == "#2563EB":
        assert (ST.CARD_HEAD, ST.CARD_HEAD_LINE, ST.CARD_HEAD_TEXT) == \
            ("#DCE6F6", "#C3D2EC", "#17305E")
    assert ST.CARD_HEAD_TEXT in ST.CARD_TITLE
    card.set_foldable(True)
    assert card._chev.isVisibleTo(card) is not False
    card._chev.click()
    assert card.is_folded() and not card._wrap.isVisible()
    card._chev.click()
    assert not card.is_folded()
    # A heading row the Map tab makes itself (adopted) gets the band too.
    adopted = UC.Card()
    from PySide6.QtWidgets import QHBoxLayout
    row = QHBoxLayout()
    row.addWidget(UC.label("MAP CONTENT", ST.SECTION), 1)
    adopted.body.addLayout(row)
    assert adopted.band is not None and adopted.title() == "MAP CONTENT"
    # The body's margins set the band's row and the settings in.
    adopted.body.setContentsMargins(14, 12, 14, 12)
    assert adopted._margins == [14, 12, 14, 12]

common.checks(check_card_folds, check_heading_band_and_round_arrow, check_head_rows_adopted, check_layer_tab,
              check_one_toggle_in_the_top_row, check_deck_reset_and_kept_tabs,
              check_tabs_built_when_opened, name="folding")
