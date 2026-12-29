"""
plot_common.py

What the Plot page's parts share: the Export menu and small helpers.
"""
from __future__ import annotations

from esdtools.core import data_model as dm
from esdtools.tools.map_workspace.workspace import _menu_qss


def load_menu(parent, open_slot):
    """The Load menu: a plot file, or an example (the gallery)."""
    from PySide6.QtWidgets import QMenu
    menu = QMenu(parent)
    menu.setStyleSheet(_menu_qss())
    menu.setToolTipsVisible(True)
    act = menu.addAction("A plot file…")
    act.setToolTip("A Plot Studio plot (.pstudio), or a Python script or notebook")
    act.triggered.connect(lambda _=False: open_slot(""))
    act = menu.addAction("An example…")
    act.setToolTip("Start from one of the example plots: pick it by its picture")
    act.triggered.connect(lambda _=False: open_slot("example"))
    return menu


def export_menu(parent, save_slot, page=None):
    """The Export menu: the whole plot as a .pstudio file or a Python script;
    and, from a map workspace `page`, the map's own code."""
    from PySide6.QtWidgets import QMenu

    from esdtools.core import plot_state
    menu = QMenu(parent)
    menu.setStyleSheet(_menu_qss())
    head = menu.addAction("Export the plot as")
    head.setEnabled(False)
    menu.setToolTipsVisible(True)
    # The plot file; a divider; the scripts and notebooks (plot_state.menu_groups).
    for g, group in enumerate(plot_state.menu_groups()):
        if g:
            menu.addSeparator()
        for kind in group:
            words = plot_state.KINDS[kind][0]
            act = menu.addAction(f"    {words}…")
            act.setToolTip(plot_state.KIND_TIPS.get(kind, ""))
            act.triggered.connect(lambda _=False, k=kind: save_slot(k))
    if page is not None and hasattr(page, "show_caption"):
        menu.addSeparator()
        act = menu.addAction("A caption for the figure…")
        act.setToolTip("What the figure shows, in sentences to paste under it: each "
                       "layer's data, file and time, what was done to it, what the "
                       "significance dots mean, the projection and the citation (the "
                       "Caption box on the Map tab)")
        act.triggered.connect(lambda _=False: (page.go_to_caption()
                                               if hasattr(page, "go_to_caption")
                                               else page.show_caption()))
    if page is not None and hasattr(page, "show_alt_text"):
        act = menu.addAction("Alt text for the figure…")
        act.setToolTip("A short description of the figure for readers who can't see it "
                       "(what it shows, where the extremes are, the area mean), and a "
                       "longer one, to paste where a journal or a page asks for alt text")
        act.triggered.connect(lambda _=False: page.show_alt_text())
    if page is not None and hasattr(page, "check_figure"):
        act = menu.addAction("Check the figure…")
        act.setToolTip("Look the figure over as it will print: text too small to read, a "
                       "colorbar without units, rainbow or red-green colors, a legend over "
                       "the data, text cut off")
        act.triggered.connect(lambda _=False: page.check_figure())
    if page is not None:
        menu.addSeparator()
        head = menu.addAction("The map on its own (no data)")
        head.setEnabled(False)
        act = menu.addAction("    Copy the code")
        act.triggered.connect(lambda _=False: page.copy_code())
        act = menu.addAction("    Export the code…")
        act.triggered.connect(lambda _=False: page.export_code())
        act = menu.addAction("    Export the saved views…")
        act.triggered.connect(lambda _=False: page.export_code(True))
    return menu




def _works_out(layer: dm.LayerSpec) -> bool:
    """Whether a layer has a time mean, zonal mean or anomaly to work out."""
    from esdtools.core import preprocess
    p = preprocess.settings(layer.processing)
    return (p.get("time_mean", "none") != "none" or p.get("anomaly", "none") != "none"
            or bool(p.get("zonal_mean")))


#: The lines of layer information under the map before they scroll, and the
#: height of one (its 12 px text).
#: The layer kinds with levels (a Levels & range card, "Levels of").
LEVELLED = ("filled", "gridded", "contour")
LAYER_INFO_LINES = 4
LAYER_INFO_FONT_PX = 12
LAYER_INFO_LINE_H = 15


def _tint(page: str, border: str, share: float = 0.35) -> str:
    """A colour `share` of the way from `page` to `border` (the status band)."""
    try:
        a = [int(page[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(border[i:i + 2], 16) for i in (1, 3, 5)]
        return "#" + "".join(f"{round(x + (y - x) * share):02X}" for x, y in zip(a, b, strict=True))
    except (ValueError, TypeError, IndexError):
        return page
