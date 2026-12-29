"""
layer_panel.py

One settings tab per layer on the Plot page, built from Projection Studio's
widgets so it matches the Map tab. What a tab offers depends on the layer's
plot type:

* Filled contour and Gridded: colormap (Colormap Studio's picker, or the
  whole of Colormap Studio as a plug-in); levels and range (automatic,
  symmetric about zero with a chosen extreme, or typed by hand as the edges
  or the centres of the colorbar's boxes); discrete or continuous colors;
  what happens out of range; the colorbar's orientation, size and gap.
* Contour: levels and range, line color (the shade-grid picker), width and
  pattern, dashed negatives, and labels.
* Vector: arrows, streamlines or barbs; fill and edge colors, edge width and
  head size; density; and the reference arrow's value, text and place.

Settings are written into LayerSpec.settings; map_render.DEFAULTS lists them.

The tab is one class, LayerPanel, put together from one part per card:

    layer_colormap.py   Colormap
    layer_levels.py     Levels and range (and the levels window)
    layer_colorbar.py   Colorbar (and its tick and text windows)
    layer_hatch.py      Hatching (and its window)
    layer_lines.py      Contour lines, and a line plot's line
    layer_vectors.py    Vectors
    layer_common.py     what they share

This file keeps the panel itself: building the cards a plot type needs,
storing settings, the small builders, opacity, drawing order, the cyclic
edge, and _sync, which asks each part to show the settings again.
"""
from __future__ import annotations

from typing import Any, Dict

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from esdtools.core import data_model as dm
from esdtools.render import map_render as mr
from esdtools.ui import studio as studio_ui
from esdtools.tools.plotter.layer_common import ROW_LABEL_W
from esdtools.tools.plotter.layer_colormap import ColormapPart
from esdtools.tools.plotter.layer_levels import LevelsPart
from esdtools.tools.plotter.layer_colorbar import ColorbarPart
from esdtools.tools.plotter.layer_hatch import HatchPart
from esdtools.tools.plotter.layer_significance import SignificancePart
from esdtools.tools.plotter.layer_lines import LinesPart
from esdtools.tools.plotter.layer_vectors import VectorPart


def _head_tools_of(card) -> list:
    """The widgets at the right of a card's heading (Show, Reset ...)."""
    tools = card.__dict__.get("_head_tools")
    if tools is None:
        return []
    return [tools.itemAt(i).widget() for i in range(tools.count())
            if tools.itemAt(i) is not None and tools.itemAt(i).widget() is not None]


def locks_on(panel) -> bool:
    """The tab locked (its Resets stay hidden: nothing to change)."""
    from esdtools.ui import locks
    return locks.is_locked(panel)


class LayerPanel(ColormapPart, LevelsPart, ColorbarPart, HatchPart, SignificancePart,
                 LinesPart, VectorPart, QWidget):
    """The settings tab for one layer."""

    #: The layer's settings changed; redraw.
    changed = Signal()

    #: The vector style changed (the Load Data form shows it too).
    styleChanged = Signal()

    #: Open Colormap Studio for this layer.
    colormapStudioRequested = Signal(object)
    #: The legend's settings asked for (Legend card ⚙): the Plot page opens
    #: them (the Overlays tab's, in a window).
    legendSettingsRequested = Signal()
    #: A Legend label typed (not empty): the Plot page switches the legend on.
    legendLabelSet = Signal()
    #: The Legend card's Show: the figure's legend on or off (Overlays › Legend).
    legendShowRequested = Signal(bool)

    #: "Seen as" on the colormap card: show the figure as seen with a kind of
    #: color vision (cvd.VISIONS) at a severity. The Plot page does it.
    visionRequested = Signal(str, float)

    #: Drawing order's ▲ / ▼: move this layer up (+1) or down (-1) in the
    #: stack of layers. The Plot page does it (it knows the other layers).
    moveRequested = Signal(int)

    #: The chips at the top (layer_type.py): draw this layer as another plot
    #: type ("filled", "gridded", "contour"). The Plot page reads it again.
    plotTypeRequested = Signal(str)

    #: Contour labels › Place by hand, on or off: the Plot page lets clicks on
    #: the map place them (add_label_spot) while it is on.
    labelPlaceRequested = Signal(bool)
    #: Delete layer (at the top of the tab): the window asks, then deletes
    #: the layer as Load Data's Delete layer does.
    deleteRequested = Signal()

    def __init__(self, layer: dm.LayerSpec, label: str = "", data=None, parent=None,
                 lazy: bool = False):
        super().__init__(parent)
        S = studio_ui.studio()
        self.T, self.C = S.T, S.C
        # The style sheet before the widgets, not after: set after, Qt works
        # out the style of every widget already made again.
        self.setStyleSheet(self.T.APP)
        self._built = True                     # (until the cards are left for later)
        self._pending: Dict[str, tuple] = {}
        self.layer = layer
        self.data = data               # map_render.LayerData, for hints and defaults
        self.view = getattr(data, "view", "map") if data is not None else "map"
        self.kind = "line" if self.view == "line" else (
            "filled" if self.view == "section" and layer.plot_type == "vector" else layer.plot_type)
        self.s = mr.settings_for(self.kind, layer.settings)
        self._syncing = False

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
        self.col = QVBoxLayout(inner)
        self.col.setContentsMargins(0, 4, 12, 8)
        self.col.setSpacing(12)

        C, T = self.C, self.T
        kind = dm.PLOT_TYPES.get(self.kind)
        # The plot type at the top in a word, as its buttons say (Filled: room
        # for Show, Lock layer and Fold all); the variable, its long name and
        # units on a small line under them (head_note). Cut with … rather than
        # under the buttons, should it not fit.
        words = self.TITLES.get(self.kind) or (kind.title if kind else self.kind)
        title = C.ElidedLabel(words, T.LABEL_STRONG)
        title.setMinimumWidth(40)
        title.set_full_text(words)
        title.setToolTip(f"{kind.title if kind else words}  ·  {self._variable_words()}")
        # Reset (red): every setting on this tab back to its default, after asking.
        self.reset_btn = C.ghost_button("Reset layer", lambda _c=False: self.reset_all(),
                                        "Every setting on this tab back to its default "
                                        "(you are asked first)", height=28, pad_x=12)
        self.reset_btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=12))
        C.danger_style(self.reset_btn)
        C.fit_text(self.reset_btn, 12)
        # Delete layer (red, the bin): the layer itself gone, as Load Data's
        # Delete layer (the window asks first).
        self.delete_btn = C.ghost_button("Delete layer", lambda _c=False: self.deleteRequested.emit(),
                                         "Delete this layer from the plot, as Load Data's "
                                         "Delete layer (you are asked first)", height=28,
                                         pad_x=12)
        self.delete_btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=12))
        C.danger_style(self.delete_btn)
        try:
            from esdtools.ui.hover_icon import HoverIcon
            HoverIcon(self.delete_btn, "trash", T.DANGER, T._pal("#1B1B22")
                      if hasattr(T, "_pal") else "#1B1B22")
            self.delete_btn.setMinimumWidth(self.delete_btn.minimumWidth() + 20)
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass
        C.fit_text(self.delete_btn, 12)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        head.addWidget(title, 1)
        # Delete layer at the top right, and beside it Fold all (when cards
        # fold). Reset layer is in the deck above (SETTINGS FOR ... Reset
        # Layer 1): the button here is kept, unseen, for what it does.
        # (Delete layer is in the page's top bar now, beside Reset plot: the
        # button here is kept, unseen, for what it does.)
        self.delete_btn.setParent(self)
        self.delete_btn.hide()
        self.reset_btn.setParent(self)
        self.reset_btn.hide()
        # Lock layer (ui/locks.py): its settings greyed, beside Fold all.
        from esdtools.ui import locks
        self.lock_chip = locks.lock_button(
            "Lock layer",
            "Keep this layer's settings as they are (greyed, and it can't be deleted or "
            "reset) until unlocked. A padlock shows on its button above while it is "
            "locked. A right-click on it above does it too.")
        head.addWidget(self.lock_chip, 0, Qt.AlignTop)
        self._head_row = head
        self.col.addLayout(head)
        # ua  ·  Eastward Wind (m/s): one small line, cut with … (kept over the
        # boxes with the top row: ui/finder).
        self.head_note = C.ElidedLabel(self._note_words(label))
        self.col.addWidget(self.head_note)
        label = self._rest_of(label)
        # How it is drawn, switched here (layer_type.py): Filled · Gridded ·
        # Lines, or for a vector Arrows · Streamlines · Barbs.
        from esdtools.tools.plotter import layer_type as LT
        self.type_chips = None
        if self.kind == "vector":
            self.vstyle_seg = LT.TypeChips(T, LT.VECTOR_TYPES, layer.vector_style)
            self.vstyle_seg.changed.connect(self._on_vector_style)
            self.col.addWidget(self.vstyle_seg)
        elif self.kind in ("filled", "gridded", "contour") and layer.plot_type != "vector":
            # (a vector on a section is drawn filled: its type stays a vector)
            self.type_chips = LT.TypeChips(T, LT.FIELD_TYPES, self.kind)
            self.type_chips.changed.connect(self._on_plot_type)
            self.col.addWidget(self.type_chips)
        self.label_widget = C.label(label, T.LABEL_SMALL, wrap=True)
        self.label_widget.setVisible(bool(label))
        self.col.addWidget(self.label_widget)
        # The tab's notes, folded to one line (ui/notices.py): another filled /
        # gridded layer on the map too (set_clash_note), with what fixes it.
        from esdtools.ui import notices
        self.notices = notices.NoticeTray()
        self.col.addWidget(self.notices)
        self._scroll = scroll
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        # The cards: now, or (lazy, the Plot page's tabs) the first time the
        # tab is shown, since building them is the slow part and only one
        # layer's tab is seen at a time (ensure_built).
        self._built = False
        if not lazy:
            self.ensure_built()

    # ======================================================================
    # The cards, built once: now or when first needed
    # ======================================================================
    #: What the Plot page tells every tab (the stack of layers, Seen as ...),
    #: kept until the cards are built and told then (the last of each).
    DEFERRED = ("show_vision", "refresh_level_sources", "show_stack", "refresh_cvd",
                "show_drawn_scale", "show_legend_state")

    def is_built(self) -> bool:
        return bool(self.__dict__.get("_built", True))

    def ensure_built(self, why: str = "asked") -> None:
        """Build the cards, if not yet (a tab left for later: shown, or a
        card's control asked for). `why`: kept as built_by, for the checks."""
        if self.__dict__.get("_built", True):
            return
        self._built = True
        self.built_by = why
        try:
            self.setUpdatesEnabled(False)
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass
        try:
            self._build_cards()
        finally:
            try:
                self.setUpdatesEnabled(True)
            except Exception:                  # noqa: BLE001
                pass
        pending, self._pending = self._pending, {}
        for name, (args, kwargs) in pending.items():
            getattr(self, name)(*args, **kwargs)
        from esdtools.ui import locks
        if locks.is_locked(self):              # (locked before its cards were built)
            locks.set_panel_locked(self, True)

    def __getattr__(self, name: str):
        # A card's control asked for before the cards are built: build them.
        # (Only called when the attribute isn't found the usual way.)
        if not name.startswith("__") and self.__dict__.get("_built", True) is False:
            self.ensure_built(f"asked for {name}")
            return getattr(self, name)
        more = getattr(super(), "__getattr__", None)    # (a stand-in Qt's own)
        if more is not None:
            return more(name)
        raise AttributeError(f"{type(self).__name__!s} has no attribute {name!r}")

    def showEvent(self, event):
        self.ensure_built("shown")
        super().showEvent(event)

    def _build_cards(self) -> None:
        on_map = self.view == "map"
        if self.kind == "line":
            self._build_line()
            self._build_error()
            self._build_trend()
        elif self.kind in ("filled", "gridded"):
            self._build_colormap()
            self._build_range(field=True)
            self._build_colorbar()
            if on_map:
                self._build_hatch()
                self._build_significance()
        elif self.kind == "contour":
            self._build_range(field=False)
            self._build_lines()
        elif self.kind == "vector":
            self._build_vector()
        self._build_legend_label()
        if on_map and self.kind in ("filled", "gridded", "contour"):
            # (between the Legend and the Drawing order)
            self._build_cyclic()
        if on_map or self.kind in ("filled", "gridded", "contour"):
            # (on a section or Hovmöller too: its layers stack as on a map)
            self._build_order()
        self.col.addStretch(1)
        # Settings › Plot page › Cards: Foldable (ui/folding.py), remembered
        # for each kind of layer.
        from esdtools.ui import folding
        self.folds = folding.attach(f"layer:{self.kind}", self.col, self._fold_summary,
                                    head=self._head_row)
        self.changed.connect(lambda *_: self.folds.refresh())
        # What did I change? Each box's count of settings not at their default,
        # and its Reset while it has some (tools/plotter/layer_changes.py).
        self.changed.connect(lambda *_: self.show_changes())
        self._fit_row_labels()
        self._sync()

    def _fold_summary(self, title: str) -> str:
        """What a folded card shows beside its heading: what it is set to."""
        s = self.s
        t = (title or "").upper()
        if t == "COLORMAP":
            spec = s.get("cmap")
            name = spec if isinstance(spec, str) and spec else "from Colormap Studio"
            if s.get("one_color"):
                return "One color"
            return name + (", reversed" if s.get("reverse") else "")
        if t == "LEVELS & RANGE":
            how = {"auto": "Automatic", "symmetric": "Symmetric",
                   "manual": "Typed levels"}.get(str(s.get("range")), "")
            if s.get("range") == "manual" and s.get("levels_text"):
                return f"{how}: {s.get('levels_text')}"
            if s.get("level_mode") == "interval" and s.get("interval"):
                return f"{how}, every {s.get('interval'):g}"
            n = s.get("n_levels")
            return f"{how}, {n} levels" if n else how
        if t == "COLORBAR":
            if not s.get("colorbar", True):
                return "Hidden"
            return str(s.get("cbar_orientation") or "").capitalize() or "Shown"
        if t == "HATCHING":
            return "On" if s.get("hatch") else "Off"
        if t == "OPACITY" and "alpha" in s:
            return f"{float(s.get('alpha') or 0):.2f}"
        if t in ("LINES", "LINE AND MARKERS") and "linewidth" in s:
            return f"{s.get('color', '')}, {float(s.get('linewidth') or 0):g} pt"
        if t == "LEGEND":
            return s.get("legend_label") or ""
        if t == "DRAWING ORDER":
            from esdtools.render import map_render as mr
            return mr.DRAW_ORDERS.get(s.get("draw_order"), "")
        return ""

    def _card_reset(self, card, keys, what: str):
        """A Reset at the card's top right: its settings (`keys`) back to the
        defaults, asked first. Every card's (Colors, Arrows, Reference arrow,
        Colorbar, Hatching ...)."""
        C, T = self.C, self.T
        btn = C.ghost_button("Reset", lambda _c=False: self._reset_keys(keys, what),
                             f"Every setting in {what} back to its default (you are asked "
                             "first)", height=26, pad_x=10)
        btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.danger_style(btn)
        C.fit_text(btn, 10)
        card.add_head_widget(btn)
        card._own_reset = btn
        return btn

    def show_changes(self) -> None:
        """Each box: how many of its settings are not at their default ("2
        changed", named in the tooltip), and a Reset while it has some (a box
        with a Reset of its own keeps that one, always shown)."""
        folds = self.__dict__.get("folds")
        if folds is None:
            return
        from esdtools.tools.plotter import layer_changes as lc
        from esdtools.ui import folding
        by_card = lc.changed_by_card(self.kind, self.layer.settings)
        locked = locks_on(self)
        for card in folding.find_cards(self.col):
            title = card.title().upper()
            keys = by_card.get(title, [])
            words = title.capitalize()
            box_keys = tuple(lc.keys_of(self.kind, title)) + tuple(
                k for k in keys if k not in lc.keys_of(self.kind, title))
            if "_crowded" not in card.__dict__:
                # (its heading's buttons leave little room: the number alone, no Reset)
                card._crowded = (not card.__dict__.get("_own_reset")
                                 and bool(_head_tools_of(card)))
            # (a click on "2 changed": this box's Reset, asked first)
            card.set_changed(len(keys), lc.name_values(keys, self.layer.settings),
                             on_click=(None if locked else
                                       (lambda k=box_keys, w=words: self._reset_keys(k, w))),
                             compact=card._crowded)
            if "_own_reset" in card.__dict__:
                continue
            reset = card.__dict__.get("_changes_reset")
            if reset is None and keys and not card._crowded:
                # A red Reset too, while the box has changes, where its heading has
                # room (Levels & range has Statistics & histogram there: the chip).
                reset = self._card_reset(card, box_keys, words)
                del card._own_reset              # (shown only while it has changes)
                card._changes_reset = reset
            if reset is not None:
                reset.setVisible(bool(keys) and not locked)

    def _reset_keys(self, keys, what: str, ask: bool = True) -> bool:
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, f"Reset {what}",
                           f"Put every setting in {what} back to its default?", yes="Reset"):
                return False
        for k in keys:
            self.layer.settings.pop(k, None)
        self.s = mr.settings_for(self.kind, self.layer.settings)
        self._sync()
        self.changed.emit()
        return True

    def set_clash_note(self, text: str) -> None:
        """Say (or stop saying) that another filled / gridded layer shares the map:
        a note in the tab's notes, with Opacity 0.6 and Drawing order to fix it."""
        from esdtools.ui import notices
        notes = [n for n in self.notices.notes() if n.key != "overlap"]
        if text:
            fixes = []
            # (the boxes may be built after the note: looked up on the click)
            if float(self.s.get("alpha", 1.0)) > 0.6:
                fixes.append(("Opacity 0.6", self._fix_opacity,
                              "Make this layer a little see-through, so the one under it "
                              "shows (Opacity, in Colormap)"))
            fixes.append(("Drawing order", self._show_order,
                          "Go to Drawing order, to choose which layer is on top"))
            notes.insert(0, notices.Note("overlap", "overlapping fills", text, fixes))
        self.notices.set_notes(notes)

    def _fix_opacity(self) -> None:
        if "alpha_field" in self.__dict__:
            self.alpha_field.set_value(0.6)
        self._set("alpha", 0.6)
        clash = [n for n in self.notices.notes() if n.key == "overlap"]
        if clash:                              # (Opacity 0.6 done: its button goes)
            self.set_clash_note(clash[0].text)

    def _show_order(self) -> None:
        """The Drawing order box, opened and scrolled to."""
        card = self.__dict__.get("order_card")
        if card is None:
            return
        if card.is_foldable() and card.is_folded():
            card.set_folded(False)
        finder = getattr(getattr(self, "folds", None), "finder", None)
        if finder is not None and finder.searching():
            finder.clear()
        try:
            self._scroll.ensureWidgetVisible(card, 0, 40)
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass

    def built_for(self) -> tuple:
        """What this panel's cards depend on: the layer, its kind and view,
        and its variables. Another time step of the same layer has the same."""
        return (id(self.layer), self.kind, self.view, self.layer.variable,
                self.layer.v_variable)

    @staticmethod
    def would_build(layer: dm.LayerSpec, data) -> tuple:
        view = getattr(data, "view", "map") if data is not None else "map"
        kind = "line" if view == "line" else (
            "filled" if view == "section" and layer.plot_type == "vector" else layer.plot_type)
        return (id(layer), kind, view, layer.variable, layer.v_variable)

    def _on_plot_type(self, key: str) -> None:
        """A chip at the top: draw the layer as `key` (the Plot page reads it
        again and builds this tab anew for its kind). Its settings stay: the
        colormap and range carry over; a card the new kind hasn't is unused."""
        if key == self.layer.plot_type and key == self.kind:
            return
        self.plotTypeRequested.emit(key)

    #: The tab's title: the plot type as its buttons name it.
    TITLES = {"filled": "Filled", "gridded": "Gridded", "contour": "Contour",
              "vector": "Vectors", "line": "Line plot"}

    def _variable_words(self) -> str:
        layer = self.layer
        return str(layer.variable or "") + (
            f" / {layer.v_variable}" if self.kind == "vector" and layer.v_variable else "")

    def _data_words(self) -> str:
        """The data's own words: its long name and units (Eastward Wind (m/s))."""
        return str(getattr(self.data, "label", "") or "")

    def _note_words(self, label: str = "") -> str:
        """ua  ·  Eastward Wind (m/s): the variable, then its long name and units."""
        what = self._data_words()
        return "  ·  ".join(w for w in (self._variable_words(), what) if w)

    def _rest_of(self, label: str) -> str:
        """The tab's label less the long name and units (on head_note): the
        time and level (0500-01-15 12:00, 250 hPa)."""
        what = self._data_words()
        if what and label.startswith(what):
            return label[len(what):].lstrip(" ·").strip()
        return label

    def refresh_data(self, data, label: str = "") -> None:
        """The same layer with new data (another time step, say): the cards
        stay, and show the new data's hints, levels and ranges. Quicker than
        building the panel anew, and the scroll position and focus stay."""
        self.data = data
        self.head_note.set_full_text(self._note_words(label))
        label = self._rest_of(label)
        self.label_widget.setText(label)
        self.label_widget.setVisible(bool(label))
        self.s = mr.settings_for(self.kind, self.layer.settings)
        if self.is_built():                    # (else: shown as built)
            self._sync()

    def reset_all(self, ask: bool = True) -> bool:
        """Every setting on this tab back to its default (Reset), after asking.
        True when reset."""
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Reset this layer",
                           f"Put every setting of {self.layer.name} (colors, levels, "
                           "colorbar, lines, legend label ...) back to its default?\n\n"
                           "The settings you made on this tab are lost.", yes="Reset layer"):
                return False
        self.layer.settings.clear()
        self.s = mr.settings_for(self.kind, self.layer.settings)
        self._sync()
        self.styleChanged.emit()
        self.changed.emit()
        return True

    def reload(self):
        """Show the layer's settings again after they were replaced (Undo, Redo)."""
        self.s = mr.settings_for(self.kind, self.layer.settings)
        if self.is_built():
            self._sync()

    # ======================================================================
    # Storage and small builders
    # ======================================================================
    def _set(self, key: str, value, redraw: bool = True):
        if self._syncing:
            return
        if key == "colorbar":
            self.layer.settings.pop("cbar_auto", None)   # set by hand (dm.default_colorbars)
        self.s[key] = value
        self.layer.settings[key] = value
        self._sync()
        if redraw:
            self.changed.emit()

    # -- drawing order among the layers ----------------------------------------------
    def _on_order_mode(self, mode: str):
        """Automatic, On top, At the bottom, or Manual: pinned where it is
        drawn now (then ▲ / ▼ move it)."""
        if mode == "manual":
            here = next((r for r in self._stack_rows() if r.get("this")), None)
            if here is not None:
                self._set_many(draw_order="manual", draw_z=round(float(here["z"]), 4))
                return
        self._set("draw_order", mode)

    def _stack_rows(self) -> list:
        try:
            return list(self.stack_source()) if self.stack_source is not None else []
        except Exception:                      # noqa: BLE001 - no stack shown
            return []

    def show_stack(self):
        """The stack of layers, top first, this one in bold; ▲ / ▼ enabled
        when there is a layer to move past."""
        if not hasattr(self, "stack_list"):
            return
        rows = self._stack_rows()
        self.stack_holder.setVisible(len(rows) > 1)
        self.stack_list.clear()
        mine = -1
        for k, r in enumerate(rows):
            kind = mr.DRAW_KIND_WORDS.get(r.get("kind", ""), r.get("kind", ""))
            text = f"{k + 1}.  {r.get('name', '')}  ·  {kind}" + (
                "  (hidden)" if r.get("hidden") else "")
            self.stack_list.addItem(text)
            if r.get("this"):
                mine = k
                item = self.stack_list.item(k)
                font = item.font()
                font.setBold(True)
                item.setFont(font)
        self.order_up.setEnabled(mine > 0)
        self.order_down.setEnabled(0 <= mine < len(rows) - 1)

    def _set_many(self, **values):
        if self._syncing:
            return
        if "colorbar" in values:
            self.layer.settings.pop("cbar_auto", None)
        self.s.update(values)
        self.layer.settings.update(values)
        self._sync()
        self.changed.emit()

    def _row(self, card, text: str, widget, stretch: bool = True) -> QWidget:
        """A labelled row. Returns a widget holding the row, to show or hide."""
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        name = self.C.label(text, self.T.LABEL)
        name.setFixedWidth(ROW_LABEL_W)
        line.addWidget(name)
        # (Each card's label column is then made as wide as its longest
        # label, no wider: _fit_row_labels.)
        card.__dict__.setdefault("row_labels", []).append(name)
        if isinstance(widget, QWidget):
            line.addWidget(widget, 1 if stretch else 0)
            if not stretch:
                line.addStretch(1)
        else:
            line.addLayout(widget, 1)
        card.body.addWidget(holder)
        return holder

    def _fit_row_labels(self) -> None:
        """Each card's labels as wide as its longest one (and the style's
        font, measured), so a short label ("Norm") isn't far from its control."""
        from PySide6.QtGui import QFont, QFontMetrics
        for i in range(self.col.count()):
            card = self.col.itemAt(i).widget() if self.col.itemAt(i) else None
            labels = getattr(card, "row_labels", None) if card is not None else None
            if not labels:
                continue
            try:
                font = QFont(labels[0].font())
                font.setPixelSize(int(self.T.UI_FS))
                fm = QFontMetrics(font)
                width = max(int(fm.horizontalAdvance(lab.text())) for lab in labels) + 6
            except Exception:                  # noqa: BLE001 - (a stand-in Qt) as they are
                continue
            for lab in labels:
                lab.setFixedWidth(max(40, min(ROW_LABEL_W, width)))

    def _edit(self, placeholder: str = "") -> QLineEdit:
        edit = QLineEdit()
        edit.setFixedHeight(30)
        edit.setStyleSheet(self.T.EDIT)
        edit.setPlaceholderText(placeholder)
        return edit

    def _swatch(self) -> Any:
        sw = self.C.ColorSwatch(30)
        sw.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        return sw

    def _pick(self, key: str, title: str, allow_none: bool = False, allow_auto: bool = False):
        # Every color can be transparent ("none"). For the colors that could
        # already be left empty (allow_none: missing data, outlines, end
        # flags, boxes), empty is still None, as before.
        color = studio_ui.pick_color(self.s.get(key) or "#808080", title, self,
                                     allow_none=True, allow_auto=allow_auto)
        if color is None:
            return
        if color == "auto" or (color == "none" and allow_none):
            self._set(key, None)
        elif color.startswith("#") or color == "none":
            self._set(key, color)

    # ======================================================================
    # Opacity
    # ======================================================================
    # -- the legend ------------------------------------------------------------------
    def _build_legend_label(self):
        """Legend: this layer's words in the figure's legend (none: not in it).
        The legend's place and look are on the Overlays tab › Legend."""
        C, T = self.C, self.T
        card = C.Card("Legend")
        # Show, at the heading's right: the same as Overlays › Legend › Show.
        self.legend_show_chip = C.ToggleChip(
            "Show", False, "Show the figure's legend (the same as Overlays › Legend › Show)",
            height=26)
        self.legend_show_chip.setFixedWidth(84)
        self.legend_show_chip.clicked.connect(
            lambda on: self.legendShowRequested.emit(bool(on)))
        card.add_head_widget(self.legend_show_chip)
        self.legend_edit = self._edit("none: not in the legend")
        self.legend_edit.setToolTip(
            "What the legend says for this layer, e.g. \"Sea ice concentration\". "
            "Empty: no entry. Where the legend goes, its frame and text: the Overlays "
            "tab › Legend. \\n starts a new line.")
        self.legend_edit.editingFinished.connect(
            lambda: self._set_legend_label("legend_label", self.legend_edit))
        # "Label" over the box (the card's full width); ⚙ Legend at the
        # card's bottom right, as the other cards' settings buttons.
        card.body.addWidget(C.label("Label", T.LABEL))
        card.body.addWidget(self.legend_edit)
        self.legend_settings_btn = C.settings_button(
            "Legend", lambda _c=False: self.legendSettingsRequested.emit(),
            "The legend's settings: where it goes, its title, text, frame, padding and "
            "opacity (the same as the Overlays tab › Legend)")
        if self.kind == "contour":
            self.hl_legend_edit = self._edit("none")
            self.hl_legend_edit.setToolTip("The highlighted lines' own entry in the legend "
                                           "(Lines › Highlight), e.g. \"Zero line\"")
            self.hl_legend_edit.editingFinished.connect(
                lambda: self._set_legend_label("hl_legend_label", self.hl_legend_edit))
            card.body.addWidget(C.label("Highlight label", T.LABEL))
            card.body.addWidget(self.hl_legend_edit)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        # Symbols (ui/symbols.py) at the bottom left, under the box: into
        # the label last typed in.
        from esdtools.ui import symbols
        self.legend_symbols = symbols.button(
            [self.legend_edit] + ([self.hl_legend_edit] if self.kind == "contour" else []),
            height=28)
        bottom.addWidget(self.legend_symbols)
        bottom.addStretch(1)
        bottom.addWidget(self.legend_settings_btn)
        card.body.addLayout(bottom)
        self.col.addWidget(card)

    def show_legend_state(self, on: bool) -> None:
        """(The Plot page.) Whether the figure's legend is shown: this card's Show."""
        chip = getattr(self, "legend_show_chip", None)
        if chip is not None:
            chip.set_checked_silent(bool(on))

    def set_legend_label(self, text: str) -> None:
        """(Overlays › Legend's box for this layer.) The label, as if typed here."""
        if not hasattr(self, "legend_edit"):
            return
        self.legend_edit.setText(text)
        self._set_legend_label("legend_label", self.legend_edit)

    def _set_legend_label(self, key: str, edit) -> None:
        text = edit.text().strip()
        new = text != str(self.s.get(key) or "")
        self._set(key, text)
        if new and text:
            self.legendLabelSet.emit()          # (the legend on, if it was off)

    def _legend_edits(self):
        out = [(self.legend_edit, "legend_label")]
        if hasattr(self, "hl_legend_edit"):
            out.append((self.hl_legend_edit, "hl_legend_label"))
        return out

    def _build_opacity(self, card=None):
        C = self.C
        own = card is None
        if own:
            card = C.Card("Opacity")
        self.alpha_field = C.SliderField("Opacity", float(self.s.get("alpha", 1.0)), 0.05, 1.0,
                                         decimals=2, tip="1 is fully opaque")
        self.alpha_field.committed.connect(lambda v: self._set("alpha", round(v, 2)))
        card.body.addWidget(self.alpha_field)
        if own:
            self.col.addWidget(card)

    # ======================================================================
    # Drawing order against the land and ocean fills
    # ======================================================================
    def _build_order(self):
        C, T = self.C, self.T
        card = self.order_card = C.Card("Drawing order")
        # Among the other layers: where its kind goes, or forced over (or
        # under) all of them, e.g. shading over contour lines.
        self.layer_order_seg = C.Segmented(
            [(label, key) for key, label in mr.DRAW_ORDERS.items()], "auto", height=30,
            tips=["Where this kind of layer goes: shading at the bottom, contour lines "
                  "over it, arrows on top",
                  "Over every other layer, whatever its kind",
                  "Under every other layer, whatever its kind"])
        self.layer_order_seg.changed.connect(self._on_order_mode)
        # Each button as wide as its words in bold, at the hint size: none moves
        # or is clipped when another is chosen (and the four fit the card).
        C.fit_segmented(self.layer_order_seg, T, font_px=T.UI_SMALL_FS, pad_x=6)
        card.body.addWidget(self.layer_order_seg)
        # The stack: every layer on the map, the top one first, this one
        # marked; ▲ / ▼ move this one past its neighbour (Manual).
        from PySide6.QtWidgets import QHBoxLayout, QListWidget, QVBoxLayout
        #: The Plot page's: the layers top down, as dicts (name, kind, this,
        #: z, hidden). None: the stack isn't shown (no other layers known).
        if 'stack_source' not in self.__dict__:      # (the Plot page's, if set before the cards)
            self.stack_source = None
        self.stack_list = QListWidget()
        self.stack_list.setSelectionMode(QListWidget.NoSelection)
        self.stack_list.setFocusPolicy(Qt.NoFocus)
        self.stack_list.setToolTip("The layers as they are drawn, the top one first; this "
                                   "layer in bold")
        self.stack_list.setFixedHeight(96)
        buttons = QVBoxLayout()
        buttons.setSpacing(4)
        self.order_up = C.ghost_button("▲ Up", lambda *_: self.moveRequested.emit(1),
                                       "Draw this layer over the one above it (sets the "
                                       "order by hand: every layer shows Manual)")
        self.order_down = C.ghost_button("▼ Down", lambda *_: self.moveRequested.emit(-1),
                                         "Draw this layer under the one below it (sets the "
                                         "order by hand: every layer shows Manual)")
        buttons.addWidget(self.order_up)
        buttons.addWidget(self.order_down)
        buttons.addStretch(1)
        stack_row = QHBoxLayout()
        stack_row.addWidget(self.stack_list, 1)
        stack_row.addLayout(buttons)
        self.stack_holder = QWidget()
        self.stack_holder.setLayout(stack_row)
        stack_row.setContentsMargins(0, 0, 0, 0)
        card.body.addWidget(self.stack_holder)
        self.stack_holder.setVisible(False)
        self.order_chip = C.ToggleChip(
            "Above land && ocean fills", False,
            "The Map tab's Fill land and Fill ocean cover what is under them. On: this "
            "layer is drawn over the fills. Off: the fills cover it.")
        self.order_chip.toggled.connect(lambda on: self._set("above_fill", bool(on)))
        # As wide as its words, at the left: not the card's whole width.
        from PySide6.QtGui import QFont, QFontMetrics
        font = QFont()
        font.setPixelSize(T.BUTTON_FS)
        font.setBold(True)
        try:
            need = int(QFontMetrics(font).horizontalAdvance("Above land & ocean fills")) + 34
        except Exception:                      # noqa: BLE001 - (no fonts: the checks)
            need = 220
        self.order_chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.order_chip.setFixedWidth(need)
        order_row = QHBoxLayout()
        order_row.setContentsMargins(0, 0, 0, 0)
        order_row.addWidget(self.order_chip)
        order_row.addStretch(1)
        card.body.addLayout(order_row)
        card.body.addWidget(C.label(
            "The fills only matter when land or ocean is filled on the Map tab. "
            "On top of arrows, a layer covers the coastlines too.", T.LABEL_SMALL, wrap=True))
        self.col.addWidget(card)

    # ======================================================================
    # The edge of the data: cyclic or not
    # ======================================================================
    def _build_cyclic(self):
        C, T = self.C, self.T
        card = C.Card("Edge of the data")
        self.cyclic_seg = C.Segmented(
            [("Auto", "auto"), ("Join", "on"), ("Leave open", "off")], "auto", height=30,
            tips=["Join the two edges when the data goes all the way round the globe",
                  "Always join the last column (or the easternmost points) to the first, "
                  "closing the gap at the edge of the data",
                  "Never join: a gap where the data's two ends meet (between its last "
                  "column and its first, wherever that is on the map), for a regional "
                  "field, or to see where the data ends"])
        self.cyclic_seg.changed.connect(lambda v: self._set("cyclic", v))
        card.body.addWidget(self.cyclic_seg)
        self.cyclic_note = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.cyclic_note)
        self.col.addWidget(card)

    def _cyclic_note(self) -> str:
        setting = self.s.get("cyclic", "auto")
        cache = self.__dict__.setdefault("_cyclic_notes", {})
        if setting not in cache:
            cache[setting] = self._make_cyclic_note()
        return cache[setting]

    def _make_cyclic_note(self) -> str:
        d = self.data
        if d is None:
            return ""
        grid = {"regular": "a regular latitude-longitude grid",
                "curvilinear": "a curvilinear grid (2-D latitude and longitude)",
                "unstructured": "an unstructured mesh"}.get(d.grid, "this grid")
        probe = mr.LayerData(d.index, d.kind, d.name, d.lon, d.lat, z=d.z, grid=d.grid,
                             settings={"cyclic": self.s.get("cyclic", "auto")})
        try:
            joined = mr.is_cyclic(probe)
        except Exception:                      # noqa: BLE001 - a hint only
            return f"The data is on {grid}."
        how = {"regular": "the first column is repeated after the last",
               "curvilinear": "a column of cells joins the last column to the first",
               "unstructured": "points near one edge are copied across before the "
                               "triangles are made"}.get(d.grid, "")
        state = f"joined ({how})" if joined else "left open"
        note = f"The data is on {grid}. Its edges are {state}."
        if d.grid == "curvilinear" and joined:
            from esdtools.core import mesh
            k = mesh.halo_columns(d.lon, d.lat)
            if k:
                note += (f" The last {k} column{'s' if k > 1 else ''} repeat the first "
                         f"(a model's halo), so {'they are' if k > 1 else 'it is'} left out.")
        return note

    # ======================================================================
    # Sync: every control shows self.s, without emitting
    # ======================================================================
    def _sync(self):
        self.show_changes()                    # (settings put back: the counts too)
        self._syncing = True
        try:
            s = self.s
            if hasattr(self, "range_seg"):
                self._sync_range(s)
            if hasattr(self, "cmap_combo"):
                self._sync_cmap(s)
            if hasattr(self, "hatch_chip"):
                self._sync_hatch(s)
            if hasattr(self, "sig_chip"):
                self._sync_significance(s)
            if hasattr(self, "horiz_chip"):
                self._sync_colorbar(s)
            if hasattr(self, "alpha_field"):
                self.alpha_field.set_value(float(s.get("alpha", 1.0)))
            if hasattr(self, "width_field"):
                self._sync_lines(s)
            if hasattr(self, "line_swatch"):
                self._sync_line(s)
            if hasattr(self, "vstyle_seg"):
                self._sync_vector(s)
            if hasattr(self, "legend_edit"):
                for edit, key in self._legend_edits():
                    if not edit.hasFocus():
                        edit.setText(str(s.get(key) or ""))
            if hasattr(self, "order_chip"):
                self.order_chip.set_checked_silent(bool(s.get("above_fill")))
            if hasattr(self, "layer_order_seg"):
                self.layer_order_seg.set_value(s.get("draw_order") or "auto")
                self.show_stack()
            if hasattr(self, "cyclic_seg"):
                self.cyclic_seg.set_value(s.get("cyclic", "auto"))
                note = self._cyclic_note()
                self.cyclic_note.setText(note)
                self.cyclic_note.setVisible(bool(note))
        finally:
            self._syncing = False


def _kept_for_later(name: str):
    """LayerPanel.`name`, kept (the last call) until the cards are built."""
    method = getattr(LayerPanel, name)

    def call(self, *args, **kwargs):
        if not self.is_built():
            self._pending.pop(name, None)
            self._pending[name] = (args, kwargs)
            return None
        return method(self, *args, **kwargs)
    call.__name__, call.__doc__ = method.__name__, method.__doc__
    return call


for _name in LayerPanel.DEFERRED:
    setattr(LayerPanel, _name, _kept_for_later(_name))
