"""
layer_colorbar.py

The Colorbar card: orientation, size and gap, label, ticks; and its
settings window (ColorbarDialog, opened by ⚙ Label, ⚙ Ticks and ⚙ Marks
alike) for the text and the tick marks, side by side.

A mixin of LayerPanel (layer_panel.py): it builds its controls into the
panel and reads and writes the layer's settings through the panel's self.s,
_set and small builders (_row, _edit, _swatch, _pick ...).
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict

from PySide6.QtWidgets import (
    QDialog, QGridLayout, QHBoxLayout, QPlainTextEdit, QSizePolicy, QVBoxLayout, QWidget,
)

from esdtools.ui import fonts
from esdtools.render import map_render as mr
from esdtools.ui import studio as studio_ui
from esdtools.tools.plotter.layer_common import _amp

if TYPE_CHECKING:
    from esdtools.tools.plotter.layer_panel import LayerPanel


#: The colorbar's Width, Height, Pad and Scale boxes: the narrowest they get
#: (they share the row's width equally).
SIZE_FIELD_W = 60


def _share_width(field) -> None:
    """A number box that takes its column's share of the row (not a fixed width)."""
    from PySide6.QtWidgets import QSizePolicy
    field.setMinimumWidth(SIZE_FIELD_W)
    field.setMaximumWidth(16777215)
    field.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)


class ColorbarPart:
    """The Colorbar card of a layer's tab. A mixin of LayerPanel."""

    # ======================================================================
    # Colorbar
    # ======================================================================
    def _build_colorbar(self):
        C, T = self.C, self.T
        card = C.Card("Colorbar")
        # Show, at the heading's right: on with Horizontal or Vertical; on by
        # itself, the colorbar comes back Horizontal (the default).
        self.cbar_show_chip = C.ToggleChip("Show", True, "Show the colorbar (off: hidden)",
                                           height=26)
        self.cbar_show_chip.setFixedWidth(84)
        self.cbar_show_chip.clicked.connect(lambda on: self._on_cbar_show(bool(on)))
        card.add_head_widget(self.cbar_show_chip)
        # Reset at the right of Show: the colorbar's settings only.
        keys = tuple(k for k in mr.settings_for(self.kind, {})
                     if k.startswith("cbar_") or k == "colorbar") + ("cbar_auto",)
        self.cbar_reset = self._card_reset(card, keys, "Colorbar")
        row = QHBoxLayout()
        row.setSpacing(6)
        self.horiz_chip = C.ToggleChip("Horizontal", True, "Below the map")
        self.vert_chip = C.ToggleChip("Vertical", False, "To the right of the map")
        self.horiz_chip.clicked.connect(lambda: self._on_orientation("horizontal"))
        self.vert_chip.clicked.connect(lambda: self._on_orientation("vertical"))
        row.addWidget(self.horiz_chip)
        row.addWidget(self.vert_chip)
        card.body.addLayout(row)
        card.body.addWidget(C.label("Click the selected one again, or Show, to hide the "
                                    "colorbar.", T.LABEL_SMALL, wrap=True))

        # Width, height, pad and scale side by side, each titled above its box:
        # four columns of one width sharing the whole row; Default size under
        # them.
        sizes = QGridLayout()
        sizes.setHorizontalSpacing(8)
        sizes.setVerticalSpacing(3)
        self.cbar_fields = {}
        for col, (key, text, tip) in enumerate((
                ("cbar_width", "Width", "How wide the colorbar is, as a percentage of the "
                                        "map's width"),
                ("cbar_height", "Height", "How tall the colorbar is, as a percentage of the "
                                          "map's height"),
                ("cbar_pad", "Pad", "The gap between the map and the colorbar, as a "
                                    "percentage of the map. Negative pulls the colorbar "
                                    "over the map (down to -100 %)."))):
            sizes.addWidget(C.label(text, T.LABEL), 0, col)
            low = -100.0 if key == "cbar_pad" else 0.0
            f = C.FloatField(10.0, low, 200.0, decimals=1, suffix=" %", width=SIZE_FIELD_W)
            _share_width(f)
            f.setToolTip(tip)
            f.valueEdited.connect(lambda v, k=key: self._set(k, round(v / 100.0, 4)))
            self.cbar_fields[key] = f
            sizes.addWidget(f, 1, col)
        sizes.addWidget(C.label("Scale", T.LABEL), 0, 3)
        self.scale_field = C.FloatField(1.0, 0.3, 3.0, decimals=2, width=SIZE_FIELD_W)
        _share_width(self.scale_field)
        self.scale_field.setToolTip("Scales the whole colorbar, its size and its text: "
                                    "0.3 to 3")
        self.scale_field.valueEdited.connect(lambda v: self._set("cbar_scale", round(v, 2)))
        sizes.addWidget(self.scale_field, 1, 3)
        for col in range(4):
            sizes.setColumnStretch(col, 1)          # the same width, the whole row
        card.body.addLayout(sizes)
        row = QHBoxLayout()
        row.setSpacing(8)
        reset = self.cbar_reset_btn = C.ghost_button("Default size", self._reset_cbar_size,
                               "Width, height, pad and scale back to their defaults",
                               height=30, pad_x=10)
        reset.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.fit_text(reset, 10)
        row.addWidget(reset)
        row.addStretch(1)
        card.body.addLayout(row)

        from esdtools.ui.widgets import divider
        card.body.addWidget(divider())          # the size above, the text below
        # The label, under a title of its own with ⚙ Label (its text style) at
        # the right, just above the box.
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(C.label("Label", T.LABEL))
        # The label's size, often changed: here as well as in the window.
        self.cbar_label_size = self._cbar_size_field(
            "cbar_label_size", "The label's size. Grey: the default, which follows the "
            "colorbar's scale (12 pt at scale 1). Type 0 to go back to it.")
        row.addWidget(self.cbar_label_size)
        row.addStretch(1)
        self.cbar_text_btn = C.settings_button(
            "Label", self._open_text_style,
            "Settings for the label (and the numbers): font size, weight, slant, family "
            "and color")
        row.addWidget(self.cbar_text_btn)
        card.body.addLayout(row)
        self.cbar_label = self._edit("The variable's name and units")
        self.cbar_label.setToolTip("The text beside the colorbar. Leave empty for the "
                                   "variable's name and units. Filled in: {var} the "
                                   "variable's name (tas), {long_name} its long name, "
                                   "{unit} the units after pre-processing, e.g. "
                                   "“{long_name} ({unit})”. \\n starts a new line.")
        self.cbar_label.editingFinished.connect(
            lambda: self._set("cbar_label", self.cbar_label.text().strip()))
        # Symbols (ui/symbols.py) between the label's size and ⚙ Label.
        from esdtools.ui import symbols
        self.cbar_symbols = symbols.button([self.cbar_label], height=28)
        row.insertWidget(2, self.cbar_symbols)
        card.body.addWidget(self.cbar_label)
        self.cbar_text_note = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.cbar_text_note)

        card.body.addWidget(divider())          # the label above, the ticks below
        # Ticks: typed like levels, independent of the colors' range; the box
        # the whole width of the card, under its title, and at the title's right
        # ⚙ Ticks: the same text window (it sets the numbers' font too).
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(C.label("Ticks", T.LABEL))
        # The tick numbers' size, as the label's above.
        self.cbar_tick_size = self._cbar_size_field(
            "cbar_tick_size", "The tick numbers' size. Grey: the default, which follows "
            "the colorbar's scale (10 pt at scale 1). Type 0 to go back to it.")
        row.addWidget(self.cbar_tick_size)
        # "Every level": a tick at every level (types "levels" in the box),
        # beside the size.
        self.every_level_btn = C.ghost_button(
            "Every level", lambda: self._set_ticks_text(mr.TICKS_AT_LEVELS),
            "A tick and its number at every level (every box's edge): types "
            "“levels” in the box below", height=28, pad_x=10)
        self.every_level_btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.fit_text(self.every_level_btn, 10)
        row.addWidget(self.every_level_btn)
        row.addStretch(1)
        self.ticks_text_btn = C.settings_button(
            "Ticks", self._open_text_style,
            "Settings for the tick numbers (and the label): font size, weight, slant, "
            "family and color")
        row.addWidget(self.ticks_text_btn)
        card.body.addLayout(row)
        self.ticks_edit = self._edit("Automatic.  e.g. -10, 0, 10  ·  0:5:50  ·  levels[::2]")
        self.ticks_edit.setToolTip(
            "Where the colorbar's tick marks and numbers go, typed like levels "
            "(numbers, start:step:stop, or numpy: np.linspace(0, 50, 6)), or "
            "levels: a tick at every level, the edge of every box (the Levels "
            "the colors use, kept in step when they change), or some of them, as "
            "Python slices a list (counting from 0): levels[::5] every 5th level from "
            "the first, levels[1::10] every 10th from the second, levels[2:-2] all but "
            "two at each end. This doesn't change the colors or their range; ticks "
            "outside the range don't show. Empty: automatic.")
        self.ticks_edit.editingFinished.connect(self._commit_ticks)
        card.body.addWidget(self.ticks_edit)
        self.ticks_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.ticks_note.setVisible(False)           # only to say what is wrong
        card.body.addWidget(self.ticks_note)
        # Which way the tick marks point, under the ticks: "Marks" and its
        # settings (length, width, color, words for numbers, their angle, minor
        # ticks) on one line, as Label and Ticks have theirs; then Out, In and In
        # & out, one width each, sharing the whole row.
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(C.label("Marks", T.LABEL))
        row.addStretch(1)
        self.tick_adv_btn = C.settings_button(
            "Marks", self._open_tick_dialog,
            "Settings for the tick marks: length, width and color; words instead of "
            "numbers (0 = dry, 10 = wet); the numbers' angle; minor ticks")
        row.addWidget(self.tick_adv_btn)
        card.body.addLayout(row)
        self.tick_dir = C.Segmented([(_amp(label), key) for key, label in mr.TICK_DIRS.items()],
                                    "out", height=28,
                                    tips=["Tick marks point away from the bar",
                                          "Tick marks point into the bar",
                                          "Tick marks cross the bar's edge"])
        self.tick_dir.changed.connect(lambda v: self._set("cbar_tick_dir", v))
        C.equal_buttons(self.tick_dir, T, font_px=T.BUTTON_FS, pad_x=8)
        card.body.addWidget(self.tick_dir)
        # ⚙ Label, ⚙ Ticks and ⚙ Marks: one width, one above the other.
        C.same_width([self.cbar_text_btn, self.ticks_text_btn, self.tick_adv_btn],
                     font_px=T.BUTTON_FS, pad_x=10)
        self.tick_adv_note = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.tick_adv_note)
        self.col.addWidget(card)

    def _cbar_size_field(self, key: str, tip: str):
        """A text size box (points) for the Label or Ticks title row."""
        f = self.C.FloatField(0.0, 0.0, 72.0, decimals=1, suffix=" pt", width=72)
        f.setToolTip(tip)
        f.valueEdited.connect(lambda v, k=key: self._set(k, v if v > 0 else None))
        return f

    def _on_cbar_show(self, on: bool):
        """Show: the colorbar on (Horizontal, the default) or off."""
        if not on:
            self._set("colorbar", False)
            return
        self._on_orientation("horizontal")       # (the default; its own sizes kept)

    def _on_orientation(self, which: str):
        on = bool(self.s.get("colorbar", True))
        current = self.s.get("cbar_orientation", "horizontal")
        if on and current == which:
            self._set("colorbar", False)            # a second click hides it
            return
        if current != which:
            # Sizes are per orientation: a horizontal bar's width is not a
            # sensible width for a vertical one. Remember what was set for
            # the orientation being left, and bring back whatever was last
            # set (this session) for the one being switched to, instead of
            # resetting it to the defaults every time.
            cache = dict(self.s.get("cbar_sizes") or {})
            cache[current] = {k: self.s.get(k) for k in
                              ("cbar_width", "cbar_height", "cbar_pad")}
            restore = cache.get(which) or {}
            self._set_many(colorbar=True, cbar_orientation=which, cbar_sizes=cache,
                           cbar_width=restore.get("cbar_width"),
                           cbar_height=restore.get("cbar_height"),
                           cbar_pad=restore.get("cbar_pad"))
        else:
            self._set("colorbar", True)

    def _set_ticks_text(self, text: str):
        self.ticks_edit.setText(text)
        self._commit_ticks()

    def _commit_ticks(self):
        text = self.ticks_edit.text().strip()
        if mr.ticks_at_levels(text):
            text = mr.TICKS_AT_LEVELS              # "all", "every": one spelling kept
            self.ticks_edit.setText(text)
        if text == (self.s.get("cbar_ticks") or ""):
            return
        if mr.levels_slice(text) is not None:
            error = ""                             # (a slice of the levels: levels[1::10])
        elif text == mr.TICKS_AT_LEVELS:
            error = ""
        else:
            _values, error = mr.parse_levels(text)
            if error and "[" in text and "levels" in text.lower():
                error = ("A slice of the levels is written levels[start:stop:step], each "
                         "part a whole number or left out: levels[1::10], levels[::5].")
        if error:
            self.ticks_note.setText(error)
            self.ticks_note.setStyleSheet(f"color: {self.T.DANGER}; "
                                          f"font-size: {self.T.UI_SMALL_FS}px;")
            self.ticks_note.setVisible(True)
            return
        self.ticks_note.setVisible(False)
        self._set("cbar_ticks", text)

    def _open_tick_dialog(self):
        self._open_colorbar_dialog()

    @staticmethod
    def _tick_note(s) -> str:
        parts = []
        if s.get("cbar_tick_labels"):
            n = len(mr.parse_tick_labels(s["cbar_tick_labels"])[0])
            parts.append(f"{n} labelled tick{'s' if n != 1 else ''}")
        if s.get("cbar_tick_rotation"):
            parts.append(f"numbers at {float(s['cbar_tick_rotation']):g}°")
        if s.get("cbar_tick_length") is not None:
            parts.append(f"length {float(s['cbar_tick_length']):g} pt")
        if s.get("cbar_tick_width") is not None:
            parts.append(f"width {float(s['cbar_tick_width']):g} pt")
        if s.get("cbar_tick_mark_color"):
            parts.append(f"marks {s['cbar_tick_mark_color']}")
        minor = s.get("cbar_minor", "off")
        if minor == "auto":
            parts.append("minor ticks")
        elif minor == "count":
            parts.append(f"{int(s.get('cbar_minor_n') or 4)} minor ticks between")
        if minor != "off" and s.get("cbar_minor_beyond"):
            parts.append("minor ticks past the end ones")
        return "  \u00B7  ".join(parts)

    def _open_text_style(self):
        self._open_colorbar_dialog()

    def _open_colorbar_dialog(self):
        """⚙ Label, ⚙ Ticks and ⚙ Marks open the one window (ColorbarDialog)."""
        if getattr(self, "_cbar_dialog", None) is None:
            self._cbar_dialog = ColorbarDialog(self)
            # The names the two windows had: kept for what still uses them.
            self._text_dialog = self._tick_dialog = self._cbar_dialog
        self._cbar_dialog.sync(self.s)
        self._cbar_dialog.show()
        self._cbar_dialog.raise_()
        self._cbar_dialog.activateWindow()

    def _text_style_note(self, s) -> str:
        # (The sizes show in their own boxes, on the Label and Ticks rows.)
        parts = []
        if s.get("cbar_label_weight", "normal") != "normal":
            parts.append(s["cbar_label_weight"])
        if s.get("cbar_label_style", "normal") != "normal":
            parts.append(s["cbar_label_style"])
        if s.get("cbar_label_family"):
            parts.append(s["cbar_label_family"])
        if s.get("cbar_label_color"):
            parts.append(s["cbar_label_color"])
        if s.get("cbar_tick_weight", "normal") != "normal":
            parts.append(f"numbers {s['cbar_tick_weight']}")
        if s.get("cbar_tick_style", "normal") != "normal":
            parts.append(f"numbers {s['cbar_tick_style']}")
        if s.get("cbar_tick_family"):
            parts.append(f"numbers {s['cbar_tick_family']}")
        if s.get("cbar_tick_color"):
            parts.append(f"numbers {s['cbar_tick_color']}")
        return ("Label text: " + ", ".join(parts)) if parts else ""

    def _reset_cbar_size(self):
        # Clear the current orientation's remembered size too, or switching
        # away and back would bring back the pre-reset numbers.
        current = self.s.get("cbar_orientation", "horizontal")
        cache = dict(self.s.get("cbar_sizes") or {})
        cache.pop(current, None)
        self._set_many(cbar_width=None, cbar_height=None, cbar_pad=None, cbar_scale=1.0,
                       cbar_sizes=cache)

    def _sync_colorbar(self, s: Dict[str, Any]):
        on = bool(s.get("colorbar", True))
        orient = s.get("cbar_orientation", "horizontal")
        self.horiz_chip.set_checked_silent(on and orient == "horizontal")
        self.vert_chip.set_checked_silent(on and orient == "vertical")
        self.cbar_show_chip.set_checked_silent(on)
        for b in (self.cbar_reset_btn, self.every_level_btn, self.ticks_text_btn):
            b.setEnabled(on)
        width, height, pad = mr.cbar_geometry(s)
        for key, value in (("cbar_width", width), ("cbar_height", height),
                           ("cbar_pad", pad)):
            self.cbar_fields[key].set_value(value * 100.0)
            self.cbar_fields[key].setEnabled(on)
        self.scale_field.set_value(float(s.get("cbar_scale") or 1.0))
        self.scale_field.setEnabled(on)
        if not self.cbar_label.hasFocus():
            self.cbar_label.setText(s.get("cbar_label", ""))
        self.cbar_label.setEnabled(on)
        self.cbar_symbols.setEnabled(on)
        self.cbar_text_btn.setEnabled(on)
        label_pt, tick_pt = mr.cbar_font_sizes({"cbar_scale": s.get("cbar_scale")})
        self.cbar_label_size.set_or_auto(s.get("cbar_label_size"), label_pt)
        self.cbar_tick_size.set_or_auto(s.get("cbar_tick_size"), tick_pt)
        self.cbar_label_size.setEnabled(on)
        self.cbar_tick_size.setEnabled(on)
        if not self.ticks_edit.hasFocus():
            self.ticks_edit.setText(s.get("cbar_ticks", ""))
        words = bool(mr.parse_tick_labels(s.get("cbar_tick_labels") or "")[0])
        self.ticks_edit.setEnabled(on and not words)
        self.ticks_edit.setToolTip(
            "Labelled ticks (⚙ Marks) set where the ticks go." if words else
            "Where the colorbar's tick marks and numbers go, typed like levels. This "
            "doesn't change the colors or their range; ticks outside the range don't "
            "show. Empty: at the levels, or tidy values.")
        self.tick_dir.set_value(s.get("cbar_tick_dir") or "out")
        self.tick_dir.setEnabled(on)
        self.tick_adv_btn.setEnabled(on)
        tick_note = self._tick_note(s)
        self.tick_adv_note.setText(tick_note)
        self.tick_adv_note.setVisible(bool(tick_note))
        if getattr(self, "_cbar_dialog", None) is not None:
            self._cbar_dialog.sync(s)       # its grey defaults follow the scale
        note = self._text_style_note(s)
        self.cbar_text_note.setText(note)
        self.cbar_text_note.setVisible(bool(note))


class ColorbarDialog(QDialog):
    """The colorbar's text and ticks in one window, opened by ⚙ Label,
    ⚙ Ticks and ⚙ Marks alike. Left: the text (the label's size, weight,
    slant, family and color, and the same for the tick numbers). Right: the
    ticks (the marks' direction, length, width and color; words instead of
    numbers and their angle; minor ticks). Changes apply as they are made."""

    def showEvent(self, event):
        # Enter in a field only commits it (see controls.enter_stays_in_fields).
        self.panel.C.enter_stays_in_fields(self)
        super().showEvent(event)

    def __init__(self, panel: "LayerPanel"):
        super().__init__(panel)
        self.panel = panel
        C, T = panel.C, panel.T
        self.setWindowTitle(f"Colorbar text and ticks \u00B7 {panel.layer.name}")
        self.setStyleSheet(T.APP)
        self.setMinimumWidth(820)
        self._syncing = False
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)
        cols = QHBoxLayout()
        cols.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(10)
        right = QVBoxLayout()
        right.setSpacing(10)
        cols.addLayout(left, 1)
        cols.addLayout(right, 1)
        root.addLayout(cols, 1)

        def grid_card(column, title):
            card = C.Card(title)
            grid = QGridLayout()
            grid.setHorizontalSpacing(10)
            grid.setVerticalSpacing(8)
            grid.setColumnStretch(1, 1)
            card.body.addLayout(grid)
            column.addWidget(card)
            return card, grid

        def row(grid, r, text, widget):
            grid.addWidget(C.label(text, T.LABEL), r, 0)
            if isinstance(widget, QWidget):
                grid.addWidget(widget, r, 1)
            else:
                grid.addLayout(widget, r, 1)

        def pt_field(key, lo, hi, tip, default_note):
            f = C.FloatField(0.0, lo, hi, decimals=1, suffix=" pt", width=90)
            f.setToolTip(f"{tip} Grey: the default, {default_note}. Type 0 to go back "
                         f"to it.")
            f.valueEdited.connect(lambda v, k=key: self._set(k, v if v > 0 else None))
            return f

        def families():
            return [("Figure font (Settings)", "")] + [(f, f) for f in fonts.families()]

        # -- left: the text ---------------------------------------------------------------
        _card, g = grid_card(left, "Label")
        self.size = pt_field("cbar_label_size", 0.0, 72.0, "The label's size (also on the "
                             "layer tab).", "which follows the colorbar's scale (12 pt at "
                             "scale 1)")
        row(g, 0, "Size", self.size)
        self.weight = C.Segmented([("Normal", "normal"), ("Bold", "bold")], "normal", height=28)
        self.weight.changed.connect(lambda v: self._set("cbar_label_weight", v))
        row(g, 1, "Weight", self.weight)
        self.slant = C.Segmented([("Upright", "normal"), ("Italic", "italic")], "normal", height=28)
        self.slant.changed.connect(lambda v: self._set("cbar_label_style", v))
        row(g, 2, "Slant", self.slant)
        self.family = C.combo(families(), "")
        self.family.setMaxVisibleItems(20)
        self.family.currentIndexChanged.connect(
            lambda _i: self._set("cbar_label_family", self.family.currentData() or ""))
        row(g, 3, "Family", self.family)
        self.label_color = C.ColorSwatch(30)
        self.label_color.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.label_color.setToolTip("The label's text color. The dashed square means it "
                                    "follows the theme, the default.")
        self.label_color.clicked.connect(
            lambda: self._pick_color("cbar_label_color", "Colorbar label color"))
        row(g, 4, "Color", self.label_color)
        self.label_gap, self.label_shift = self._gap_pair(
            "cbar_label_gap", "cbar_label_shift", "the label")
        row(g, 5, "Place", self._gap_row(self.label_gap, self.label_shift))

        _card, g = grid_card(left, "Tick numbers")
        self.ticks = pt_field("cbar_tick_size", 0.0, 72.0, "The tick numbers' size (also "
                              "on the layer tab).", "which follows the colorbar's scale "
                              "(10 pt at scale 1)")
        row(g, 0, "Size", self.ticks)
        self.tick_weight = C.Segmented([("Normal", "normal"), ("Bold", "bold")], "normal",
                                       height=28)
        self.tick_weight.changed.connect(lambda v: self._set("cbar_tick_weight", v))
        row(g, 1, "Weight", self.tick_weight)
        self.tick_slant = C.Segmented([("Upright", "normal"), ("Italic", "italic")], "normal",
                                      height=28)
        self.tick_slant.changed.connect(lambda v: self._set("cbar_tick_style", v))
        row(g, 2, "Slant", self.tick_slant)
        self.tick_family = C.combo(families(), "")
        self.tick_family.setMaxVisibleItems(20)
        self.tick_family.currentIndexChanged.connect(
            lambda _i: self._set("cbar_tick_family", self.tick_family.currentData() or ""))
        row(g, 3, "Family", self.tick_family)
        self.tick_color = C.ColorSwatch(30)
        self.tick_color.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.tick_color.setToolTip("The numbers along the bar. The dashed square means it "
                                   "follows the theme, the default.")
        self.tick_color.clicked.connect(
            lambda: self._pick_color("cbar_tick_color", "Colorbar number color"))
        row(g, 4, "Color", self.tick_color)
        self.tick_gap, self.tick_shift = self._gap_pair(
            "cbar_tick_gap", "cbar_tick_shift", "the numbers")
        row(g, 5, "Place", self._gap_row(self.tick_gap, self.tick_shift))
        left.addStretch(1)

        # -- right: the ticks ---------------------------------------------------------------
        _card, g = grid_card(right, "Tick marks")
        self.direction = C.Segmented([(_amp(label), key) for key, label in mr.TICK_DIRS.items()],
                                     "out", height=28)
        self.direction.changed.connect(lambda v: self._set("cbar_tick_dir", v))
        row(g, 0, "Direction", self.direction)
        self.tick_length = pt_field("cbar_tick_length", 0.0, 30.0, "How long the marks are.",
                                    "matplotlib's 3.5 pt, times the colorbar's scale")
        self.tick_width = pt_field("cbar_tick_width", 0.0, 10.0, "How thick the marks are.",
                                   "matplotlib's 0.8 pt, times the colorbar's scale")
        pair = QHBoxLayout()
        pair.setSpacing(8)
        pair.addWidget(C.label("Length", T.LABEL_SMALL))
        pair.addWidget(self.tick_length)
        pair.addWidget(C.label("Width", T.LABEL_SMALL))
        pair.addWidget(self.tick_width)
        pair.addStretch(1)
        row(g, 1, "Size", pair)
        self.mark_color = C.ColorSwatch(30)
        self.mark_color.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.mark_color.setToolTip("The tick marks' color. The dashed square means the "
                                   "same color as the numbers, the default.")
        self.mark_color.clicked.connect(self._pick_mark_color)
        row(g, 2, "Color", self.mark_color)

        card, g = grid_card(right, "Words for numbers")
        self.labels = QPlainTextEdit()
        self.labels.setStyleSheet(T.EDIT.replace("QLineEdit", "QPlainTextEdit"))
        self.labels.setFixedHeight(84)
        self.labels.setPlaceholderText("0 = dry, 10 = wet\n(or one per line: 0 = dry)")
        self.labels.setToolTip(
            "Words instead of numbers: value = label, separated by commas (or by new "
            "lines or semicolons when a label has a comma of its own). A value alone "
            "keeps its number. These ticks replace the Ticks typed on the layer tab.")
        row(g, 0, "Labels", self.labels)
        foot = QHBoxLayout()
        self.labels_error = C.label("", f"color: {T.DANGER}; font-size: {T.UI_SMALL_FS}px;")
        self.labels_error.setWordWrap(True)
        foot.addWidget(self.labels_error, 1)
        from esdtools.ui import symbols
        self.labels_symbols = symbols.button([self.labels], parent=self, height=28)
        foot.addWidget(self.labels_symbols)
        clear = C.ghost_button("Clear", self._clear_labels, "Back to numbers", height=28,
                               pad_x=10)
        clear.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.fit_text(clear, 10)
        C.danger_style(clear)
        apply = C.ghost_button("Apply", self._apply_labels, "Use the labels typed above",
                               height=28, pad_x=10)
        apply.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.fit_text(apply, 10)
        foot.addWidget(clear)
        foot.addWidget(apply)
        row(g, 1, "", foot)
        self.rotation = C.SliderField("Angle", 0.0, -90.0, 90.0, decimals=0, suffix="\u00B0",
                                      inline=True, tip="Turn the numbers (or words): 45° "
                                                       "fits long labels under a horizontal bar")
        self.rotation.committed.connect(lambda v: self._set("cbar_tick_rotation", float(v)))
        card.body.addWidget(self.rotation)

        _card, g = grid_card(right, "Minor ticks")
        self.minor = C.Segmented([(label, key) for key, label in mr.MINOR_MODES.items()],
                                 "off", height=28,
                                 tips=["No minor ticks", "matplotlib picks them",
                                       "A set number between two numbered ticks"])
        self.minor.changed.connect(lambda v: self._set("cbar_minor", v))
        row(g, 0, "Show", self.minor)
        self.minor_n = C.FloatField(4, 1, 20, decimals=0, width=90)
        self.minor_n.setToolTip("How many minor ticks between two numbered ones")
        self.minor_n.valueEdited.connect(lambda v: self._set("cbar_minor_n", int(v)))
        row(g, 1, "Count", self.minor_n)
        self.minor_dir = C.Segmented([("Same", "")] + [(_amp(label), key) for key, label
                                                        in mr.TICK_DIRS.items()],
                                     "", height=28)
        self.minor_dir.changed.connect(lambda v: self._set("cbar_minor_dir", v))
        row(g, 2, "Direction", self.minor_dir)
        self.minor_length = pt_field("cbar_minor_length", 0.0, 30.0, "How long the minor "
                                     "marks are.", "2 pt, times the colorbar's scale")
        self.minor_width = pt_field("cbar_minor_width", 0.0, 10.0, "How thick the minor "
                                    "marks are.", "0.6 pt, times the colorbar's scale")
        pair = QHBoxLayout()
        pair.setSpacing(8)
        pair.addWidget(C.label("Length", T.LABEL_SMALL))
        pair.addWidget(self.minor_length)
        pair.addWidget(C.label("Width", T.LABEL_SMALL))
        pair.addWidget(self.minor_width)
        pair.addStretch(1)
        row(g, 3, "Size", pair)
        # Off (the default): the minor ticks stop at the first and last
        # numbered ticks, so ticks at the box centers get none past them.
        self.minor_beyond = C.ToggleChip(
            "Past the end ticks", False,
            "Minor ticks beyond the first and last numbered ticks too, out to the ends "
            "of the bar. Off: they stop at the end ticks (with ticks at the box centers, "
            "nothing past the middle of the end boxes).", height=28)
        self.minor_beyond.toggled.connect(lambda on: self._set("cbar_minor_beyond", bool(on)))
        row(g, 4, "Ends", self.minor_beyond)
        right.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addWidget(C.danger_style(C.ghost_button(
            "Reset text", self._reset_text, "The label's and the numbers' text back to the "
            "defaults", height=30, pad_x=12)))
        buttons.addWidget(C.danger_style(C.ghost_button(
            "Reset ticks", self._reset_ticks, "Every tick setting back to its default",
            height=30, pad_x=12)))
        buttons.addStretch(1)
        buttons.addWidget(C.primary_button("Done", self.accept))
        root.addLayout(buttons)

    # -- changes ------------------------------------------------------------------------
    def _set(self, key, value):
        if not self._syncing:
            self.panel._set(key, value)

    def _pick_color(self, key, title):
        color = studio_ui.pick_color(self.panel.s.get(key) or "#000000", title, self,
                                     allow_none=True)
        if color is None:
            return
        self.panel._set(key, None if color == "none" else color)
        self.sync(self.panel.s)

    def _pick_mark_color(self):
        s = self.panel.s
        color = studio_ui.pick_color(s.get("cbar_tick_mark_color") or "#000000",
                                     "Tick mark color", self, allow_auto=True)
        if color is None:
            return
        self.panel._set("cbar_tick_mark_color", color if color.startswith("#") or color == "none" else None)
        self.sync(self.panel.s)

    def _apply_labels(self):
        text = self.labels.toPlainText().strip()
        _pairs, error = mr.parse_tick_labels(text)
        self.labels_error.setText(error)
        if not error:
            self._set("cbar_tick_labels", text)

    def _clear_labels(self):
        self.labels.setPlainText("")
        self.labels_error.setText("")
        self._set("cbar_tick_labels", "")

    def _reset_text(self):
        self.panel._set_many(cbar_label_size=None, cbar_label_weight="normal",
                             cbar_label_style="normal", cbar_label_family="",
                             cbar_label_color=None, cbar_tick_size=None,
                             cbar_tick_weight="normal", cbar_tick_style="normal",
                             cbar_tick_family="", cbar_tick_color=None)
        self.sync(self.panel.s)

    def _reset_ticks(self):
        self.panel._set_many(cbar_tick_dir="out", cbar_tick_length=None, cbar_tick_width=None,
                             cbar_tick_mark_color=None, cbar_tick_labels="",
                             cbar_tick_rotation=0.0, cbar_minor="off", cbar_minor_n=4,
                             cbar_minor_length=None, cbar_minor_width=None, cbar_minor_dir="",
                             cbar_minor_beyond=False)
        self.sync(self.panel.s)

    def _reset(self):
        """Everything in the window back to its default."""
        self._reset_text()
        self._reset_ticks()

    def _gap_pair(self, gap_key: str, shift_key: str, what: str):
        """Gap (further from the bar; less: closer) and Along (moved along
        the bar), in points: 0 is matplotlib's own place."""
        C = self.panel.C
        gap = C.FloatField(0.0, -50.0, 100.0, decimals=1, suffix=" pt", width=90)
        gap.setToolTip(f"Moves {what} further from the bar (negative: closer), in points")
        gap.valueEdited.connect(lambda v, k=gap_key: self._set(k, round(v, 1)))
        along = C.FloatField(0.0, -300.0, 300.0, decimals=1, suffix=" pt", width=90)
        along.setToolTip(f"Moves {what} along the bar (right on a horizontal bar, up on a "
                         "vertical one; negative: the other way), in points")
        along.valueEdited.connect(lambda v, k=shift_key: self._set(k, round(v, 1)))
        return gap, along

    def _gap_row(self, gap, along):
        C, T = self.panel.C, self.panel.T
        pair = QHBoxLayout()
        pair.setSpacing(8)
        pair.addWidget(C.label("Gap", T.LABEL_SMALL))
        pair.addWidget(gap)
        pair.addWidget(C.label("Along", T.LABEL_SMALL))
        pair.addWidget(along)
        pair.addStretch(1)
        return pair

    def sync(self, s):
        self._syncing = True
        try:
            for f, key in ((self.label_gap, "cbar_label_gap"),
                           (self.label_shift, "cbar_label_shift"),
                           (self.tick_gap, "cbar_tick_gap"), (self.tick_shift, "cbar_tick_shift")):
                f.set_value(float(s.get(key) or 0.0))
            label_pt, tick_pt = mr.cbar_font_sizes({"cbar_scale": s.get("cbar_scale")})
            self.size.set_or_auto(s.get("cbar_label_size"), label_pt)
            self.weight.set_value(s.get("cbar_label_weight", "normal"))
            self.slant.set_value(s.get("cbar_label_style", "normal"))
            i = self.family.findData(s.get("cbar_label_family") or "")
            self.family.setCurrentIndex(max(0, i))
            label_color = s.get("cbar_label_color")
            self.label_color.set_color(label_color or "#000000", auto=not label_color)
            self.ticks.set_or_auto(s.get("cbar_tick_size"), tick_pt)
            self.tick_weight.set_value(s.get("cbar_tick_weight", "normal"))
            self.tick_slant.set_value(s.get("cbar_tick_style", "normal"))
            i = self.tick_family.findData(s.get("cbar_tick_family") or "")
            self.tick_family.setCurrentIndex(max(0, i))
            tick_color = s.get("cbar_tick_color")
            self.tick_color.set_color(tick_color or "#000000", auto=not tick_color)

            self.direction.set_value(s.get("cbar_tick_dir") or "out")
            auto = mr.tick_marks({"cbar_scale": s.get("cbar_scale")})
            self.tick_length.set_or_auto(s.get("cbar_tick_length"), auto["length"])
            self.tick_width.set_or_auto(s.get("cbar_tick_width"), auto["width"])
            color = s.get("cbar_tick_mark_color")
            self.mark_color.set_color(color or "#000000", auto=not color)
            if not self.labels.hasFocus():
                self.labels.setPlainText(s.get("cbar_tick_labels") or "")
            self.rotation.set_value(float(s.get("cbar_tick_rotation") or 0))
            minor = s.get("cbar_minor") or "off"
            self.minor.set_value(minor)
            self.minor_n.set_value(float(s.get("cbar_minor_n") or 4))
            self.minor_dir.set_value(s.get("cbar_minor_dir") or "")
            self.minor_length.set_or_auto(s.get("cbar_minor_length"), auto["minor_length"])
            self.minor_width.set_or_auto(s.get("cbar_minor_width"), auto["minor_width"])
            self.minor_beyond.set_checked_silent(bool(s.get("cbar_minor_beyond", False)))
            for w in (self.minor_n, self.minor_dir, self.minor_length, self.minor_width,
                      self.minor_beyond):
                w.setEnabled(minor != "off")
            self.minor_n.setEnabled(minor == "count")
        finally:
            self._syncing = False


#: The names the two windows had before they became one.
TextStyleDialog = TickDialog = ColorbarDialog
