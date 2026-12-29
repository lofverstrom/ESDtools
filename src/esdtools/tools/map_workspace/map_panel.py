"""
map_panel.py

The Map tab of a map workspace (the Plot page, Projection Studio): the
projection and its parameters at the top, then the view and regions, map
content, land and ocean colors, detail, direct color and width controls for
coastlines and gridlines, titles and axis titles.

The Line styles, Gridlines & labels, Detail per layer and Images windows are
the map's own (ui/maps/dialogs.py), and every color opens the shade-grid
color picker (the same grid as Colormap Studio's). Large relief and
night-light downloads are asked about first.

Everything edits the map's view state (see map_bridge.py).
"""
from __future__ import annotations

import copy
import threading
import traceback
from typing import Any, Dict, Optional

from PySide6.QtCore import QEvent, QObject, QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QMessageBox, QScrollArea,
    QSizePolicy,
    QVBoxLayout, QWidget,
)

from esdtools.core import map_bridge as mb
from esdtools.ui import studio as studio_ui

def _image_settings() -> QSettings:
    """Where the stored images' size is kept (shared with Projection Studio)."""
    return QSettings("ProjectionStudio", "ProjectionStudio")


class _TidyBridge(QObject):
    """Carries the image tidy-up's progress back to the UI thread."""
    note = Signal(str)
    done = Signal(object)


#: The map-content toggles, three per row, as in Projection Studio.
CONTENT_TOGGLES = (
    ("coastlines", "Coastlines", "Natural Earth coastlines"),
    ("gridlines", "Gridlines", "Latitude and longitude lines"),
    ("labels", "Labels", "Degree labels on the gridlines"),
    ("borders", "Borders", "Country borders"),
    ("lakes", "Lakes", "Major lakes"),
    ("rivers", "Rivers", "Major rivers"),
)
LINE_PATTERNS = (("Solid", "-"), ("Dashed", "--"), ("Dotted", ":"), ("Dash-dot", "-."))
ROW_LABEL_W = 84


#: What the title buttons put in: (button, text inserted, tooltip).
TITLE_TOKENS = (
    ("Date", "{date}", "The date of the time step shown, e.g. 1995-06-15"),
    ("Time", "{time}", "Its time of day, e.g. 12:00 (nothing for daily data)"),
    ("Variable", "{var}", "The variable's name"),
    ("Long name", "{long_name}", "The variable's long name, from the file's metadata "
                                 "(its long_name; else its name)"),
    ("Units", "{unit}", "The first layer's units, after pre-processing"),
)
TITLE_TOKENS_TIP = ("Words in braces are filled in with the time step shown, and follow "
                    "it when stepping through time or making a movie: {date}, {time}, "
                    "{datetime} (both), {var}, {long_name}, {unit}, {step}, {layer}. $date, $time and so on "
                    "work too, e.g. \"Air temperature, $date ($time)\". When the figure "
                    "is made: {now}, {date_now}, {time_now}, {today}, {year_now}, "
                    "{now_utc}, or a format of your own: {now:%d %b %Y}. \\n starts a new "
                    "line.")


class _LastClicked(QObject):
    """Remembers which of several line edits the user last clicked or tabbed
    into. Only focus and mouse presses count: text set by the program (which
    moves the cursor of every title in turn) doesn't."""

    def __init__(self, edits: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.key = next(iter(edits))
        self._by_edit = {}
        for key, edit in edits.items():
            self._by_edit[edit] = key
            edit.installEventFilter(self)
            edit.textEdited.connect(lambda _t="", k=key: self._set(k))

    def _set(self, key):
        self.key = key

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.FocusIn, QEvent.MouseButtonPress):
            key = self._by_edit.get(obj)
            if key is not None:
                self.key = key
        return False


def title_token_row(C, T, edits: Dict[str, Any], commit) -> QGridLayout:
    """Buttons that put a date, a time, ... into the title last clicked in
    (the first one if none has been), at the cursor. `commit(key, text)`
    keeps the new text."""
    first = next(iter(edits.values()))
    last = _LastClicked(edits, first.parentWidget() or first)
    first._cp_last_clicked = last               # keep it alive

    def insert(token: str):
        key = last.key
        edit = edits[key]
        edit.insert(token)
        commit(key, edit.text().strip())
        edit.setFocus()

    row = QGridLayout()                         # three to a row, so none is squeezed
    row.setHorizontalSpacing(4)
    row.setVerticalSpacing(4)
    for c in range(3):
        row.setColumnStretch(c, 1)
    # (The first place is Symbols': symbols_token. "Date (time)" is gone:
    # Date then Time put in both.)
    for n, (text, token, tip) in enumerate(TITLE_TOKENS, start=1):
        b = C.ghost_button(text, None, f"{tip}. Inserts {token} into the title last "
                           "clicked in.", height=26, pad_x=6)
        b.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=6))
        C.fit_text(b, 6)
        b.setFocusPolicy(Qt.NoFocus)            # the title keeps the cursor
        b.clicked.connect(lambda _c=False, t=token: insert(t))
        row.addWidget(b, n // 3, n % 3)
    return row


def named_thirds(C, T, body, names, widgets, columns: int = 3) -> QGridLayout:
    """Names on a line (each over its third), `widgets` on the line below
    across the column, a third each (None: that third empty). Each widget
    takes its third (Bold and Italic too), the gaps as the Insert buttons'."""
    from PySide6.QtWidgets import QSizePolicy as _SP
    grid = QGridLayout()
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(6)
    grid.setVerticalSpacing(3)
    for c in range(columns):
        grid.setColumnStretch(c, 1)
    for c, name in enumerate(names):
        if name:
            grid.addWidget(C.label(name, T.LABEL), 0, c)
    for c, w in enumerate(widgets):
        if w is None:
            continue
        w.setMinimumWidth(0)
        w.setMaximumWidth(16777215)
        w.setSizePolicy(_SP.Expanding, _SP.Fixed)
        grid.addWidget(w, 1, c)
    body.addLayout(grid)
    return grid


def named_quarters(C, T, body, names, widgets) -> QGridLayout:
    """As named_thirds, a quarter each (four on a line)."""
    return named_thirds(C, T, body, names, widgets, columns=4)


def follow_width(owner, source, targets) -> None:
    """`targets` kept exactly as wide as `source`, at each resize of it."""
    from PySide6.QtCore import QEvent

    class Follow(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Resize:
                w = obj.width()
                for t in targets:
                    if w > 0 and t.width() != w:
                        t.setFixedWidth(w)
            return False
    keep = owner.__dict__.setdefault("_width_followers", [])
    f = Follow(owner)
    keep.append(f)
    try:
        source.installEventFilter(f)
    except Exception:                          # noqa: BLE001 - (a stand-in Qt)
        pass


#: A Text row's color chip: no wider than this (as the Figure tab's).
TEXT_SWATCH_W = 120


def symbols_token(C, T, edits, tokens: QGridLayout):
    """The Symbols button (ui/symbols.py) in the Insert buttons' grid, at its
    top left (Date and Time after it), styled as they are."""
    from esdtools.ui import symbols
    btn = symbols.button(list(edits), height=26)
    btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=6))
    try:
        C.fit_text(btn, 6)
    except Exception:                          # noqa: BLE001 - (a stand-in Qt)
        pass
    btn.setFocusPolicy(Qt.NoFocus)             # the box keeps the cursor
    tokens.addWidget(btn, 0, 0)
    return btn


def text_color_chip(C, tip: str, slot):
    """A Text row's color chip: grows with the row, up to TEXT_SWATCH_W."""
    from PySide6.QtWidgets import QSizePolicy as _SP
    sw = C.ColorSwatch(30)
    sw.setToolTip(tip)
    sw.setSizePolicy(_SP.Expanding, _SP.Fixed)
    sw.setMinimumWidth(60)
    sw.setMaximumWidth(TEXT_SWATCH_W)
    sw.clicked.connect(lambda _c=False: slot())
    return sw


def stacked(C, T, text: str, widget, *extra) -> QWidget:
    """`widget` on a line of its own, the column's full width; its name on
    the line above at its left edge, and `extra` (a No label button, a size)
    at that line's right."""
    holder = QWidget()
    box = QVBoxLayout(holder)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(3)
    if not extra:
        box.addWidget(C.label(text, T.LABEL))
    else:
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(C.label(text, T.LABEL), 1, Qt.AlignBottom)
        for w in extra:
            line.addWidget(w)
        box.addLayout(line)
    box.addWidget(widget)
    return holder


def no_label_chip(C, T, on_click) -> Any:
    """"No label": on, the axis label is NO_LABEL ({none}): no label drawn.
    on_click(on) is called with the new state."""
    from esdtools.render.defaults import NO_LABEL
    chip = C.ToggleChip("No label", False, f"No label on this axis (its box says "
                        f"{NO_LABEL}). Click again for a label.", height=28)
    from PySide6.QtWidgets import QSizePolicy as _SP
    chip.setSizePolicy(_SP.Fixed, _SP.Fixed)
    chip.setFixedWidth(104)
    chip.clicked.connect(lambda on: on_click(bool(on)))
    return chip


def bold_italic(C, set_value, what: str = "the titles"):
    """Bold and Italic: two buttons, each on or off (weight "bold" /
    "normal", style "italic" / "normal", through set_value(key, value)).
    Returns (bold, italic); show them with show_bold_italic."""
    bold = C.ToggleChip("Bold", False, f"Bold {what} (off: normal weight)", height=30)
    bold.clicked.connect(lambda on: set_value("weight", "bold" if on else "normal"))
    italic = C.ToggleChip("Italic", False, f"Italic {what} (off: upright)", height=30)
    italic.clicked.connect(lambda on: set_value("style", "italic" if on else "normal"))
    # As wide as their words at the one button size (sharing the row with a
    # stretch, they were squeezed to the smallest size).
    from PySide6.QtWidgets import QSizePolicy as _SP
    for chip in (bold, italic):
        chip.setSizePolicy(_SP.Fixed, _SP.Fixed)
        try:
            C.refit_text(chip)
        except Exception:                      # noqa: BLE001 - (refit on show anyway)
            pass
    return bold, italic


def show_bold_italic(chips, weight, style) -> None:
    bold, italic = chips
    bold.set_checked_silent(weight == "bold")
    italic.set_checked_silent(style == "italic")


def pj_num(v) -> str:
    """A number as a box shows it: 10, -52.5."""
    return f"{float(v):g}"


class MapPanel(QWidget):
    """The Map settings tab. Emits the whole new state on every change."""

    stateChanged = Signal(object)
    studioRequested = Signal()
    #: Lock map switched on or off (the map can't be dragged, zoomed, turned).
    lockChanged = Signal(bool)
    #: "Load projection": a map saved from Projection Studio.
    loadMapRequested = Signal()
    message = Signal(str)
    #: {"land": bool, "ocean": bool}: fill land / ocean over the data.
    overlayChanged = Signal(object)
    #: ("lines" or "fields", above: bool): put those layers above or under the fills.
    orderRequested = Signal(str, bool)
    #: {"xlabel", "ylabel", "size", "weight"}: the map's axis titles.
    axesChanged = Signal(object)
    #: {"left", "center", "right", "size", "weight"}: titles above the map.
    titlesChanged = Signal(object)
    #: "Fill from the layers" was clicked: the page supplies the text.
    titleSuggestionRequested = Signal()

    def __init__(self, parent=None, with_layers: bool = True, studio_button: bool = True):
        super().__init__(parent)
        S = studio_ui.studio()
        self.S, self.T, self.C, self.D = S, S.T, S.C, S.D
        #: The controls that only make sense with data layers (drawing order).
        self._with_layers = bool(with_layers)
        self.pj, self.cg = S.pj, S.cg
        self._state: Dict[str, Any] = mb.default_state()
        self._overlay: Dict[str, bool] = {"land": False, "ocean": False}
        from esdtools.render import map_render as mr
        self._axes: Dict[str, Any] = copy.deepcopy(mr.DEFAULT_OPTIONS["axes"])
        self._titles: Dict[str, Any] = copy.deepcopy(mr.DEFAULT_OPTIONS["titles"])
        self._title_dialog = None
        self._axes_dialog = None
        self._param_widgets: Dict[str, Any] = {}
        self._param_proj: Optional[str] = None
        self._region_group = "land"
        self._relief_ok: set = set()
        self._night_ok: set = set()
        self._asking = False
        self.line_dialog = None
        self.grid_dialog = None
        self.images_dialog = None
        self.detail_dialog = None
        self._tidying = False
        self._tidy_again = False
        self._tidy_bridge = _TidyBridge()
        self._tidy_bridge.done.connect(self._on_tidied, Qt.QueuedConnection)
        self._tidy_bridge.note.connect(self._on_tidy_note, Qt.QueuedConnection)
        from esdtools.maps import image_store
        image_store.set_detail(_image_settings().value("images/detail", image_store.detail()))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Always there: the tab is the same width whether it is long enough to
        # scroll or not (folded boxes made it jump).
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        inner = QWidget()
        inner.setObjectName("sidebar")
        col = QVBoxLayout(inner)
        self.col = col                         # (Lock map greys what is in it: ui/locks.py)
        col.setContentsMargins(0, 4, 12, 8)     # room for the scrollbar
        col.setSpacing(12)
        C, T = self.C, self.T

        # -- Projection Studio (placed in the Projection card below) -------------
        studio = C.dark_button("Open projection studio", None,
                               "Open this map in Projection Studio, with the whole window for "
                               "it: explore projections and views, then Apply sends the "
                               "projection, view and map content back here",
                               pad_x=10)
        studio.clicked.connect(C.busy_click(studio, "Opening…", self._request_studio))
        self.studio_btn = studio
        # The same dark navy as Projection Studio…: the two go together.
        # Load ▾: a saved view, or a projection from a file (a map saved from
        # Projection Studio, or a saved plot's map).
        load = C.dark_button("Load ▾", None,
                             "Show one of your saved views, or load a projection from a "
                             "file (a map saved from Projection Studio, or a saved plot's "
                             "map)", pad_x=10)
        # (Qt's own menu arrow hidden: the ▾ in the text says it. Borrowed from
        # Qt's style sheet examples, as ui/maps/marked_lines.py.)
        load.setStyleSheet(load.styleSheet()
                           + "QPushButton::menu-indicator { image: none; width: 0px; }")
        from PySide6.QtWidgets import QMenu
        self.load_menu = QMenu(load)
        self.load_menu.aboutToShow.connect(self._fill_load_menu)
        load.setMenu(self.load_menu)
        #: The saved views as [(name, open it)], set by the workspace
        #: (workspace.py); None: none known here.
        self.views_source = None
        self.load_btn = load
        studio_row = QWidget()
        sr = QHBoxLayout(studio_row)
        sr.setContentsMargins(0, 0, 0, 0)
        sr.setSpacing(8)
        # Each as wide as its words, the row shared in proportion (the Studio's a
        # little wider): no text cut, and nothing wider than the tab.
        self._studio_shares = C.share_row([studio, load], T.UI_FS, 10, sr)
        # Load ▾ is short: at least 3/5 of Open projection studio's width, so
        # the two look balanced (it was as wide as Circular map under it).
        shares = list(self._studio_shares)
        if len(shares) == 2 and shares[1] < 0.6 * shares[0]:
            shares[1] = int(0.6 * shares[0])
            load.setMinimumWidth(shares[1])
            sr.setStretch(1, shares[1])
            self._studio_shares = shares
        studio_row.setVisible(bool(studio_button))

        # -- Reset map (red, at the top): every setting of this tab back to its
        # default, after asking (as a layer's Reset layer).
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)                      # (as every tab's top row)
        top.addWidget(C.label("Map", T.LABEL_STRONG), 1)
        self.reset_btn = C.ghost_button(
            "Reset map", lambda _c=False: self.reset_all(),
            "Every setting on this tab back to its default: projection, view, map content, "
            "lines, shape, frame and labels, marked lines, titles (you are asked first)",
            height=28, pad_x=12)
        self.reset_btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=12))
        C.danger_style(self.reset_btn)
        C.fit_text(self.reset_btn, 12)
        # (shown in the deck above: SETTINGS FOR ... Reset map; Fold all here)
        self.reset_btn.setParent(self)
        self.reset_btn.hide()
        # Lock map: the view kept as it is (no dragging, zooming or turning
        # on the map); a padlock on Map in the deck says so.
        from esdtools.ui import locks
        self.lock_chip = locks.lock_button(
            "Lock map",
            "Keep the map as it is: dragging, the wheel, a double-click and the arrow "
            "keys don't move, zoom or turn it, and the settings here are greyed. A padlock "
            "shows on Map above while it is locked. A right-click on Map above does it "
            "too.")
        self.lock_chip.toggled.connect(lambda on: self.lockChanged.emit(bool(on)))
        top.addWidget(self.lock_chip, 0, Qt.AlignTop)
        self._head_row = top
        col.addLayout(top)
        #: The map Reset map goes back to: () -> state (the workspace's own
        #: start; set by it), else the usual one.
        self.default_state = None

        # -- projection -----------------------------------------------------------
        # The Studio buttons at the top of the Projection card, as Colormap
        # Studio sits at the top of a layer's Colormap card.
        card = C.Card("Projection")
        card.body.addWidget(studio_row)
        row = QHBoxLayout()
        row.setSpacing(6)
        prev_btn = C.ghost_button("‹", lambda: self.proj_combo.step(-1),
                                  "Previous projection", pad_x=0)
        prev_btn.setFixedWidth(36)
        next_btn = C.ghost_button("›", lambda: self.proj_combo.step(1),
                                  "Next projection", pad_x=0)
        next_btn.setFixedWidth(36)
        self.proj_combo = C.ProjectionCombo()
        self.proj_combo.projectionChosen.connect(self._on_projection)
        row.addWidget(prev_btn)
        row.addWidget(self.proj_combo, 1)
        row.addWidget(next_btn)
        card.body.addLayout(row)
        self.proj_desc = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.proj_desc)
        col.addWidget(card)

        # -- parameters -------------------------------------------------------------
        card = C.Card()
        card.body.addLayout(self._card_head("PARAMETERS", "Reset", self._reset_params,
                                            "Put this projection's parameters back to their defaults"))
        self.param_box = QVBoxLayout()
        self.param_box.setSpacing(8)
        card.body.addLayout(self.param_box)
        self.param_card = card
        col.addWidget(card)

        # -- view -------------------------------------------------------------------
        card = C.Card()
        card.body.addLayout(self._card_head("VIEW", "Reset", self._reset_view,
                                            "Show the whole projection, as the view shows "
                                            "it, with a plain frame"))
        self.zoom_field = C.SliderField("Zoom", 1.0, self.pj.ZOOM_MIN, self.pj.ZOOM_MAX,
                                        decimals=2, suffix="×", log=True)
        self.zoom_field.committed.connect(self._on_zoom)
        # Jump to region (Land / Ocean and the list) first, the Zoom slider under it.
        region_head = QHBoxLayout()
        region_head.setSpacing(8)
        region_head.addWidget(C.label("Jump to region", T.LABEL), 1)
        self.region_group_seg = C.Segmented([("Land", "land"), ("Ocean", "ocean")], "land",
                                            height=28, tips=["Continents and land regions",
                                                             "Ocean basins and seas"])
        self.region_group_seg.setFixedWidth(150)
        self.region_group_seg.changed.connect(self._on_region_group)
        region_head.addWidget(self.region_group_seg)
        card.body.addLayout(region_head)
        self.region_combo = C.combo([("", "")])
        # As wide as the row, whatever the regions' names (a long one, after a
        # saved view's region, made the panel wider than the tab).
        self.region_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.region_combo.setMinimumContentsLength(8)
        self.region_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._fill_region_combo()
        self.region_combo.setToolTip("Centers the projection on the region and zooms to fit it.")
        self.region_combo.activated.connect(self._on_region)
        card.body.addWidget(self.region_combo)
        card.body.addWidget(self.zoom_field)
        # Shape and frame: what the view is cut to and what goes round it.
        # (Gridlines & labels: its gridlines part first, the labels added to it
        # by _build_edge_card.)
        lines_card = self._build_lines_card()
        self._build_edge_card(card, lines_card)
        col.addWidget(card)

        # -- map content (with the coastlines' color) -----------------------------------
        col.addWidget(self._build_content_card())
        # -- gridlines & labels, marked lines --------------------------------------------
        col.addWidget(lines_card)
        col.addWidget(self._build_marked_card())

        # -- titles and axis titles --------------------------------------------------------
        col.addWidget(self._build_titles_card())
        col.addWidget(self._build_axes_card())
        # -- the plot's own background (the page round the map) --------------------------
        col.addWidget(self._build_background_card())

        self._col = col
        col.addStretch(1)
        from esdtools.ui import folding           # Settings › Plot page › Cards
        self.folds = folding.attach("map", col, head=self._head_row)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        self.setStyleSheet(T.APP)
        self._sync()

    def reset_all(self, ask: bool = True) -> bool:
        """Reset map: every setting of this tab back to its default (the
        projection, view and content the page starts with; no fills over the
        data; no titles or axis titles). Gridline labels placed by hand stay
        (hidden until By hand is chosen again). True when reset."""
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Reset the map",
                           "Put every setting of the Map tab (projection, view, map "
                           "content, lines, shape, frame and labels, marked lines, titles) "
                           "back to its default?\n\nUndo brings them back.",
                           yes="Reset map"):
                return False
        from esdtools.render import map_render as mr
        start = self.default_state() if callable(self.default_state) else mb.default_state()
        self._wedge_memory = None
        self._overlay = {"land": False, "ocean": False}
        self.overlayChanged.emit(self.overlay())
        self.set_axis_labels(copy.deepcopy(mr.DEFAULT_OPTIONS["axes"]))
        self.axesChanged.emit(self.axis_labels())
        self.set_titles_silent(copy.deepcopy(mr.DEFAULT_OPTIONS["titles"]))
        self.titlesChanged.emit(self.titles())
        self._apply(start)
        self._sync()
        return True

    def _reset_label_look(self):
        """⚙ Labels' Reset labels: every setting there back to its default;
        where the labels go (the card's choice, its lines) stays."""
        st = copy.deepcopy(self._state)
        ls = self.cg.label_spec(st["content"])
        keep = {k: ls[k] for k in ("place", "along_lons", "along_lats", "lats_from", "lats_to",
                                   "lats_every", "lons_from", "lons_to", "lons_every")}
        st["content"]["label_style"] = dict(copy.deepcopy(self.cg.DEFAULT_CONTENT["label_style"]),
                                            **keep)
        st["content"]["edge"] = dict(self.cg.edge_spec(st["content"]), figure_color=None)
        self._apply(st)

    def add_bottom(self, widget: QWidget) -> None:
        """A card at the bottom of the tab (the workspace's Saved views)."""
        self._col.insertWidget(self._col.count() - 1, widget)

    # ======================================================================
    # Construction helpers
    # ======================================================================
    def _card_head(self, title: str, button: str, slot, tip: str) -> QHBoxLayout:
        C, T = self.C, self.T
        head = QHBoxLayout()
        head.addWidget(C.label(title, T.SECTION), 1)
        btn = self._head_button(button, slot, tip, 26, 10)
        if button.startswith(("Reset", "Clear")):
            C.danger_style(btn)
        head.addWidget(btn)
        return head

    def _head_button(self, text: str, slot, tip: str, height: int, pad_x: int):
        """A button at the right of a heading. One that opens a window of
        settings ("Line styles", "Images", "Per layer") is a ⚙ settings
        button, as everywhere else; the words fit (fit_text: wider, not
        smaller)."""
        C, T = self.C, self.T
        if text.endswith(("…", "...")):
            return C.settings_button(text.rstrip(".…").strip(), slot, tip, height=28,
                                     pad_x=pad_x)
        btn = C.ghost_button(text, slot, tip, height=height, pad_x=pad_x)
        btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=pad_x))
        C.fit_text(btn, pad_x)
        return btn

    def _build_content_card(self) -> QWidget:
        C, T, cg = self.C, self.T, self.cg
        card = C.Card()
        card.body.addLayout(self._card_head(
            "MAP CONTENT", "Reset", lambda: self._reset_content_card(),
            "Every setting in this box back to its default: what is drawn, the "
            "background, the colors, line styles and detail (you are asked first)"))
        grid = QGridLayout()
        grid.setSpacing(6)
        self.chips: Dict[str, Any] = {}
        for i, (key, text, tip) in enumerate(CONTENT_TOGGLES):
            chip = C.ToggleChip(text, cg.DEFAULT_CONTENT[key], tip)
            chip.toggled.connect(lambda on, k=key: self._on_content(k, bool(on)))
            grid.addWidget(chip, i // 3, i % 3)
            self.chips[key] = chip
        # ⚙ Line styles under Rivers (the lines' colors and widths, lake and
        # country fills).
        styles_btn = self._head_button(
            "Line styles…", self.show_line_styles,
            "Line colors and widths, lake fill, and country fills", 28, 10)
        grid.addWidget(styles_btn, 2, 2)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        card.body.addLayout(grid)
        # The coastlines' color and width (the others' in ⚙ Line styles; the
        # gridlines' in Gridlines & labels), set apart from the buttons above;
        # then how detailed the lines are, right under them.
        from esdtools.ui.widgets import divider
        card.body.addWidget(divider())
        self._add_line_rows(card)
        self.scale_seg = C.Segmented(
            [("Low", "110m"), ("Medium", "50m"), ("High", "10m")], "110m", equal=True,
            tips=["Natural Earth 1:110m. Fastest.", "Natural Earth 1:50m. Good for continents.",
                  "Natural Earth 1:10m. For small regions; slow for the whole globe."])
        self.scale_seg.changed.connect(lambda v: self._on_content("scale", v))
        card.body.addWidget(C.label("Detail", T.LABEL))
        card.body.addWidget(self.scale_seg)
        # ⚙ Detail under High: a different detail for each kind of line.
        card.body.addLayout(self._under_third(self._head_button(
            "Detail…", self.show_detail,
            "A different detail for each kind of line (coastlines, borders, rivers…), the "
            "land fill and the relief", 28, 10)))
        card.body.addWidget(divider())          # the lines above, the fills below

        def row(title: str, widget: QWidget):
            card.body.addWidget(C.label(title, T.LABEL))
            card.body.addWidget(widget)

        self.bg_seg = C.Segmented(
            [("None", "none"), ("Solid", "fill"), ("Relief", "relief")], "none", equal=True,
            tips=["No fill: the data shows, with the lines you have switched on",
                  "Solid land and ocean colors, under the data",
                  "Shaded relief, under the data"])
        self.bg_seg.changed.connect(lambda v: self._on_content("background", v))
        card.body.addWidget(C.label("Background (under the data)" if self._with_layers
                                    else "Background", T.LABEL))
        card.body.addWidget(self.bg_seg)
        # ⚙ Background under Relief: the relief and night-lights images on disk.
        card.body.addLayout(self._under_third(self._head_button(
            "Background…", self.show_images,
            "The relief and night-lights images kept on disk: how much of them maps "
            "read, and deleting them", 28, 10)))

        # Fills over the data: only where there is data (the Plot page).
        over_box = QWidget()
        over_col = QVBoxLayout(over_box)
        over_col.setContentsMargins(0, 0, 0, 0)
        over_col.setSpacing(6)
        over_col.addWidget(C.label("Fill over the data", T.LABEL))
        over = QHBoxLayout()
        over.setSpacing(6)
        self.overlay_chips: Dict[str, Any] = {}
        for which, text, tip in (
                ("land", "Fill land", "Cover the land with a solid color, over filled and "
                                      "gridded layers. Contour lines, vectors, coastlines and "
                                      "borders stay on top."),
                ("ocean", "Fill ocean", "Cover the ocean with a solid color, over filled and "
                                        "gridded layers. Contour lines, vectors, coastlines and "
                                        "borders stay on top.")):
            chip = C.ToggleChip(text, False, tip)
            chip.toggled.connect(lambda on, w=which: self._on_overlay(w, bool(on)))
            over.addWidget(chip, 1)
            self.overlay_chips[which] = chip
        over_col.addLayout(over)
        over_box.setVisible(self._with_layers)
        card.body.addWidget(over_box)
        order = QGridLayout()
        self.order_buttons: Dict[Any, Any] = {}
        order.setHorizontalSpacing(6)
        order.setVerticalSpacing(6)
        for r, (group, text, tip) in enumerate((
                ("lines", "Contours & vectors", "Every contour and vector layer"),
                ("fields", "Filled & gridded", "Every filled and gridded layer"))):
            order.addWidget(C.label(text, T.LABEL_SMALL), r, 0)
            for c, (above, label) in enumerate(((True, "Over the fills"),
                                                (False, "Under the fills")), start=1):
                btn = C.ghost_button(label, lambda _=False, g=group, a=above:
                                     self.orderRequested.emit(g, a),
                                     f"{tip}: drawn {label.lower()}. Each layer's tab has "
                                     "the same switch (Drawing order).", height=26, pad_x=8)
                btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=8))
                C.fit_text(btn, 8)
                order.addWidget(btn, r, c)
                self.order_buttons[(group, above)] = btn
        order.setColumnStretch(0, 1)
        self.order_box = QWidget()
        self.order_box.setLayout(order)
        self.order_box.setVisible(self._with_layers)
        card.body.addWidget(self.order_box)

        fill_head = QHBoxLayout()
        fill_head.setSpacing(6)
        self.fill_label = C.label("Land & ocean colors (for both kinds of fill)"
                                  if self._with_layers else "Land & ocean colors", T.LABEL_SMALL,
                                  wrap=True)       # (on two lines rather than a wider tab)
        fill_head.addWidget(self.fill_label, 1)
        self.fill_reset = C.ghost_button("Reset both", self._reset_fills,
                                         "Put both colors back to the style's", height=24, pad_x=8)
        self.fill_reset.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=8))
        C.fit_text(self.fill_reset, 8)
        C.danger_style(self.fill_reset)
        fill_head.addWidget(self.fill_reset)
        card.body.addLayout(fill_head)
        fills = QHBoxLayout()
        fills.setSpacing(6)
        self.fill_swatches: Dict[str, Any] = {}
        for which, text in (("land", "Land"), ("ocean", "Ocean")):
            sw = C.ColorSwatch(30, prefix=text)
            sw.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            sw.clicked.connect(lambda _=False, w=which: self._pick_fill(w))
            fills.addWidget(sw, 1)
            self.fill_swatches[which] = sw
        card.body.addLayout(fills)

        # The map's Style (Auto / Dark / Light) is on the Settings page.
        return card

    @staticmethod
    def _thirds() -> QGridLayout:
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(8)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        return grid

    def _line_widgets(self, feature: str, text: str):
        """A line's color chip and width box (kept in self.line_rows)."""
        C = self.C
        sw = C.ColorSwatch(30)
        sw.setMinimumWidth(0)
        sw.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        sw.setToolTip(f"{text} color. Click to choose.")
        sw.clicked.connect(lambda _=False, f=feature: self._pick_line_color(f))
        width = C.FloatField(0.7, self.cg.LINE_WIDTH_MIN, self.cg.LINE_WIDTH_MAX,
                             decimals=1, suffix=" pt", width=76)
        width.setToolTip(f"{text} width, in points")
        width.valueEdited.connect(lambda v, f=feature: self._set_line(f, "width", round(v, 2)))
        width.setMinimumWidth(0)
        width.setMaximumWidth(16777215)
        width.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if not hasattr(self, "line_rows"):
            self.line_rows: Dict[str, Any] = {}
        self.line_rows[feature] = (sw, width)
        return sw, width

    def _add_line_rows(self, card) -> None:
        """Map content's Coastlines: the name on a row of its own, its color
        and width under it, in thirds as the buttons above."""
        C, T = self.C, self.T
        card.body.addWidget(C.label("Coastlines", T.LABEL))
        sw, width = self._line_widgets("coastlines", "Coastlines")
        grid = self._thirds()
        grid.addWidget(sw, 0, 0)
        grid.addWidget(width, 0, 1)
        card.body.addLayout(grid)

    def _build_lines_card(self) -> QWidget:
        """Gridlines & labels, its gridlines part: the name on a row of its
        own; their color, width and pattern under it; where they go (⚙
        Gridlines: automatic or chosen, how far to the poles, on top or not).
        The labels' part follows (_build_edge_card). One Reset for both."""
        C, T = self.C, self.T
        card = C.Card()
        card.body.addLayout(self._card_head(
            "GRIDLINES & LABELS", "Reset", lambda: self._reset_lines_card(),
            "The gridlines automatic again in the style's color, width and pattern, and "
            "every label setting back to its default (you are asked first; labels placed "
            "by hand stay)"))
        card.body.addWidget(C.label("Gridlines", T.LABEL))
        sw, width = self._line_widgets("gridlines", "Gridlines")
        self.pattern_combo = C.combo(LINE_PATTERNS, "--")
        self.pattern_combo.setMinimumWidth(0)
        self.pattern_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.pattern_combo.setToolTip("The gridlines' pattern")
        self.pattern_combo.currentIndexChanged.connect(
            lambda _i: self._set_line("gridlines", "style", self.pattern_combo.currentData()))
        # A third each, as the Labels' color and size below (the same gaps).
        look = self._thirds()
        for c, widget in enumerate((sw, width, self.pattern_combo)):
            look.addWidget(widget, 0, c)
        card.body.addLayout(look)
        grid = self._thirds()
        # (Wrapped: "Manual: 37 lon, 19 lat", a saved view's, made the panel
        # wider than the tab. A width of 0 is no minimum to Qt: its text's is.)
        self.grid_summary = C.label("", T.LABEL_SMALL, wrap=True)
        self.grid_summary.setMinimumWidth(1)
        edit = C.settings_button("Gridlines", self.show_grid_labels,
                                 "Where the gridlines go (automatic, or the ones you choose), "
                                 "how far toward the poles, on top of the data or not, and "
                                 "their style", height=30, pad_x=10)
        grid.addWidget(C.label("Placement", T.LABEL), 0, 0)
        grid.addWidget(self.grid_summary, 0, 1)
        grid.addWidget(edit, 0, 2)
        card.body.addLayout(grid)
        return card

    def _build_edge_card(self, view_card, labels_card) -> QWidget:
        """Shape, frame & labels (maps/codegen.edge_spec, label_spec): the
        map as the view shows it or as a wedge (a lon/lat box as its edge,
        starting from the view's own box), its frame (plain, in a color and
        width, or alternating), the background round the map, and where the
        gridline labels go. Nothing here is on until chosen, and nothing is
        kept for the next session (only in a saved plot or view)."""
        C, T, cg = self.C, self.T, self.cg
        # Shape and frame go in the View card (what the map shows, and what
        # goes round it); the labels get a card of their own (returned).
        from esdtools.ui.widgets import divider
        card = view_card
        card.body.addSpacing(4)
        card.body.addWidget(divider())

        def named(parts):
            # Names over their controls, one grid (as the layer cards' rows).
            holder = QWidget()
            grid = QGridLayout(holder)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(6)          # (as the choices' buttons above)
            grid.setVerticalSpacing(3)
            for i, (text, widget, stretch) in enumerate(parts):
                grid.addWidget(C.label(text, T.LABEL), 0, i)
                grid.addWidget(widget, 1, i)
                grid.setColumnStretch(i, stretch)
            card.body.addWidget(holder)
            return holder

        # -- shape -----------------------------------------------------------------
        # The four shapes in a 2 x 2 grid.
        self.shape_seg = C.Segmented(
            [(t, v) for t, v in cg.EDGE_SHAPES], "view", height=30, equal=True, columns=2,
            tips=["The map as the view shows it (the usual)",
                  "The circle that fits the view as the map's edge (any projection; "
                  "round a pole on a polar map)",
                  "The map cut to a box of longitudes and latitudes, starting from what "
                  "the view shows: a wedge on a conic or polar projection (Lambert "
                  "conformal, Albers, polar stereographic)",
                  "The map cut to the data: the outer edge of the top layer's grid as the "
                  "map's edge (a regional model's grid, say), and the view round it. It "
                  "follows the layers as they change; a grid over the whole globe, or a "
                  "mesh of cells, leaves the map as the view shows it"])
        self.shape_seg.changed.connect(self._on_shape)
        named([("Shape", self.shape_seg, 1)])
        # The box: each edge a slider with its number (moved: drawn on letting go).
        self.wedge_box = QWidget()
        wl = QVBoxLayout(self.wedge_box)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(4)
        self.wedge_fields = {}
        for key, text, lo, hi, tip in (
                ("lon0", "West", -180.0, 360.0, "The wedge's western edge (degrees east)"),
                ("lon1", "East", -180.0, 360.0, "The wedge's eastern edge (degrees east)"),
                ("lat0", "South", -90.0, 90.0, "The wedge's southern edge (degrees north)"),
                ("lat1", "North", -90.0, 90.0, "The wedge's northern edge (degrees north)")):
            f = C.SliderField(text, 0.0, lo, hi, decimals=1, suffix="°", tip=tip,
                              inline=True)
            f.name.setFixedWidth(ROW_LABEL_W - 30)
            f.committed.connect(lambda v, k=key: self._set_edge(**{k: round(v, 1)}))
            self.wedge_fields[key] = f
            wl.addWidget(f)
        card.body.addWidget(self.wedge_box)
        self.wedge_note = C.label("The box sets what the map shows: zooming and panning "
                                  "don't move it. Switch to As the view to move the map, then "
                                  "back to Wedge for the new view's box.", T.LABEL_SMALL,
                                  wrap=True)
        card.body.addWidget(self.wedge_note)

        # -- frame and background ---------------------------------------------------
        self.frame_seg = C.Segmented(
            [(t, v) for t, v in cg.EDGE_FRAMES], "plain", height=30, equal=True,
            off_value=cg.NO_FRAME,
            tips=["A line round the map, in a color and width of your choice. Click it "
                  "again for no frame at all",
                  "The map's edge in segments of two colors, a new one every few "
                  "degrees, as on a printed atlas map. Click it again for no frame"])
        self.frame_seg.changed.connect(lambda v: self._set_edge(frame=v))
        named([("Frame", self.frame_seg, 1)])
        # Plain: its color and width.
        self.outline_swatch = C.ColorSwatch(30)
        self.outline_swatch.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.outline_swatch.setToolTip("The line round the map. The dashed square: the map "
                                       "style's own; Reset to default in the picker goes "
                                       "back to it.")
        self.outline_swatch.clicked.connect(lambda _=False: self._pick_edge_color(
            "outline_color", "Frame color", auto=True))
        self.outline_width = C.FloatField(1.0, cg.OUTLINE_WIDTH_MIN, cg.OUTLINE_WIDTH_MAX,
                                          decimals=1, suffix=" pt", width=104)
        self.outline_width.setToolTip("How wide the line round the map is, in points")
        self.outline_width.valueEdited.connect(
            lambda v: self._set_edge(outline_width=round(v, 2)))
        self.outline_swatch.setMinimumWidth(0)
        self.outline_width.setMinimumWidth(0)
        self.outline_width.setMaximumWidth(16777215)
        self.outline_width.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        # A third each, as Map content's Coastlines (the same gaps).
        self.outline_row = named([("Edge color", self.outline_swatch, 1),
                                  ("Width", self.outline_width, 1), ("", QWidget(), 1)])
        # Alternating: two colors, width, step.
        self.frame_colors = []
        swatches = QWidget()
        sl = QHBoxLayout(swatches)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(6)
        for i in range(2):
            sw = C.ColorSwatch(30)
            sw.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            sw.setToolTip(("First", "Second")[i] + " color of the frame. Click to choose.")
            sw.clicked.connect(lambda _=False, k=i: self._pick_frame_color(k))
            sl.addWidget(sw, 1)
            self.frame_colors.append(sw)
        self.frame_width = C.FloatField(5.0, cg.EDGE_WIDTH_MIN, cg.EDGE_WIDTH_MAX, decimals=1,
                                        suffix=" pt", width=88)
        self.frame_width.setToolTip("How wide the frame is, in points")
        self.frame_width.valueEdited.connect(lambda v: self._set_edge(width=round(v, 1)))
        self.frame_step = C.FloatField(10.0, cg.EDGE_STEP_MIN, cg.EDGE_STEP_MAX, decimals=1,
                                       suffix="°", width=80)
        self.frame_step.setToolTip("A new segment every this many degrees of longitude "
                                   "(along the top and bottom) or latitude (up the sides)")
        self.frame_step.valueEdited.connect(lambda v: self._set_edge(step=round(v, 2)))
        self.frame_row = named([("Edge colors", swatches, 1), ("Width", self.frame_width, 0),
                                ("Every", self.frame_step, 0)])

        # -- gridline labels: in Gridlines & labels, under the gridlines ------------
        card = labels_card
        card.body.addSpacing(4)
        card.body.addWidget(divider())
        self._add_label_look_row(card)
        self.place_seg = C.Segmented(
            [(t, v) for t, v in cg.LABEL_PLACES], "edges", height=30, columns=2,
            tips=["Round the map's edge (the sides chosen in Gridlines)",
                  "On the map, just inside its edge, where each gridline meets it",
                  "Latitudes along meridians and longitudes along parallels of your "
                  "choice",
                  "Placed one by one on the map, where you click (they keep to the "
                  "nearest gridline; drag one to move it): the controls show below"])
        self.place_seg.changed.connect(self._on_place)
        # ⚙ Labels: how they read and look, and the figure's background
        # (label_settings.py).
        self.label_settings_btn = C.settings_button(
            "Labels", self.show_label_settings,
            "Every setting of the gridline labels: the numbers (120°W or 240°; 30°S or "
            "-30°), the text (size, color, bold, italic, font), what is behind them, the "
            "sides and gap round the edge, placing by hand, and where they are drawn",
            height=28, pad_x=10)
        self.label_settings_dialog = None
        self.place_row = named([("Where", self.place_seg, 1)])
        # On lines: the latitude labels along meridians, the longitude labels
        # along parallels, each From, To and Every (empty: the gridlines').
        self.along_row = QWidget()
        al = QGridLayout(self.along_row)
        al.setContentsMargins(0, 0, 0, 0)
        al.setHorizontalSpacing(6)
        al.setVerticalSpacing(4)
        self.along_edits: Dict[str, QLineEdit] = {}

        def edit(key, tip, holder):
            e = QLineEdit()
            e.setStyleSheet(T.EDIT)
            e.setFixedHeight(30)
            e.setMinimumWidth(40)
            e.setToolTip(tip)
            e.setPlaceholderText(holder)
            e.editingFinished.connect(lambda k=key, w=e: self._set_along(w, k))
            self.along_edits[key] = e
            return e
        row = 0
        for kind, title, line_words, line_tip, unit in (
                ("lat", "Latitude labels", "Along meridians",
                 "The meridians the latitude labels go along: degrees east, or with E/W "
                 "(50W, -50, 20E)", "N/S"),
                ("lon", "Longitude labels", "Along parallels",
                 "The parallels the longitude labels go along: degrees north, or with N/S "
                 "(60N, 30S)", "E/W")):
            al.addWidget(C.label(title, T.SECTION), row, 0, 1, 4)
            row += 1
            key = "along_lons" if kind == "lat" else "along_lats"
            al.addWidget(C.label(line_words, T.LABEL), row, 0, 1, 2)
            al.addWidget(edit(key, line_tip, "50W" if kind == "lat" else "60N"), row, 2, 1, 2)
            row += 1
            span = "latitudes" if kind == "lat" else "longitudes"
            for c, (word, part) in enumerate((("From", "from"), ("To", "to"),
                                              ("Every", "every"))):
                k = f"{kind}s_{part}"
                tip = {"from": f"The first of the {span} labelled (empty: as the gridlines)",
                       "to": f"The last of the {span} labelled (empty: as the gridlines)",
                       "every": "A label every so many degrees (empty: at each gridline)"}
                al.addWidget(C.label(word, T.LABEL_SMALL), row, c)
                al.addWidget(edit(k, tip[part], "auto"), row + 1, c)
            row += 2
        for c in range(3):
            al.setColumnStretch(c, 1)
        self.along_lons = self.along_edits["along_lons"]
        self.along_lats = self.along_edits["along_lats"]
        card.body.addWidget(self.along_row)
        self.along_note = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.along_note)
        # By hand: placed on the map, with their look (grid_label_settings.py);
        # the labels are the Overlays tab's items (attach_overlays).
        from esdtools.tools.map_workspace.grid_label_settings import GridLabelsBox
        self.grid_box = GridLabelsBox()
        self.grid_box.center = self._view_center
        self.grid_box.to_hand = self._labels_to_hand
        # Move labels · Remove labels, for every Where (on the Plot page):
        # under the labels placed by hand (their list and Remove buttons)
        # when By hand is on, else under Where; a gap above, as they are
        # another thing than where the labels go.
        card.body.addWidget(self.grid_box)
        card.body.addWidget(self.grid_box.edit_row)
        # ⚙ Labels at the bottom right: every other setting of the labels.
        card.body.addLayout(self._under_third(self.label_settings_btn))
        return card

    def _add_label_look_row(self, card) -> None:
        """The labels' color and size, in thirds as the lines' rows."""
        C, T = self.C, self.T
        self.label_swatch = C.ColorSwatch(30)
        self.label_swatch.setMinimumWidth(0)
        self.label_swatch.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.label_swatch.setToolTip("Color of the gridline labels. The dashed square means "
                                     "the map style's own; Reset to default in the picker "
                                     "goes back to it.")
        self.label_swatch.clicked.connect(lambda _=False: self._pick_label_color())
        self.label_size = C.FloatField(8.0, self.cg.LABEL_SIZE_MIN, self.cg.LABEL_SIZE_MAX,
                                       decimals=1, suffix=" pt", width=76)
        self.label_size.setToolTip("Size of the gridline labels, in points")
        self.label_size.valueEdited.connect(lambda v: self._set_label("size", round(v, 1)))
        self.label_size.setMinimumWidth(0)
        self.label_size.setMaximumWidth(16777215)
        self.label_size.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        card.body.addWidget(C.label("Labels", T.LABEL))
        # Exactly as wide as the Gridlines' color and width above (each
        # resize of those), from the same left edge, the same gap apart.
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addWidget(self.label_swatch)
        row.addWidget(self.label_size)
        row.addStretch(1)
        card.body.addLayout(row)
        grid_sw, grid_width = self.line_rows.get("gridlines", (None, None))
        if grid_sw is not None:
            follow_width(self, grid_sw, [self.label_swatch])
            follow_width(self, grid_width, [self.label_size])

    def attach_overlays(self, panel) -> None:
        """The Overlays panel, which holds the gridline labels placed by hand."""
        self.grid_box.attach(panel)

    #: As the data: the outline of the data's grid, [[lon, lat], ...], from the
    #: Plot page (plot_page.data_ring); None: no data here (Projection Studio).
    data_ring_source = None

    def _on_shape(self, shape: str):
        """Wedge: the box starts as what the view shows (sensible bounds when
        it shows the whole globe); back to As the view and to Wedge again, it
        is the wedge as it was (while this window is open: _wedge_memory).
        As the data: the outline of the data's grid (data_ring_source)."""
        edge = self.cg.edge_spec(self._state["content"])
        if shape == "data":
            ring = list(self.data_ring_source() or []) if self.data_ring_source else []
            if not ring:
                self.message.emit("As the data: no layer on a regional grid to take the "
                                  "shape from yet (a grid over the whole globe, or a mesh of "
                                  "cells, has none); the map stays as the view shows it.")
            st = copy.deepcopy(self._state)
            st["content"]["edge"] = dict(edge, shape="data", ring=ring)
            st["content"]["circular"] = False
            self._apply(st)
            return
        if shape != "wedge":
            if edge["shape"] == "wedge":
                self._wedge_memory = {k: edge[k] for k in ("lon0", "lon1", "lat0", "lat1")}
            st = copy.deepcopy(self._state)
            st["content"]["edge"] = dict(edge, shape=shape)
            st["content"]["circular"] = False      # (the old polar-only switch: now Circle)
            self._apply(st)
            return
        box = getattr(self, "_wedge_memory", None) or self._view_box()
        self._set_edge(shape="wedge", **box)

    def show_label_settings(self):
        from esdtools.tools.map_workspace.label_settings import LabelSettingsDialog
        if self.label_settings_dialog is None:
            self.label_settings_dialog = LabelSettingsDialog(
                self._state["content"], self._set_label,
                lambda k, v: self._set_edge(**{k: v}), self, reset=self._reset_label_look)
        self.label_settings_dialog.sync(self._state["content"])
        self.label_settings_dialog.show()
        self.label_settings_dialog.raise_()

    def _view_box(self) -> Dict[str, float]:
        st, pj = self._state, self.pj
        try:
            crs = pj.build_cached(st["projection"], st["params"])
            lon0, lon1, lat0, lat1 = pj.view_lonlat_box(crs, st["zoom"], st["ox"], st["oy"],
                                                        pad=0.0)
        except Exception:                      # noqa: BLE001 - the usual box then
            lon0, lon1, lat0, lat1 = -180.0, 180.0, -90.0, 90.0
        center_lon = float(st["params"].get("central_longitude", 0.0) or 0.0)
        center_lat = float(st["params"].get("central_latitude", 0.0) or 0.0)
        if lon1 - lon0 >= 359.0:
            # The whole way round: a wedge either side of the map's middle.
            lon0, lon1 = center_lon - 60.0, center_lon + 60.0
        if lat1 - lat0 >= 179.0:
            north = center_lat >= 0 if "South" not in st["projection"] else False
            lat0, lat1 = (20.0, 80.0) if north else (-80.0, -20.0)
        return {"lon0": round(lon0, 1), "lon1": round(lon1, 1),
                "lat0": round(max(-90.0, lat0), 1), "lat1": round(min(90.0, lat1), 1)}

    def _set_edge(self, **changes):
        st = copy.deepcopy(self._state)
        edge = self.cg.edge_spec(st["content"])
        edge.update(changes)
        st["content"]["edge"] = edge
        self._apply(st)

    @staticmethod
    def _nice_step(span: float) -> float:
        """A gridline spacing for `span` degrees: about five lines."""
        for step in (1.0, 2.0, 2.5, 5.0, 10.0, 15.0, 20.0, 30.0, 45.0, 60.0, 90.0):
            if span / step <= 6.0:
                return step
        return 90.0

    def _auto_label_spots(self, ls) -> list:
        """Where the labels drawn now (Edges, Inside, On lines) are, as
        [(lon, lat, axis)]: on their lines; round the edge, just inside it."""
        import math
        box = self._view_box()
        lon0, lon1, lat0, lat1 = box["lon0"], box["lon1"], box["lat0"], box["lat1"]
        gs = self.cg.grid_spec(self._state["content"])

        def within(values, lo, hi):
            return [v for v in values if lo - 1e-6 <= v <= hi + 1e-6]
        if gs.get("mode") == "manual" and (gs.get("lons") or gs.get("lats")):
            lons = within(gs.get("lons") or [], lon0, lon1)
            lats = within(gs.get("lats") or [], lat0, lat1)
        else:
            sx, sy = self._nice_step(lon1 - lon0), self._nice_step(lat1 - lat0)
            lons = [k * sx for k in range(math.ceil(lon0 / sx), math.floor(lon1 / sx) + 1)]
            lats = [k * sy for k in range(math.ceil(lat0 / sy), math.floor(lat1 / sy) + 1)]
        lats = [v for v in lats if -90.0 < v < 90.0]
        if ls["place"] == "along":
            return ([(lon, lat, "lon") for lat in ls["along_lats"] for lon in lons]
                    + [(lon, lat, "lat") for lon in ls["along_lons"] for lat in lats])
        sides = ls.get("sides") or {}
        top = not sides.get("bottom", True) and sides.get("top", False)
        right = not sides.get("left", True) and sides.get("right", False)
        y = lat1 - 0.05 * (lat1 - lat0) if top else lat0 + 0.05 * (lat1 - lat0)
        x = lon1 - 0.07 * (lon1 - lon0) if right else lon0 + 0.07 * (lon1 - lon0)
        return [(lon, y, "lon") for lon in lons] + [(x, lat, "lat") for lat in lats]

    def _labels_to_hand(self) -> bool:
        """Move labels / Remove labels with Edges, Inside or On lines: the
        labels drawn now become labels placed by hand, where they are (asked
        first). True when they are labels placed by hand."""
        ls = self.cg.label_spec(self._state["content"])
        host = self.grid_box.host
        if ls["place"] == "hand":
            return True
        if host is None:
            return False
        where = {"edges": "round the edge", "inside": "inside the edge",
                 "along": "on lines"}.get(ls["place"], "")
        from esdtools.ui.widgets import confirm
        if not confirm(self, "Move or remove labels",
                       f"To move or take away labels one by one, the labels drawn {where} "
                       "become labels placed by hand, where they are now (those round the "
                       "edge go just inside it). Their look stays; each can then be "
                       "dragged, removed or typed (Where: By hand).",
                       yes="Make them movable", kind="Dark"):
            return False
        host.add_grid_labels(self._auto_label_spots(ls))
        self._set_label("place", "hand")
        return True

    def _view_center(self):
        """(lon, lat) in the middle of what the map shows (a new label's place)."""
        box = self._view_box()
        return ((box["lon0"] + box["lon1"]) / 2.0, (box["lat0"] + box["lat1"]) / 2.0)

    def _on_place(self, place: str):
        """Where the gridline labels go. On lines, the first time: lines in
        the middle of what the map shows (not 0°, which may not be on it),
        on the gridlines."""
        ls = self.cg.label_spec(self._state["content"])
        # Placing or removing labels by clicking stops with another Where: a
        # click on the map then never adds a label unseen.
        self.grid_box.stop_tools()
        if place == "along":
            # A line still at its first 0° that isn't on the map: the middle's.
            box = self._view_box()
            lon, lat = self._view_center()
            style = dict(ls, place="along")
            if ls["along_lons"] == [0.0] and not box["lon0"] <= 0.0 <= box["lon1"]:
                style["along_lons"] = [round(lon / 10.0) * 10.0]
            if ls["along_lats"] == [0.0] and not box["lat0"] <= 0.0 <= box["lat1"]:
                style["along_lats"] = [round(lat / 10.0) * 10.0]
            st = copy.deepcopy(self._state)
            st["content"]["label_style"] = style
            self._apply(st)
            return
        if place != ls["place"]:
            self._set_label("place", place)

    def _set_along(self, edit, key: str):
        """On lines: a box typed in (the lines, or a range's From, To, Every)."""
        text = edit.text().strip()
        kind = "lon" if key in ("along_lons", "lons_from", "lons_to") else "lat"
        try:
            if key in ("along_lons", "along_lats"):
                values = self.cg.parse_values(text, kind)
                if not values:
                    lon, lat = self._view_center()
                    values = [round((lon if kind == "lon" else lat) / 10.0) * 10.0]
                value = values
            elif not text:
                value = None                   # (as the gridlines)
            elif key.endswith("every"):
                value = float(text.replace("°", ""))
                if not value > 0:
                    raise ValueError("Every: a number of degrees above 0")
            else:
                got = self.cg.parse_values(text, kind)
                if len(got) != 1:
                    raise ValueError(f"'{text}': one {'longitude' if kind == 'lon' else 'latitude'}")
                value = got[0]
        except ValueError as exc:
            self.along_note.setText(str(exc).replace("could not convert string to float",
                                                     "not a number"))
            self.along_note.setVisible(True)
            return
        self.along_note.setVisible(False)
        self._set_label(key, value)

    def _pick_edge_color(self, key: str, title: str, auto: bool = False):
        c = self._state["content"]
        edge = self.cg.edge_spec(c)
        pal = self.cg.palette(c)
        now = edge.get(key) or (pal["outline"] if key == "outline_color" else pal["figure"])
        color = studio_ui.pick_color(now, title, self, allow_auto=auto)
        if color is None:
            return
        if color == self.D.ColorPickerDialog.AUTO:
            self._set_edge(**{key: None})
        elif str(color).startswith("#"):
            self._set_edge(**{key: color})

    def _pick_frame_color(self, which: int):
        edge = self.cg.edge_spec(self._state["content"])
        color = studio_ui.pick_color(edge["colors"][which], "Frame color", self)
        if color is None or not str(color).startswith("#"):
            return
        colors = list(edge["colors"])
        colors[which] = color
        self._set_edge(colors=colors)

    def _sync_edge(self, c):
        cg = self.cg
        edge = cg.edge_spec(c)
        pal = cg.palette(c)
        wedge = edge["shape"] == "wedge"
        shape = "circle" if cg.is_circular(self._state) else edge["shape"]
        self.shape_seg.set_value(shape)
        for w in (self.wedge_box, self.wedge_note):
            w.setVisible(wedge)
        for key, f in self.wedge_fields.items():
            v = edge[key]
            f.set_value(v - 360.0 if key == "lon1" and v > 360.0 else v)
        alternating = edge["frame"] == "alternating"
        self.frame_seg.set_value(edge["frame"])
        self.frame_row.setVisible(alternating)
        self.outline_row.setVisible(edge["frame"] == "plain")
        self.outline_swatch.set_color(edge["outline_color"] or pal["outline"],
                                      auto=not edge["outline_color"])
        if getattr(self, "background_swatch", None) is not None:
            self.background_swatch.set_color(edge["figure_color"] or pal["figure"],
                                             auto=not edge["figure_color"])
        self.outline_width.set_value(edge["outline_width"])
        for sw, color in zip(self.frame_colors, edge["colors"], strict=False):
            sw.set_color(color)
        self.frame_width.set_value(edge["width"])
        self.frame_step.set_value(edge["step"])
        ls = cg.label_spec(c)
        labels_on = bool(c["gridlines"] and c.get("labels"))
        self.place_seg.set_value(ls["place"])
        self.place_row.setEnabled(labels_on)
        self.along_row.setVisible(labels_on and ls["place"] == "along")
        self.grid_box.setVisible(labels_on and ls["place"] == "hand")
        self.grid_box.edit_row.setVisible(labels_on and self.grid_box.host is not None)
        from esdtools.tools.map_workspace.grid_label_settings import look_from_labels
        self.grid_box.set_look(look_from_labels(ls, pal))
        for key, e in self.along_edits.items():
            if e.hasFocus():
                continue
            v = ls[key]
            e.setText(cg.format_values(v) if isinstance(v, list)
                      else "" if v is None else pj_num(v))
        if ls["place"] != "along":
            self.along_note.setVisible(False)
        if getattr(self, "label_settings_dialog", None) is not None:
            self.label_settings_dialog.sync(c)

    def _build_marked_card(self) -> QWidget:
        """Marked lines: latitudes and longitudes of interest (the Arctic
        Circle, 40°N...) in a style of their own (ui/maps/marked_lines.py)."""
        C, T = self.C, self.T
        from esdtools.ui.maps import marked_lines as ML
        card = C.Card("Marked lines")
        card.body.addWidget(C.label(
            "Latitude or longitude lines in a color, width and pattern of their own, "
            "over the data, gridlines on or not. Click a line's name to switch it off "
            "or on.", T.LABEL_SMALL, wrap=True))
        self.marked = ML.MarkedLinesEditor()
        self.marked.linesChanged.connect(self._set_marked)
        # The usual lines first, the width of the card; the list and the row
        # to type a line of one's own below.
        self.marked_presets = ML.presets_button(self.marked.add)
        card.body.addWidget(self.marked_presets)
        card.body.addWidget(self.marked)
        return card

    def _set_marked(self, lines):
        st = copy.deepcopy(self._state)
        grid = self.cg.grid_spec(st["content"])
        grid["marked"] = self.cg.marked_lines(lines)
        st["content"]["grid"] = grid
        self._apply(st)

    def _build_titles_card(self) -> QWidget:
        C, T = self.C, self.T
        card = C.Card()
        head = self._card_head(
            "TITLES", "Fill from the layers", lambda: self.titleSuggestionRequested.emit(),
            "Left: the top layer's variable and units. Right: its date and level.")
        # Reset (red) at the right end; Fill from the layers to its left.
        self.clear_titles_btn = self._head_button(
            "Reset", lambda: self._reset_titles(),
            "Empty the three titles; their size, style, gap and each one's own settings "
            "back to the defaults (you are asked first)", 26, 10)
        C.danger_style(self.clear_titles_btn)
        head.addSpacing(6)
        head.addWidget(self.clear_titles_btn)
        card.body.addLayout(head)
        self.title_edits: Dict[str, Any] = {}
        self.title_sizes: Dict[str, Any] = {}
        # Each title's box on a line of its own, its name above it and its
        # own text size at that line's right (as the axis labels have).
        for key, text, tip in (("left", "Left", "Above the map, on the left"),
                               ("center", "Center", "Above the middle of the map"),
                               ("right", "Right", "Above the map, on the right")):
            edit = QLineEdit()
            edit.setFixedHeight(30)
            edit.setStyleSheet(T.EDIT)
            edit.setPlaceholderText(f"{tip} (none)")
            edit.setToolTip(f"{tip}. " + TITLE_TOKENS_TIP)
            edit.editingFinished.connect(lambda k=key, e=edit: self._set_title(k, e.text().strip()))
            size = C.FloatField(0.0, 0.0, 60.0, decimals=1, suffix=" pt", width=84)
            size.setFixedHeight(28)
            size.setToolTip(f"The {text.lower()} title's text size. Grey: the titles' usual "
                            "size; type 0 to go back to it.")
            size.valueEdited.connect(lambda v, k=key: self._set_title_size(k, v))
            card.body.addWidget(stacked(C, T, text, edit, size))
            self.title_edits[key] = edit
            self.title_sizes[key] = size
        # Insert, Text and Gap each named on a line of its own, its buttons
        # under it across the column, a third each.
        card.body.addWidget(C.label("Insert", T.LABEL))
        tokens = title_token_row(C, T, self.title_edits, self._set_title)
        # Symbols (ui/symbols.py): into the title box last typed in, top left.
        self.title_symbols = symbols_token(C, T, list(self.title_edits.values()), tokens)
        card.body.addLayout(tokens)
        self.title_style = bold_italic(C, self._set_title)
        self.title_color = text_color_chip(C, "The three titles' color (Default: the map "
                                              "style's)", self._pick_title_color)
        # The color first, then Bold and Italic.
        named_thirds(C, T, card.body, ["Text"], [self.title_color] + list(self.title_style))
        self.title_pad = C.FloatField(4.0, 0.0, 72.0, decimals=1, suffix=" pt", width=84)
        self.title_pad.setToolTip("Space between the titles and the top of the map (or of "
                                  "its gridline labels, when they are along the top). A "
                                  "reference arrow above the map doesn't move the titles; "
                                  "it is drawn over them.")
        self.title_pad.valueEdited.connect(lambda v: self._set_title("pad", float(v)))
        adv = C.settings_button("Titles", self._open_title_dialog,
                                "Settings for each title on its own: size, weight, slant, "
                                "font family, color, and a nudge in any direction",
                                height=30, pad_x=12)
        named_thirds(C, T, card.body, ["Gap"], [self.title_pad, None, adv])
        self.title_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.title_note.setVisible(False)
        card.body.addWidget(self.title_note)
        self._show_title_sizes()
        self._show_title_color()
        return card

    TITLE_PARTS = (("left", "Left"), ("center", "Center"), ("right", "Right"))
    AXIS_PARTS = (("xlabel", "Horizontal"), ("ylabel", "Vertical"))

    def _open_title_dialog(self):
        if self._title_dialog is None:
            from esdtools.ui.text_styles import TextPartsDialog
            self._title_dialog = TextPartsDialog(
                self, "Titles \u00B7 advanced", self.TITLE_PARTS, lambda: self._titles,
                self._set_title, texts=True,
                note="Each title's size is also on the Map tab, above its box; Bold and "
                     "Italic there are for all three. Nudges are in points, from where the title would be.")
        self._title_dialog.sync()
        self._title_dialog.show()
        self._title_dialog.raise_()
        self._title_dialog.activateWindow()

    def _open_axes_dialog(self):
        if self._axes_dialog is None:
            from esdtools.ui.text_styles import TextPartsDialog
            self._axes_dialog = TextPartsDialog(
                self, "Axis labels \u00B7 advanced", self.AXIS_PARTS, lambda: self._axes,
                self._set_axes, rotation="ylabel", texts=True,
                note="Each axis label can differ from the Bold and Italic set on the Map "
                     "tab. Nudges are in points, from where the label would be.")
        self._axes_dialog.sync()
        self._axes_dialog.show()
        self._axes_dialog.raise_()
        self._axes_dialog.activateWindow()

    def _advanced_notes(self):
        from esdtools.ui.text_styles import summary
        for label, values, parts in (
                (getattr(self, "title_note", None), self._titles, self.TITLE_PARTS),
                (getattr(self, "axes_note", None), self._axes, self.AXIS_PARTS)):
            if label is None:
                continue
            text = summary(values, parts)
            label.setText(text)
            label.setVisible(bool(text))

    def titles(self) -> Dict[str, Any]:
        return dict(self._titles)

    def clear_titles(self):
        """Clear: all three titles empty."""
        self.set_titles(left="", center="", right="")
        dialog = getattr(self, "_title_dialog", None)
        if dialog is not None:
            for key in ("left", "center", "right"):
                try:
                    dialog._w[key]["text"].setText("")
                except Exception:              # noqa: BLE001 - shown afresh when opened
                    pass

    def set_titles(self, **values):
        """Set some titles (from 'Fill from the layers') and show them."""
        changed = False
        for key, value in values.items():
            if key in self._titles and self._titles[key] != value:
                self._titles[key] = value
                changed = True
        for key, edit in self.title_edits.items():
            edit.setText(self._titles[key])
        if changed:
            self.titlesChanged.emit(self.titles())

    def _pick_title_color(self):
        from esdtools.ui import studio as studio_ui
        color = studio_ui.pick_color(self._titles.get("color") or "#1F2937", "Titles", self,
                                     allow_auto=True)
        if color is None:
            return
        self._set_title("color", color if color.startswith("#") else None)
        self._show_title_color()

    def _show_title_color(self):
        chip = getattr(self, "title_color", None)
        if chip is not None:
            color = self._titles.get("color")
            chip.set_color(color or "#1F2937", auto=not color)

    def _set_title_size(self, key: str, value: float):
        """A title's own size (0 or empty: the shared size again)."""
        self._set_title(f"{key}_size", float(value) if value else None)
        self._show_title_sizes()

    def _show_title_sizes(self):
        """Each title's size box: its own size, or (grey) the shared one."""
        shared = float(self._titles.get("size") or 12.0)
        for key, field in getattr(self, "title_sizes", {}).items():
            if not field.hasFocus():
                field.set_or_auto(self._titles.get(f"{key}_size"), shared)

    def _set_title(self, key: str, value):
        if self._titles.get(key) == value:
            return
        self._titles[key] = value
        # The box on the tab and the ⚙ Titles window show the same text.
        edit = self.title_edits.get(key)
        if edit is not None and edit.text() != str(value or "") and not edit.hasFocus():
            edit.setText(str(value or ""))
        if self._title_dialog is not None:
            self._title_dialog.sync()
        if key.endswith("size"):
            self._show_title_sizes()           # (from the ⚙ Titles window, say)
        self._advanced_notes()
        self.titlesChanged.emit(self.titles())

    def _build_background_card(self) -> QWidget:
        """PLOT BACKGROUND: the color of the figure round the map, where the
        titles, labels and colorbars sit (content["edge"]["figure_color"];
        None: the map style's, white in the light style). Its chip is as wide
        as Map content's Coastlines chip (a third of the card)."""
        C, T = self.C, self.T
        card = C.Card()
        card.body.addLayout(self._card_head(
            "PLOT BACKGROUND", "Reset", lambda: self._set_edge(figure_color=None),
            "Back to the map style's background (white in the light style)"))
        sw = C.ColorSwatch(30)
        sw.setMinimumWidth(0)
        sw.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        sw.setToolTip("The plot's background round the map: the titles, gridline labels and "
                      "colorbars sit on it. Dashed: the map style's own. Click to choose.")
        sw.clicked.connect(lambda _=False: self._pick_edge_color(
            "figure_color", "Plot background", auto=True))
        self.background_swatch = sw
        grid = self._thirds()
        grid.addWidget(sw, 0, 0)
        note = C.label("Round the map: under the titles, labels and colorbars",
                       T.LABEL_SMALL, wrap=True)
        grid.addWidget(note, 0, 1, 1, 2)
        card.body.addLayout(grid)
        return card

    def _build_axes_card(self) -> QWidget:
        C, T = self.C, self.T
        card = C.Card()
        card.body.addLayout(self._card_head(
            "AXIS LABELS", "Reset", lambda: self._reset_axes(),
            "Both axis labels empty, their sizes and style back to the defaults (you are "
            "asked first)"))
        self.axis_edits: Dict[str, Any] = {}
        self.axis_sizes: Dict[str, Any] = {}
        self.axis_none: Dict[str, Any] = {}
        # Each label's box on a line of its own, its name above it, and its
        # own size at its right.
        for key, text, tip in (("xlabel", "Horizontal", "Under the map, e.g. Longitude"),
                               ("ylabel", "Vertical", "Left of the map, e.g. Latitude")):
            edit = QLineEdit()
            edit.setFixedHeight(30)
            edit.setStyleSheet(T.EDIT)
            edit.setPlaceholderText(tip)
            edit.setToolTip(f"{tip}. {{unit}} is filled in with the first layer's units "
                            "(after pre-processing). \\n starts a new line.")
            edit.editingFinished.connect(lambda k=key, e=edit: self._set_axes(k, e.text().strip()))
            size = C.FloatField(0.0, 0.0, 48.0, decimals=1, suffix=" pt", width=84)
            size.setFixedHeight(28)
            size.setToolTip(f"The {text.lower()} label's size")
            size.valueEdited.connect(lambda v, k=key: self._set_axes(f"{k}_size", v or None))
            none = no_label_chip(C, T, lambda on, k=key: self._no_axis_label(k, on))
            card.body.addWidget(stacked(C, T, text, edit, none, size))
            self.axis_edits[key] = edit
            self.axis_sizes[key] = size
            self.axis_none[key] = none
        # Text on a line of its own; under it the labels' color, Symbols,
        # Bold and Italic, a quarter each.
        self.axis_style = bold_italic(C, self._set_axes, "the axis labels")
        from esdtools.ui import symbols
        self.axis_symbols = symbols.button(list(self.axis_edits.values()))
        self.axis_color = text_color_chip(C, "Both axis labels' color (Default: the map "
                                             "style's)", self._pick_axis_color)
        named_quarters(C, T, card.body, ["Text"],
                       [self.axis_color, self.axis_symbols] + list(self.axis_style))
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addStretch(1)
        adv = C.settings_button("Axis labels", self._open_axes_dialog,
                                "Settings for each axis label on its own: its text, size, "
                                "weight, slant, font family, color, a nudge in any "
                                "direction, and which way the vertical one reads",
                                height=30, pad_x=12)
        line.addWidget(adv)
        card.body.addLayout(line)
        self._show_axis_sizes()
        self._show_axis_color()
        self.axes_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.axes_note.setVisible(False)
        card.body.addWidget(self.axes_note)
        card.body.addWidget(C.label("The font family for the whole figure is on the "
                                    "Settings page.", T.LABEL_SMALL, wrap=True))
        return card

    def axis_labels(self) -> Dict[str, Any]:
        return dict(self._axes)

    def _pick_axis_color(self):
        from esdtools.ui import studio as studio_ui
        color = studio_ui.pick_color(self._axes.get("color") or "#1F2937", "Axis labels",
                                     self, allow_auto=True)
        if color is None:
            return
        self._set_axes("color", color if color.startswith("#") else None)
        self._show_axis_color()

    def _show_axis_color(self):
        chip = getattr(self, "axis_color", None)
        if chip is not None:
            color = self._axes.get("color")
            chip.set_color(color or "#1F2937", auto=not color)

    def set_axis_labels(self, values: Dict[str, Any]):
        """Show saved axis titles (opening a plot), without emitting."""
        for key in self._axes:
            if key in (values or {}):
                self._axes[key] = values[key]
        for key, edit in self.axis_edits.items():
            edit.setText(str(self._axes.get(key) or ""))
        self._show_axis_sizes()
        self._show_axis_color()
        show_bold_italic(self.axis_style, self._axes.get("weight"), self._axes.get("style"))
        self._advanced_notes()
        if self._axes_dialog is not None:
            self._axes_dialog.sync()

    def set_titles_silent(self, values: Dict[str, Any]):
        """Show saved titles (opening a plot), without emitting."""
        for key in self._titles:
            if key in (values or {}):
                self._titles[key] = values[key]
        for key, edit in self.title_edits.items():
            edit.setText(str(self._titles.get(key) or ""))
        self._show_title_sizes()
        self._show_title_color()
        show_bold_italic(self.title_style, self._titles.get("weight"), self._titles.get("style"))
        pad = self._titles.get("pad")
        self.title_pad.set_value(4.0 if pad is None else float(pad))
        self._advanced_notes()
        if self._title_dialog is not None:
            self._title_dialog.sync()

    def _set_axes(self, key: str, value):
        if self._axes.get(key) == value:
            return
        self._axes[key] = value
        # The tab and the ⚙ Axis labels window show the same text and sizes.
        edit = self.axis_edits.get(key)
        if edit is not None and edit.text() != str(value or "") and not edit.hasFocus():
            edit.setText(str(value or ""))
        self._show_axis_sizes()
        if self._axes_dialog is not None:
            self._axes_dialog.sync()
        self._advanced_notes()
        self.axesChanged.emit(self.axis_labels())

    def _fill_load_menu(self):
        """Load ▾: the saved views (each opens), then a projection from a file."""
        menu = self.load_menu
        menu.clear()
        try:
            views = list(self.views_source()) if self.views_source is not None else []
        except Exception:                      # noqa: BLE001 - listed as none
            views = []
        menu.addAction("Saved views").setEnabled(False)
        for name, open_it in views:
            act = menu.addAction(f"    {name}")
            act.triggered.connect(lambda _c=False, f=open_it: f())
        if not views:
            menu.addAction("    None saved yet").setEnabled(False)
        menu.addSeparator()
        act = menu.addAction("Projection from a file…")
        act.setToolTip("A map saved from Projection Studio (Save map…), or the map of a "
                       "saved plot (.pstudio): its projection, view and map content")
        act.triggered.connect(lambda _c=False: self.loadMapRequested.emit())

    def _no_axis_label(self, key: str, on: bool):
        """No label: the box says NO_LABEL (no label drawn); off: empty."""
        from esdtools.render.defaults import NO_LABEL
        text = NO_LABEL if on else ""
        self.axis_edits[key].setText(text)
        self._set_axes(key, text)

    def _show_axis_sizes(self):
        """Each axis label's size box: its own size, or (grey) the shared one;
        No label on while the label is {none}."""
        from esdtools.render.defaults import is_no_label
        for key, chip in getattr(self, "axis_none", {}).items():
            chip.set_checked_silent(is_no_label(self._axes.get(key)))
        shared = float(self._axes.get("size") or 10.0)
        for key, field in getattr(self, "axis_sizes", {}).items():
            if not field.hasFocus():
                field.set_or_auto(self._axes.get(f"{key}_size"), shared)

    # ======================================================================
    # State in and out
    # ======================================================================
    def state(self) -> Dict[str, Any]:
        return copy.deepcopy(self._state)

    def set_state(self, state: Dict[str, Any]):
        """Show `state` without emitting anything."""
        self._state = mb.normalize(state)
        self._sync()

    def _apply(self, new: Dict[str, Any]):
        new = self.confirm_downloads(mb.normalize(new))
        if new == self._state:
            return
        self._state = new
        self._sync()
        self.stateChanged.emit(self.state())

    # ======================================================================
    # Projection, parameters, view
    # ======================================================================
    def _on_projection(self, key: str):
        if key == self._state["projection"]:
            return
        try:
            self._apply(mb.with_projection(self._state, key))
        except Exception as exc:              # noqa: BLE001
            self.message.emit(f"Couldn't switch projection: {exc}")
            self._sync()

    def _rebuild_params(self):
        C, T = self.C, self.T
        while self.param_box.count():
            item = self.param_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._param_widgets = {}
        spec = self.pj.spec_for(self._state["projection"])
        self._param_proj = spec.key
        for p in spec.params:
            value = self._state["params"].get(p.key, p.default)
            if p.kind == "choice":
                box = QWidget()
                lay = QVBoxLayout(box)
                lay.setContentsMargins(0, 0, 0, 0)
                lay.setSpacing(6)
                lay.addWidget(C.label(p.label, T.LABEL))
                seg = C.Segmented([(t, v) for t, v in p.choices], value)
                seg.changed.connect(lambda v, k=p.key: self._on_param(k, v))
                lay.addWidget(seg)
                if p.tip:
                    box.setToolTip(p.tip)
                self.param_box.addWidget(box)
                self._param_widgets[p.key] = seg
            else:
                w = C.SliderField(p.label, value / p.scale, p.lo, p.hi,
                                  decimals=0 if p.kind == "int" else p.decimals,
                                  suffix=p.suffix, log=p.log, tip=p.tip)
                w.committed.connect(lambda v, k=p.key: self._on_param(k, v))
                self.param_box.addWidget(w)
                self._param_widgets[p.key] = w
        self.param_card.setVisible(bool(spec.params))

    def _on_param(self, key: str, ui_value):
        p = self.pj.spec_for(self._state["projection"]).param(key)
        if p is None:
            return
        st = copy.deepcopy(self._state)
        if p.kind == "choice":
            st["params"][key] = ui_value
        elif p.kind == "int":
            st["params"][key] = int(round(ui_value))
        else:
            st["params"][key] = float(ui_value) * p.scale
        st["region"] = None
        self._apply(st)

    def _reset_params(self):
        st = copy.deepcopy(self._state)
        st["params"] = self.pj.spec_for(st["projection"]).defaults()
        st["region"] = None
        self._apply(st)

    def _reset_view(self):
        """View's Reset: the whole projection, as the view shows it (no
        circle or wedge), with a plain frame."""
        st = copy.deepcopy(self._state)
        st.update(zoom=1.0, ox=0.0, oy=0.0, region=None)
        d = self.cg.DEFAULT_CONTENT["edge"]
        st["content"]["edge"] = dict(self.cg.edge_spec(st["content"]), **{
            k: copy.deepcopy(d[k]) for k in ("shape", "frame", "colors", "width", "step",
                                             "outline_color", "outline_width")})
        st["content"]["circular"] = False
        self._wedge_memory = None
        self._apply(st)

    def _on_zoom(self, value: float):
        self._apply(mb.with_zoom(self._state, value))

    def _fill_region_combo(self):
        box, group = self.region_combo, self._region_group
        blocked = box.blockSignals(True)
        box.clear()
        box.addItem("Choose a region…" if group == "land" else "Choose an ocean region…", "")
        for name in self.pj.REGION_GROUPS[group]:
            box.addItem(name, name)
        box.setCurrentIndex(0)
        box.blockSignals(blocked)
        self.C.fit_popup_width(box)

    def _on_region_group(self, group: str):
        if group == self._region_group:
            return
        self._region_group = group
        self._fill_region_combo()
        self.region_combo.showPopup()

    def _on_region(self, _index: int):
        name = self.region_combo.currentData()
        if not name:
            return
        try:
            new = mb.with_region(self._state, name)
        except Exception as exc:              # noqa: BLE001
            self.message.emit(f"Couldn't fit {name}: {exc}")
            return
        self._apply(new)
        if new["zoom"] <= 1.0 and name != "Global":
            self.message.emit(f"{name} already fills this projection, so the view wasn't zoomed.")

    # ======================================================================
    # Map content
    # ======================================================================
    def _on_content(self, key: str, value):
        if value is None or self._state["content"].get(key) == value:
            return
        st = copy.deepcopy(self._state)
        st["content"][key] = value
        if key in ("scale", "background"):
            st["content"]["relief_scale"] = None     # ask about downloads afresh
        self._apply(st)

    def confirm_downloads(self, st: Dict[str, Any]) -> Dict[str, Any]:
        """Ask before a large relief or night-lights download; on Cancel the
        state keeps the small image."""
        return self._confirm_night(self._confirm_relief(st))

    def _ask_download(self, text: str, info: str) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle("Large download")
        box.setIcon(QMessageBox.NoIcon)
        box.setStyleSheet(self.T.APP)
        box.setText(text)
        box.setInformativeText(info)
        box.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Ok)
        box.setEscapeButton(QMessageBox.Cancel)
        self._asking = True
        try:
            box.exec()
            return box.clickedButton() is box.button(QMessageBox.Ok)
        finally:
            self._asking = False

    def _confirm_relief(self, st: Dict[str, Any]) -> Dict[str, Any]:
        """Ask before a large relief download, as Projection Studio did."""
        scale = self.cg.relief_download_needed(st)
        if not scale or scale in self._relief_ok:
            return st
        declined = copy.deepcopy(st)
        declined["content"]["relief_scale"] = "110m"
        if self._asking:
            return declined                     # never download behind an open question
        from esdtools.maps import relief
        _stem, size, width = relief.SOURCES[scale]
        name = {"50m": "Medium", "10m": "High"}.get(scale, scale)
        ok = self._ask_download(
            f"{name}-detail relief needs a one-time download of about {size} MB.",
            f"The {width:,} \u00D7 {width // 2:,} image comes from Natural Earth and is "
            f"kept whole in Cartopy's data folder (about {relief.disk_mb(width)} MB on disk; "
            "⚙ Images beside Background lists and deletes them). The map stays usable "
            "while it downloads.\n\nCancel keeps the low-resolution relief image. The "
            "Detail setting still applies to coastlines and the other lines.")
        if ok:
            self._relief_ok.add(scale)
            return st
        self.message.emit("Kept the low-resolution relief image. Choose the detail again "
                          "to download the larger one.")
        return declined

    def _confirm_night(self, st: Dict[str, Any]) -> Dict[str, Any]:
        """Ask before the large night-lights download; on Cancel use the small image."""
        detail = self.cg.night_download_needed(st)
        if detail != "high" or detail in self._night_ok:
            return st
        declined = copy.deepcopy(st)
        declined["content"]["night"]["lights_detail"] = "low"
        if self._asking:
            return declined
        from esdtools.maps import nightlights, relief
        _stem, width = nightlights.SOURCES["high"]
        ok = self._ask_download(
            f"High-detail night lights need a one-time download of NASA's "
            f"{width:,} \u00D7 {width // 2:,} Earth at Night image.",
            f"It is kept whole in Cartopy's data folder (about {relief.disk_mb(width)} MB "
            "on disk). The map stays usable while it downloads.\n\nCancel uses the "
            "3,600 \u00D7 1,800 image instead.")
        if ok:
            self._night_ok.add(detail)
            return st
        self.message.emit("Using the smaller night-lights image. Choose High detail or "
                          "switch the lights on again to download the larger one.")
        return declined

    # -- images kept on disk, and detail per layer ----------------------------------
    @staticmethod
    def _under_third(widget) -> QGridLayout:
        """`widget` under the last third of a row of three (a settings button
        under the last of three choices it goes with)."""
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        grid.addWidget(widget, 0, 2)
        return grid

    def _reset_content_card(self, ask: bool = True) -> bool:
        """Map content's Reset: what is drawn, the background, the land and
        ocean colors, line styles, lake and country fills, the detail (as
        the page starts), and no fills over the data."""
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Reset map content",
                           "Put everything in Map content (what is drawn, the background, "
                           "colors, line styles and detail) back to its default?\n\nUndo "
                           "brings it back.", yes="Reset"):
                return False
        cg = self.cg
        start = self.default_state() if callable(self.default_state) else mb.default_state()
        sc = start["content"]
        st = copy.deepcopy(self._state)
        c = st["content"]
        for key, _t, _tip in CONTENT_TOGGLES:
            c[key] = copy.deepcopy(sc.get(key, cg.DEFAULT_CONTENT[key]))
        for key in ("background", "scale", "fill", "countries"):
            c[key] = copy.deepcopy(sc.get(key, cg.DEFAULT_CONTENT[key]))
        for key, _n, _t in cg.SCALE_GROUPS:
            c.pop(key, None)
        lines = dict(c.get("lines") or {})
        for f in cg.LINE_STYLE_ROWS:
            lines[f] = copy.deepcopy(cg.DEFAULT_CONTENT["lines"][f])
        c["lines"] = lines
        if self._overlay != {"land": False, "ocean": False}:
            self._overlay = {"land": False, "ocean": False}
            self.overlayChanged.emit(self.overlay())
        self._apply(st)
        self._sync()
        return True

    def _reset_lines_card(self, ask: bool = True) -> bool:
        """Gridlines & labels' Reset: automatic again, in the style's color,
        width and pattern; the labels' settings back to the defaults (those
        placed by hand stay, hidden until By hand is chosen again)."""
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Reset gridlines & labels",
                           "Put where the gridlines go, their color, width and pattern, and "
                           "every setting of their labels back to the defaults?\n\nUndo "
                           "brings them back.", yes="Reset"):
                return False
        d = self.cg.DEFAULT_CONTENT
        st = copy.deepcopy(self._state)
        c = st["content"]
        lines = dict(c.get("lines") or {})
        lines["gridlines"] = copy.deepcopy(d["lines"]["gridlines"])
        c["lines"] = lines
        marked = self.cg.grid_spec(c)["marked"]
        c["grid"] = dict(copy.deepcopy(d["grid"]), marked=marked)
        c["label_style"] = copy.deepcopy(d["label_style"])
        self._apply(st)
        return True

    def _reset_axes(self, ask: bool = True) -> bool:
        """Axis labels' Reset: none, at the default size and style."""
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Reset the axis labels",
                           "Empty both axis labels and put their size and style back to the "
                           "defaults?\n\nUndo brings them back.", yes="Reset"):
                return False
        from esdtools.render import map_render as mr
        self.set_axis_labels(copy.deepcopy(mr.DEFAULT_OPTIONS["axes"]))
        self.axesChanged.emit(self.axis_labels())
        return True

    def _reset_titles(self, ask: bool = True) -> bool:
        """Titles' Reset: no titles, and their size, style, gap and each
        one's own settings back to the defaults."""
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Reset the titles",
                           "Empty the three titles and put their size, style, gap and each "
                           "one's own settings back to the defaults?\n\nUndo brings them "
                           "back.", yes="Reset"):
                return False
        from esdtools.render import map_render as mr
        self.set_titles_silent(copy.deepcopy(mr.DEFAULT_OPTIONS["titles"]))
        self.titlesChanged.emit(self.titles())
        return True

    def _show_window(self, dialog):
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def show_images(self):
        from esdtools.maps import image_store
        if self.images_dialog is None:
            self.images_dialog = self.D.ImagesDialog(image_store.detail(), self)
            self.images_dialog.detailChanged.connect(self._on_image_detail)
            self.images_dialog.removeRequested.connect(self._on_remove_image)
        self._show_window(self.images_dialog)

    def show_detail(self):
        if self.detail_dialog is None:
            self.detail_dialog = self.D.DetailDialog(self._state["content"], self)
            self.detail_dialog.changed.connect(self._on_side_change)
        if hasattr(self.detail_dialog, "sync"):
            self.detail_dialog.sync(self._state["content"])
        self._show_window(self.detail_dialog)

    def _redraw(self):
        """The same map, drawn again (its images changed)."""
        self.stateChanged.emit(self.state())

    def _on_image_detail(self, detail: str):
        from esdtools.maps import image_store, quick_render
        if detail == image_store.detail():
            return
        image_store.set_detail(detail)
        _image_settings().setValue("images/detail", image_store.detail())
        quick_render.forget()
        self._redraw()
        if self.images_dialog is not None:
            self.images_dialog.refresh()
        self.tidy_images()

    def _on_remove_image(self, key: str):
        from esdtools.maps import image_store, quick_render
        img = next((i for i in image_store.images() if i.key == key), None)
        if img is None:
            return
        freed = img.remove()
        quick_render.forget()
        self._relief_ok.clear()
        self._night_ok.clear()
        self.message.emit(f"Deleted the stored {img.name.lower()} image "
                          f"({max(1, round(freed / 1e6))} MB).")
        if self.images_dialog is not None:
            self.images_dialog.refresh()
        self._sync()

    def tidy_images(self):
        """Bring the stored images in line with the chosen size, on a thread."""
        from esdtools.maps import image_store
        if self._tidying:
            self._tidy_again = True
            return
        self._tidying = True
        bridge = self._tidy_bridge

        def work():
            changed = []
            try:
                changed = image_store.tidy(log=bridge.note.emit)
            except Exception:                  # noqa: BLE001 - tidying is optional
                traceback.print_exc()
            finally:
                bridge.done.emit(changed)

        threading.Thread(target=work, name="image-tidy", daemon=True).start()

    def _on_tidy_note(self, text: str):
        self.message.emit(text)
        if self.images_dialog is not None:
            self.images_dialog.set_busy(text)

    def _on_tidied(self, changed):
        from esdtools.maps import quick_render
        self._tidying = False
        if changed:
            quick_render.forget()
            self.message.emit("Ready to draw quickly: " + ", ".join(changed).lower() + ".")
        if self.images_dialog is not None:
            self.images_dialog.set_busy("")
        if self._tidy_again:
            self._tidy_again = False
            self.tidy_images()

    # -- fills over the data (figure options, not part of the map state) -------
    def overlay(self) -> Dict[str, bool]:
        return dict(self._overlay)

    def set_overlay(self, overlay: Dict[str, Any]):
        for which in ("land", "ocean"):
            self._overlay[which] = bool((overlay or {}).get(which))
        self._sync()

    def _on_overlay(self, which: str, on: bool):
        if self._overlay.get(which) == on:
            return
        self._overlay[which] = on
        self._sync()
        self.overlayChanged.emit(self.overlay())

    def _pick_fill(self, which: str):
        D = self.D
        c = self._state["content"]
        color = studio_ui.pick_color(self.cg.fill_color(c, which), f"{which.capitalize()} color",
                                     self, allow_auto=True, allow_none=True)
        if color is None:
            return
        st = copy.deepcopy(self._state)
        st["content"]["fill"][which] = None if color == D.ColorPickerDialog.AUTO else color
        self._apply(st)

    def set_order_state(self, state: Dict[str, Any]):
        """Highlight where each group of layers is drawn: {"lines": True
        (over the fills) / False (under) / None (some each way, or no such
        layers), "fields": ...}."""
        T = self.T
        on_qss = (T.SEGMENT_ACTIVE
                  + f" QPushButton {{ font-size: {T.BUTTON_FS}px; padding: 0 8px; }}")
        off_qss = T.ghost_qss(font_size=T.BUTTON_FS, pad_x=8)
        for (group, above), btn in self.order_buttons.items():
            on = state.get(group) is not None and state.get(group) == above
            btn.setStyleSheet(on_qss if on else off_qss)
            self.C.refit_text(btn)              # (smaller only if the words don't fit)
            btn.setProperty("active", on)

    def _reset_fills(self):
        st = copy.deepcopy(self._state)
        st["content"]["fill"].update(land=None, ocean=None)
        self._apply(st)

    def _pick_line_color(self, feature: str):
        color_now, _w = self.cg.line_style(self._state["content"], feature)
        color = studio_ui.pick_color(color_now, f"{feature.capitalize()} color", self,
                                     allow_auto=True)
        if color is None:
            return
        self._set_line(feature, "color", None if color == self.D.ColorPickerDialog.AUTO else color)

    def _pick_label_color(self):
        spec = self.cg.label_spec(self._state["content"])
        now = spec.get("color") or self.cg.palette(self._state["content"])["label"]
        color = studio_ui.pick_color(now, "Gridline label color", self, allow_auto=True)
        if color is None:
            return
        self._set_label("color", None if color == self.D.ColorPickerDialog.AUTO else color)

    def _set_label(self, key: str, value):
        st = copy.deepcopy(self._state)
        style = st["content"].get("label_style")
        style = dict(style) if isinstance(style, dict) else {}
        style[key] = value
        st["content"]["label_style"] = style
        self._apply(st)

    def _set_line(self, feature: str, key: str, value):
        if value is None and key != "color":
            return
        st = copy.deepcopy(self._state)
        st["content"].setdefault("lines", {}).setdefault(feature, {})[key] = value
        self._apply(st)

    # -- Projection Studio's own side windows -----------------------------------
    def show_line_styles(self):
        if self.line_dialog is None:
            self.line_dialog = self.D.LineStyleDialog(self._state["content"], self)
            self.line_dialog.changed.connect(self._on_side_change)
            self.line_dialog.resetAll.connect(self._reset_line_styles)
        self.line_dialog.sync(self._state["content"])
        self.line_dialog.show()
        self.line_dialog.raise_()
        self.line_dialog.activateWindow()

    def _request_studio(self) -> int:
        self.studioRequested.emit()
        try:
            from esdtools.tools import studio_link
        except ImportError:
            return 0
        return studio_link.busy_hold_ms()

    def show_grid_labels(self):
        if self.grid_dialog is None:
            self.grid_dialog = self.D.GridLabelDialog(self._state["content"], self)
            self.grid_dialog.changed.connect(self._on_side_change)
            self.grid_dialog.resetAll.connect(self._reset_grid_labels)
        self.grid_dialog.sync(self._state["content"])
        self.grid_dialog.show()
        self.grid_dialog.raise_()
        self.grid_dialog.activateWindow()

    def _on_side_change(self, path: str, value, commit: bool):
        """A change from a side window: `path` is a content key, dotted for nesting."""
        if not commit:
            return          # the map redraws once the slider settles
        st = copy.deepcopy(self._state)
        target = st["content"]
        keys = path.split(".")
        for key in keys[:-1]:
            target = target.setdefault(key, {})
        target[keys[-1]] = copy.deepcopy(value)
        self._apply(st)

    def _reset_content(self, **values):
        st = copy.deepcopy(self._state)
        for path, value in values.items():
            target = st["content"]
            keys = path.split("__")
            for key in keys[:-1]:
                target = target[key]
            target[keys[-1]] = copy.deepcopy(value)
        self._apply(st)

    def _reset_grid_labels(self):
        d = self.cg.DEFAULT_CONTENT
        # The marked lines stay: they are lines of their own, not gridlines.
        marked = self.cg.grid_spec(self._state["content"])["marked"]
        self._reset_content(grid=dict(d["grid"], marked=marked),
                            lines__gridlines=d["lines"]["gridlines"])

    def _reset_line_styles(self):
        d = self.cg.DEFAULT_CONTENT
        values = {f"lines__{f}": d["lines"][f] for f in self.cg.LINE_STYLE_ROWS}
        self._reset_content(fill__lakes=None, countries=d["countries"], **values)

    # ======================================================================
    # Sync: every control shows the state, without emitting
    # ======================================================================
    def _sync(self):
        st, pj, cg = self._state, self.pj, self.cg
        spec = pj.spec_for(st["projection"])
        self.proj_combo.set_key(spec.key)
        self.proj_desc.setText(spec.description)

        if self._param_proj != spec.key:
            self._rebuild_params()
        for key, w in self._param_widgets.items():
            p = spec.param(key)
            value = st["params"].get(key, p.default)
            w.set_value(value if p.kind == "choice" else value / p.scale)
        self.zoom_field.set_value(st["zoom"])

        region = st.get("region") or ""
        if region and pj.region_group(region) != self._region_group:
            self._region_group = pj.region_group(region)
            self.region_group_seg.set_value(self._region_group)
            self._fill_region_combo()
        i = self.region_combo.findData(region)
        blocked = self.region_combo.blockSignals(True)
        self.region_combo.setCurrentIndex(max(0, i))
        self.region_combo.blockSignals(blocked)

        c = st["content"]
        for key, chip in self.chips.items():
            chip.set_checked_silent(bool(c[key]))
        self.chips["labels"].setEnabled(bool(c["gridlines"]))
        self.bg_seg.set_value(c["background"])
        # The same two colors fill a Solid background and the fills over the data.
        solid = c["background"] == "fill"
        for which, sw in self.fill_swatches.items():
            sw.set_color(cg.fill_color(c, which), auto=not c["fill"][which])
            sw.setEnabled(solid or self._overlay.get(which, False))
        for which, chip in self.overlay_chips.items():
            chip.set_checked_silent(self._overlay.get(which, False))
        any_fill = solid or any(self._overlay.values())
        self.order_box.setVisible(self._with_layers and any(self._overlay.values()))
        self.fill_reset.setEnabled(any_fill and bool(c["fill"]["land"] or c["fill"]["ocean"]))
        self.scale_seg.set_value(c["scale"])

        for feature, (sw, width) in self.line_rows.items():
            color, w = cg.line_style(c, feature)
            spec_line = cg.line_spec(c, feature)
            sw.set_color(color, auto=not spec_line.get("color"))
            width.set_value(w)
            on = bool(c[feature])
            sw.setEnabled(on)
            width.setEnabled(on)
        spec_label = cg.label_spec(c)
        self.label_swatch.set_color(spec_label.get("color") or cg.palette(c)["label"],
                                    auto=not spec_label.get("color"))
        self.label_size.set_value(float(spec_label.get("size", 8)))
        labels_on = bool(c["gridlines"] and c.get("labels"))
        self.label_swatch.setEnabled(labels_on)
        self.label_size.setEnabled(labels_on)
        blocked = self.pattern_combo.blockSignals(True)
        i = self.pattern_combo.findData(cg.line_spec(c, "gridlines").get("style", "--"))
        self.pattern_combo.setCurrentIndex(max(0, i))
        self.pattern_combo.blockSignals(blocked)
        self.pattern_combo.setEnabled(bool(c["gridlines"]))
        summary = cg.grid_summary(c)
        if cg.label_spec(c) != cg.DEFAULT_CONTENT["label_style"]:
            summary += "  ·  custom labels"
        self.grid_summary.setText(summary)
        self.grid_summary.setToolTip(summary)
        self.marked.set_lines(cg.grid_spec(c)["marked"])
        self._sync_edge(c)

        if self.line_dialog is not None:
            self.line_dialog.sync(c)
        if self.grid_dialog is not None:
            self.grid_dialog.sync(c)
