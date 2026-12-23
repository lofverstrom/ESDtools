"""
mode_scratch.py  (Colormap Studio; part of what was modes.py)

From scratch: colors dragged from a palette onto an empty row of boxes
(ScratchMode).
"""
from __future__ import annotations

import _kit  # noqa: F401  (finds Plot Studio's shared kit)
from typing import List, Optional
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QFrame, QSlider,
    QLineEdit, QColorDialog, QGridLayout, QSizePolicy,
)
from PySide6.QtGui import QColor
import cmap_utils as cu
from widgets import (
    PercentRuler, ColorSwatch, PaletteChip, ShadeGridPicker, REVERSE_LABEL,
    link_slider_and_field, confirm, centered, TYPED_COLOR_PLACEHOLDER, TYPED_COLOR_TIP,
    add_color_names, parse_typed_color, TypedColorChip, PALETTE_W, card_shadow, FoldRow,
)
from mode_common import (
    BOXES_DEFAULT, BOXES_MAX, BoxKeysMixin, CARD_STYLE, CmapPicker, DRAG_MOVE, DRAG_SWAP,
    ENDS_HOLD, ENDS_STRETCH, INTERPOLATE_TIP, LOCK_LABEL, LOCK_TIP, UI_CTRL_H, UI_EDIT_STYLE,
    UI_GHOST_COMPACT, UI_LABEL, UI_LABEL_STRONG, UI_SEGMENT_ACTIVE, UI_SEGMENT_IDLE,
    UNLOCK_ALL_LABEL, UNLOCK_ALL_TIP, UNLOCK_LABEL, _add_match_switch, _add_percent_switch,
    _danger_button, _danger_column, _field_label, _flex_width, _ghost_button, _number_field,
    _primary_button, _title_row, button_lit, ends_row, open_colormap_chips,
    selection_modifier_held, show_ends_mode,
)


# ---------------------------------------------------------------------------
# Mode 3 — Build from scratch
# ---------------------------------------------------------------------------
#: Chip geometry for the scratch palette. 5 columns == one hue's light->dark
#: ramp per row, which is what makes the grid read as ordered.
#: One size for every chip in the column — the shade grids, the custom colors
#: and the quick palette. The quick palette used to be 22px on the argument
#: that nine rows of 30px overflowed the column, but the column scrolls and a
#: chip you have to aim at more carefully is a worse trade than a scrollbar.
#: It also made the two palettes look like different kinds of thing when they
#: are two views of the same one.
CHIP_SIZE = 30
#: Spacing between chips, shared by all three grids so they line up.
CHIP_SPACING = 4
CHIPS_PER_ROW = cu.SHADES_PER_HUE

#: A colormap needs at least two boxes to interpolate between.
SCRATCH_MIN_SLOTS = 2
#: The palette button, which names the palette you are NOT looking at.
QUICK_PALETTE_LABEL = "\u25B8  Quick palette"
DEFAULT_PALETTE_LABEL = "\u25C2  Default palette"
#: Floor for the selected-box readout. Enough for the common "Box 4 of 12";
#: the longest form ("Box 32 of 32 - empty") elides at the very narrowest
#: window, which is the right trade - the swatch beside it already shows
#: whether the box is empty.
READOUT_LABEL_MIN_W = 120


class ScratchMode(BoxKeysMixin, QWidget):
    colormapChanged = Signal(list)

    #: Which studio colormap this tab publishes, so it is never offered
    #: itself as a source.
    STUDIO_KEY = "scratch"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        self.n_slots = BOXES_DEFAULT
        self.hex_colors: List[Optional[str]] = [None] * self.n_slots
        self.init_selection()
        #: Index of the most recently added box, ringed in white.
        self.new_index: Optional[int] = None
        #: Colors the box-count slider trimmed off the end, newest last, so
        #: sliding back up restores them. Cleared by any other structural edit.
        self._trimmed: List[Optional[str]] = []
        #: Identifies this grid so a swatch dragged from elsewhere is ignored.
        self._drag_group = f"scratch-{id(self)}"

        root = QHBoxLayout(self)
        # A little air, but the whole tab still without scrolling.
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        # -- left: the palette ------------------------------------------------
        palette_card = QFrame()
        palette_card.setObjectName("card")
        palette_card.setStyleSheet(CARD_STYLE)
        card_shadow(palette_card)
        palette_card.setFixedWidth(PALETTE_W)
        pal_layout = QVBoxLayout(palette_card)
        pal_layout.setContentsMargins(14, 14, 14, 14)
        pal_layout.setSpacing(8)

        pal_title = QLabel("Palette")
        pal_title.setStyleSheet(UI_LABEL_STRONG)
        pal_layout.addWidget(pal_title)
        self.pal_hint = QLabel("Click a color for its shades")
        self.pal_hint.setStyleSheet(UI_LABEL)
        pal_layout.addWidget(self.pal_hint)

        # The two palette buttons sit at the TOP, above the chips, so they are
        # on screen whatever the column's height. The palettes take turns: the
        # one button swaps between the shade grids ("Default palette") and the
        # flat light-to-dark grid ("Quick palette"), and names the one you are
        # not looking at — so it never offers what is already showing.
        self.quick_btn = _ghost_button(QUICK_PALETTE_LABEL, self._toggle_quick_palette)
        self.quick_btn.setToolTip(
            "Swap the shade grids for the flat light-to-dark grid. Press again "
            "for the default palette."
        )
        pal_layout.addWidget(self.quick_btn)
        # Custom and Colormap: two ways to bring in a color from outside the
        # palette, side by side and the same width. Each lights up while its
        # window is open.
        self.custom_btn = _ghost_button("Custom", self._add_custom_chip)
        self.custom_btn.setToolTip(
            "Custom color: pick any color in the system's color window for the "
            "selected boxes (select one first; with none selected it does nothing)."
        )
        self.cmap_colors_btn = _ghost_button("Colormap", self._on_pick_from_colormap)
        self.cmap_colors_btn.setToolTip(
            "Colormap colors: a colormap cut into chips, in a window that stays open: "
            "click one (or drag it onto a box) to use it, as with the palette's own chips")
        pair = self.palette_buttons_row = QHBoxLayout()
        pair.setSpacing(8)
        for btn in (self.custom_btn, self.cmap_colors_btn):
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btn.setMinimumWidth(60)
            pair.addWidget(btn, 1)
        pal_layout.addLayout(pair)

        # The column still scrolls as a safety net - a fixed-height stack would
        # put a floor under the window's height - but the default contents are
        # budgeted to fit without it.
        pal_scroll = QScrollArea()
        pal_scroll.setWidgetResizable(True)
        pal_scroll.setFrameShape(QFrame.NoFrame)
        pal_inner = QWidget()
        pal_grid_wrap = QVBoxLayout(pal_inner)
        pal_grid_wrap.setContentsMargins(0, 0, 4, 0)
        pal_grid_wrap.setSpacing(8)

        # The hue buttons and their 5x5 grid: the default palette.
        self.shade_picker = ShadeGridPicker(chip=CHIP_SIZE)
        self.shade_picker.colorChosen.connect(self._on_chip_clicked)
        pal_grid_wrap.addWidget(self.shade_picker)

        # The flat light->dark grid: the quick palette. Same chip size and
        # spacing as the shade grids, and centred in the column the same way
        # (a stretch either side), so the two are one control seen two ways.
        self.quick_panel = QWidget()
        quick_layout = QVBoxLayout(self.quick_panel)
        quick_layout.setContentsMargins(0, 0, 0, 0)
        quick_layout.setSpacing(CHIP_SPACING)
        quick_grid = QGridLayout()
        quick_grid.setSpacing(CHIP_SPACING)
        self.preset_chips: List[PaletteChip] = []
        for r, (_family, row_colors) in enumerate(cu.default_palette_rows()):
            for c, color in enumerate(row_colors):
                chip = PaletteChip(color, size=CHIP_SIZE)
                chip.clicked.connect(self._on_chip_clicked)
                quick_grid.addWidget(chip, r, c)
                self.preset_chips.append(chip)
        quick_layout.addLayout(centered(quick_grid))
        self.quick_panel.setVisible(False)
        pal_grid_wrap.addWidget(self.quick_panel)

        # Type a color — a hex code or a name — at the bottom of the grid:
        # its chip takes the color on, to click like any other.
        self.typed_chip = TypedColorChip(chip=CHIP_SIZE)
        self.typed_chip.colorChosen.connect(self._on_chip_clicked)
        pal_grid_wrap.addWidget(self.typed_chip)

        # Your own colors, under whichever palette is showing, centred too.
        self.custom_chip_grid = QGridLayout()
        self.custom_chip_grid.setSpacing(CHIP_SPACING)
        pal_grid_wrap.addLayout(centered(self.custom_chip_grid))

        pal_grid_wrap.addStretch()
        pal_scroll.setWidget(pal_inner)
        pal_layout.addWidget(pal_scroll, 1)
        root.addWidget(palette_card)

        # -- right: the boxes and what you can do to them --------------------
        right = QVBoxLayout()
        right.setSpacing(12)
        right.addLayout(_title_row(
            "From scratch",
            "Drop colors on the boxes, then Interpolate the gaps."))

        # -- import: Discretize's Package / Category / Colormap dropdowns and an
        # Import button, all on one line above the row's own actions. No
        # labels — the line is shared with the palette's width, and each
        # dropdown says what it is in its tooltip — and the dropdowns give
        # ground before the button does. Picking one changes nothing until
        # Import samples it into the boxes: they hold your work.
        self.import_picker = CmapPicker(exclude=self.STUDIO_KEY)
        ip = self.import_picker
        _flex_width(ip.package_combo, 145, 96)
        _flex_width(ip.cat_combo, 170, 96)
        _flex_width(ip.source_combo, 240, 130)
        ip.package_combo.setToolTip("Package: " + ip.package_combo.toolTip())
        ip.cat_combo.setToolTip("Category: narrow the Colormap list to one kind")
        ip.source_combo.setToolTip("Colormap: the one Import samples into the boxes")
        imp = self.import_rows = self.import_name_row = QHBoxLayout()
        imp.setSpacing(6)
        imp.addWidget(ip.package_combo, 2)
        imp.addWidget(ip.cat_combo, 2)
        imp.addWidget(ip.source_combo, 3)
        self.import_btn = _ghost_button("\u2b07  Import", self._import_selected)
        self.import_btn.setToolTip(
            "Sample the colormap picked here into the boxes (as many as the row has), "
            "as colors you can then edit \u2014 a starting point, not a link. Colors "
            "already placed are asked about first.")
        imp.addWidget(self.import_btn)
        right.addLayout(imp)

        # -- row 1: act on the whole row ---------------------------------------
        header = self.actions_row = QHBoxLayout()
        header.setSpacing(8)
        header.addStretch()
        # Reverse in the top-right corner, where every tab keeps it.
        self.reverse_btn = _ghost_button(REVERSE_LABEL, self.reverse_boxes)
        self.reverse_btn.setToolTip(
            "Flip the order of the boxes, and with them the colormap. "
            "Press again to flip back."
        )
        header.addWidget(self.reverse_btn)
        right.addLayout(header)


        # -- row 2: what a drag does, and how many boxes ------------------------
        # The same Drag control as Discretize. Swap is the default here: on a
        # row with gaps, dragging a color onto an empty box then simply moves
        # it there, which is what this tab has always done.
        # A FoldRow: when the tab is too narrow for one line, the right-hand
        # group goes under the left-hand one (no sideways scrolling).
        self.count_fold = FoldRow()
        count = self.modes_row = self.count_fold.first
        count.addWidget(_field_label("Drag"))
        self.drag_move_btn = QPushButton("Move")
        self.drag_swap_btn = QPushButton("Swap")
        for btn, tip in (
            (self.drag_move_btn,
             "Dragging a box moves it to that position and shifts the boxes "
             "between along by one — good for resequencing"),
            (self.drag_swap_btn,
             "Dragging a box exchanges it with the one you drop on, leaving "
             "every other box where it is — onto an empty box, that "
             "moves the color there"),
        ):
            btn.setCheckable(True)
            btn.setFixedHeight(UI_CTRL_H)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(tip)
            count.addWidget(btn)
        self.drag_move_btn.clicked.connect(lambda: self.set_drag_mode(DRAG_MOVE))
        self.drag_swap_btn.clicked.connect(lambda: self.set_drag_mode(DRAG_SWAP))
        self.set_drag_mode(DRAG_SWAP)
        count = self.count_row = self.count_fold.second
        # Interpolate just left of the Boxes slider, as on Discretize.
        self.interpolate_btn = _primary_button("Interpolate", self._interpolate_gaps)
        self.interpolate_btn.setToolTip(INTERPOLATE_TIP)
        count.addWidget(self.interpolate_btn)
        count.addSpacing(8)
        count.addWidget(_field_label("Boxes"))
        self.boxes_slider = QSlider(Qt.Horizontal)
        self.boxes_slider.setRange(SCRATCH_MIN_SLOTS, BOXES_MAX)
        self.boxes_slider.setValue(self.n_slots)
        _flex_width(self.boxes_slider, 150, 60)
        count.addWidget(self.boxes_slider)
        self.boxes_field = _number_field(
            self.n_slots, SCRATCH_MIN_SLOTS, BOXES_MAX, width=60,
            tooltip=f"How many boxes the row has ({SCRATCH_MIN_SLOTS}–{BOXES_MAX})"
                    " — type one and press Enter. Dragging it down and back up "
                    "returns the colors it trimmed.",
        )
        count.addWidget(self.boxes_field)
        _add_match_switch(self, count, self.boxes_slider)
        right.addWidget(self.count_fold)

        # The boxes and their ruler share one card and one set of margins, so
        # the 0%-to-100% scale lines up with the row above it by construction.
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
            "10% (20% when narrow), with half-steps between. The caret marks the midpoint — "
            "the middle box when there is an odd number of them, and the join "
            "between the two middle boxes when there is an even number."
        )
        grid_outer.addWidget(self.grid_ruler)
        ends = ends_row(self)
        _add_percent_switch(self, ends)          # (the row's right-hand end)
        grid_outer.addLayout(ends)
        show_ends_mode(self)
        right.addWidget(self.grid_frame)

        # -- the tools card, as on Discretize ---------------------------------
        # Four short lines rather than Discretize's three long ones: this tab
        # shares its width with the palette, and a row of buttons is a floor
        # under the window's width.
        edit_card = self.edit_card = QFrame()
        edit_card.setObjectName("card")
        edit_card.setStyleSheet(CARD_STYLE)
        card_shadow(edit_card)
        form = QVBoxLayout(edit_card)
        form.setContentsMargins(12, 12, 12, 12)
        form.setSpacing(8)

        # Line 1: the selected box — its color chip with the hex code right
        # beside it, as on Discretize — then what you can do to the box
        # itself. Picking a color is the palette's job, on the left.
        readout = self.readout_row = QHBoxLayout()
        readout.setSpacing(8)
        self.selected_swatch = ColorSwatch()
        self.selected_swatch.setFixedSize(UI_CTRL_H, UI_CTRL_H)
        readout.addWidget(self.selected_swatch)
        self.selected_hex = QLineEdit()
        _flex_width(self.selected_hex, 120, 96)   # room for "#RRGGBB", no more
        self.selected_hex.setFixedHeight(UI_CTRL_H)
        self.selected_hex.setStyleSheet(UI_EDIT_STYLE)
        self.selected_hex.setPlaceholderText(TYPED_COLOR_PLACEHOLDER)
        self.selected_hex.setToolTip(
            "Hex code of the selected box — copy it, or type a new one and press "
            "Enter. " + TYPED_COLOR_TIP
        )
        add_color_names(self.selected_hex)
        self.selected_hex.editingFinished.connect(self._on_hex_typed)
        readout.addWidget(self.selected_hex)
        self.selected_label = QLabel("Click a box to see its color")
        self.selected_label.setStyleSheet(UI_LABEL)
        # Ignored horizontally with a small floor, so a long sentence never
        # becomes a floor under the window's width.
        self.selected_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.selected_label.setMinimumWidth(READOUT_LABEL_MIN_W)
        readout.addWidget(self.selected_label, 1)
        self.lock_btn = _ghost_button(LOCK_LABEL, self.toggle_lock_selection)
        self.lock_btn.setToolTip(LOCK_TIP)
        self.lock_btn.setStyleSheet(UI_GHOST_COMPACT)
        readout.addWidget(self.lock_btn)
        self.unlock_all_btn = _ghost_button(UNLOCK_ALL_LABEL, self.unlock_all)
        self.unlock_all_btn.setToolTip(UNLOCK_ALL_TIP)
        self.unlock_all_btn.setStyleSheet(UI_GHOST_COMPACT)
        readout.addWidget(self.unlock_all_btn)
        # The destructive three — Clear cell, Delete box, Reset colors — at the
        # card's right edge, one above another, in the danger color: the same
        # names, color and place as on Discretize.
        self.clear_cell_btn = _danger_button("Clear color", self._clear_cell)
        self.clear_cell_btn.setToolTip(
            "Empty the selected boxes, keeping the boxes themselves. Same "
            "as Backspace or right-clicking; use Delete box to take them out. "
            "Shift-click a second box to select a range."
        )
        readout.addWidget(self.clear_cell_btn)
        self.remove_slot_btn = _danger_button("Delete box", self._remove_slot)
        self.remove_slot_btn.setToolTip(
            "Take the selected boxes out of the row (select one first; "
            "shift-click to select a range). To empty boxes without losing them, "
            "use Clear color."
        )
        form.addLayout(readout)

        # Line 3: new boxes that blend with their neighbours, or copy one.
        insert_row = self.blend_row = QHBoxLayout()
        insert_row.setSpacing(8)
        insert_row.addWidget(_field_label("Insert"))
        self.insert_before_btn = _ghost_button("←  Before", self._on_insert_before)
        self.insert_before_btn.setToolTip(
            "Add a box to the left of the selection, colored halfway to its "
            "left neighbour (at the left edge it copies the first color)"
        )
        self.insert_after_btn = _ghost_button("After  →", self._on_insert_after)
        self.insert_after_btn.setToolTip(
            "Add a box to the right of the selection, colored halfway to its "
            "right neighbour (at the right edge it copies the last color)"
        )
        self.duplicate_btn = _ghost_button("⧉ Duplicate", self._on_duplicate)
        self.duplicate_btn.setToolTip(
            "Insert a copy of the selected box beside it — widens that "
            "band without changing the colors on either side"
        )
        for w in (self.insert_before_btn, self.insert_after_btn, self.duplicate_btn):
            insert_row.addWidget(w)
        insert_row.addStretch()
        insert_row.addWidget(self.remove_slot_btn)
        form.addLayout(insert_row)

        # Line 4: empty boxes, where you want them.
        empty_row = self.insert_row = QHBoxLayout()
        empty_row.setSpacing(8)
        # Words and arrows, a little tighter than elsewhere (this card shares
        # its width with the palette), with the short red Reset at the end.
        empty_row.addWidget(_field_label("Add blank"))
        self.add_start_btn = _ghost_button("⇤  Start", self._add_at_start)
        self.add_start_btn.setToolTip("Add a blank box at the very start")
        self.add_before_btn = _ghost_button("←  Before", self._add_before)
        self.add_before_btn.setToolTip(
            "Add a blank box just before (left of) the selected one, pushing it right"
        )
        self.add_after_btn = _ghost_button("After  →", self._add_after)
        self.add_after_btn.setToolTip(
            "Add a blank box just after (right of) the selected one"
        )
        self.add_end_btn = _ghost_button("End  ⇥", self._add_at_end)
        self.add_end_btn.setToolTip("Add a blank box at the very end")
        for btn in (self.add_start_btn, self.add_before_btn,
                    self.add_after_btn, self.add_end_btn,
                    self.insert_before_btn, self.insert_after_btn, self.duplicate_btn):
            btn.setStyleSheet(UI_GHOST_COMPACT)
        for btn in (self.add_start_btn, self.add_before_btn,
                    self.add_after_btn, self.add_end_btn):
            empty_row.addWidget(btn)
        empty_row.addStretch()
        self.clear_all_btn = _danger_button("Reset colors", self._clear_all)
        self.clear_all_btn.setToolTip(
            "Empty every box, back to the starting state. It asks "
            "first; this can't be undone."
        )
        empty_row.addWidget(self.clear_all_btn)
        self.danger_row = empty_row
        _danger_column(self.clear_cell_btn, self.remove_slot_btn, self.clear_all_btn)
        form.addLayout(empty_row)
        right.addWidget(edit_card)

        right.addStretch()
        root.addLayout(right, 1)

        link_slider_and_field(self.boxes_slider, self.boxes_field,
                              self._on_count_changed)
        self._set_quick_palette(False)
        self.install_copy_paste()
        self._rebuild_grid()

    # -- reverse ------------------------------------------------------------
    def reverse_boxes(self):
        """Flip the whole row of boxes end to end.

        Gaps mirror along with the colors, so a color 3/12 from the left ends
        up 3/12 from the right and the colormap reverses with it. Its own
        inverse: press twice and you are back where you started.
        """
        self.hex_colors = self.hex_colors[::-1]
        self._locks_reverse()
        self._trimmed.clear()      # "trimmed off the end" means the other end now
        select = self.flip_selection(self.n_slots - 1)
        self._rebuild_grid(select=select, new_index=-1)

    # -- palette ------------------------------------------------------------
    def _set_quick_palette(self, showing: bool):
        """Show one palette or the other; the button names the other one."""
        self._quick_showing = bool(showing)
        self.quick_panel.setVisible(self._quick_showing)
        self.shade_picker.setVisible(not self._quick_showing)
        self.pal_hint.setText("Click a color to use it" if self._quick_showing
                              else "Click a color for its shades")
        self.quick_btn.setText(DEFAULT_PALETTE_LABEL if self._quick_showing
                               else QUICK_PALETTE_LABEL)
        self.quick_btn.setToolTip(
            "Back to the shade grids: a family of colors, then its 25 shades"
            if self._quick_showing else
            "Swap the shade grids for the flat light-to-dark grid. Press again "
            "for the default palette.")

    def quick_palette_showing(self) -> bool:
        return getattr(self, "_quick_showing", False)

    def _toggle_quick_palette(self):
        """Swap the shade grids and the flat light-to-dark grid.

        Only one is ever on screen: the two are two ways of doing the same job,
        and both at once is what made the column scroll.
        """
        showing = not self.quick_palette_showing()
        if showing:
            self.shade_picker.close_grid()
        self._set_quick_palette(showing)

    def _on_pick_from_colormap(self):
        open_colormap_chips(self, self._on_chip_clicked, self.cmap_colors_btn)

    # -- importing -----------------------------------------------------------
    def _import_selected(self):
        """Import whatever the Package / Category / Colormap dropdowns show."""
        self._import_colormap(self.import_picker.name)

    def refresh_sources(self):
        """The other tabs have been publishing while this one was hidden."""
        self.import_picker.refresh()

    def _import_colormap(self, name: str):
        """Sample a colormap — another tab's, or any package's — into these
        boxes, keeping how many there are.

        Deliberately one-shot. The boxes here are edited by hand, so a live
        link would mean an edit elsewhere silently overwriting work in this
        one. Colors already placed are asked about first.
        """
        if cu.is_studio_name(name):
            colors = cu.studio_colors(name)
        else:
            try:
                colors = cu.discretize_colormap(name, max(self.n_slots, 2))
            except Exception:          # noqa: BLE001 - not a colormap after all
                colors = []
        if len(colors) < 2:
            return
        filled = sum(1 for c in self.hex_colors if c)
        if filled and not confirm(
            self, "Import colormap",
            f"Replace the {filled} colored "
            f"{'box' if filled == 1 else 'boxes'} with “{name}”, sampled into "
            f"{self.n_slots} boxes?\n\nThis can't be undone.",
        ):
            return
        self.hex_colors = cu.resample_hex_list(colors, self.n_slots)
        self.clear_locks()
        # A fresh set of colors invalidates the slider's undo stash: those
        # were trimmed off a different colormap and no longer line up.
        self._trimmed = []
        self.new_index = None
        self.clear_selection()
        self._rebuild_grid()

    def _add_custom_chip(self, color_hex: Optional[str] = None):
        """Custom: a color picked in the system's color window goes into the
        selected boxes. With no box selected it does nothing — nothing is
        filled, and nothing is added to the palette."""
        if not color_hex:
            with button_lit(self.custom_btn):
                picked = QColorDialog.getColor(QColor("#FFFFFF"), self, "Pick a custom color")
            if not picked.isValid():
                return
            color_hex = picked.name().upper()
        self.apply_color_to_selection(color_hex)


    def _on_chip_clicked(self, color_hex: str):
        """Fill the selection with this color, else the first empty box."""
        if self.apply_color_to_selection(color_hex):
            return

        empty = [i for i, c in enumerate(self.hex_colors) if not c]
        if not empty:
            return
        self.hex_colors[empty[0]] = color_hex
        # Deliberately leave nothing selected: clicking chip after chip should
        # walk along the empty boxes. Selecting the one we just filled would
        # make the next click overwrite it instead.
        self._rebuild_grid(select=None)


    # -- adding boxes -------------------------------------------------------
    def _insert_slot(self, index: int):
        """Put an empty box at `index` and select it.

        Capped for the same reason the discretize slider is: a row of boxes
        sets this page's minimum width, and an unbounded row would eventually
        force the window wider no matter how narrow each box gets.
        """
        if self.n_slots >= BOXES_MAX:
            return
        index = max(0, min(index, self.n_slots))
        self._trimmed.clear()      # a structural edit; the slider's stash is stale
        self.hex_colors.insert(index, None)
        self._locks_insert(index)
        self.n_slots += 1
        # Selected and ringed, so you can see where it landed in a long row
        # and the next chip click fills it.
        self._rebuild_grid(select=index, new_index=index)

    def _add_at_start(self):
        self._insert_slot(0)

    def _add_at_end(self):
        self._insert_slot(self.n_slots)

    def _add_before(self):
        """Left of the selection. With nothing selected this is the start."""
        i = self.selected_index
        self._insert_slot(0 if i is None else i)

    def _add_after(self):
        """Right of the selection. With nothing selected this is the end."""
        i = self.selected_index
        self._insert_slot(self.n_slots if i is None else i + 1)


    def _remove_slot(self):
        """Remove whole boxes, not just their colors.

        Takes out every selected box so you can drop a run from the middle;
        with nothing selected it does nothing (and is greyed out). Stops at the
        floor: a selection bigger than the room available removes as many as
        it can from the left rather than refusing outright.
        """
        boxes = [i for i in self.selected_boxes() if not self.is_locked(i)]
        if not boxes or self.n_slots <= SCRATCH_MIN_SLOTS:
            return                          # nothing (unlocked) selected: nothing to delete
        allowed = self.n_slots - SCRATCH_MIN_SLOTS
        boxes = boxes[:allowed]
        self._trimmed.clear()
        self._locks_delete(boxes)
        for index in sorted(boxes, reverse=True):
            del self.hex_colors[index]
            self.n_slots -= 1
        self.set_selection([])
        self._rebuild_grid(select=min(boxes[0], self.n_slots - 1))

    # -- the box-count slider ----------------------------------------------
    def _on_count_changed(self, n: int):
        """Grow or shrink the row from the end.

        Shrinking stashes the colors it trims rather than dropping them, so
        dragging the slider down and back up is not destructive — a slider is
        something you sweep to look at options, and a sweep that quietly ate
        your colors would make it unusable. Any other structural edit clears
        the stash, since by then the positions no longer line up.
        """
        n = max(SCRATCH_MIN_SLOTS, min(BOXES_MAX, int(n)))
        if n == self.n_slots:
            return
        if n < self.n_slots:
            # Trim from the end, newest-trimmed last so it comes back first.
            for _ in range(self.n_slots - n):
                self._trimmed.append(self.hex_colors.pop())
        else:
            for _ in range(n - self.n_slots):
                self.hex_colors.append(self._trimmed.pop() if self._trimmed else None)
        self.n_slots = n
        select = self.selected_index
        if select is not None and select >= n:
            select = None
        self._rebuild_grid(select=select)

    def _sync_count_controls(self):
        """Point the slider and field at the real box count.

        Blocked both ways: the slider drives `_on_count_changed`, which would
        otherwise re-enter here after every button press.
        """
        if self.boxes_slider.value() != self.n_slots:
            self.boxes_slider.blockSignals(True)
            self.boxes_slider.setValue(self.n_slots)
            self.boxes_slider.blockSignals(False)
        if self.boxes_field.value() != self.n_slots:
            self.boxes_field.set_value(self.n_slots)

    def _rebuild_grid(self, select: Optional[int] = None,
                      new_index: Optional[int] = None):
        """Rebuild the row. `new_index` rings that box white as just-added;
        pass -1 to clear the marker, or leave it off to keep whatever is set."""
        if new_index is not None:
            self.new_index = new_index if new_index >= 0 else None

        # `select` names the box to make current; it replaces the selection
        # unless it is already part of one, which is how a range survives a
        # rebuild triggered by an edit to one of its members.
        if select is None:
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
        for i, color in enumerate(self.hex_colors):
            swatch = ColorSwatch(color, deletable=True, draggable=not locks[i],
                                 index=i, group=self._drag_group)
            swatch.clicked.connect(self._on_select_factory(i))
            swatch.colorDropped.connect(self._on_drop_factory(i))
            # Right-click › Clear its color (as before) / Delete this box.
            swatch.clearRequested.connect(self._on_delete_factory(i))
            swatch.deleteRequested.connect(
                lambda _s, k=i: self._on_box_menu(k, self._remove_slot))
            swatch.moveRequested.connect(self._on_move_requested)
            swatch.lockToggled.connect(lambda _s, k=i: self.toggle_lock(k))
            swatch.lockable = True
            swatch.set_locked(locks[i])
            if i in selected:
                swatch.set_selected(True)
            if self.new_index == i:
                swatch.set_new(True)
                swatch.setToolTip("Just added")
            self.grid_layout.addWidget(swatch)
        self._sync_count_controls()
        self._update_slot_buttons()
        self._update_readout()
        self._emit()

    def set_ends_mode(self, mode: str):
        """Empty boxes at the ends: stretch the colors that remain over the
        whole colormap, or hold the end color across them (ends_row)."""
        self.ends_mode = ENDS_HOLD if mode == ENDS_HOLD else ENDS_STRETCH
        show_ends_mode(self)
        self._emit()

    def set_drag_mode(self, mode: str):
        """Choose what a drag does, and show which is active (as on Discretize)."""
        self.drag_mode = DRAG_MOVE if mode == DRAG_MOVE else DRAG_SWAP
        for btn, value in ((self.drag_move_btn, DRAG_MOVE),
                           (self.drag_swap_btn, DRAG_SWAP)):
            active = value == self.drag_mode
            btn.setChecked(active)
            btn.setStyleSheet(UI_SEGMENT_ACTIVE if active else UI_SEGMENT_IDLE)

    def _on_move_requested(self, target: ColorSwatch, source_index: int):
        """Drag a box onto another, doing what the Drag control says.

        Swap trades the two, so dragging onto an empty box moves the color and
        empties the box it came from — nothing is ever silently lost. Move
        takes the box out and puts it back at the drop position, shifting the
        boxes between along by one, gaps and all.
        """
        dst = target.index
        n = self.n_slots
        if not (0 <= source_index < n) or not (0 <= dst < n) or source_index == dst:
            return
        swap = getattr(self, "drag_mode", DRAG_SWAP) != DRAG_MOVE
        if self.move_blocked(source_index, dst, swap):
            return                          # locked boxes stay put
        colors = list(self.hex_colors)
        if swap:
            colors[source_index], colors[dst] = colors[dst], colors[source_index]
        else:
            colors.insert(dst, colors.pop(source_index))
        self._locks_move(source_index, dst, swap)
        self.hex_colors = colors
        self._rebuild_grid(select=dst, new_index=-1)

    # -- the tools card (the same actions as Discretize) --------------------
    def _nearest_color(self, start: int, step: int) -> Optional[str]:
        """The first real color at or beyond `start`, walking in `step`:
        an empty box is a hole, not a color to blend with."""
        i = start
        while 0 <= i < len(self.hex_colors):
            if self.hex_colors[i]:
                return self.hex_colors[i]
            i += step
        return None

    def _insert_blended(self, index: int, left: Optional[str], right: Optional[str]):
        if self.n_slots >= BOXES_MAX:
            return
        color = (cu.interpolate_hex(left, right, 0.5) if left and right
                 else (left or right))
        self._trimmed.clear()
        self.hex_colors.insert(index, color)
        self._locks_insert(index)
        self.n_slots += 1
        self._rebuild_grid(select=index, new_index=index)

    def _on_insert_before(self):
        """A box left of the selection, halfway to its left neighbour's color
        (at the left edge, a copy of the first color)."""
        boxes = self.selected_boxes()
        i = boxes[0] if boxes else 0
        right = self._nearest_color(i, 1)
        left = self._nearest_color(i - 1, -1) or right
        self._insert_blended(i, left, right)

    def _on_insert_after(self):
        """A box right of the selection, halfway to its right neighbour's color
        (at the right edge, a copy of the last color)."""
        boxes = self.selected_boxes()
        i = boxes[-1] if boxes else self.n_slots - 1
        left = self._nearest_color(i, -1)
        right = self._nearest_color(i + 1, 1) or left
        self._insert_blended(i + 1, left, right)

    def _on_duplicate(self):
        """A copy of the selected box right after it: that band gets wider and
        every other color stays put."""
        i = self.selected_index
        if i is None or self.n_slots >= BOXES_MAX:
            return
        self._trimmed.clear()
        self.hex_colors.insert(i + 1, self.hex_colors[i])
        self._locks_insert(i + 1)
        self.n_slots += 1
        self._rebuild_grid(select=i + 1, new_index=i + 1)

    # -- selection + keyboard (BoxKeysMixin) -------------------------------
    def box_count(self) -> int:
        return self.n_slots

    def clear_box(self, index: int):
        if 0 <= index < self.n_slots:
            self.hex_colors[index] = None

    def set_box_color(self, index: int, hex_color: str):
        if 0 <= index < self.n_slots:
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
        self._update_slot_buttons()
        self._update_readout()

    def _clear_cell(self):
        """Empty every selected box, keeping the boxes and the selection.

        Staying selected is the point: clearing is usually the first half of
        recoloring, so the next chip click lands where you just emptied.
        """
        self.clear_selected_boxes()

    def _update_readout(self):
        """Describe the selection: one box's hex, or a range and what it holds."""
        boxes = self.selected_boxes()
        shared = self.common_color()
        self.selected_swatch.set_color(shared)
        # Something to clear as soon as any selected box holds a color.
        self.clear_cell_btn.setEnabled(any(
            self.hex_colors[i] for i in self.selected_boxes() if not self.is_locked(i)))
        if not boxes:
            self.selected_label.setText("Click a box to see its color")
            self.selected_hex.setText("")
            self.selected_hex.setEnabled(False)
            return

        self.selected_hex.setEnabled(True)
        label = self.selection_label(self.n_slots)
        self.selected_hex.setPlaceholderText(TYPED_COLOR_PLACEHOLDER)
        if shared:
            self.selected_label.setText(label)
            self.selected_hex.setText(shared)
        elif len(boxes) > 1:
            # A range of different colors has no single hex to show, so show
            # none rather than pick one and imply it is the value.
            filled = sum(1 for c in self.selection_colors() if c)
            self.selected_label.setText(f"{label} — {filled} colored")
            self.selected_hex.setText("")
            self.selected_hex.setPlaceholderText("mixed — type to set all")
        else:
            self.selected_label.setText(f"{label} — empty")
            self.selected_hex.setText("")

    def _on_hex_typed(self):
        """Typing a hex into the readout recolors every selected box."""
        if not self.selected_boxes():
            return
        text = self.selected_hex.text().strip()
        if not text:
            return
        color = parse_typed_color(text)      # a hex code, or a name like teal
        if color is None:
            self._update_readout()          # revert; never show a lie
            return
        if color != self.common_color():
            self.apply_color_to_selection(color)
        else:
            self._update_readout()

    def _clear_all(self):
        """Reset colors: empty every box (and any custom palette chips)."""
        filled = sum(1 for c in self.hex_colors if c)
        custom = self.custom_chip_grid.count()
        if filled or custom:
            # Spell out what goes, with counts: "are you sure?" on its own
            # tells you nothing you didn't already know.
            parts = []
            if filled:
                parts.append(f"clear {filled} colored "
                             f"{'box' if filled == 1 else 'boxes'}")
            if custom:
                parts.append(f"remove {custom} custom "
                             f"{'color' if custom == 1 else 'colors'} from "
                             f"the palette")
            if not confirm(
                self, "Reset colors",
                f"This will {' and '.join(parts)}, back to the starting "
                f"state.\n\nIt can't be undone. Continue?",
            ):
                return
        self.hex_colors = [None] * self.n_slots
        self._trimmed.clear()
        self.clear_locks()
        while self.custom_chip_grid.count():
            item = self.custom_chip_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._rebuild_grid(select=None, new_index=-1)

    def _update_slot_buttons(self):
        room = self.n_slots < BOXES_MAX
        for btn in (self.add_start_btn, self.add_before_btn,
                    self.add_after_btn, self.add_end_btn):
            btn.setEnabled(room)
            if not room:
                btn.setToolTip(f"At the {BOXES_MAX}-box limit")
        # The per-box tools need a selection (the inserts also need room).
        has_sel = bool(self.selected_boxes())
        free = [i for i in self.selected_boxes() if not self.is_locked(i)]
        self.remove_slot_btn.setEnabled(bool(free) and self.n_slots > SCRATCH_MIN_SLOTS)
        for btn in (self.insert_before_btn, self.insert_after_btn, self.duplicate_btn):
            btn.setEnabled(has_sel and room)
        self.lock_btn.setEnabled(has_sel)
        self.lock_btn.setText(UNLOCK_LABEL if self.selection_locked() else LOCK_LABEL)
        self.unlock_all_btn.setEnabled(bool(self.locked_indices()))
        self.interpolate_btn.setEnabled(self.can_interpolate())
        self.clear_all_btn.setEnabled(
            any(self.hex_colors) or self.custom_chip_grid.count() > 0)

    def _on_select_factory(self, index: int):
        def _select(_swatch):
            # Shift extends the range from the anchor; a plain click starts a
            # new one there. The tab takes the keyboard, so arrows, Backspace
            # and Ctrl/Cmd+C / V act on the boxes rather than a text field.
            self.setFocus()
            self.select_box(index, extend=selection_modifier_held())
        return _select

    def _on_drop_factory(self, index: int):
        def _drop(_swatch, hex_color: str):
            if self.is_locked(index):
                return                      # a locked box keeps its color
            self.hex_colors[index] = hex_color
            self._rebuild_grid(select=index)
        return _drop

    def _on_delete_factory(self, index: int):
        def _delete(_swatch):
            # Right-click clears the color but keeps the box; use "Remove box"
            # to take the box itself out. Right-clicking inside a selected
            # range clears the range, matching Backspace.
            if index in self.selected_boxes():
                self.clear_selected_boxes()
                return
            if self.is_locked(index):
                return                      # a locked box keeps its color
            self.hex_colors[index] = None
            self._rebuild_grid(select=index)
        return _delete

    def _interpolate_gaps(self):
        """Interpolate: between the locked boxes when two or more are locked,
        else every blank between two colored boxes (interpolate_row)."""
        if self.interpolate_row():
            self._rebuild_grid(select=self.selected_index)

    def _emit(self):
        # Interpolate across the grid rather than dropping the gaps: a color
        # in box 3 of 12 belongs 3/11 of the way along the bar, not next to
        # whatever the previous filled box happened to be.
        ends = getattr(self, "ends_mode", ENDS_HOLD)
        n = cu.dense_slot_sample_count(len(cu.trim_slots(self.hex_colors))
                                       if ends == ENDS_STRETCH else self.n_slots)
        self.colormapChanged.emit(cu.interpolate_slots(self.hex_colors, max(2, n), ends=ends))

    def emit_current(self):
        """Re-broadcast the current colormap (used to seed the live preview)."""
        self._emit()

    # -- project state ------------------------------------------------------
    def project_state(self) -> dict:
        """The grid as placed, gaps and all — the gaps are half the design."""
        return {"n_slots": self.n_slots, "colors": list(self.hex_colors),
                "locked": self.locked_indices()}

    def load_project_state(self, data: dict):
        colors = data.get("colors")
        if not isinstance(colors, list) or len(colors) < SCRATCH_MIN_SLOTS:
            return
        n = max(SCRATCH_MIN_SLOTS, min(BOXES_MAX, len(colors)))
        self.hex_colors = [c if isinstance(c, str) else None for c in colors[:n]]
        self.clear_locks()
        locks = self.locks()
        for i in data.get("locked") or []:
            if isinstance(i, int) and 0 <= i < len(locks):
                locks[i] = True
        self.n_slots = n
        self.clear_selection()
        self._trimmed.clear()
        self._rebuild_grid(select=None, new_index=-1)

    def reset(self):
        """Back to an empty grid (BOXES_DEFAULT boxes) with the stock palette."""
        self.shade_picker.close_grid()
        self._set_quick_palette(False)
        self.typed_chip.set_text("")
        self.set_drag_mode(DRAG_SWAP)
        self.n_slots = BOXES_DEFAULT
        self.hex_colors = [None] * self.n_slots
        self.clear_selection()
        self.clear_locks()
        self._trimmed.clear()
        while self.custom_chip_grid.count():
            item = self.custom_chip_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._rebuild_grid(select=None, new_index=-1)
