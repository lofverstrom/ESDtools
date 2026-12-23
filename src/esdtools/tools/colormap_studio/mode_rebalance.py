"""
mode_rebalance.py  (Colormap Studio; part of what was modes.py)

Rebalance: where one colormap's colors sit along the bar (RebalanceMode).
"""
from __future__ import annotations

import _kit  # noqa: F401  (finds Plot Studio's shared kit)
from typing import List, Optional
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSlider, QLineEdit, QSizePolicy,
)
import cmap_utils as cu
from widgets import (
    PercentRuler, ReverseToggle, WeightTrack, FractionField, CmapComboBox,
    link_slider_and_field, picker_names, sync_category_items, confirm, FoldRow,
)
from mode_common import (
    BOXES_DEFAULT, BOXES_MIN, CMAP_ICON_W, LEVELS_MAX, REBALANCE_LABEL_MIN_W, UI_COMBO_STYLE,
    UI_CTRL_H, UI_EDIT_STYLE, UI_FS, UI_LABEL, _add_match_switch, _add_percent_switch, _combo,
    _danger_button, _field_label, _flex_width, _ghost_button, _number_field, _selected_source,
    _source_combo, _stretch_words, _title_row, add_default_menu, segment_pair, style_segment,
)


# ---------------------------------------------------------------------------
# Mode 4 — Rebalance
# ---------------------------------------------------------------------------
#: Where the tab starts: one point on the midpoint of a diverging colormap,
#: which is the case this tab exists for — RdBu's white sits at 0.50, and
#: moving it is how you make one side of a diverging map carry more of the bar
#: than the other. Starting with the point already placed means the tab is
#: usable the moment you open it, with nothing to set up first.
REBALANCE_DEFAULT_CMAP = "RdBu"
#: ... reversed (RdBu_r: Plot Studio's default colormap), in Diverging.
REBALANCE_DEFAULT_REVERSED = True
REBALANCE_DEFAULT_POINT = 0.5

#: Shift range, as a percentage of the whole bar either way. A full 100% is
#: a complete turn and lands back where it started, so the ends of the slider
#: meet — which is what you want from a control for a cyclic operation.
SHIFT_MIN, SHIFT_MAX = -100, 100


class RebalanceMode(QWidget):
    """Redistribute a single colormap's weight along the bar.

    The splice tab weights whole colormaps against each other. This does the
    same thing *inside* one: put a point on a color, drag it, and everything
    either side stretches or squeezes to make room. See the notes in
    ``cmap_utils`` for why it is a reparameterization rather than a resample.
    """

    colormapChanged = Signal(list)

    #: Which studio colormap this tab publishes, so it is never offered
    #: itself as a source.
    STUDIO_KEY = "rebalance"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        self.reversed_ = REBALANCE_DEFAULT_REVERSED
        self.source_name = REBALANCE_DEFAULT_CMAP
        self.source_key = cu.MATPLOTLIB_SOURCE
        #: (src, dst) pairs — where a color was grabbed, where it now sits.
        self.anchors: List[tuple] = [(REBALANCE_DEFAULT_POINT, REBALANCE_DEFAULT_POINT)]
        self.selected: Optional[int] = 0
        self._base_colors: List[str] = []
        #: Whether the result is handed on as a smooth ramp or as n_levels
        #: flat bands. The anchors are unaffected either way — banding is
        #: applied to the finished colormap, so you can switch back and forth
        #: without losing the rebalance.
        self.discrete = False
        self.n_levels = BOXES_DEFAULT
        #: Cyclic shift of the source colormap, as a fraction of the bar.
        #: Applied before the rebalance, so the two compose: shift picks
        #: where the colormap starts, the points decide how it is spread.
        self.shift = 0.0
        #: Reverse flips the points too (and the shift), so your edits stay
        #: on the colors you made them on. Off: the points stay where they are
        #: on the bar and the flipped colormap passes under them.
        self.mirror_points = True

        root = QVBoxLayout(self)
        # A little air, but the whole tab still without scrolling.
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        root.addLayout(_title_row(
            "Rebalance",
            "Click a bar to put a point on a color, then drag it on the lower bar; "
            "the ends stay put."))

        # A FoldRow: when the tab is too narrow for one line, the right-hand
        # group goes under the left-hand one (no sideways scrolling).
        self.picker_fold = FoldRow()
        header = self.picker_row = self.picker_fold.first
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
        # Whether Reverse takes the points with it (on) or leaves them where
        # they are on the bar (off), just left of Reverse.
        from widgets import PillSwitch
        self.mirror_switch = PillSwitch(True, "On: Reverse flips your points with the "
                                              "colormap, so each edit stays on its color. "
                                              "Off: the points stay put and the flipped "
                                              "colormap moves under them.")
        self.mirror_switch.toggled.connect(self._on_mirror_points)
        header.addWidget(self.mirror_switch)
        self.mirror_label = _field_label("Flip points")
        header.addWidget(self.mirror_label)
        header.addSpacing(10)
        self.reverse_toggle = ReverseToggle(height=UI_CTRL_H, font_size=UI_FS)
        self.reverse_toggle.set_checked(self.reversed_)
        header.addWidget(self.reverse_toggle)
        root.addWidget(self.picker_fold)

        # -- shifting the source ------------------------------------------
        # Above the bars, because it changes what the upper one shows. It is
        # deliberately not one of the "points": a shift moves every color by
        # the same amount and keeps the spacing, where a point moves one
        # color relative to the rest. Two different questions, two controls.
        # A FoldRow: when the tab is too narrow for one line, the right-hand
        # group goes under the left-hand one (no sideways scrolling).
        self.shift_fold = FoldRow()
        shift_row = self.shift_row = self.shift_fold.first
        shift_row.addWidget(_field_label("Shift"))
        self.shift_slider = QSlider(Qt.Horizontal)
        self.shift_slider.setRange(SHIFT_MIN, SHIFT_MAX)
        self.shift_slider.setValue(0)
        _flex_width(self.shift_slider, 220, 80)
        add_default_menu(self.shift_slider, "Back to the default (no shift, 0%)",
                         self._reset_shift)
        shift_row.addWidget(self.shift_slider)
        self.shift_field = _number_field(
            0, SHIFT_MIN, SHIFT_MAX, suffix="%", width=70,
            tooltip="Roll the colormap along itself. Every color is kept and "
                    "so is the spacing between them \u2014 the ramp is simply "
                    "rotated, so what was at the left-hand end ends up this "
                    "far along. \u00b1100% is a full turn and comes back to "
                    "where it started.",
        )
        shift_row.addWidget(self.shift_field)
        self.shift_reset_btn = _ghost_button("\u21ba", self._reset_shift, width=44)
        self.shift_reset_btn.setToolTip("Put the shift back to 0%")
        shift_row.addWidget(self.shift_reset_btn)
        self.shift_note = QLabel("")
        self.shift_note.setStyleSheet(UI_LABEL)
        self.shift_note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.shift_note.setMinimumWidth(0)
        shift_row.addSpacing(10)
        shift_row.addWidget(self.shift_note, 1)

        # -- continuous or banded, on the same line ---------------------------
        # At the right of the Shift row, above the bars: one line fewer, so
        # the tab fits without scrolling. Same control, words and slider-plus-
        # field pair as the box tabs. `bar_row` is the Shift row now.
        bar_row = self.bar_row = self.shift_fold.second
        bar_row.addWidget(_field_label("Bar"))
        self.continuous_btn, self.discrete_btn = segment_pair(
            "Continuous", "Discrete",
            "The rebalanced colormap as a smooth ramp",
            "Cut into flat bands — the rebalancing decides how wide each "
            "band is in the original colormap's terms",
        )
        self.continuous_btn.clicked.connect(lambda: self.set_discrete(False))
        self.discrete_btn.clicked.connect(lambda: self.set_discrete(True))
        bar_row.addWidget(self.continuous_btn)
        bar_row.addWidget(self.discrete_btn)
        bar_row.addSpacing(8)
        self.levels_label = _field_label("Levels")
        bar_row.addWidget(self.levels_label)
        self.levels_slider = QSlider(Qt.Horizontal)
        self.levels_slider.setRange(BOXES_MIN, LEVELS_MAX)
        self.levels_slider.setValue(self.n_levels)
        _flex_width(self.levels_slider, 150, 60)
        add_default_menu(self.levels_slider, f"Back to the default ({BOXES_DEFAULT} levels)",
                         lambda: self.levels_slider.setValue(BOXES_DEFAULT))
        bar_row.addWidget(self.levels_slider)
        self.levels_field = _number_field(
            self.n_levels, BOXES_MIN, LEVELS_MAX, width=60,
            tooltip=f"How many bands ({BOXES_MIN}–{LEVELS_MAX}) — type "
                    "one and press Enter. Only used when the bar is Discrete.",
        )
        bar_row.addWidget(self.levels_field)
        _add_match_switch(self, bar_row, self.levels_slider)
        root.addWidget(self.shift_fold)

        # Two bars, because a rebalance is a statement about two things at
        # once: where a color came from and where it went. One bar could only
        # ever show the second half of that.
        self.source_caption = _field_label("Source — click to put a point on a color")
        root.addWidget(self.source_caption)
        self.source_track = WeightTrack(interactive=False)
        self.source_track.setToolTip(
            "The colormap as it comes. The ticks show where each point was "
            "grabbed from — click anywhere to add one."
        )
        root.addWidget(self.source_track)
        self.source_ruler = PercentRuler()
        self.source_ruler.setToolTip(
            "Distance along the original colormap \u2014 where each point was "
            "grabbed from."
        )
        root.addWidget(self.source_ruler)

        self.result_caption = _field_label("Result — drag the handles")
        # Rulers in % at the right of this caption's line: the one row of the
        # tab with room to spare (any other row it went on grew wider than
        # the window).
        caption_row = self.result_caption_row = QHBoxLayout()
        caption_row.setSpacing(8)
        caption_row.addWidget(self.result_caption)
        caption_row.addStretch()
        _add_percent_switch(self, caption_row)
        root.addLayout(caption_row)
        self.result_track = WeightTrack(interactive=True, values=True)
        self.result_track.setToolTip(
            "The rebalanced colormap. Drag a handle to move that color along "
            "the bar; click in open space to put a point on the color there."
        )
        root.addWidget(self.result_track)
        self.result_ruler = PercentRuler(values=True)
        # (No midpoint here: the points you put are what to look at.)
        self.result_ruler.show_midpoint(False)
        self.result_ruler.setToolTip(
            "Distance along the rebalanced colormap \u2014 where each color "
            "now sits."
        )
        root.addWidget(self.result_ruler)


        # -- the selected point -------------------------------------------
        # A FoldRow: when the tab is too narrow for one line, the right-hand
        # group goes under the left-hand one (no sideways scrolling).
        self.point_fold = FoldRow()
        point_row = self.point_row = self.point_fold.first
        self.point_label = _field_label("Point 1 of 1")
        self.point_label.setMinimumWidth(REBALANCE_LABEL_MIN_W)
        point_row.addWidget(self.point_label)

        # The point is a color of the source (where along it, in percent) and
        # where that color now sits on the result (a data value, or percent).
        point_row.addWidget(_field_label("Source color at"))
        self.from_field = FractionField(REBALANCE_DEFAULT_POINT, width=72, percent=True)
        self.from_field.setFixedHeight(UI_CTRL_H - 4)
        self.from_field.setStyleSheet(UI_EDIT_STYLE)
        self.from_field.setToolTip(
            "Which color of the source colormap this point holds, as how far along "
            "the source bar it is: 50% is the color halfway along it."
        )
        point_row.addWidget(self.from_field)

        self.to_label = _field_label("→  placed at")
        point_row.addWidget(self.to_label)
        self.to_field = FractionField(REBALANCE_DEFAULT_POINT, width=80, values=True,
                                      percent=True)
        self.to_field.setFixedHeight(UI_CTRL_H - 4)
        self.to_field.setStyleSheet(UI_EDIT_STYLE)
        self.to_field.setToolTip(
            "Where that color sits on the result: a data value of the plot (0 puts "
            "this color exactly at 0), or, with no data values, a percent along the "
            "result bar. Dragging the handle sets it; type it for an exact place."
        )
        point_row.addWidget(self.to_field)

        point_row.addSpacing(6)
        # Short labels: the point label beside them says what they act on,
        # and all four buttons have to share this line with the two fields.
        self.add_btn = _ghost_button("+ Add", self._add_point)
        self.add_btn.setToolTip(
            "Add a point in the middle of the widest untouched stretch. It "
            "starts where it was grabbed, so adding one changes nothing until "
            "you move it."
        )
        point_row.addWidget(self.add_btn)
        self.remove_btn = _ghost_button("− Remove", self._remove_point)
        self.remove_btn.setToolTip(
            "Take out the selected point. The colormap re-flows around the "
            "points that are left."
        )
        point_row.addWidget(self.remove_btn)

        # The two buttons that act on ALL the points, at the far right of the
        # line — away from the per-point buttons, so the destructive pair is
        # not hit by accident (under them, when the tab is narrow).
        all_row = self.all_points_row = self.point_fold.second
        self.reset_btn = _danger_button("↺ Reset", self._reset_weights)
        self.reset_btn.setToolTip(
            "Reset weights: put every point back where it was grabbed, undoing "
            "the whole rebalance. The points stay, so you can try again."
        )
        all_row.addWidget(self.reset_btn)
        self.drop_all_btn = _danger_button("⌧ Drop all", self._drop_all_points)
        self.drop_all_btn.setToolTip(
            "Drop all points: remove every point and put the colormap back to "
            "its normal spacing. Unlike Reset, the points themselves go too."
        )
        all_row.addWidget(self.drop_all_btn)
        root.addWidget(self.point_fold)

        # -- a point's value, typed beside its handle (data values) ------------
        # Double-click a handle: a small box over its value tag takes a value.
        # Right-click the bar: put a point, or the middle color, at a level.
        self.inline_edit = QLineEdit(self.result_track)
        self.inline_edit.setStyleSheet(UI_EDIT_STYLE)
        self.inline_edit.setFixedHeight(24)
        self.inline_edit.setFixedWidth(90)
        self.inline_edit.hide()
        self.inline_edit.setToolTip("A value for this point: Enter puts its color there")
        self.inline_edit.returnPressed.connect(self._inline_done)
        self.inline_edit.editingFinished.connect(self.inline_edit.hide)
        self._inline_index: Optional[int] = None
        self.middle_note = QLabel("")
        self.middle_note.setStyleSheet(UI_LABEL)
        self.middle_note.setVisible(False)    # (only when it has something to say)
        root.addWidget(self.middle_note)

        self.stretch_label = QLabel("")
        self.stretch_label.setStyleSheet(UI_LABEL)
        self.stretch_label.setWordWrap(True)
        root.addWidget(self.stretch_label)


        root.addStretch()

        # -- wiring ---------------------------------------------------------
        self.package_combo.currentIndexChanged.connect(self._on_package_changed)
        self.cat_combo.currentTextChanged.connect(self._on_category_changed)
        self.source_combo.currentTextChanged.connect(self._on_source_changed)
        self.reverse_toggle.toggledState.connect(self._on_reverse)

        self.source_track.trackClicked.connect(self._add_point_at_source)
        self.result_track.trackClicked.connect(self._add_point_at_result)
        self.result_track.handlePicked.connect(self._select_point)
        self.result_track.handleMoved.connect(self._drag_point)
        self.result_track.handleDoubleClicked.connect(self._edit_point_value)
        import values as _values
        _values.NOTIFY.changed.connect(self._show_to_units)
        self._show_to_units()
        self.result_track.contextRequested.connect(self._result_menu)

        self.from_field.fractionEdited.connect(self._set_from)
        self.to_field.fractionEdited.connect(self._set_to)
        link_slider_and_field(self.levels_slider, self.levels_field,
                              self._on_levels_changed)
        link_slider_and_field(self.shift_slider, self.shift_field,
                              self._on_shift_changed)

        self.set_discrete(False)
        self._populate_sources(self.source_name)
        self._reload_base()

    # -- source colormap ----------------------------------------------------
    def _reload_base(self):
        """Re-sample the source colormap, then redraw everything from it."""
        self._base_colors = cu.roll_hex_list(
            [cu.hex_from_rgba(c) for c in
             cu.sample_colormap(self.source_name, cu.REBALANCE_N,
                                reversed_=self.reversed_)],
            self.shift)
        self._refresh()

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
        there.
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
        selected = self._populate_sources(prefer=self.source_name)
        if selected and selected != self.source_name:
            self._on_source_changed(selected)

    def _on_source_changed(self, name: str):
        if not name:
            return
        self.source_name = name
        # The points are positions, not colors, so they survive a change of
        # colormap — swapping RdBu for coolwarm keeps your 70/30 split and
        # just re-colors it, which is the whole reason to try another map.
        self._reload_base()

    def _on_reverse(self, checked: bool):
        if bool(checked) != bool(self.reversed_) and self.mirror_points:
            self._mirror_edits()
        self.reversed_ = checked
        self.source_combo.set_reversed(checked)
        self._reload_base()

    def _on_mirror_points(self, on: bool):
        self.mirror_points = bool(on)

    def _mirror_edits(self):
        """Flip the points end to end (a point grabbed at 30% and put at 40%
        is now grabbed at 70% and put at 60%), and the shift with them, so
        the reversed result is the edited one read backwards."""
        n = len(self.anchors)
        self.anchors = cu.normalize_anchors([(1.0 - s, 1.0 - d) for s, d in self.anchors])
        if self.selected is not None and 0 <= self.selected < n:
            self.selected = n - 1 - self.selected
        if abs(self.shift) > 1e-9:
            percent = max(SHIFT_MIN, min(SHIFT_MAX, int(round(-self.shift * 100))))
            self.shift = percent / 100.0
            blocked = self.shift_slider.blockSignals(True)
            self.shift_slider.setValue(percent)
            self.shift_slider.blockSignals(blocked)
            self.shift_field.set_value(percent)
            self._update_shift_note()


    def is_edited(self) -> bool:
        """True when any point has actually been moved off where it started."""
        return any(abs(s - d) > 1e-9 for s, d in self.anchors)

    def _insert_anchor(self, src: float, dst: float):
        """Add a point and leave it selected, wherever it sorts to."""
        self.anchors.append((src, dst))
        self.anchors = cu.normalize_anchors(self.anchors)
        # normalize sorts, so find where this one landed rather than assuming.
        nearest, best = 0, None
        for i, (s, _d) in enumerate(self.anchors):
            gap = abs(s - src)
            if best is None or gap < best:
                nearest, best = i, gap
        self.selected = nearest
        self._refresh()

    def _add_point(self):
        src = cu.widest_gap_midpoint(self.anchors)
        self._insert_anchor(src, cu.output_position_of(self.anchors, src))

    def _add_point_at_source(self, src: float):
        """Clicked the source bar: grab the color that lives there."""
        self._insert_anchor(src, cu.output_position_of(self.anchors, src))

    def _add_point_at_result(self, dst: float):
        """Clicked the result bar in open space: grab whatever shows there.

        Both bars add a point that lies exactly on the current map, so the
        colormap does not so much as flicker when you add one. A point that
        moved the colors merely by existing would make the bar jump under the
        cursor at the moment you were aiming at it.
        """
        import values as _values
        dst = _values.snap_drag(dst)     # (Alt: free)
        self._insert_anchor(cu.source_position_at(self.anchors, dst), dst)

    def _remove_point(self):
        if self.selected is None or not self.anchors:
            return
        del self.anchors[self.selected]
        if not self.anchors:
            self.selected = None
        else:
            self.selected = min(self.selected, len(self.anchors) - 1)
        self._refresh()

    def _drop_all_points(self):
        """Take every point off the bar and leave the colormap as it ships.

        The difference from Reset weights is worth keeping straight: Reset
        un-moves the points but keeps them, so you can re-drag the same
        positions; this clears the slate. Both are offered because after a few
        minutes' work the positions you chose are themselves worth something.
        """
        if not self.anchors:
            return
        plural = "s" if len(self.anchors) != 1 else ""
        if not confirm(
            self, "Drop all points",
            f"Remove all {len(self.anchors)} point{plural} from the bar?\n\n"
            "The colormap goes back to its normal spacing and the points are "
            "gone. This can't be undone.",
        ):
            return
        self.anchors = []
        self.selected = None
        self._refresh()

    def _reset_weights(self):
        if not self.is_edited():
            return
        if not confirm(
            self, "Reset weights",
            "Put every point back where it was grabbed?\n\nThe colormap "
            "returns to its original spacing. The points stay where they "
            "are, so you can move them again.",
        ):
            return
        self.anchors = [(s, s) for s, _d in self.anchors]
        self._refresh()

    def _reset_point(self, index: int):
        """One point back where it was grabbed (right-click on it)."""
        if not 0 <= index < len(self.anchors):
            return
        src = self.anchors[index][0]
        same = lambda a: abs(a[0] - src) < 1e-6                         # noqa: E731
        # Any other point that would now be on its wrong side goes (the
        # colors stay in order), as when a point is placed at a value.
        others = [a for a in self.anchors if not same(a)]
        kept = [a for a in others if (a[0] < src) == (a[1] < src)]
        self.anchors = cu.normalize_anchors(kept + [(src, src)])
        self.selected = next((i for i, a in enumerate(self.anchors) if same(a)), None)
        dropped = len(others) - len(kept)
        self._say_note(f"{dropped} point{'s' if dropped > 1 else ''} on the other side "
                       "dropped, to keep the colors in order." if dropped else "")
        self._refresh()

    def _select_point(self, index: int):
        if 0 <= index < len(self.anchors):
            self.selected = index
            self._refresh(redraw_tracks=False)

    # -- data values -----------------------------------------------------------
    def _place_at(self, src: float, value: float) -> bool:
        """The color grabbed at `src` (of the source) put exactly at `value`
        (data values): that point moved, or added, and any point now on its
        wrong side dropped, so the colors stay in order."""
        import values as _values
        scale = _values.SCALE
        if not scale.active():
            return False
        if not scale.vmin <= value <= scale.vmax:
            self._say_note(f"{scale.fmt(value)} is outside "
                                     f"{scale.fmt(scale.vmin)} to {scale.fmt(scale.vmax)}")
            return False
        self._say_note("")
        gap = cu.REBALANCE_MIN_GAP
        dst = min(max(scale.fraction_of(value), gap), 1.0 - gap)
        same = lambda a: abs(a[0] - src) < 1e-6                     # noqa: E731
        kept = [a for a in self.anchors if not same(a) and (a[0] < src) == (a[1] < dst)]
        self.anchors = cu.normalize_anchors(kept + [(src, dst)])
        self.selected = next((i for i, a in enumerate(self.anchors) if same(a)), None)
        self._refresh()
        return True

    def _place_middle(self, value: float = 0.0):
        """The source's middle color (a diverging map's white) at `value`."""
        self._place_at(0.5, float(value))

    def _result_menu(self, fraction: float, where):
        """Right-click on the result: a point here, the middle color here, or
        the selected point's color here; at a level when one is near."""
        import values as _values
        from PySide6.QtWidgets import QMenu
        scale = _values.SCALE
        dst = _values.snap_drag(fraction)
        menu = QMenu(self)
        # Right-clicked on a point: drop it (first), or pick it.
        near = self.result_track.nearest_mark(fraction * max(1, self.result_track.width()))
        if near is not None and 0 <= near < len(self.anchors):
            self._select_point(near)
            src, dst_now = self.anchors[near]
            back = menu.addAction(f"Put point {near + 1} back where it was grabbed")
            back.setToolTip("Its default place: the color goes back to where it is in "
                            "the source colormap")
            back.setEnabled(abs(src - dst_now) > 1e-9)
            back.triggered.connect(lambda _c=False, i=near: self._reset_point(i))
            drop = menu.addAction(f"Drop point {near + 1}")
            drop.setToolTip("Take this point out: the colormap re-flows round the others")
            drop.triggered.connect(lambda _c=False, i=near: self._drop_point(i))
            menu.addSeparator()
        words = (f" at {scale.fmt(scale.value_at(dst))}" + (f" {scale.units}" if scale.units
                                                          else "")) if scale.active() else ""
        add = menu.addAction(f"Put a point here{words}")
        add.triggered.connect(lambda: self._insert_anchor(
            cu.source_position_at(self.anchors, dst), dst))
        if scale.active():
            mid = menu.addAction(f"Put the middle color here{words}")
            mid.triggered.connect(lambda: self._place_middle(scale.value_at(dst)))
            if self.selected is not None and self.anchors:
                src = self.anchors[self.selected][0]
                sel = menu.addAction(f"Move point {self.selected + 1} here{words}")
                sel.triggered.connect(lambda: self._place_at(src, scale.value_at(dst)))
        try:
            menu.exec(where)
        except Exception:                      # noqa: BLE001 - (no window system)
            pass

    def _show_to_units(self):
        """"→ placed at (Sv)" with data values, "→ placed at" (a percent) without."""
        import values as _values
        s = _values.SCALE
        try:
            units = f" ({s.units})" if s.active() and s.units else ""
            self.to_label.setText(f"\u2192  placed at{units}")
        except RuntimeError:                   # (deleted)
            pass

    def _say_note(self, text: str):
        self.middle_note.setText(text)
        self.middle_note.setVisible(bool(text))

    def _drop_point(self, index: int):
        """Take out one point (right-click on it › Drop point)."""
        if 0 <= index < len(self.anchors):
            self.selected = index
            self._remove_point()

    def _edit_point_value(self, index: int):
        """Double-clicked handle: type a value for it in a box over its tag."""
        import values as _values
        if not _values.SCALE.active() or not (0 <= index < len(self.anchors)):
            return
        self._select_point(index)
        self._inline_index = index
        rect = self.result_track.tag_rect(index)
        scale = _values.SCALE
        self.inline_edit.setText(scale.fmt(scale.value_at(self.anchors[index][1])))
        if rect is not None:
            self.inline_edit.move(rect.left(), max(0, rect.top() - 3))
        self.inline_edit.show()
        self.inline_edit.raise_()
        self.inline_edit.setFocus()
        self.inline_edit.selectAll()

    def _inline_done(self):
        index = self._inline_index
        self.inline_edit.hide()
        if index is None or not (0 <= index < len(self.anchors)):
            return
        try:
            value = float(self.inline_edit.text().strip().replace("\u2212", "-"))
        except ValueError:
            self._say_note("Type a number")
            return
        self._place_at(self.anchors[index][0], value)

    def use_source(self, key: str, name: str):
        """Start from this colormap (an imported one, say): its package and
        name chosen in the pickers."""
        i = self.package_combo.findData(key) if hasattr(self.package_combo, "findData") else -1
        if i >= 0:
            self.package_combo.setCurrentIndex(i)
        self.source_key = key
        self._populate_sources(prefer=name)
        self.source_name = name
        self.anchors = []
        self.selected = None
        self._reload_base()

    def _drag_point(self, index: int, dst: float):
        """A handle was dragged. Only its destination moves — where the color
        was grabbed from is what makes it *that* color, so a drag must not
        change it. Near a level (with data values) it lands on it, unless Alt
        (⌥) is held."""
        if not (0 <= index < len(self.anchors)):
            return
        import values as _values
        dst = _values.snap_drag(dst)     # (Alt: free)
        src, _old = self.anchors[index]
        gap = cu.REBALANCE_MIN_GAP
        low = self.anchors[index - 1][1] + gap if index > 0 else gap
        high = (self.anchors[index + 1][1] - gap if index < len(self.anchors) - 1
                else 1.0 - gap)
        self.anchors[index] = (src, min(max(dst, low), max(low, high)))
        self.selected = index
        self._refresh()

    def _set_from(self, value: float):
        if self.selected is None:
            return
        _src, dst = self.anchors[self.selected]
        self.anchors[self.selected] = (value, dst)
        self.anchors = cu.normalize_anchors(self.anchors)
        self._refresh()

    def _set_to(self, value: float):
        if self.selected is None:
            return
        self._drag_point(self.selected, value)

    # -- shifting -----------------------------------------------------------
    def _on_shift_changed(self, percent: int):
        self.shift = max(SHIFT_MIN, min(SHIFT_MAX, int(percent))) / 100.0
        self._update_shift_note()
        # The roll is applied to the sampled source, so re-read it rather
        # than rolling what is already rolled — otherwise dragging the slider
        # would compound instead of setting an absolute position.
        self._reload_base()

    def _reset_shift(self):
        self.shift_slider.setValue(0)

    def _update_shift_note(self):
        if abs(self.shift) < 0.005:
            self.shift_note.setText("")
            return
        direction = "toward the high end" if self.shift > 0 else "toward the low end"
        self.shift_note.setText(
            f"rolled {abs(self.shift) * 100:.0f}% {direction}")

    # -- continuous / discrete ---------------------------------------------
    def set_discrete(self, on: bool):
        self.discrete = bool(on)
        style_segment((self.continuous_btn, self.discrete_btn),
                      1 if self.discrete else 0)
        for w in (self.levels_label, self.levels_slider, self.levels_field):
            w.setEnabled(self.discrete)
        self._refresh()

    def _on_levels_changed(self, n: int):
        self.n_levels = max(BOXES_MIN, min(LEVELS_MAX, int(n)))
        if self.discrete:
            self._refresh()

    # -- redraw -------------------------------------------------------------
    def colors(self) -> List[str]:
        """The rebalanced colormap as a smooth ramp, before any banding."""
        if not self._base_colors:
            return []
        return cu.rebalance_hex_list(self._base_colors, self.anchors, cu.REBALANCE_N)

    def output_colors(self) -> List[str]:
        """What this tab hands on: the ramp, or n_levels colors from it.

        Discrete emits the band colors themselves rather than a stepped ramp,
        which is what the discretize tab does with its boxes — so the two tabs
        mean the same thing by "this colormap has N levels" and the preview
        dock and the exports treat them the same way.
        """
        colors = self.colors()
        if colors and self.discrete:
            return cu.resample_hex_list(colors, self.n_levels)
        return colors

    def _result_track_colors(self) -> List[str]:
        """What the lower bar paints — stepped when discrete.

        The emitted N colors would be drawn as a gradient *through* them by a
        track that blends between its colors, which would show a banded
        colormap as a smooth one. The bands are written out at full length
        instead, so the bar shows what the colormap actually is.
        """
        colors = self.colors()
        if colors and self.discrete:
            return cu.quantize_hex_list(colors, self.n_levels, cu.REBALANCE_N)
        return colors

    def _band_colors(self) -> List[str]:
        """The discrete bar's band colors: the rebalanced colormap sampled
        once per band, as the export samples it."""
        colors = self.colors()
        return cu.resample_hex_list(colors, self.n_levels) if colors else []

    def _refresh(self, redraw_tracks: bool = True):
        self.anchors = cu.normalize_anchors(self.anchors)
        if self.selected is not None and self.selected >= len(self.anchors):
            self.selected = len(self.anchors) - 1 if self.anchors else None

        if redraw_tracks:
            self.source_track.set_colors(self._base_colors)
            self.result_track.set_colors(self._result_track_colors())
            # Discrete: the bar is drawn as its bands themselves — flat cells,
            # nothing blended across their edges — with faint lines between.
            self.result_track.set_bands(self._band_colors() if self.discrete else None)
        self.source_track.set_marks([s for s, _d in self.anchors], self.selected)
        self.result_track.set_marks([d for _s, d in self.anchors], self.selected)

        self._update_readout()
        self._update_buttons()
        if redraw_tracks:
            self._emit()

    def _update_readout(self):
        n = len(self.anchors)
        if self.selected is None or not self.anchors:
            self.point_label.setText("No points" if not n else f"{n} points")
            self.from_field.setEnabled(False)
            self.to_field.setEnabled(False)
            self.stretch_label.setText(
                "No points yet — the colormap is evenly spaced. Click "
                "either bar to put one on a color."
            )
            return

        self.from_field.setEnabled(True)
        self.to_field.setEnabled(True)
        src, dst = self.anchors[self.selected]
        self.point_label.setText(f"Point {self.selected + 1} of {n}")
        self.from_field.set_fraction(src)
        self.to_field.set_fraction(dst)

        below, above = cu.stretch_around(self.anchors, self.selected)
        self.stretch_label.setText(
            f"Everything below this point: {_stretch_words(below)}.  "
            f"Everything above it: {_stretch_words(above)}."
        )

    def _update_buttons(self):
        self.remove_btn.setEnabled(self.selected is not None and bool(self.anchors))
        # There is only so much room to subdivide before the points collide.
        room = len(self.anchors) + 1 < int(1.0 / cu.REBALANCE_MIN_GAP)
        self.add_btn.setEnabled(room)
        self.reset_btn.setEnabled(self.is_edited())
        # Drop all is live whenever there is a point to drop, moved or not —
        # points you placed and never used are still clutter worth clearing.
        self.drop_all_btn.setEnabled(bool(self.anchors))

    def _emit(self):
        colors = self.output_colors()
        if colors:
            self.colormapChanged.emit(colors)

    def emit_current(self):
        """Re-broadcast the current colormap (used to seed the live preview)."""
        self._emit()

    def preview_marks(self) -> List[float]:
        """The points, where they now sit on the result bar."""
        return sorted(d for _s, d in self.anchors)

    def reset(self):
        """Back to one point in the middle of the starting colormap."""
        self.anchors = [(REBALANCE_DEFAULT_POINT, REBALANCE_DEFAULT_POINT)]
        self.selected = 0
        self.reversed_ = REBALANCE_DEFAULT_REVERSED
        self.reverse_toggle.set_checked(self.reversed_)
        self.n_levels = BOXES_DEFAULT
        self.levels_slider.setValue(BOXES_DEFAULT)
        self.levels_field.set_value(BOXES_DEFAULT)
        self.set_discrete(False)
        self.shift = 0.0
        self.shift_slider.setValue(0)
        self.shift_field.set_value(0)
        self._update_shift_note()
        self.source_key = cu.MATPLOTLIB_SOURCE
        self._show_source_choice(self.source_key, cu.category_of(REBALANCE_DEFAULT_CMAP))
        self.source_name = self._populate_sources(REBALANCE_DEFAULT_CMAP) or REBALANCE_DEFAULT_CMAP
        self._reload_base()

    def _show_source_choice(self, key: str, category: Optional[str]) -> None:
        """The package and category boxes set to `key` and `category`
        (signals held: what they would do is done by the caller)."""
        index = self.package_combo.findData(key)
        if index >= 0:
            self.package_combo.blockSignals(True)
            self.package_combo.setCurrentIndex(index)
            self.package_combo.blockSignals(False)
        if category and cu.category_allowed(key, category):
            self.cat_combo.blockSignals(True)
            self.cat_combo.setCurrentText(category)
            self.cat_combo.blockSignals(False)

    def reload_if_from_project(self) -> None:
        """When the source is another tab of this project ("This project"),
        take its colors again: a project's tabs are loaded one by one, and
        this tab may have read another before that one was loaded."""
        if self.source_key == cu.STUDIO_SOURCE:
            self._populate_sources(prefer=self.source_name)
            self._reload_base()

    # -- project state ------------------------------------------------------
    def project_state(self) -> dict:
        return {
            "cmap_name": self.source_name,
            "source_key": self.source_key,
            "category": self.cat_combo.currentText(),
            "reversed": self.reversed_,
            "anchors": [[s, d] for s, d in self.anchors],
            "selected": self.selected,
            "discrete": self.discrete,
            "n_levels": self.n_levels,
            "shift": self.shift,
            "mirror_points": self.mirror_points,
        }

    def load_project_state(self, data: dict):
        if not isinstance(data, dict):
            return
        key = data.get("source_key")
        if isinstance(key, str) and key in cu.SOURCE_BY_KEY:
            self.source_key = key
        # The package and category as saved (an older project has no
        # category: all colormaps), so the saved colormap is in the list and
        # is the one rebuilt, not the first of whatever category was showing.
        self._show_source_choice(self.source_key, data.get("category") or cu.ALL_CATEGORY)
        self.reversed_ = bool(data.get("reversed", False))
        self.reverse_toggle.set_checked(self.reversed_)
        self.source_combo.set_reversed(self.reversed_)
        self.mirror_points = bool(data.get("mirror_points", True))
        self.mirror_switch.set_checked_silent(self.mirror_points)

        try:
            self.n_levels = max(BOXES_MIN, min(LEVELS_MAX,
                                               int(data.get("n_levels", BOXES_DEFAULT))))
        except (TypeError, ValueError):
            self.n_levels = BOXES_DEFAULT
        self.levels_slider.setValue(self.n_levels)
        self.levels_field.set_value(self.n_levels)
        self.set_discrete(bool(data.get("discrete", False)))

        try:
            self.shift = float(data.get("shift", 0.0))
        except (TypeError, ValueError):
            self.shift = 0.0
        self.shift_slider.blockSignals(True)
        self.shift_slider.setValue(int(round(self.shift * 100)))
        self.shift_slider.blockSignals(False)
        self.shift_field.set_value(int(round(self.shift * 100)))
        self._update_shift_note()

        pairs = []
        for item in data.get("anchors", []) or []:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                pairs.append((item[0], item[1]))
        self.anchors = cu.normalize_anchors(pairs)

        index = data.get("selected")
        self.selected = (index if isinstance(index, int) and 0 <= index < len(self.anchors)
                         else (0 if self.anchors else None))
        wanted = data.get("cmap_name")
        if wanted and wanted not in self._available_names():
            self._show_source_choice(self.source_key, cu.ALL_CATEGORY)
        self.source_name = self._populate_sources(wanted) or self.source_name
        self._reload_base()
