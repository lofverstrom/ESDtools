"""
mode_splice.py  (Colormap Studio; part of what was modes.py)

Splice: fractions of several colormaps end to end (SpliceRow, SpliceMode).
"""
from __future__ import annotations

import _kit  # noqa: F401  (finds Plot Studio's shared kit)
from esdtools.ui import palette as _palette
from typing import List, Optional
from PySide6.QtCore import Qt, Signal, QMimeData, QByteArray, QPoint
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QScrollArea, QFrame,
    QSlider, QToolButton,
)
from PySide6.QtGui import QDrag
import cmap_utils as cu
from widgets import (
    PercentRuler, RangeTrack, ReverseToggle, ghost_qss, REVERSE_LABEL, CmapComboBox,
    link_slider_and_field, picker_names, sync_category_items, style_combo_popup, DragHandle,
    MIME_ROW_MOVE, encode_move, decode_move, card_shadow, FoldRow,
)
from mode_common import (
    CARD_STYLE, CMAP_ICON_W, DEFAULT_RESOLUTION, LOCKED_GLYPH, RESOLUTION_MAX, RESOLUTION_MIN,
    SPLICE_DEFAULT_CMAPS, UI_ADD_BUTTON, UI_COMBO_STYLE, UI_CTRL_H, UI_DANGER_BUTTON, UI_FS,
    UI_LABEL, UI_UNDO_BUTTON, UNLOCKED_GLYPH, WEIGHT_MAX, WEIGHT_MIN, _danger_button,
    _field_label, _flex_width, _number_field, _selected_source, _source_combo, _title_row,
)

# The colors of its surface: dark, or the theme's (Settings > Appearance).
_pal, _hover = _palette.surface()


# ---------------------------------------------------------------------------
# Mode 1 — Splice
# ---------------------------------------------------------------------------
class SpliceRow(QFrame):
    weightChanged = Signal(int)   # the user moved this weight
    lockChanged = Signal(bool)    # the user locked or unlocked this weight
    removed = Signal(object)
    changed = Signal()
    moveRequested = Signal(object, int)   # target row, source row index

    #: Card outline while a dragged card hovers over this one.
    DROP_STYLE = CARD_STYLE + f"""
QFrame#card {{ border: 2px dashed {_pal('#7F77DD')}; background: {_pal('#24232E')}; }}
"""

    def __init__(self, cmap_name: str, category: Optional[str] = None,
                 source: Optional[str] = None, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setStyleSheet(CARD_STYLE)
        card_shadow(self)
        self.cmap_name = cmap_name
        self.reversed_ = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 10, 16, 10)
        outer.setSpacing(7)

        # --- top row: category filter -> colormap picker -------------------
        # A FoldRow: Reverse goes under the pickers when the card is narrow.
        self.top_fold = FoldRow()
        top = self.top_row = self.top_fold.first

        self.source_key = source or cu.source_of_colormap(cmap_name)
        start_cat = category or cu.category_of(cmap_name)

        #: Position in the splice list; kept current by SpliceMode.
        self.row_index = -1
        self.drag_group = ""
        self.setAcceptDrops(True)

        self.handle = DragHandle()
        self.handle.dragStarted.connect(self._start_drag)
        top.addWidget(self.handle)

        self.source_combo = _source_combo(self.source_key, width=150)
        self.source_combo.setToolTip(
            "Which package the colormaps come from. Packages you don't have "
            "installed are greyed out."
        )

        self.cat_combo = QComboBox()
        self.cat_combo.addItems(cu.category_names())
        self.cat_combo.setCurrentText(start_cat)
        self.cat_combo.setFixedHeight(UI_CTRL_H)
        _flex_width(self.cat_combo, 175, 110)
        self.cat_combo.setStyleSheet(UI_COMBO_STYLE)
        style_combo_popup(self.cat_combo)

        self.name_combo = CmapComboBox(icon_width=CMAP_ICON_W, icon_height=14)
        self.name_combo.setFixedHeight(UI_CTRL_H)
        _flex_width(self.name_combo, 230, 130)
        self.name_combo.setStyleSheet(UI_COMBO_STYLE)

        self.remove_btn = remove_btn = _danger_button("Remove", width=96)
        self.reverse_toggle = ReverseToggle(height=UI_CTRL_H, font_size=UI_FS)

        # Three dropdowns plus reverse and remove on one line would set a floor
        # on the window width (see README). Pickers on top, actions below.
        top.addWidget(_field_label("Source"))
        top.addWidget(self.source_combo)
        top.addSpacing(6)
        top.addWidget(_field_label("Category"))
        top.addWidget(self.cat_combo)
        top.addSpacing(6)
        top.addWidget(_field_label("Colormap"))
        top.addWidget(self.name_combo)
        # Reverse in the card's top-right corner, the same corner every tab
        # puts it in. It swapped places with Remove, which was sitting at the
        # end of the row of pickers — the row you use to set the card up.
        self.top_fold.second.addWidget(self.reverse_toggle)
        outer.addWidget(self.top_fold)

        self._populate_names(cmap_name)

        self.track = RangeTrack(self._colors())
        self.track.setMinimumHeight(40)
        outer.addWidget(self.track)
        # Under the handles, because this row is where you say "take 20% to
        # 60% of this colormap" and the handles alone only show it as a
        # proportion of the card.
        self.track_ruler = PercentRuler(height=18)
        # Inset as the bar is (room for the handles at its ends).
        self.track_ruler.set_inset(RangeTrack.INSET, RangeTrack.INSET)
        self.track_ruler.setToolTip(
            "Distance along the source colormap. The two handles above pick "
            "the slice of it this card contributes."
        )
        outer.addWidget(self.track_ruler)

        bottom = self.bottom_row = QHBoxLayout()
        bottom.setSpacing(10)
        # Remove at the far left of the bottom row, with the whole card
        # between it and the Weight controls on the right. Same treatment as
        # Clear all on the scratch tab: a button that deletes a colormap wants
        # distance from the slider you drag, not the seat beside it.
        bottom.addWidget(remove_btn)
        bottom.addSpacing(6)
        self.range_label = QLabel(self._range_text())
        self.range_label.setStyleSheet(UI_LABEL)
        bottom.addWidget(self.range_label)
        bottom.addStretch()
        bottom.addWidget(_field_label("Weight"))
        self.weight_slider = QSlider(Qt.Horizontal)
        self.weight_slider.setRange(WEIGHT_MIN, WEIGHT_MAX)
        self.weight_slider.setValue(50)
        _flex_width(self.weight_slider, 150, 90)
        bottom.addWidget(self.weight_slider)

        # Type an exact percentage instead of hunting for it with the slider.
        self.weight_edit = _number_field(
            50, WEIGHT_MIN, WEIGHT_MAX, suffix="%", width=66,
            tooltip="This colormap's share of the bar. The weights add up to 100%: "
                    "changing one shares the rest among the others, in proportion. "
                    "Type a value and press Enter",
        )
        bottom.addWidget(self.weight_edit)
        # Lock: hold this weight while the others move. With three or more
        # colormaps, lock one at 30% and the rest share the other 70% — moving
        # one of them then only trades with the unlocked ones.
        self.lock_btn = QToolButton()
        self.lock_btn.setCheckable(True)
        self.lock_btn.setFixedSize(UI_CTRL_H + 4, UI_CTRL_H)
        self.lock_btn.setCursor(Qt.PointingHandCursor)
        self.lock_btn.toggled.connect(self._on_lock)
        bottom.addWidget(self.lock_btn)
        self._show_lock(False)
        outer.addLayout(bottom)

        # wiring
        self.name_combo.currentTextChanged.connect(self._on_name_changed)
        self.cat_combo.currentTextChanged.connect(self._on_category_changed)
        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        self.reverse_toggle.toggledState.connect(self._on_reverse)
        self.track.rangeChanged.connect(self._on_range_changed)
        self.weight_slider.setToolTip(self.weight_edit.toolTip())
        link_slider_and_field(self.weight_slider, self.weight_edit, self._on_weight)
        remove_btn.clicked.connect(lambda: self.removed.emit(self))

    def _colors(self) -> List[str]:
        rgba = cu.sample_colormap(self.cmap_name, 64, 0.0, 1.0, self.reversed_)
        return [cu.hex_from_rgba(c) for c in rgba]

    def _range_text(self) -> str:
        vmin, vmax = self.track.values() if hasattr(self, "track") else (0.0, 1.0)
        suffix = " (reversed)" if self.reversed_ else ""
        return f"{vmin:.2f} \u2013 {vmax:.2f}{suffix}"

    def _on_name_changed(self, name: str):
        if not name:
            return
        self.cmap_name = name
        self.track.set_colors(self._colors())
        self.changed.emit()

    #: Which studio colormap this tab publishes, and therefore must never
    #: offer itself as a source.
    STUDIO_KEY = "splice"

    def _available_names(self) -> List[str]:
        """Names for the current source, narrowed by category: matplotlib's
        own (its built-ins only), or the color-blind safe ones (any source)."""
        return picker_names(self.cat_combo, self.source_key, exclude=self.STUDIO_KEY)

    def _populate_names(self, prefer: Optional[str] = None):
        """Refill the colormap dropdown; keep `prefer` selected if it's there."""
        names = self._available_names()
        if not names:                       # empty source: fall back to matplotlib
            self.source_key = cu.MATPLOTLIB_SOURCE
            names = cu.all_colormap_names()
        keep = prefer if prefer in names else None
        selected = self.name_combo.set_names(names, keep)
        if selected:
            self.cmap_name = selected
        # matplotlib's categories for its own maps; "Color-blind safe" for all.
        sync_category_items(self.cat_combo, self.source_key)
        return selected

    def refresh_sources(self):
        """Re-read this row's colormap list, for when the tab comes back.

        The other tabs have been publishing while this one was hidden, so
        both the list of this project's colormaps and the swatches beside
        them may be out of date. The current selection is kept if it is
        still there.

        Note the two combos: on a splice row `source_combo` is the *package*
        picker and `name_combo` holds the colormaps — the reverse of the
        naming on Rebalance and Discretize, which is worth knowing before
        editing either.
        """
        if self.source_key == cu.STUDIO_SOURCE:
            self._populate_names(prefer=self.cmap_name)
        self.name_combo.refresh_studio_icons()

    def _on_source_changed(self, _index: int):
        """Switch packages: repopulate the colormap list from the new source."""
        key = _selected_source(self.source_combo)
        if key == self.source_key:
            return
        self.source_key = key
        before = self.cmap_name
        self._populate_names(prefer=before)
        if self.cmap_name != before:
            self.track.set_colors(self._colors())
        self.changed.emit()

    def _on_category_changed(self, _category: str):
        """Restrict the colormap dropdown to the chosen matplotlib category."""
        before = self.cmap_name
        self._populate_names(prefer=before)
        if self.cmap_name != before:
            self.track.set_colors(self._colors())
        self.changed.emit()

    def _on_reverse(self, checked: bool):
        self.reversed_ = checked
        self.name_combo.set_reversed(checked)
        self.track.set_colors(self._colors())
        self.range_label.setText(self._range_text())
        self.changed.emit()

    def _on_range_changed(self, _vmin: float, _vmax: float):
        self.range_label.setText(self._range_text())
        self.changed.emit()

    # -- drag to reorder ----------------------------------------------------
    def _start_drag(self):
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(MIME_ROW_MOVE, QByteArray(encode_move(self.drag_group,
                                                           self.row_index)))
        drag.setMimeData(mime)
        # A picture of the actual card, so you can see what you're moving.
        pixmap = self.grab()
        if pixmap.width() > 420:
            pixmap = pixmap.scaledToWidth(420, Qt.SmoothTransformation)
        drag.setPixmap(pixmap)
        drag.setHotSpot(QPoint(24, pixmap.height() // 2))
        drag.exec(Qt.MoveAction)

    def _row_source(self, mime) -> Optional[int]:
        if not mime.hasFormat(MIME_ROW_MOVE):
            return None
        decoded = decode_move(mime.data(MIME_ROW_MOVE))
        if not decoded:
            return None
        group, index = decoded
        return index if group == self.drag_group and self.drag_group else None

    def _set_drop_highlight(self, on: bool):
        self.setStyleSheet(self.DROP_STYLE if on else CARD_STYLE)

    def dragEnterEvent(self, event):
        if self._row_source(event.mimeData()) is not None:
            self._set_drop_highlight(True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._set_drop_highlight(False)

    def dropEvent(self, event):
        self._set_drop_highlight(False)
        source = self._row_source(event.mimeData())
        if source is None:
            return
        event.acceptProposedAction()
        # Emit last: the handler re-orders the layout underneath us.
        if source != self.row_index:
            self.moveRequested.emit(self, source)

    def state(self) -> dict:
        """Everything needed to rebuild this row exactly (for undo)."""
        vmin, vmax = self.track.values()
        return {
            "cmap_name": self.cmap_name,
            "source": self.source_key,
            "category": self.cat_combo.currentText(),
            "reversed": self.reversed_,
            "vmin": vmin,
            "vmax": vmax,
            "weight": self.weight_slider.value(),
            "locked": self.is_locked(),
        }

    def _on_weight(self, value: int):
        self.weightChanged.emit(int(value))
        self.changed.emit()

    # -- lock -------------------------------------------------------------------
    def is_locked(self) -> bool:
        return bool(self.lock_btn.isChecked())

    def set_locked(self, on: bool):
        """Lock or unlock without telling anyone (used when restoring)."""
        blocked = self.lock_btn.blockSignals(True)
        self.lock_btn.setChecked(bool(on))
        self.lock_btn.blockSignals(blocked)
        self._show_lock(bool(on))

    def _on_lock(self, on: bool):
        self._show_lock(bool(on))
        self.lockChanged.emit(bool(on))

    def _show_lock(self, on: bool):
        self.lock_btn.setText(LOCKED_GLYPH if on else UNLOCKED_GLYPH)
        self.lock_btn.setStyleSheet(ghost_qss("QToolButton", UI_FS, checked=on, pad_x=4))
        self.lock_btn.setToolTip(
            "Locked: this weight stays put while you move the others. "
            "Click to unlock." if on else
            "Lock this weight, so moving the others leaves it alone and only "
            "the unlocked colormaps share what is left.")

    def set_weight_movable(self, movable: bool, why: str = ""):
        """A locked weight, or the only unlocked one (nothing to trade with),
        can't be moved: its slider and field are greyed out."""
        for w in (self.weight_slider, self.weight_edit):
            w.setEnabled(movable)
        tip = self.weight_edit.toolTip() if movable or not why else why
        self.weight_slider.setToolTip(tip)

    def weight(self) -> int:
        return int(self.weight_slider.value())

    def set_weight(self, value: int):
        """Set the weight without telling anyone (the others are being
        rebalanced to fit)."""
        self.weight_slider.blockSignals(True)
        self.weight_slider.setValue(int(value))
        self.weight_slider.blockSignals(False)
        self.weight_edit.set_value(int(value))

    def apply_state(self, state: dict):
        """Restore a state() snapshot onto a freshly built row."""
        self.reverse_toggle.setChecked(bool(state.get("reversed")))
        self.track.set_values(state.get("vmin", 0.0), state.get("vmax", 1.0))
        self.range_label.setText(self._range_text())
        weight = int(state.get("weight", 50))
        self.weight_slider.setValue(weight)
        self.weight_edit.set_value(weight)
        self.set_locked(bool(state.get("locked", False)))

    def set_remove_enabled(self, enabled: bool):
        self.remove_btn.setEnabled(enabled)
        self.remove_btn.setCursor(Qt.PointingHandCursor if enabled else Qt.ArrowCursor)
        self.remove_btn.setToolTip(
            "Remove this colormap from the splice. Undo (Ctrl+Z) brings it back."
            if enabled else "Keep at least one colormap"
        )
        # Destructive colouring, like Clear all and Reset colors: it takes a
        # whole colormap out of the splice. Softer case than those two — this
        # one is undoable, which the tooltip says — but it is still the button
        # on the card that throws work away. UI_DANGER_BUTTON already carries
        # its own :disabled rule, so the one-off override is gone.
        self.remove_btn.setStyleSheet(UI_DANGER_BUTTON)

    def to_segment(self) -> cu.SpliceSegment:
        vmin, vmax = self.track.values()
        return cu.SpliceSegment(
            cmap_name=self.cmap_name,
            vmin=vmin,
            vmax=vmax,
            reversed_=self.reversed_,
            weight=self.weight_slider.value() / 100.0,
        )


class SpliceMode(QWidget):
    #: What this tab publishes to the studio registry. The same key as
    #: SpliceRow.STUDIO_KEY — the page publishes it, the rows must not offer
    #: it back.
    STUDIO_KEY = "splice"

    colormapChanged = Signal(list)  # list of hex colors
    #: Undo/redo availability changed — lets the window re-gate its buttons.
    historyChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        # Tighter than the other tabs: every pixel here is one the list of
        # colormaps (and "Add colormap" under it) can use before scrolling.
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 14)
        root.setSpacing(10)

        self.resolution = DEFAULT_RESOLUTION

        # Title and what it does on one line, as the other tabs (no row to
        # scroll past).
        root.addLayout(_title_row(
            "Splice",
            "Pick colormaps, drag the handles to keep part of each, and set each "
            "one's share."))

        # Seam smoothing across the joins.
        blend_row = QHBoxLayout()
        blend_row.setSpacing(8)
        blend_row.addWidget(_field_label("Smooth joins"))
        self.blend_slider = QSlider(Qt.Horizontal)
        self.blend_slider.setRange(cu.BLEND_MIN, cu.BLEND_MAX)
        self.blend_slider.setValue(cu.DEFAULT_BLEND)
        _flex_width(self.blend_slider, 200, 110)
        blend_row.addWidget(self.blend_slider)
        self.blend_field = _number_field(
            cu.DEFAULT_BLEND, cu.BLEND_MIN, cu.BLEND_MAX, suffix="%", width=66,
            tooltip="How much of each join to cross-fade, as a share of the "
                    "shorter of the two colormaps meeting there. 0% butts them "
                    "together; higher values ease the transition.",
        )
        blend_row.addWidget(self.blend_field)
        self.blend_hint = QLabel("hard joins")
        self.blend_hint.setStyleSheet(UI_LABEL)
        blend_row.addWidget(self.blend_hint)
        blend_row.addStretch()

        # Flips the finished colormap end to end — distinct from the per-row
        # Reverse, which only flips that one segment in place.
        self.global_reverse_toggle = ReverseToggle(height=UI_CTRL_H, font_size=UI_FS)
        self.global_reverse_toggle.setText(REVERSE_LABEL + " whole colormap")
        self.global_reverse_toggle.setToolTip(
            "Flip the finished colormap end to end. The per-colormap Reverse "
            "below flips just that segment, leaving its position alone."
        )
        blend_row.addWidget(self.global_reverse_toggle)
        root.addLayout(blend_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        # Never sideways: the cards fold their rows to fit instead.
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        self.rows_layout = QVBoxLayout(inner)
        self.rows_layout.setContentsMargins(0, 0, 6, 0)
        self.rows_layout.setSpacing(8)

        # The footer lives inside the scrolling list, directly below the last
        # colormap card, so "Add colormap" reads as "append one here".
        self.footer = QWidget()
        footer_layout = QHBoxLayout(self.footer)
        footer_layout.setContentsMargins(0, 0, 0, 0)
        footer_layout.setSpacing(10)

        self.add_btn = QPushButton("+   Add colormap")
        self.add_btn.setStyleSheet(UI_ADD_BUTTON)
        self.add_btn.setFixedHeight(40)
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.clicked.connect(self._on_add_clicked)
        footer_layout.addWidget(self.add_btn, 1)

        # Only appears once there is something to bring back.
        self.undo_btn = QPushButton("↩  Undo remove")
        self.undo_btn.setStyleSheet(UI_UNDO_BUTTON)
        self.undo_btn.setFixedHeight(40)
        self.undo_btn.setCursor(Qt.PointingHandCursor)
        self.undo_btn.clicked.connect(self.undo_remove)
        self.undo_btn.setVisible(False)
        footer_layout.addWidget(self.undo_btn)

        self.rows_layout.addWidget(self.footer)
        self.rows_layout.addStretch()

        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        self.rows: List[SpliceRow] = []
        self.current_colors: List[str] = []
        #: Identifies this list so a card dragged from elsewhere is ignored.
        self._drag_group = f"splice-{id(self)}"
        self.blend_pct = cu.DEFAULT_BLEND
        self.global_reversed = False
        # Single-step undo/redo: the last removed row's state and where it
        # sat. _last_removed is what undo would put back; _redo_removed is
        # what redo would take out again.
        self._last_removed: Optional[tuple] = None
        self._redo_removed: Optional[tuple] = None
        link_slider_and_field(self.blend_slider, self.blend_field,
                              self._on_blend_changed)
        self.global_reverse_toggle.toggledState.connect(self._on_global_reverse)
        self.add_row(SPLICE_DEFAULT_CMAPS[0])
        self.add_row(SPLICE_DEFAULT_CMAPS[1])

    # -- row management -----------------------------------------------------
    def _on_add_clicked(self):
        """Adding a colormap by hand is a new action, so it drops the redo."""
        self._redo_removed = None
        self.add_row()
        self.historyChanged.emit()

    def add_row(self, name: Optional[str] = None, state: Optional[dict] = None,
                index: Optional[int] = None):
        """Append a colormap row, or reinsert one from a state() snapshot."""
        if state is not None:
            row = SpliceRow(state.get("cmap_name", "viridis"), state.get("category"),
                            state.get("source"))
            row.apply_state(state)
        else:
            # "RdBu_r": RdBu with the row's Reverse on (the lists have no "_r" names).
            flip = bool(name) and name.endswith("_r") \
                and name[:-2] in cu.all_colormap_names()
            row = SpliceRow((name[:-2] if flip else name) or cu.all_colormap_names()[0])
            if flip:
                row.reverse_toggle.setChecked(True)
        row.removed.connect(self.remove_row)
        row.changed.connect(self._recompute)
        row.weightChanged.connect(lambda v, r=row: self._on_weight(r, v))
        row.lockChanged.connect(lambda _on: self._update_weight_locks())
        row.moveRequested.connect(self._on_row_move)
        row.drag_group = self._drag_group

        # Rows occupy layout slots 0..n-1; the footer and stretch follow, so a
        # row index doubles as its layout index.
        pos = len(self.rows) if index is None else max(0, min(index, len(self.rows)))
        self.rows.insert(pos, row)
        self.rows_layout.insertWidget(pos, row)
        if not getattr(self, "_loading", False):
            # A new colormap gets an even share (one put back gets its old
            # weight); the others make room in proportion.
            want = row.weight() if state is not None else round(100 / len(self.rows))
            self._set_weights(cu.rebalance(self._weights(), pos, want,
                                           WEIGHT_MIN, 100, locked=self._locked()))
        self._reindex_rows()
        self._update_remove_state()
        self._update_weight_locks()
        self._recompute()

    # -- weights: always adding up to 100 % ------------------------------------
    def _weights(self) -> List[int]:
        return [row.weight() for row in self.rows]

    def _set_weights(self, weights: List[int]):
        for row, w in zip(self.rows, weights, strict=False):
            if row.weight() != w or row.weight_edit.value() != w:
                row.set_weight(w)

    def _locked(self) -> set:
        """Indices of the rows whose weight is locked."""
        return {i for i, row in enumerate(self.rows) if row.is_locked()}

    def _update_weight_locks(self):
        """Grey out the weights that can't move: the locked ones, and an
        unlocked one with no other unlocked weight to trade with."""
        free = [row for row in self.rows if not row.is_locked()]
        for row in self.rows:
            if row.is_locked():
                row.set_weight_movable(False, "Locked — unlock it to change it")
            elif len(free) < 2:
                row.set_weight_movable(
                    False, "Every other weight is locked, so there is nothing for "
                           "this one to trade with — unlock one to change it")
            else:
                row.set_weight_movable(True)

    def _on_weight(self, row: "SpliceRow", value: int):
        """One weight moved: the unlocked others share the rest (row.changed
        redraws); locked weights stay as they are."""
        if row not in self.rows:
            return
        index = self.rows.index(row)
        weights = cu.rebalance(self._weights(), index, value, WEIGHT_MIN, 100,
                               locked=self._locked())
        if weights[index] != value:        # asked for more than there is room for
            row.set_weight(weights[index])
        self._set_weights(weights)

    def _reindex_rows(self):
        """Keep every card's row_index matching its position in the list."""
        for i, row in enumerate(self.rows):
            row.row_index = i

    def _on_row_move(self, target: SpliceRow, source_index: int):
        """Drag-and-drop reorder: move the dragged card into the target's slot."""
        if target not in self.rows:
            return
        dst = self.rows.index(target)
        n = len(self.rows)
        if not (0 <= source_index < n) or source_index == dst:
            return

        row = self.rows.pop(source_index)
        self.rows.insert(dst, row)
        # Re-seat the widgets so the layout matches the new order.
        for widget in self.rows:
            self.rows_layout.removeWidget(widget)
        for i, widget in enumerate(self.rows):
            self.rows_layout.insertWidget(i, widget)
        self._reindex_rows()
        self._recompute()

    def remove_row(self, row: SpliceRow):
        if len(self.rows) <= 1:
            return
        index = self.rows.index(row)
        self._last_removed = (index, row.state())  # replaces any older undo
        # A fresh remove invalidates any pending redo, the usual rule: you
        # cannot redo your way back into a branch you have stepped off.
        # redo_remove clears this itself before calling, so its own call here
        # is harmless.
        self._redo_removed = None
        self.rows.remove(row)
        self.rows_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        # The unlocked others grow to fill its share, in proportion.
        self._set_weights(cu.normalize_weights(self._weights(), WEIGHT_MIN, 100,
                                               locked=self._locked()))
        self._reindex_rows()
        self._update_remove_state()
        self._update_weight_locks()
        self._update_undo_button()
        self.historyChanged.emit()
        self._recompute()

    # -- undo / redo --------------------------------------------------------
    # One step each way, and they are exact inverses: undo puts the removed
    # colormap back at its old index, redo takes that same one out again.
    def can_undo(self) -> bool:
        return self._last_removed is not None

    def can_redo(self) -> bool:
        return self._redo_removed is not None

    def undo_label(self) -> str:
        return self._last_removed[1].get("cmap_name", "") if self._last_removed else ""

    def redo_label(self) -> str:
        return self._redo_removed[1].get("cmap_name", "") if self._redo_removed else ""

    def undo_remove(self):
        """Put the most recently removed colormap back where it was."""
        if self._last_removed is None:
            return
        index, state = self._last_removed
        self._last_removed = None
        # Hand the same snapshot to redo, so redoing removes exactly this row
        # rather than whatever now happens to sit at that index.
        self._redo_removed = (index, state)
        self.add_row(state=state, index=index)
        self._update_undo_button()
        self.historyChanged.emit()

    def redo_remove(self):
        """Take the restored colormap out again."""
        if self._redo_removed is None:
            return
        index, _state = self._redo_removed
        self._redo_removed = None
        if len(self.rows) <= 1 or not (0 <= index < len(self.rows)):
            self.historyChanged.emit()
            return
        # remove_row refills the undo slot, so undo -> redo -> undo works.
        self.remove_row(self.rows[index])

    # -- project state ------------------------------------------------------
    def project_state(self) -> dict:
        """The recipe, not the result — enough to carry on editing later."""
        return {
            "rows": [row.state() for row in self.rows],
            "blend_pct": self.blend_pct,
            "global_reversed": self.global_reversed,
            "resolution": self.resolution,
        }

    def load_project_state(self, data: dict):
        rows = [r for r in data.get("rows", []) if isinstance(r, dict)]
        if not rows:
            return
        for row in list(self.rows):
            self.rows.remove(row)
            self.rows_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._last_removed = None
        self._redo_removed = None
        self._loading = True
        try:
            for state in rows:
                self.add_row(state=state)
        finally:
            self._loading = False
        # Older projects saved weights that needn't add up to 100: keep
        # their proportions.
        self._set_weights(cu.normalize_weights(self._weights(), WEIGHT_MIN, 100,
                                               locked=self._locked()))
        self._update_weight_locks()
        self.set_blend(int(data.get("blend_pct", cu.DEFAULT_BLEND)))
        self.set_global_reversed(bool(data.get("global_reversed", False)))
        self.set_resolution(int(data.get("resolution", DEFAULT_RESOLUTION)))
        self._update_undo_button()
        self.historyChanged.emit()

    def _update_undo_button(self):
        can = self.can_undo()
        self.undo_btn.setVisible(can)
        if can:
            name = self.undo_label()
            self.undo_btn.setText(f"↩  Undo remove ({name})")
            self.undo_btn.setToolTip(f"Bring back “{name}”")

    def _update_remove_state(self):
        """A single remaining colormap can't be removed — show that."""
        only_one = len(self.rows) <= 1
        for row in self.rows:
            row.set_remove_enabled(not only_one)

    # -- seam smoothing -----------------------------------------------------
    def _on_blend_changed(self, value: int):
        self.blend_pct = value
        self.blend_hint.setText("hard joins" if value == 0 else "cross-faded")
        self._recompute()

    def set_blend(self, pct: int):
        """Set the join blend programmatically (drives slider + field)."""
        self.blend_slider.setValue(max(cu.BLEND_MIN, min(cu.BLEND_MAX, int(pct))))

    # -- global reverse -----------------------------------------------------
    def _on_global_reverse(self, checked: bool):
        self.global_reversed = checked
        self._recompute()

    def set_global_reversed(self, reversed_: bool):
        self.global_reverse_toggle.setChecked(bool(reversed_))

    # -- output -------------------------------------------------------------
    def set_resolution(self, n: int):
        """Number of colors sampled from the spliced result (matplotlib's N)."""
        n = max(RESOLUTION_MIN, min(RESOLUTION_MAX, int(n)))
        if n == self.resolution:
            return
        self.resolution = n
        self._recompute()

    def _recompute(self):
        if not self.rows:
            return
        n = self.resolution
        segments = [r.to_segment() for r in self.rows]
        cmap = cu.build_spliced_colormap(segments, n=n, blend_pct=self.blend_pct)
        colors = [cu.hex_from_rgba(cmap(i / (n - 1))) for i in range(n)]
        if self.global_reversed:
            # Reverse the finished list: the blend is already baked in, so the
            # seams stay exactly as smooth as they were.
            colors = colors[::-1]
        self.current_colors = colors
        self.colormapChanged.emit(colors)

    def emit_current(self):
        """Re-broadcast the current colormap (used to seed the live preview)."""
        self._recompute()

    def preview_marks(self) -> List[float]:
        """Where the joins between cards fall, as fractions of the finished bar.

        The seams are the one thing about a splice you cannot read off the
        result: the colors either side of a well-blended join look continuous,
        which is the point, and then there is no way to tell where 'the first
        colormap' stopped. These are drawn on the preview dock's ruler.
        """
        weights = [max(r.weight_slider.value(), 1) for r in self.rows]
        total = sum(weights)
        if len(weights) < 2 or total <= 0:
            return []
        marks, running = [], 0
        for weight in weights[:-1]:
            running += weight
            marks.append(running / total)
        if self.global_reversed:
            marks = [1.0 - m for m in marks]
        return sorted(marks)

    def refresh_sources(self):
        """Hand the call down to every row — each has its own picker."""
        for row in self.rows:
            row.refresh_sources()
        self._recompute()

    def reset(self):
        """Back to the two starting colormaps, no blend, no pending undo."""
        for row in list(self.rows):
            self.rows.remove(row)
            self.rows_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._last_removed = None
        self._redo_removed = None
        self._update_undo_button()
        self.historyChanged.emit()
        self.set_blend(cu.DEFAULT_BLEND)
        self.set_global_reversed(False)
        self.set_resolution(DEFAULT_RESOLUTION)
        self.add_row(SPLICE_DEFAULT_CMAPS[0])
        self.add_row(SPLICE_DEFAULT_CMAPS[1])
