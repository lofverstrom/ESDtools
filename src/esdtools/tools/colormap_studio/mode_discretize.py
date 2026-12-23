"""
mode_discretize.py  (Colormap Studio; part of what was modes.py)

Discretize and edit: one colormap made into N boxes, then edited
(DiscretizeMode).
"""
from __future__ import annotations

import _kit  # noqa: F401  (finds Plot Studio's shared kit)
from typing import List, Optional
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QSlider, QLineEdit,
    QColorDialog,
)
from PySide6.QtGui import QColor
import cmap_utils as cu
from widgets import (
    PercentRuler, ReverseToggle, ColorSwatch, ShadeGridDialog, CmapComboBox,
    link_slider_and_field, picker_names, sync_category_items, confirm,
    TYPED_COLOR_PLACEHOLDER, TYPED_COLOR_TIP, add_color_names, parse_typed_color, card_shadow,
    FoldRow,
)
from mode_common import (
    BOXES_DEFAULT, BOXES_MAX, BOXES_MIN, BoxKeysMixin, CARD_STYLE, CLEAR_TO_BLANK,
    CLEAR_TO_COLORMAP, CMAP_ICON_W, DISCRETIZE_DEFAULT_CMAP, DRAG_MOVE, DRAG_SWAP, ENDS_HOLD,
    ENDS_STRETCH, INTERPOLATE_TIP, LOCK_LABEL, LOCK_TIP, UI_COMBO_STYLE, UI_CTRL_H,
    UI_DANGER_BUTTON, UI_EDIT_STYLE, UI_FS, UI_LABEL, UI_SEGMENT_ACTIVE, UI_SEGMENT_IDLE,
    UNLOCK_ALL_LABEL, UNLOCK_ALL_TIP, UNLOCK_LABEL, _add_match_switch, _add_percent_switch,
    _combo, _danger_button, _danger_column, _field_label, _flex_width, _ghost_button,
    _number_field, _primary_button, _selected_source, _source_combo, _title_row, button_lit,
    ends_row, open_colormap_chips, selection_modifier_held, show_ends_mode,
)


# ---------------------------------------------------------------------------
# Mode 2 — Discretize and edit
# ---------------------------------------------------------------------------
class DiscretizeMode(BoxKeysMixin, QWidget):
    colormapChanged = Signal(list)

    #: Which studio colormap this tab publishes, so it is never offered
    #: itself as a source.
    STUDIO_KEY = "discretize"

    # Real class attributes, not left to hasattr(). set_clear_mode() runs
    # while the header is being built, before the edit row and the grid
    # exist, so it has to ask whether they are there yet — and hasattr is the
    # wrong way to ask: a stubbed QWidget answers to any attribute name (and
    # even in real Qt the answer is about the wrong thing). A declared None
    # is unambiguous in both.
    clear_cell_btn = None
    grid_layout = None

    def __init__(self, parent=None):
        super().__init__(parent)
        # StrongFocus so arrow keys and Backspace reach keyPressEvent. A
        # focused QLineEdit still gets them first, which is what you want
        # while typing a hex code.
        self.setFocusPolicy(Qt.StrongFocus)
        self.reversed_ = False
        self.source_name = DISCRETIZE_DEFAULT_CMAP
        # Optional[str]: a box may be blank. A blank is a deliberate hole in
        # the colormap that you then fill, so the row is no longer "whatever
        # the colormap gave us" — see _emit for what a hole means downstream.
        self.hex_colors: List[Optional[str]] = cu.discretize_colormap(self.source_name,
                                                                       BOXES_DEFAULT)
        self.init_selection()
        #: Index of the most recently inserted box, ringed in white.
        self.new_index: Optional[int] = None
        #: Identifies this row so a dragged swatch is only accepted back here.
        self._drag_group = f"discretize-{id(self)}"

        root = QVBoxLayout(self)
        # A little air, but the whole tab still without scrolling.
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        root.addLayout(_title_row(
            "Discretize and edit",
            "Split a colormap into boxes, then recolor, insert or delete boxes."))

        # A FoldRow: when the tab is too narrow for one line, the right-hand
        # group goes under the left-hand one (no sideways scrolling).
        self.picker_fold = FoldRow()
        header = self.picker_row = self.picker_fold.first

        self.source_key = cu.MATPLOTLIB_SOURCE
        header.addWidget(_field_label("Package"))
        self.package_combo = _source_combo(self.source_key, width=145)
        self.package_combo.setToolTip(
            "Which package the colormaps come from. Packages you don't have "
            "installed are greyed out."
        )
        header.addWidget(self.package_combo)

        header.addSpacing(6)
        header.addWidget(_field_label("Category"))
        # 170, not 145: "Sequential (2)" is the longest label and was being
        # elided to "Sequential (…" at the old cap.
        self.cat_combo = _combo(cu.category_names(),
                                cu.category_of(self.source_name), width=170)
        header.addWidget(self.cat_combo)

        header.addSpacing(6)
        header.addWidget(_field_label("Colormap"))
        self.source_combo = CmapComboBox(icon_width=CMAP_ICON_W, icon_height=14)
        self.source_combo.setFixedHeight(UI_CTRL_H)
        _flex_width(self.source_combo, 240, 150)
        self.source_combo.setStyleSheet(UI_COMBO_STYLE)
        header.addWidget(self.source_combo)

        # Reverse is pinned to the RIGHT of this row, not packed against the
        # colormap picker. Every tab puts it in the same corner, so it is one
        # place to look for rather than four — and a stretch is what pins it
        # there, since a packed row leaves it wherever the combos happen to
        # end.
        header = self.picker_fold.second
        # Whether Reverse takes your edits with it (on) or leaves them where
        # they are in the row (off), just left of Reverse.
        from widgets import PillSwitch
        self.mirror_points = True
        self.mirror_switch = PillSwitch(True, "On: Reverse flips your edited and locked "
                                              "boxes with the colormap. Off: they stay "
                                              "where they are and the flipped colormap "
                                              "fills the rest.")
        self.mirror_switch.toggled.connect(self._on_mirror_points)
        header.addWidget(self.mirror_switch)
        self.mirror_label = _field_label("Flip edits")
        header.addWidget(self.mirror_label)
        header.addSpacing(10)
        self.reverse_toggle = ReverseToggle(height=UI_CTRL_H, font_size=UI_FS)
        header.addWidget(self.reverse_toggle)
        root.addWidget(self.picker_fold)

        # Boxes on their own line: three dropdowns plus a slider on one row
        # would put a floor under the window's width.
        # A FoldRow: when the tab is too narrow for one line, the right-hand
        # group goes under the left-hand one (no sideways scrolling).
        self.count_fold = FoldRow()
        header = self.modes_row = self.count_fold.first
        # What a drag does, said out loud. Both behaviours are useful and
        # neither is guessable from the row itself: Move slides a color to a
        # new position and shifts the rest along, Swap exchanges two boxes and
        # leaves everything else alone. Move is the default because that is
        # what this tab has always done.
        header.addWidget(_field_label("Drag"))
        self.drag_move_btn = QPushButton("Move")
        self.drag_swap_btn = QPushButton("Swap")
        for btn, tip in (
            (self.drag_move_btn,
             "Dragging a box moves it to that position and shifts the boxes "
             "between along by one \u2014 good for resequencing a colormap"),
            (self.drag_swap_btn,
             "Dragging a box exchanges it with the one you drop on, leaving "
             "every other box where it is \u2014 good for moving one color"),
        ):
            btn.setCheckable(True)
            btn.setFixedHeight(UI_CTRL_H)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(tip)
            header.addWidget(btn)
        self.drag_move_btn.clicked.connect(lambda: self.set_drag_mode(DRAG_MOVE))
        self.drag_swap_btn.clicked.connect(lambda: self.set_drag_mode(DRAG_SWAP))
        self.set_drag_mode(DRAG_MOVE)

        # And what "clear" does, on the same principle. Clearing to the
        # colormap undoes an edit; clearing to blank punches a hole you can
        # then fill with anything, which is how you get a color into magma
        # that magma does not contain. To colormap is the default because it
        # is what this tab has always done.
        header.addSpacing(10)
        header.addWidget(_field_label("Clear"))
        self.clear_cmap_btn = QPushButton("To colormap")
        self.clear_blank_btn = QPushButton("To blank")
        for btn, tip in (
            (self.clear_cmap_btn,
             "Clearing a box puts back the shade the source colormap has at "
             "that position — it undoes your edit and leaves no hole"),
            (self.clear_blank_btn,
             "Clearing a box empties it, leaving a hole at that position "
             "while every other box stays exactly as it is. The preview "
             "interpolates across a hole until you fill it"),
        ):
            btn.setCheckable(True)
            btn.setFixedHeight(UI_CTRL_H)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(tip)
            header.addWidget(btn)
        self.clear_cmap_btn.clicked.connect(lambda: self.set_clear_mode(CLEAR_TO_COLORMAP))
        self.clear_blank_btn.clicked.connect(lambda: self.set_clear_mode(CLEAR_TO_BLANK))
        self.set_clear_mode(CLEAR_TO_COLORMAP)

        header = self.count_row = self.count_fold.second
        # Interpolate just left of the Boxes slider, as on From scratch: it
        # acts on the row as a whole.
        self.interpolate_btn = _primary_button("Interpolate", self._interpolate_blanks)
        self.interpolate_btn.setToolTip(INTERPOLATE_TIP)
        header.addWidget(self.interpolate_btn)
        header.addSpacing(8)
        header.addWidget(_field_label("Boxes"))
        self.n_slider = QSlider(Qt.Horizontal)
        self.n_slider.setRange(BOXES_MIN, BOXES_MAX)
        self.n_slider.setValue(BOXES_DEFAULT)
        _flex_width(self.n_slider, 130, 80)
        header.addWidget(self.n_slider)
        self.n_field = _number_field(
            BOXES_DEFAULT, BOXES_MIN, BOXES_MAX, width=60,
            tooltip=f"Number of boxes ({BOXES_MIN}–{BOXES_MAX}) — type one and press Enter",
        )
        header.addWidget(self.n_field)
        _add_match_switch(self, header, self.n_slider)
        root.addWidget(self.count_fold)

        # The boxes and their ruler share one card and one set of margins, so
        # the 0%-to-100% scale lines up with the row above it by construction
        # rather than by matching two sets of numbers that could drift.
        self.grid_frame = QFrame()
        self.grid_frame.setObjectName("card")
        self.grid_frame.setStyleSheet(CARD_STYLE)
        card_shadow(self.grid_frame)
        grid_outer = QVBoxLayout(self.grid_frame)
        grid_outer.setContentsMargins(12, 12, 12, 10)
        grid_outer.setSpacing(4)
        self.grid_layout = QHBoxLayout()
        self.grid_layout.setContentsMargins(0, 0, 0, 0)
        self.grid_layout.setSpacing(2)
        grid_outer.addLayout(self.grid_layout)
        self.grid_ruler = PercentRuler(values=True)
        self.grid_ruler.show_midpoint(True)
        self.grid_ruler.setToolTip(
            "Distance from the left-hand end of the colormap: labelled every "
            "10% (20% when narrow), with half-steps between. The caret marks the midpoint \u2014 "
            "the middle box when there is an odd number of them, and the join "
            "between the two middle boxes when there is an even number."
        )
        grid_outer.addWidget(self.grid_ruler)
        ends = ends_row(self)
        _add_percent_switch(self, ends)          # (the row's right-hand end)
        grid_outer.addLayout(ends)
        show_ends_mode(self)
        root.addWidget(self.grid_frame)

        edit_card = QFrame()
        edit_card.setObjectName("card")
        edit_card.setStyleSheet(CARD_STYLE)
        card_shadow(edit_card)
        edit_layout = QHBoxLayout(edit_card)
        edit_layout.setContentsMargins(14, 14, 14, 14)

        # The selected box's color chip, the same size as From scratch's, with
        # the hex code right beside it.
        self.preview_swatch = ColorSwatch()
        self.preview_swatch.setFixedSize(UI_CTRL_H, UI_CTRL_H)

        form = QVBoxLayout()
        form.setSpacing(10)
        self.edit_label = QLabel("Select a box to edit its color")
        self.edit_label.setStyleSheet(UI_LABEL)
        form.addWidget(self.edit_label)

        row = self.edit_row = QHBoxLayout()
        row.setSpacing(8)
        self.hex_input = QLineEdit()
        self.hex_input.setFixedWidth(130)
        self.hex_input.setFixedHeight(UI_CTRL_H)
        self.hex_input.setStyleSheet(UI_EDIT_STYLE)
        self.hex_input.setPlaceholderText(TYPED_COLOR_PLACEHOLDER)
        self.hex_input.setToolTip(TYPED_COLOR_TIP + " Press Enter to color the "
                                  "selected boxes.")
        add_color_names(self.hex_input)
        self.pick_btn = _ghost_button("Pick color\u2026", self._on_pick_color)
        self.clear_cell_btn = _ghost_button("Clear color", self._clear_cell)
        self.clear_cell_btn.setToolTip(
            "Put this box back to the color the source colormap has at its "
            "position, discarding your edit to it. Backspace does the same. "
            "A box here can't be empty \u2014 the row is a colormap."
        )
        self.grid_btn = _ghost_button("Color grid\u2026", self._on_pick_from_grid)
        self.grid_btn.setToolTip(
            "Pick from the same tint/shade grids as the 'from scratch' tab. "
            "Opens on the family closest to the current color."
        )
        self.insert_before_btn = _ghost_button("\u2190  Before", self._on_insert_before)
        self.insert_after_btn = _ghost_button("After  \u2192", self._on_insert_after)
        self.duplicate_btn = _ghost_button("\u29c9 Duplicate", self._on_duplicate)
        self.delete_btn = _ghost_button("Delete box", self._on_delete_box)
        self.delete_btn.setToolTip(
            "Remove the selected boxes from the row. Shift-click to "
            "select a range first; it stops at the two-box floor."
        )
        self.duplicate_btn.setToolTip(
            "Insert a copy of the selected color beside it \u2014 widens that "
            "band without changing the colors on either side"
        )
        self.insert_before_btn.setToolTip(
            "Add a box to the left of the selected one, colored halfway to its "
            "left neighbour (at the left edge it copies the first box)"
        )
        self.insert_after_btn.setToolTip(
            "Add a box to the right of the selected one, colored halfway to its "
            "right neighbour (at the right edge it copies the last box)"
        )
        # Two lines, not one. Seven incompressible buttons in a row set a floor
        # under the window's width — the same trap the box slider fell into —
        # and the floor is the SUM of the line, so splitting it roughly halves
        # what the row demands. It also groups by job: line one says what color
        # the box is, line two changes which boxes there are.
        self.cmap_colors_btn = _ghost_button("Colormap colors\u2026",
                                             self._on_pick_from_colormap)
        self.cmap_colors_btn.setToolTip(
            "A colormap cut into a few chips: click one to color the selected boxes "
            "(the window stays open, so you can use several)")
        self.lock_btn = _ghost_button(LOCK_LABEL, self.toggle_lock_selection)
        self.lock_btn.setToolTip(LOCK_TIP)
        self.unlock_all_btn = _ghost_button(UNLOCK_ALL_LABEL, self.unlock_all)
        self.unlock_all_btn.setToolTip(UNLOCK_ALL_TIP)
        for w in (self.preview_swatch, self.hex_input, self.pick_btn, self.grid_btn,
                  self.cmap_colors_btn, self.lock_btn, self.unlock_all_btn):
            row.addWidget(w)
        row.addStretch()
        # The destructive three — Clear cell, Delete box, Reset colors — sit at
        # the card's right edge, one above another, in the danger color.
        self.clear_cell_btn.setStyleSheet(UI_DANGER_BUTTON)
        row.addWidget(self.clear_cell_btn)
        form.addLayout(row)

        row2 = self.box_row = QHBoxLayout()
        row2.setSpacing(8)
        row2.addWidget(_field_label("Insert"))
        for w in (self.insert_before_btn, self.insert_after_btn, self.duplicate_btn):
            row2.addWidget(w)
        row2.addStretch()
        self.delete_btn.setStyleSheet(UI_DANGER_BUTTON)
        row2.addWidget(self.delete_btn)
        form.addLayout(row2)

        # A third row for blanks. Same four placements, same labels, as the
        # "from scratch" tab: a box you add here is the same idea, and there
        # is no reason to make you learn it twice.
        row3 = self.blank_row = QHBoxLayout()
        row3.setSpacing(8)
        row3.addWidget(_field_label("Add blank"))
        self.blank_start_btn = _ghost_button("\u21E4  Start", self._blank_at_start)
        self.blank_before_btn = _ghost_button("\u2190  Before", self._blank_before)
        self.blank_after_btn = _ghost_button("After  \u2192", self._blank_after)
        self.blank_end_btn = _ghost_button("End  \u21E5", self._blank_at_end)
        for btn, tip in (
            (self.blank_start_btn, "Add an empty box at the very beginning"),
            (self.blank_before_btn, "Add an empty box just left of the selected one"),
            (self.blank_after_btn, "Add an empty box just right of the selected one"),
            (self.blank_end_btn, "Add an empty box at the very end"),
        ):
            btn.setToolTip(
                tip + ". It takes no color from its neighbours \u2014 give it "
                "any color you like, or leave it and the preview blends across it."
            )
            row3.addWidget(btn)
        row3.addStretch()
        form.addLayout(row3)
        edit_layout.addLayout(form, 1)
        root.addWidget(edit_card)

        # Reset colors sits in the tools card's lower-right corner, at the end
        # of its last row: no line of its own (less to scroll), and still far
        # from the Boxes slider, the control you sweep most on this tab — a
        # stray release a few pixels wide of it once landed on the one button
        # that throws every edit away.
        danger_row = self.danger_row = row3
        self.reset_btn = _danger_button("Reset colors", self.reset_colors)
        _danger_column(self.clear_cell_btn, self.delete_btn, self.reset_btn)
        self.reset_btn.setToolTip(
            "Put the boxes back to an even sampling of the selected "
            "colormap, keeping however many boxes you have now. Discards every edit you "
            "have made to them and can't be undone. Greyed out when they "
            "already match."
        )
        danger_row.addWidget(self.reset_btn)

        root.addStretch()

        # wiring
        self.source_combo.currentTextChanged.connect(self._on_source_changed)
        self.cat_combo.currentTextChanged.connect(self._on_category_changed)
        self.reverse_toggle.toggledState.connect(self._on_reverse)
        link_slider_and_field(self.n_slider, self.n_field, self._on_n_changed)
        self.hex_input.editingFinished.connect(self._on_hex_edited)
        self.package_combo.currentIndexChanged.connect(self._on_package_changed)

        self._populate_sources(self.source_name)
        self.install_copy_paste()
        self._rebuild_grid()

    def _rebuild_grid(self, select: Optional[int] = None,
                      new_index: Optional[int] = None):
        """Rebuild the row of boxes.

        `select` leaves a box selected; `new_index` additionally rings it in
        white as "just inserted". Pass new_index=-1 to clear the marker.
        """
        if new_index is not None:
            self.new_index = new_index if new_index >= 0 else None

        # `select` names the box to make current; it replaces the selection
        # unless it already belongs to one, which is how a range survives a
        # rebuild caused by editing one of its members.
        if select is None or not (0 <= select < len(self.hex_colors)):
            self.set_selection([])
        elif select not in self.selected_boxes():
            self.set_selection([select], current=select, anchor=select)
        else:
            self.set_selection(self.selected_boxes(), current=select)
        selected = set(self.selected_boxes())

        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        locks = self.locks()
        for i, hex_color in enumerate(self.hex_colors):
            swatch = ColorSwatch(hex_color, deletable=True, draggable=not locks[i],
                                 index=i, group=self._drag_group)
            swatch.clicked.connect(self._select_index_factory(i))
            # Right-click › Clear its color / Delete this box: that box (or the
            # selection it is part of), as the buttons do.
            swatch.clearRequested.connect(
                lambda _s, k=i: self._on_box_menu(k, self._clear_cell))
            swatch.deleteRequested.connect(
                lambda _s, k=i: self._on_box_menu(k, self._on_delete_box))
            swatch.moveRequested.connect(self._on_move_requested)
            swatch.lockToggled.connect(lambda _s, k=i: self.toggle_lock(k))
            swatch.lockable = True
            swatch.set_locked(locks[i])
            if i in selected:
                swatch.set_selected(True)
            if self.new_index == i:
                swatch.set_new(True)
                swatch.setToolTip("Just inserted")
            self.grid_layout.addWidget(swatch)

        self._update_edit_readout()
        self._update_edit_buttons()
        self._emit()

    def set_ends_mode(self, mode: str):
        """Empty boxes at the ends: stretch the colors that remain over the
        whole colormap, or hold the end color across them (ends_row)."""
        self.ends_mode = ENDS_HOLD if mode == ENDS_HOLD else ENDS_STRETCH
        show_ends_mode(self)
        self._emit()

    def set_drag_mode(self, mode: str):
        """Choose what a drag does, and show which is active."""
        self.drag_mode = DRAG_SWAP if mode == DRAG_SWAP else DRAG_MOVE
        for btn, value in ((self.drag_move_btn, DRAG_MOVE),
                           (self.drag_swap_btn, DRAG_SWAP)):
            active = value == self.drag_mode
            btn.setChecked(active)
            btn.setStyleSheet(UI_SEGMENT_ACTIVE if active else UI_SEGMENT_IDLE)

    def set_clear_mode(self, mode: str):
        """Choose what clearing a box does, and show which is active."""
        self.clear_mode = CLEAR_TO_BLANK if mode == CLEAR_TO_BLANK else CLEAR_TO_COLORMAP
        for btn, value in ((self.clear_cmap_btn, CLEAR_TO_COLORMAP),
                           (self.clear_blank_btn, CLEAR_TO_BLANK)):
            active = value == self.clear_mode
            btn.setChecked(active)
            btn.setStyleSheet(UI_SEGMENT_ACTIVE if active else UI_SEGMENT_IDLE)
        # The button keeps its name — it is still Clear cell on both tabs —
        # but what it will actually do has changed, so the tooltip says so.
        if self.clear_cell_btn is not None:
            self.clear_cell_btn.setToolTip(
                "Empty the selected box, leaving a hole you can fill with any "
                "color. Every other box stays where it is."
                if self.clear_mode == CLEAR_TO_BLANK else
                "Put the selected box back to its colormap's own color. "
                "Reset colors does this for the whole row."
            )
        if self.grid_layout is not None:
            self._update_edit_buttons()

    def _on_move_requested(self, target: ColorSwatch, source_index: int):
        """Drag-and-drop, doing whichever of the two the Drag control says."""
        dst = target.index
        n = len(self.hex_colors)
        if not (0 <= source_index < n) or not (0 <= dst < n) or source_index == dst:
            return
        if self.move_blocked(source_index, dst, self.drag_mode == DRAG_SWAP):
            return                          # locked boxes stay put
        colors = list(self.hex_colors)
        if self.drag_mode == DRAG_SWAP:
            colors[source_index], colors[dst] = colors[dst], colors[source_index]
        else:
            colors.insert(dst, colors.pop(source_index))
        self._locks_move(source_index, dst, self.drag_mode == DRAG_SWAP)
        self.hex_colors = colors
        # A moved box isn't a new box; drop the insert marker.
        self._rebuild_grid(select=dst, new_index=-1)

    def pristine_colors(self) -> List[str]:
        """What the row would look like untouched, at the count it has now.

        The count comes from the boxes on screen rather than from the slider:
        inserting and deleting changes one without the other, and it is the
        boxes you can see that the reset should preserve.
        """
        n = max(BOXES_MIN, min(BOXES_MAX, len(self.hex_colors)))
        return cu.discretize_colormap(self.source_name, n, self.reversed_)

    def is_edited(self) -> bool:
        """True when the row differs from an even sampling of its colormap."""
        return self.hex_colors != self.pristine_colors()

    def reset_colors(self):
        """Discard hand edits, keep the number of boxes.

        Recoloring, reordering, inserts and deletes all go; the count you
        built up to stays, resampled evenly from the selected colormap. The
        source, category, reverse state and selection are all left alone —
        this resets the colors, not the tab.
        """
        if not self.is_edited():
            return
        # It only reaches here when there is something to lose, so the confirm
        # is never noise — and there is no undo on this tab to fall back on.
        n = len(self.hex_colors)
        if not confirm(
            self, "Reset colors",
            f"Discard your edits and put all {n} boxes back to an even "
            f"sampling of “{self.source_name}”?\n\n"
            f"The {n} boxes stay; only the colors in them change. "
            f"This can't be undone."
        ):
            return
        keep = self.selected_index
        self.hex_colors = self.pristine_colors()
        self.clear_locks()
        # An insert or delete may have pushed the count past the slider's
        # range; the row is now back inside it, so say so.
        n = len(self.hex_colors)
        if self.n_slider.value() != n:
            self.n_slider.blockSignals(True)
            self.n_slider.setValue(n)
            self.n_slider.blockSignals(False)
            self.n_field.set_value(n)
        select = keep if (keep is not None and keep < n) else None
        self._rebuild_grid(select=select, new_index=-1)

    def _update_edit_buttons(self):
        """The per-box actions need a selected box; delete also needs >2 boxes."""
        has_sel = bool(self.selected_boxes())
        for btn in (self.pick_btn, self.grid_btn, self.insert_before_btn,
                    self.insert_after_btn, self.duplicate_btn):
            btn.setEnabled(has_sel)
        free = [i for i in self.selected_boxes() if not self.is_locked(i)]
        self.delete_btn.setEnabled(bool(free) and len(self.hex_colors) > 2)
        self.hex_input.setEnabled(has_sel)
        # What counts as "something to clear" depends on which sense of clear
        # is armed. To colormap has work to do when a selected box carries an
        # edit; To blank has work to do when a selected box still has a color
        # — including a pristine one, since punching a hole in an untouched
        # magma is the whole point of that mode.
        boxes = free                        # locked boxes can't be cleared
        if self.clear_mode == CLEAR_TO_BLANK:
            filled = sum(1 for c in self.hex_colors if c)
            hitting = sum(1 for i in boxes if 0 <= i < len(self.hex_colors)
                          and self.hex_colors[i])
            # A colormap needs two colors to exist. Blanking the last two
            # would leave nothing to interpolate between, so the button stops
            # rather than letting the row empty itself out.
            self.clear_cell_btn.setEnabled(hitting > 0 and filled - hitting >= 2)
        else:
            pristine = self.pristine_colors()
            self.clear_cell_btn.setEnabled(any(
                self.hex_colors[i] != pristine[i]
                for i in boxes if 0 <= i < len(pristine)
            ))
        # Nothing to reset when the row already matches its colormap — which
        # doubles as a readout of whether you have edited anything.
        self.reset_btn.setEnabled(self.is_edited())
        self.interpolate_btn.setEnabled(self.can_interpolate())
        self.lock_btn.setEnabled(has_sel)
        self.lock_btn.setText(UNLOCK_LABEL if self.selection_locked() else LOCK_LABEL)
        self.unlock_all_btn.setEnabled(bool(self.locked_indices()))
        self.cmap_colors_btn.setEnabled(has_sel)

    def _select_index_factory(self, index: int):
        def _select(_swatch):
            # Shift extends the range from the anchor; a plain click starts a
            # new one there. The tab takes the keyboard, so arrows, Backspace
            # and Ctrl/Cmd+C / V act on the boxes rather than a text field.
            self.setFocus()
            self.select_box(index, extend=selection_modifier_held())
        return _select

    def _update_edit_readout(self):
        """Describe the selection above the edit controls."""
        boxes = self.selected_boxes()
        if not boxes:
            self.preview_swatch.set_color(None)
            self.hex_input.setText("")
            self.hex_input.setPlaceholderText(TYPED_COLOR_PLACEHOLDER)
            self.edit_label.setText("Select a box to edit its color")
            return

        shared = self.common_color()
        self.preview_swatch.set_color(shared)
        total = len(self.hex_colors)
        if len(boxes) == 1:
            color = self.hex_colors[boxes[0]]
            self.hex_input.setText(color or "")
            self.hex_input.setPlaceholderText(TYPED_COLOR_PLACEHOLDER)
            self.edit_label.setText(
                f"Box {boxes[0] + 1} of {total}"
                + ("" if color else " \u2014 blank"))
            return

        self.edit_label.setText(
            f"Boxes {boxes[0] + 1}\u2013{boxes[-1] + 1} "
            f"({len(boxes)} of {total})")
        if shared:
            self.hex_input.setText(shared)
            self.hex_input.setPlaceholderText(TYPED_COLOR_PLACEHOLDER)
        else:
            # No single value to show, so show none rather than pick one of
            # them and imply it is the selection's color.
            self.hex_input.setText("")
            self.hex_input.setPlaceholderText("mixed \u2014 type to set all")

    def _on_source_changed(self, name: str):
        if not name:
            return
        self.source_name = name
        self.hex_colors = cu.discretize_colormap(name, self.n_slider.value(), self.reversed_)
        self.clear_locks()
        self._rebuild_grid(new_index=-1)

    def _available_names(self) -> List[str]:
        return picker_names(self.cat_combo, self.source_key, exclude=self.STUDIO_KEY)

    def _populate_sources(self, prefer: Optional[str] = None) -> str:
        names = self._available_names()
        if not names:
            self.source_key = cu.MATPLOTLIB_SOURCE
            names = cu.all_colormap_names()
        keep = prefer if prefer in names else None
        selected = self.source_combo.set_names(names, keep)
        sync_category_items(self.cat_combo, self.source_key)
        return selected

    def refresh_sources(self):
        """Re-read the source list, for when this tab comes back into view.

        The other tabs have been publishing while this one was hidden, so
        both the list of this project's colormaps and the swatches beside
        them may be out of date. Keeps the current selection if it is still
        there. The boxes are deliberately left alone: they hold your edits,
        and importing again is a thing you ask for, not something that
        happens because you changed tabs.
        """
        if self.source_key == cu.STUDIO_SOURCE:
            self._populate_sources(prefer=self.source_name)
        self.source_combo.refresh_studio_icons()

    def _on_package_changed(self, _index: int):
        key = _selected_source(self.package_combo)
        if key == self.source_key:
            return
        self.source_key = key
        selected = self._populate_sources(prefer=self.source_name)
        if selected and selected != self.source_name:
            self._on_source_changed(selected)

    def _on_category_changed(self, _category: str):
        """Restrict the colormap dropdown to the chosen matplotlib category."""
        selected = self._populate_sources(prefer=self.source_name)
        if selected and selected != self.source_name:
            self._on_source_changed(selected)

    def _on_reverse(self, checked: bool):
        """Flip the row end to end — keeping every edit in it.

        This used to re-derive the row from the source colormap, which threw
        away recolors, blanks, inserts and reordering the instant you pressed
        Reverse. Nothing on this tab may discard your work except Reset
        colors, which asks first.

        Flipping in place is not a compromise, it is the correct answer: box
        i of `magma_r` IS box (n-1-i) of `magma`, so on an untouched row this
        gives byte-for-byte what regenerating gave. On an edited row it keeps
        the edits and mirrors them, which is the only reading of "reverse"
        that leaves the bar you were looking at recognisable.
        """
        if not self.mirror_points:
            self._reverse_keeping_places(checked)
            return
        self.reversed_ = checked
        self.source_combo.set_reversed(checked)
        last = len(self.hex_colors) - 1
        self.hex_colors = list(reversed(self.hex_colors))
        self._locks_reverse()
        select = self.flip_selection(last)
        if self.new_index is not None:
            self.new_index = last - self.new_index
        self._rebuild_grid(select=select)

    def _on_mirror_points(self, on: bool):
        self.mirror_points = bool(on)

    def _reverse_keeping_places(self, checked: bool):
        """Flip edits off: the colormap is reversed under the row, and each
        box you changed (recolored, cleared or locked) keeps its color and
        its place; the untouched boxes take the reversed colormap's."""
        before = self.pristine_colors()
        locks = self.locks()
        kept = {i: c for i, c in enumerate(self.hex_colors)
                if locks[i] or i >= len(before) or c != before[i]}
        self.reversed_ = checked
        self.source_combo.set_reversed(checked)
        after = self.pristine_colors()
        self.hex_colors = [kept[i] if i in kept else after[i] for i in range(len(after))]
        self._rebuild_grid(select=self.selected_index)

    def _on_n_changed(self, value: int):
        self.hex_colors = cu.discretize_colormap(self.source_name, value, self.reversed_)
        self.clear_locks()
        self._rebuild_grid(new_index=-1)

    def _on_hex_edited(self):
        """A hex code or a color name ('teal', 'xkcd:ultramarine') colors
        every selected box; anything else is put back as it was."""
        if not self.selected_boxes():
            return
        text = self.hex_input.text().strip()
        if not text:
            return
        color = parse_typed_color(text)
        if color is None:
            self._update_edit_readout()      # never leave a value that isn't used
            return
        if color != self.common_color():
            self.apply_color_to_selection(color)
        else:
            self._update_edit_readout()

    def _interpolate_blanks(self):
        """Interpolate: between the locked boxes when two or more are locked,
        else every blank between two colored boxes (interpolate_row)."""
        if not self.interpolate_row():
            return
        self._rebuild_grid(select=self.selected_index)

    def _on_pick_from_colormap(self):
        """A colormap cut into chips, in a window that stays open: each chip
        clicked colors the selected boxes."""
        open_colormap_chips(self, self._use_colormap_chip, self.cmap_colors_btn)

    def _use_colormap_chip(self, color: str):
        self.apply_color_to_selection(color)     # nothing selected: nothing to color

    # -- selection + keyboard (BoxKeysMixin) -------------------------------
    def box_count(self) -> int:
        return len(self.hex_colors)

    def clear_box(self, index: int):
        """Clear one box, in whichever sense the Clear control is set to.

        A box here started life with a color by definition — the row *is* a
        colormap, sampled evenly — so "clear" has two honest readings, and the
        Clear control picks between them rather than the tab guessing:

        - **To colormap** clears your *edit*: the box returns to the shade the
          source colormap has at that position, and there is no hole.
        - **To blank** clears the *color*: the box empties, leaving a hole at
          that position while every other box stays exactly as it is. That is
          what lets you put a green into magma — the preview interpolates
          across the hole until you fill it.
        """
        if not (0 <= index < len(self.hex_colors)):
            return
        if self.clear_mode == CLEAR_TO_BLANK:
            self.hex_colors[index] = None
            return
        pristine = self.pristine_colors()
        if index < len(pristine):
            self.hex_colors[index] = pristine[index]

    def set_box_color(self, index: int, hex_color: str):
        if 0 <= index < len(self.hex_colors):
            self.hex_colors[index] = hex_color

    def refresh_after_selection(self, select: Optional[int] = None):
        self._rebuild_grid(select=select)

    def refresh_selection_only(self):
        """Re-ring the existing swatches; do not replace them."""
        selected = set(self.selected_boxes())
        for j in range(self.grid_layout.count()):
            w = self.grid_layout.itemAt(j).widget()
            if isinstance(w, ColorSwatch):
                w.set_selected(j in selected)
        self._update_edit_readout()
        self._update_edit_buttons()

    def _clear_cell(self):
        """Clear the edit on every selected box."""
        self.clear_selected_boxes()

    def _on_pick_color(self):
        if not self.selected_boxes():
            return
        initial = QColor(self.common_color()
                         or self.hex_colors[self.selected_index] or "#FFFFFF")
        with button_lit(self.pick_btn):
            color = QColorDialog.getColor(initial, self, "Choose color")
        if color.isValid():
            self.apply_color_to_selection(color.name().upper())

    def _on_pick_from_grid(self):
        """The scratch tab's tint/shade grids, as a dialog.

        Inline there is no room — a 25-chip block plus its buttons would put a
        floor under the window's height — but the dialog is the very same
        picker widget, so the two tabs cannot drift apart.
        """
        if not self.selected_boxes():
            return
        current = (self.common_color()
                   or self.hex_colors[self.selected_index] or "#808080")
        with button_lit(self.grid_btn):
            chosen = ShadeGridDialog.get_color(current, self)
        if chosen:
            self.apply_color_to_selection(chosen)

    def _on_insert_after(self):
        """New box to the RIGHT of the selection, halfway to its right neighbour.

        At the right edge there is no neighbour to blend with, so the new box
        copies the last color.
        """
        boxes = self.selected_boxes()
        i = boxes[-1] if boxes else len(self.hex_colors) - 1
        left = self._nearest_color(i, -1)
        right = self._nearest_color(i + 1, 1) or left
        self.hex_colors.insert(
            i + 1, cu.interpolate_hex(left, right, 0.5) if left and right else None)
        self._locks_insert(i + 1)
        self._rebuild_grid(select=i + 1, new_index=i + 1)

    def _on_insert_before(self):
        """New box to the LEFT of the selection, halfway to its left neighbour.

        Mirror image of insert-after: at the left edge (index 0) there is no
        neighbour to blend with, so the new box copies the first color — the
        same edge behaviour insert-after has on the right.
        """
        boxes = self.selected_boxes()
        i = boxes[0] if boxes else 0
        right = self._nearest_color(i, 1)
        left = self._nearest_color(i - 1, -1) or right
        self.hex_colors.insert(
            i, cu.interpolate_hex(left, right, 0.5) if left and right else None)
        self._locks_insert(i)
        # The old selection shifted one to the right; keep the new box selected.
        self._rebuild_grid(select=i, new_index=i)

    def _nearest_color(self, start: int, step: int) -> Optional[str]:
        """The first real color at or beyond `start`, walking in `step`.

        Blanks are holes, so an insert next to one blends with whatever lies
        past it rather than treating "no color" as a color.
        """
        i = start
        while 0 <= i < len(self.hex_colors):
            if self.hex_colors[i]:
                return self.hex_colors[i]
            i += step
        return None

    # -- blank boxes --------------------------------------------------------
    def _insert_blank(self, index: int):
        """Put an empty box at `index`, selected and ringed, ready to colour.

        Unlike the blended inserts this takes no colour from its neighbours:
        the point is a hole you fill with something the source colormap never
        contained.
        """
        index = max(0, min(index, len(self.hex_colors)))
        self.hex_colors.insert(index, None)
        self._locks_insert(index)
        self._rebuild_grid(select=index, new_index=index)

    def _blank_at_start(self):
        self._insert_blank(0)

    def _blank_at_end(self):
        self._insert_blank(len(self.hex_colors))

    def _blank_before(self):
        """Left of the selection — of ALL of it, when a range is selected."""
        boxes = self.selected_boxes()
        self._insert_blank(boxes[0] if boxes else 0)

    def _blank_after(self):
        boxes = self.selected_boxes()
        self._insert_blank(boxes[-1] + 1 if boxes else len(self.hex_colors))

    def _on_duplicate(self):
        """Insert a copy of the selected color right after it.

        Unlike the insert buttons this blends with nothing, so the band of that
        exact color gets wider while every neighbouring color stays put.
        """
        if self.selected_index is None:
            return
        i = self.selected_index
        self.hex_colors.insert(i + 1, self.hex_colors[i])
        self._locks_insert(i + 1)
        self._rebuild_grid(select=i + 1, new_index=i + 1)

    def _on_delete_box(self):
        """Delete every selected box, down to the two-box floor (locked ones
        stay)."""
        boxes = [i for i in self.selected_boxes() if not self.is_locked(i)]
        if not boxes or len(self.hex_colors) <= 2:
            return
        allowed = len(self.hex_colors) - 2
        boxes = boxes[:allowed]
        self._locks_delete(boxes)
        for i in sorted(boxes, reverse=True):
            del self.hex_colors[i]
        self.set_selection([])
        self._rebuild_grid(select=min(boxes[0], len(self.hex_colors) - 1),
                           new_index=-1)


    def _emit(self):
        """Send the row on, interpolating across any blank boxes.

        With no blanks this is the row itself, unchanged. With blanks it
        becomes the same positional interpolation the scratch tab uses: a
        blank means "work it out from the colors either side", which is the
        only reading that makes an empty box in the middle of a colormap
        mean anything. The boxes on screen still show the hole.
        """
        boxes = list(self.hex_colors)
        if getattr(self, "ends_mode", ENDS_HOLD) == ENDS_STRETCH:
            boxes = cu.trim_slots(boxes)       # the colors left, over the whole bar
        if all(boxes) and len(boxes) >= 2:
            self.colormapChanged.emit(boxes)
            return
        n = cu.dense_slot_sample_count(len(boxes))
        self.colormapChanged.emit(cu.interpolate_slots(boxes, n))

    def emit_current(self):
        """Re-broadcast the current colormap (used to seed the live preview)."""
        self._emit()

    def load_colors(self, colors: List[Optional[str]], keep_blanks: bool = False):
        """Show an existing colormap as editable boxes (used by File > Open).

        `keep_blanks` is for reopening a project, where a hole in the row is
        something the user put there. A plain list of colors from anywhere
        else has no holes worth preserving, so by default they are dropped.
        """
        if keep_blanks:
            colors = [c if isinstance(c, str) else None for c in colors]
            real = sum(1 for c in colors if c)
        else:
            colors = [c for c in colors if c]
            real = len(colors)
        if real < 2:
            return
        # More boxes than the slider allows would desync the two; resample to
        # something the tab can actually represent. Resampling can't carry a
        # hole through, so a row that long loses its blanks — which only
        # happens past BOXES_MAX boxes, where they were never going to be legible.
        if len(colors) > BOXES_MAX:
            colors = cu.resample_hex_list([c for c in colors if c], BOXES_MAX)
        # Move the count controls FIRST. If the slider fires and regenerates the
        # row from the source colormap, the assignment below overwrites it —
        # so this doesn't depend on signal-blocking behaving a particular way.
        self.n_slider.setValue(len(colors))
        self.n_field.set_value(len(colors))
        self.hex_colors = list(colors)
        self.clear_locks()
        self._rebuild_grid(new_index=-1)

    # -- project state ------------------------------------------------------
    def project_state(self) -> dict:
        """Colors plus the colormap they came from, so Reset still works."""
        return {
            "source": self.source_key,
            "cmap_name": self.source_name,
            "category": self.cat_combo.currentText(),
            "reversed": self.reversed_,
            "colors": list(self.hex_colors),
            "locked": self.locked_indices(),
            "mirror_points": self.mirror_points,
        }

    def load_project_state(self, data: dict):
        raw = data.get("colors", [])
        # Blanks are part of the row now, so keep them rather than closing up
        # the gaps they leave.
        colors = [c if isinstance(c, str) else None for c in raw]
        if sum(1 for c in colors if c) < 2:
            return
        key = data.get("source", cu.MATPLOTLIB_SOURCE)
        if cu.source_available(key):
            self.source_key = key
            index = self.package_combo.findData(key)
            if index >= 0:
                self.package_combo.blockSignals(True)
                self.package_combo.setCurrentIndex(index)
                self.package_combo.blockSignals(False)
        category = data.get("category")
        if category and cu.category_allowed(self.source_key, category):
            self.cat_combo.blockSignals(True)
            self.cat_combo.setCurrentText(category)
            self.cat_combo.blockSignals(False)
        self.mirror_points = bool(data.get("mirror_points", True))
        self.mirror_switch.set_checked_silent(self.mirror_points)
        self.reversed_ = bool(data.get("reversed"))
        self.reverse_toggle.setChecked(self.reversed_)
        self.source_combo.set_reversed(self.reversed_)
        self.source_name = self._populate_sources(data.get("cmap_name")) or self.source_name
        # Colors last: _populate_sources may have regenerated the row from the
        # colormap, and the saved row is what should win.
        self.load_colors(colors, keep_blanks=True)
        self._load_locks(data.get("locked"))

    def reset(self):
        self.reversed_ = False
        self.reverse_toggle.setChecked(False)
        self.package_combo.setCurrentIndex(
            self.package_combo.findData(cu.MATPLOTLIB_SOURCE))
        self.source_key = cu.MATPLOTLIB_SOURCE
        self.n_slider.setValue(BOXES_DEFAULT)
        self.source_name = (self._populate_sources(DISCRETIZE_DEFAULT_CMAP)
                            or DISCRETIZE_DEFAULT_CMAP)
        self.hex_colors = cu.discretize_colormap(self.source_name, BOXES_DEFAULT, False)
        self.clear_locks()
        self._rebuild_grid(new_index=-1)
