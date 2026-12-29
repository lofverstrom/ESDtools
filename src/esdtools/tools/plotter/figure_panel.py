"""
figure_panel.py

The Plot page's "Figure" tab, used instead of the Map tab when the layers
are a Section, a Hovmöller or a line: titles, axis labels, which way the
vertical axis runs, log scales, the axes' ranges, and the grid (shown or
not, its lines' color, width, style and opacity, and the spacing of the
ticks and lines along each axis, every so much or at the levels listed:
-30:10:70). Styled like
the Map tab (Projection Studio's controls). Its values go into the figure
options as "titles" and "section" (map_render.DEFAULT_OPTIONS).
"""
from __future__ import annotations

import copy
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLineEdit, QScrollArea, QVBoxLayout, QWidget,
)

from esdtools.render import map_render as mr
from esdtools.ui import studio as studio_ui
from esdtools.tools.map_workspace.map_panel import (
    TITLE_TOKENS_TIP, bold_italic, named_thirds, no_label_chip, show_bold_italic, stacked,
    symbols_token, title_token_row,
)

ROW_LABEL_W = 92


def _extent_of(values):
    """(lowest, highest) of `values` (numbers), or None."""
    import numpy as np
    try:
        v = np.asarray(values, dtype=float).ravel()
    except (TypeError, ValueError):
        return None
    v = v[np.isfinite(v)]
    return (float(v.min()), float(v.max())) if v.size else None


class FigurePanel(QWidget):
    changed = Signal()

    #: Titles' Vertical gap and Horizontal gap shown (False: saved for later,
    #: made but not shown; see the Titles card).
    SHOW_TITLE_GAPS = False

    def __init__(self, parent=None):
        super().__init__(parent)
        S = studio_ui.studio()
        self.C, self.T = S.C, S.T
        C, T = self.C, self.T
        self._titles: Dict[str, Any] = copy.deepcopy(mr.DEFAULT_OPTIONS["titles"])
        self._sec: Dict[str, Any] = copy.deepcopy(mr.DEFAULT_OPTIONS["section"])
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
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 4, 12, 8)
        col.setSpacing(12)
        self.col = col
        # The head: Lock figure (ui/locks.py) beside Fold all.
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        head.addWidget(C.label("Figure", T.LABEL_STRONG), 1)
        from esdtools.ui import locks
        self.lock_chip = locks.lock_button(
            "Lock figure",
            "Keep the figure's settings as they are (greyed) until unlocked. A padlock "
            "shows on Figure above while it is locked. A right-click on Figure above "
            "does it too.")
        head.addWidget(self.lock_chip, 0, Qt.AlignTop)
        self._head_row = head
        col.addLayout(head)
        col.addWidget(C.label("These layers aren't on a map, so the Map tab is hidden. The "
                              "figure's titles, axes and grid are set here.", T.LABEL_SMALL,
                              wrap=True))

        # -- titles --------------------------------------------------------------
        card = C.Card("Titles")
        self.titles_reset = self._card_reset(card, "Titles", self.reset_titles)
        self.title_edits: Dict[str, QLineEdit] = {}
        self.title_sizes: Dict[str, Any] = {}
        # As on the Map tab: each title's box on a line of its own, its name
        # above it and its own text size at that line's right.
        for key, text in (("left", "Left"), ("center", "Center"), ("right", "Right")):
            edit = self._edit(f"Above the plot, {text.lower()} (none)")
            edit.setToolTip(TITLE_TOKENS_TIP)
            edit.editingFinished.connect(lambda k=key, e=edit: self._set_title(k, e.text().strip()))
            size = C.FloatField(0.0, 0.0, 60.0, decimals=1, suffix=" pt", width=84)
            size.setFixedHeight(28)
            size.setToolTip(f"The {text.lower()} title's text size. Grey: the titles' usual "
                            "size; type 0 to go back to it.")
            size.valueEdited.connect(lambda v, k=key: self._set_title_size(k, v))
            card.body.addWidget(stacked(C, T, text, edit, size))
            self.title_edits[key] = edit
            self.title_sizes[key] = size
        # Insert, Text and Gap each named on a line of its own, the controls
        # under it across the column, a third each (as on the Map tab).
        card.body.addWidget(C.label("Insert", T.LABEL))
        tokens = title_token_row(C, T, self.title_edits, self._set_title)
        # Symbols (ui/symbols.py): into the title last typed in, top left.
        self.title_symbols = symbols_token(C, T, list(self.title_edits.values()), tokens)
        card.body.addLayout(tokens)
        self.title_style = bold_italic(C, self._set_title)
        self.title_color = self._text_swatch("The titles' color (Default: the theme's "
                                             "text color)", self._pick_title_color)
        # The color first, then Bold and Italic.
        named_thirds(C, T, card.body, ["Text"], [self.title_color] + list(self.title_style))
        self.title_pad = C.FloatField(4.0, 0.0, 72.0, decimals=1, suffix=" pt", width=84)
        self.title_pad.setToolTip("Vertical gap: the space between the titles and the top "
                                  "of the plot")
        self.title_pad.valueEdited.connect(lambda v: self._set_title("pad", float(v)))
        self.title_pad_x = C.FloatField(0.0, 0.0, 200.0, decimals=1, suffix=" pt", width=84)
        self.title_pad_x.setToolTip("Horizontal gap: the left title moved right, and the "
                                    "right one left, in from the plot's sides (the center "
                                    "one stays)")
        self.title_pad_x.valueEdited.connect(lambda v: self._set_title("pad_x", float(v)))
        titles_btn = C.settings_button(
            "Titles", self._open_title_dialog,
            "Settings for each title on its own: size, weight, slant, font family, color, "
            "and a nudge in any direction", height=30, pad_x=12)
        if self.SHOW_TITLE_GAPS:
            named_thirds(C, T, card.body, ["Vertical gap", "Horizontal gap"],
                         [self.title_pad, self.title_pad_x, titles_btn])
        else:
            # SAVED FOR LATER: the Vertical gap and Horizontal gap boxes are
            # made (and kept with the titles) but not shown; SHOW_TITLE_GAPS
            # brings them back. ⚙ Titles alone at the bottom right.
            self.title_pad.setParent(self)
            self.title_pad.hide()
            self.title_pad_x.setParent(self)
            self.title_pad_x.hide()
            self._bottom_right(card, titles_btn)
        self.title_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.title_note.setVisible(False)
        card.body.addWidget(self.title_note)
        self._fit_names(card)
        col.addWidget(card)
        self._title_dialog = self._axes_dialog = None

        # -- axes ------------------------------------------------------------------
        card = C.Card("Axis labels")
        self.axes_reset = self._card_reset(card, "Axis labels", self.reset_axis_labels)
        # Each label's box on a line of its own, its name above it, and its
        # own size at its right.
        self.axis_sizes: Dict[str, Any] = {}
        self.axis_none: Dict[str, Any] = {}
        self.xlabel = self._edit("Automatic (the dimension's name and units)")
        self.xlabel.editingFinished.connect(lambda: self._set("xlabel", self.xlabel.text().strip()))
        self.ylabel = self._edit("Automatic")
        self.ylabel.editingFinished.connect(lambda: self._set("ylabel", self.ylabel.text().strip()))
        for key, text, edit in (("xlabel", "Horizontal", self.xlabel),
                                ("ylabel", "Vertical", self.ylabel)):
            size = C.FloatField(0.0, 0.0, 48.0, decimals=1, suffix=" pt", width=84)
            size.setFixedHeight(28)
            size.setToolTip(f"The {text.lower()} label's size")
            size.valueEdited.connect(lambda v, k=key: self._set(f"{k}_size", v or None))
            none = no_label_chip(C, T, lambda on, k=key, e=edit: self._no_axis_label(k, e, on))
            card.body.addWidget(stacked(C, T, text, edit, none, size))
            self.axis_sizes[key] = size
            self.axis_none[key] = none
        # A line plot's second axis (lines read on the right: their Trend & y
        # axis card): shown only while there is one.
        self.y2label = self._edit("Automatic (the first line on it)")
        self.y2label.editingFinished.connect(
            lambda: self._set("y2label", self.y2label.text().strip()))
        self.y2label_row = stacked(C, T, "Right axis", self.y2label)
        self.y2label_row.setVisible(False)
        card.body.addWidget(self.y2label_row)
        # Insert, Text and Gap each named on a line of its own, the controls
        # under it a third each; the numbers along the axes under a divider.
        card.body.addWidget(C.label("Insert", T.LABEL))
        card.body.addLayout(self._axis_tokens())
        self.label_style = bold_italic(C, lambda k, v: self._set(f"label_{k}", v),
                                       "the axis labels")
        self.label_color = self._text_swatch("Both axis labels' color (Default: the "
                                             "theme's text color)", self._pick_label_color)
        named_thirds(C, T, card.body, ["Text"], [self.label_color] + list(self.label_style))
        self.label_pad = C.FloatField(4.0, 0.0, 72.0, decimals=1, suffix=" pt", width=84)
        self.label_pad.setToolTip("Vertical gap: the space between the horizontal axis' "
                                  "label and the numbers above it")
        self.label_pad.valueEdited.connect(lambda v: self._set("label_pad", float(v)))
        self.ylabel_pad = C.FloatField(4.0, 0.0, 72.0, decimals=1, suffix=" pt", width=84)
        self.ylabel_pad.setToolTip("Horizontal gap: the space between the vertical axis' "
                                   "label and the numbers beside it")
        self.ylabel_pad.valueEdited.connect(lambda v: self._set("ylabel_pad", float(v)))
        named_thirds(C, T, card.body, ["Vertical gap", "Horizontal gap"],
                     [self.label_pad, self.ylabel_pad])
        from esdtools.ui.widgets import divider
        card.body.addWidget(divider())
        card.body.addWidget(C.label("The numbers along the axes", T.LABEL))
        self.tick_size = C.FloatField(9.0, 4.0, 48.0, decimals=1, suffix=" pt", width=84)
        self.tick_size.setToolTip("Size of the numbers along the axes (their ticks: ⚙ "
                                  "Ticks, in Grid & ticks)")
        self.tick_size.valueEdited.connect(lambda v: self._set("tick_size", float(v)))
        named_thirds(C, T, card.body, ["Size"], [self.tick_size])
        self.axes_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.axes_note.setVisible(False)
        card.body.addWidget(self.axes_note)
        # ⚙ Axis labels at the card's bottom right, as ⚙ Ticks in Grid.
        self._bottom_right(card, C.settings_button(
            "Axis labels", self._open_axes_dialog,
            "Settings for each axis label on its own: its text, size, weight, slant, font "
            "family, color, a nudge in any direction, and which way the vertical one reads",
            height=30, pad_x=12))
        self._show_axis_sizes()
        self._fit_names(card)
        col.addWidget(card)

        # -- the axes themselves: which way, log, a stretched vertical axis --------
        card = C.Card("Axes")
        self.axes_card_reset = self._card_reset(card, "Axes", self.reset_axes)
        # Names above their buttons: which way the vertical axis runs (a
        # button: on, downwards) and the log scales, on one row.
        from PySide6.QtWidgets import QSizePolicy
        self._auto_down = False
        self.invert = C.ToggleChip("Low on top", False,
                                   "On: the lowest values at the top, growing downwards "
                                   "(depth, pressure). Until you click it: so for depth and "
                                   "pressure, and for levels marked positive=down in the "
                                   "file.", height=30)
        self.invert.clicked.connect(lambda on: self._set_invert(bool(on)))
        self.ylog = C.ToggleChip("Vertical", False, "A log scale up the vertical axis "
                                 "(e.g. pressure)", height=30)
        self.ylog.toggled.connect(lambda on: self._set("y_log", bool(on)))
        self.xlog = C.ToggleChip("Horizontal", False, "A log scale along the horizontal "
                                 "axis", height=30)
        self.xlog.toggled.connect(lambda on: self._set("x_log", bool(on)))
        for chip in (self.invert, self.ylog, self.xlog):
            chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            C.refit_text(chip)
        logs = QWidget()
        row = QHBoxLayout(logs)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addWidget(self.ylog)
        row.addWidget(self.xlog)
        # The log scales at the right, apart from the vertical axis' button.
        self._named(card, [("Vertical axis", self.invert, 0), ("", QWidget(), 1),
                           ("Log scale", logs, 0)])
        # A stretched vertical axis: the top part (down to a value) given more
        # of the height, e.g. the upper 2000 m of an ocean as tall as the rest.
        tip = ("Stretch the vertical axis: the part from the top of the plot down to "
               "this value takes the share of the height given beside it, the rest the "
               "remainder. E.g. 2000 and 50%: the upper 2000 m of a 6000 m ocean as tall "
               "as the 4000 m below them. Empty: an even axis.")
        self.split_edit = self._edit("e.g. 2000")
        self.split_edit.setMinimumWidth(60)
        self.split_edit.setToolTip(tip)
        self.split_edit.editingFinished.connect(self._set_split)
        self.split_share = C.FloatField(50.0, 5.0, 95.0, decimals=0, suffix=" %", width=78)
        self._grow(self.split_share)
        self.split_share.setToolTip("How much of the height the top part takes")
        self.split_share.valueEdited.connect(
            lambda v: self._set("y_split_share", float(v) / 100.0))
        # (Half each: the share's box was squeezed beside a wide one.)
        self._named(card, [("Stretch top to", self.split_edit, 1),
                           ("Share of height", self.split_share, 1)])
        # The line where the stretch changes: none, or its pattern, color, width.
        row = QHBoxLayout()
        row.setSpacing(6)
        self.split_style = C.combo([("None", ""), ("Solid", "-"), ("Dashed", "--"),
                                    ("Dotted", ":"), ("Dash-dot", "-.")], "")
        self.split_style.setToolTip("The line across the plot where the stretch changes "
                                    "(None: no line)")
        self.split_style.currentIndexChanged.connect(
            lambda _i: self._set("y_split_style", self.split_style.currentData()))
        self.split_color = self._grow(C.ColorSwatch(30))
        self.split_color.setToolTip("The line's color (Default: the frame's)")
        self.split_color.clicked.connect(self._pick_split_color)
        self.split_width = C.FloatField(0.8, 0.1, 10.0, decimals=1, suffix=" pt", width=78)
        self.split_width.setToolTip("The line's width")
        self.split_width.valueEdited.connect(lambda v: self._set("y_split_width", float(v)))
        # Their own row, names above, a third each.
        self._grow(self.split_style)
        self._grow(self.split_width)
        self._named(card, [("Stretch line", self.split_style, 1),
                           ("Color", self.split_color, 1), ("Width", self.split_width, 1)])
        # The ranges: what the axes show (empty: the data's own extent), apart
        # from how they are drawn above.
        from esdtools.ui.widgets import divider
        card.body.addWidget(divider())
        self._build_ranges(card)
        self._fit_names(card)
        col.addWidget(card)

        # -- grid & ticks ------------------------------------------------------------
        card = C.Card("Grid & ticks")
        self.grid_reset = self._card_reset(card, "Grid & ticks", self.reset_grid)
        # The grid lines' look: shown or not, line, color, width, opacity.
        self._kind = "section"
        self.grid = C.ToggleChip("Show grid lines", False,
                                 "Grid lines across the plot. Until you click it: on a line "
                                 "plot, off over a Section or Hovmöller.", height=30)
        self.grid.clicked.connect(lambda on: self._set_grid_shown(bool(on)))
        from PySide6.QtWidgets import QSizePolicy
        self.grid.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        C.refit_text(self.grid)
        self._row_widgets(card, self.grid)
        self.grid_style = C.combo([("Solid", "-"), ("Dashed", "--"), ("Dotted", ":"),
                                   ("Dash-dot", "-.")], "-")
        self.grid_style.setToolTip("The grid lines' pattern")
        self.grid_style.setMinimumWidth(96)
        self.grid_style.setMaximumWidth(124)
        self.grid_style.currentIndexChanged.connect(
            lambda _i: self._set("grid_style", self.grid_style.currentData()))
        self.grid_color = self._text_swatch("The grid lines' color (Default: the theme's)",
                                            self._pick_grid_color)
        self.grid_width = C.FloatField(0.5, 0.1, 10.0, decimals=1, suffix=" pt", width=78)
        self.grid_width.setToolTip("The grid lines' width")
        self.grid_width.valueEdited.connect(lambda v: self._set("grid_width", float(v)))
        self._named(card, [("Line", self.grid_style, 0), ("Color", self.grid_color, 0),
                           ("Width", self.grid_width, 0), ("", QWidget(), 1)])
        # Opacity: the slider across the card, its value at the top right.
        self.grid_alpha = C.SliderField("Opacity", 0.5, 0.0, 1.0, decimals=2,
                                        tip="The grid lines' opacity, 0 to 1. Grey: "
                                            "automatic (light over a filled plot, stronger "
                                            "on a line plot).")
        self.grid_alpha.name.setStyleSheet(T.LABEL)
        self.grid_alpha.committed.connect(lambda v: self._set_grid_alpha(v))
        card.body.addWidget(self.grid_alpha)
        # Ticks: where the numbered ticks (and the grid lines on them) go,
        # and ⚙ Ticks for the marks themselves.
        from esdtools.ui.widgets import divider
        card.body.addWidget(divider())
        card.body.addWidget(C.label(
            "Ticks and grid lines: every so much along each axis, counted from a value, "
            "or at the levels you list. In the axis' own units (a time axis: years). "
            "Empty: automatic.", T.LABEL_SMALL, wrap=True))
        from PySide6.QtWidgets import QGridLayout
        holder = QWidget()
        g = QGridLayout(holder)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(4)
        for c, word in enumerate(("", "Every", "From")):
            if word:
                g.addWidget(C.label(word, T.LABEL), 0, c)
        self.step_edits: Dict[str, QLineEdit] = {}
        self.from_edits: Dict[str, QLineEdit] = {}
        self.at_edits: Dict[str, QLineEdit] = {}
        for r, (axis, name) in enumerate((("x", "Horizontal"), ("y", "Vertical")), start=1):
            g.addWidget(C.label(name, T.LABEL), r, 0)
            step = self._edit("auto")
            step.setToolTip(f"A tick and grid line every so much along the {name.lower()} "
                            "axis")
            step.editingFinished.connect(lambda k=f"{axis}_step", e=step: self._set_step(k, e))
            start = self._edit("0")
            start.setToolTip("The value the ticks are counted from (one falls on it)")
            start.editingFinished.connect(lambda k=f"{axis}_from", e=start: self._set_number(k, e))
            for c, w in ((1, step), (2, start)):
                w.setMinimumWidth(40)
                g.addWidget(w, r, c)
            self.step_edits[f"{axis}_step"] = step
            self.from_edits[f"{axis}_from"] = start
        # (Every and From as wide as when Or at sat beside them.)
        for c, share in ((1, 2), (2, 2), (3, 4)):
            g.setColumnStretch(c, share)
        card.body.addWidget(holder)
        # The levels, each on a row of its own across the card.
        for axis, name in (("x", "Horizontal"), ("y", "Vertical")):
            at = self._edit("e.g. 0, 500, 1000 or -30:10:70")
            at.setToolTip(f"Ticks and grid lines at exactly these values of the "
                          f"{name.lower()} axis: numbers apart by commas, and start:step:stop "
                          "for a run (-30:10:70 is -30, -20, ... 70). When given, Every and "
                          "From aren't used. Grey: the levels Every and From give.")
            at.editingFinished.connect(lambda k=f"{axis}_at", e=at: self._set_at(k, e))
            card.body.addWidget(stacked(C, T, f"{name} levels", at))
            self.at_edits[f"{axis}_at"] = at
        self.levels_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.levels_note.setVisible(False)
        card.body.addWidget(self.levels_note)
        self._extent: Dict[str, Any] = {}
        #: What each levels box shows in grey.
        self.levels_shown: Dict[str, str] = {}
        # ⚙ Ticks: the marks, minor ticks, grid lines on them (section_ticks.py).
        self.ticks_btn = C.settings_button(
            "Ticks", self.show_ticks,
            "Settings for the ticks of each axis: which way the marks point, their length "
            "and width, on the top or right too, minor ticks, grid lines at the minor ticks")
        self._ticks_dialog = None
        self._bottom_right(card, self.ticks_btn)
        self._fit_names(card)
        col.addWidget(card)

        # -- the plot's own background ----------------------------------------------------
        # -- shaded periods and marked dates along the horizontal axis -----------
        col.addWidget(self._build_periods())

        card = C.Card("Plot background")
        self.background_reset = self._card_reset(card, "Plot background",
                                                 self.reset_background)
        self.background = self._text_swatch(
            "The plot's background: round the plot, under the titles, axis labels and "
            "colorbars (and behind a line plot). Default: the theme's (white in the light "
            "one)", self._pick_background)
        named_thirds(C, T, card.body, ["Color"], [self.background])
        self._fit_names(card)
        col.addWidget(card)

        col.addStretch(1)
        from esdtools.ui import folding           # Settings › Plot page › Cards
        self.folds = folding.attach("figure", col, head=self._head_row)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        self.setStyleSheet(T.APP)
        self._show_grid_color()
        self._show_title_sizes()
        self._show_text_colors()
        self._show_grid()

    # -- periods and dates (core/line_extras.py) --------------------------------------
    PERIODS_TIP = ("One period per line: two dates, then its label (if any). 1991-2020 "
                   "Reference period; 1940 to 1945 War years; 1991-06 to 1993-12. An end "
                   "counts whole: 2020 is to the end of 2020. Not a time axis: numbers "
                   "(-30 to 30 Tropics).")
    DATES_TIP = ("One date per line, then its label (if any): 1991-06-15 Pinatubo; "
                 "1982-04 El Chichón; 1997.9. Not a time axis: a number.")

    def _build_periods(self):
        """Shaded periods and marked dates, typed (one per line), with their
        colors; a line that can't be read is said under the boxes."""
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QPlainTextEdit
        C, T = self.C, self.T
        card = C.Card("Periods & dates")
        self.periods_reset = self._card_reset(card, "Periods & dates", self.reset_periods)
        self.period_edits: Dict[str, Any] = {}
        for key, name, holder, tip in (
                ("periods_text", "Shaded periods", "1991-2020 Reference period",
                 self.PERIODS_TIP),
                ("dates_text", "Marked dates", "1991-06-15 Pinatubo", self.DATES_TIP)):
            box = QPlainTextEdit()
            box.setPlaceholderText(holder)
            box.setToolTip(tip)
            box.setFixedHeight(64)
            box.setStyleSheet(T.EDIT)
            box.setLineWrapMode(QPlainTextEdit.WidgetWidth)
            timer = QTimer(box)
            timer.setSingleShot(True)
            timer.setInterval(600)
            timer.timeout.connect(lambda k=key, b=box: self._set_marks(k, b))
            box.textChanged.connect(timer.start)
            card.body.addWidget(stacked(C, T, name, box))
            self.period_edits[key] = box
        self.period_swatch = self._text_swatch(
            "The shaded periods' color (Default: a grey of the theme's)",
            lambda: self._pick_mark_color("period_color", "Shaded periods"))
        self.date_swatch = self._text_swatch(
            "The marked dates' lines' color (Default: a grey of the theme's)",
            lambda: self._pick_mark_color("date_color", "Marked dates"))
        named_thirds(C, T, card.body, ["Periods", "Dates"],
                     [self.period_swatch, self.date_swatch])
        self.periods_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.periods_note.setVisible(False)
        card.body.addWidget(self.periods_note)
        self._show_mark_colors()
        return card

    def _time_x(self):
        return getattr(self, "_x_is_time", True)

    def _set_marks(self, key: str, box) -> None:
        text = box.toPlainText()
        self._say_marks()
        self._set(key, text)

    def _say_marks(self) -> None:
        from esdtools.core import line_extras as LE
        time = self._time_x()
        bad = LE.periods(self.period_edits["periods_text"].toPlainText(), time)[1]
        bad += LE.marks(self.period_edits["dates_text"].toPlainText(), time)[1]
        self.periods_note.setText("Left out: " + "; ".join(bad) + "." if bad else "")
        self.periods_note.setVisible(bool(bad))

    def _pick_mark_color(self, key: str, title: str):
        color = studio_ui.pick_color(self._sec.get(key) or "#8A94A6", title, self,
                                     allow_auto=True, allow_none=False)
        if color is None:
            return
        self._set(key, color if color.startswith("#") else None)
        self._show_mark_colors()

    def _show_mark_colors(self):
        for key, sw in (("period_color", self.period_swatch), ("date_color", self.date_swatch)):
            c = self._sec.get(key)
            sw.set_color(c or "#8A94A6", auto=not c)

    def reset_periods(self, ask: bool = True) -> bool:
        keys = ("periods_text", "dates_text", "period_color", "date_color")
        if not self._reset_section(keys, "Periods & dates", ask):
            return False
        return True

    # ------------------------------------------------------------------------------
    def _edit(self, placeholder: str) -> QLineEdit:
        e = QLineEdit()
        e.setFixedHeight(30)
        e.setStyleSheet(self.T.EDIT)
        e.setPlaceholderText(placeholder)
        return e

    #: A Text row's color button: at least this wide (then as the Axes' Color).
    SWATCH_MAX_W = 104

    @staticmethod
    def _grow(widget):
        """`widget` as wide as its column gives it."""
        from PySide6.QtWidgets import QSizePolicy
        widget.setMinimumWidth(0)
        widget.setMaximumWidth(16777215)
        widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        return widget

    def _axis_tokens(self):
        """Insert for the axis labels: Units ({unit}) into the label last
        clicked in, and Symbols beside it, a third each (map_panel's
        title_token_row's way)."""
        from PySide6.QtWidgets import QGridLayout
        from esdtools.tools.map_workspace.map_panel import _LastClicked
        C, T = self.C, self.T
        edits = {"xlabel": self.xlabel, "ylabel": self.ylabel}
        last = _LastClicked(edits, self.xlabel.parentWidget() or self.xlabel)
        self.xlabel._cp_last_clicked = last

        def insert(token: str):
            key = last.key
            edit = edits[key]
            edit.insert(token)
            self._set(key, edit.text().strip())
            edit.setFocus()
        grid = QGridLayout()
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(4)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        b = C.ghost_button("Units", None, "The first layer's units (after pre-processing). "
                           "Inserts {unit} into the axis label last clicked in.", height=26,
                           pad_x=6)
        b.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=6))
        C.fit_text(b, 6)
        b.setFocusPolicy(Qt.NoFocus)
        b.clicked.connect(lambda _c=False: insert("{unit}"))
        grid.addWidget(b, 0, 0)
        self.axis_units_btn = b
        from esdtools.ui import symbols
        btn = symbols.button([self.xlabel, self.ylabel], height=26)
        btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=6))
        C.fit_text(btn, 6)
        btn.setFocusPolicy(Qt.NoFocus)
        grid.addWidget(btn, 0, 1)             # (beside Units)
        self.axis_symbols = btn
        return grid

    def _build_ranges(self, card) -> None:
        """Ranges (in Axes, under a divider): each axis' min and max, names
        above; empty, the data's own extent."""
        from PySide6.QtWidgets import QGridLayout
        C, T = self.C, self.T
        card.body.addWidget(C.label("Ranges: leave a box empty for the data's own extent.",
                                    T.LABEL_SMALL, wrap=True))
        holder = QWidget()
        g = QGridLayout(holder)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(3)
        self.range_edits: Dict[str, QLineEdit] = {}
        # Min and Max named above their columns, an axis a row (as Every and
        # From in Grid & ticks): narrow enough for the column, no sideways cut.
        for k, end in enumerate(("Min", "Max"), 1):
            g.addWidget(C.label(end, T.LABEL), 0, k)
        for r, (axis, text) in enumerate((("x", "Horizontal"), ("y", "Vertical")), 1):
            g.addWidget(C.label(text, T.LABEL), r, 0)
            for k, end in enumerate(("min", "max"), 1):
                key = f"{axis}_{end}"
                edit = self._edit(end)
                edit.setMinimumWidth(40)
                edit.setToolTip(f"The {text.lower()} axis' {'lowest' if end == 'min' else 'highest'}"
                                " value shown (empty: the data's own)")
                edit.editingFinished.connect(lambda k_=key, e=edit: self._set_number(k_, e))
                g.addWidget(edit, r, k)
                g.setColumnStretch(k, 1)
                self.range_edits[key] = edit
        card.body.addWidget(holder)

    def _text_swatch(self, tip: str, slot):
        from PySide6.QtWidgets import QSizePolicy
        sw = self.C.ColorSwatch(30)
        sw.setToolTip(tip)
        sw.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        sw.setMaximumWidth(self.SWATCH_MAX_W)
        sw.clicked.connect(slot)
        return sw

    def _pick_text(self, current, title: str):
        """A color from the grid: "#rrggbb", None (Default), or False (kept)."""
        color = studio_ui.pick_color(current or "#1F2937", title, self, allow_auto=True)
        if color is None:
            return False
        return color if color.startswith("#") else None

    def _pick_title_color(self):
        color = self._pick_text(self._titles.get("color"), "Titles")
        if color is not False:
            self._set_title("color", color)
            self._show_text_colors()

    def _pick_label_color(self):
        color = self._pick_text(self._sec.get("label_color"), "Axis labels")
        if color is not False:
            self._set("label_color", color)
            self._show_text_colors()

    def _show_text_colors(self):
        for sw, color in ((self.title_color, self._titles.get("color")),
                          (self.label_color, self._sec.get("label_color"))):
            sw.set_color(color or "#1F2937", auto=not color)

    def _set_title_size(self, key: str, value):
        """A title's own size (0 or empty: the shared size again)."""
        self._set_title(f"{key}_size", float(value) if value else None)
        self._show_title_sizes()

    def _show_title_sizes(self):
        """Each title's size box: its own size, or (grey) the shared one."""
        shared = float(self._titles.get("size") or 12.0)
        for key, field in getattr(self, "title_sizes", {}).items():
            if not field.hasFocus():
                field.set_or_auto(self._titles.get(f"{key}_size"), shared)

    def _named(self, card, parts) -> QWidget:
        """Controls on a row of their own, each name on the line above at its
        left edge (one grid): parts = [(name, widget, stretch)]."""
        from PySide6.QtWidgets import QGridLayout
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        for c, (text, widget, stretch) in enumerate(parts):
            grid.addWidget(self.C.label(text, self.T.LABEL), 0, c)
            grid.addWidget(widget, 1, c)
            grid.setColumnStretch(c, int(stretch))
        card.body.addWidget(holder)
        return holder

    def _row(self, card, text: str, widget, stretch: bool = True):
        """`text` and its widget on a line. The names of a card's rows are
        all as wide as its longest (_fit_names), no wider: no gap between a
        short name and its buttons."""
        line = QHBoxLayout()
        line.setSpacing(8)
        lab = self.C.label(text, self.T.LABEL)
        lab.setFixedWidth(ROW_LABEL_W)
        card.__dict__.setdefault("_row_names", []).append(lab)
        line.addWidget(lab)
        if isinstance(widget, QWidget):
            line.addWidget(widget, 1 if stretch else 0)
            if not stretch:
                line.addStretch(1)
        else:
            line.addLayout(widget, 1)
        card.body.addLayout(line)

    @staticmethod
    def _row_widgets(card, *widgets) -> None:
        """Widgets from the left of a row of their own (no name)."""
        line = QHBoxLayout()
        line.setSpacing(8)
        for w in widgets:
            line.addWidget(w)
        line.addStretch(1)
        card.body.addLayout(line)

    def _card_reset(self, card, what: str, slot):
        """A red Reset at the top right of `card` (asks first)."""
        C, T = self.C, self.T
        btn = C.ghost_button("Reset", lambda _c=False: slot(),
                             f"Every setting in {what} back to its default (you are asked "
                             "first)", height=26, pad_x=10)
        btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.danger_style(btn)
        C.fit_text(btn, 10)
        card.add_head_widget(btn)
        return btn

    @staticmethod
    def _bottom_right(card, widget) -> None:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(widget)
        card.body.addLayout(row)

    def _ask(self, what: str) -> bool:
        from esdtools.ui.widgets import confirm
        return confirm(self, f"Reset {what}",
                       f"Put every setting in {what} back to its default?", yes="Reset")

    #: What each card's Reset puts back (keys of the figure's "section" options).
    GRID_KEYS = ("grid", "grid_color", "grid_width", "grid_style", "grid_alpha", "x_step",
                 "y_step", "x_from", "y_from", "x_at", "y_at", "x_at_text", "y_at_text",
                 "tick_dir", "tick_length", "tick_width", "ticks_top", "ticks_right", "minor",
                 "minor_n", "minor_length", "grid_minor", "y_tick_dir", "y_tick_length",
                 "y_tick_width", "y_minor", "y_minor_n", "y_minor_length", "y_grid_minor")

    @staticmethod
    def axis_label_keys():
        return tuple(k for k in mr.DEFAULT_OPTIONS["section"]
                     if k.startswith(("xlabel", "ylabel", "y2label", "label_")) or k == "tick_size")

    def _reset_section(self, keys, what: str, ask: bool) -> bool:
        if ask and not self._ask(what):
            return False
        base = mr.DEFAULT_OPTIONS["section"]
        for k in keys:
            self._sec[k] = copy.deepcopy(base[k])
        self.set_values(None, {k: self._sec[k] for k in keys})
        self.changed.emit()
        return True

    def reset_all(self, ask: bool = True) -> bool:
        """Every setting on this tab back to its default (the deck's Reset
        figure), after asking. True when reset."""
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Reset the figure",
                           "Put every setting on the Figure tab (titles, axis labels, axes, "
                           "grid and ranges) back to its default?", yes="Reset figure"):
                return False
        self._titles = copy.deepcopy(mr.DEFAULT_OPTIONS["titles"])
        self._sec = copy.deepcopy(mr.DEFAULT_OPTIONS["section"])
        self.set_values(self._titles, self._sec)
        self.changed.emit()
        return True

    def reset_titles(self, ask: bool = True) -> bool:
        if ask and not self._ask("Titles"):
            return False
        self._titles = copy.deepcopy(mr.DEFAULT_OPTIONS["titles"])
        self.set_values(self._titles, None)
        self.changed.emit()
        return True

    AXES_KEYS = ("y_invert", "y_log", "x_log", "y_split", "y_split_share", "y_split_style",
                 "y_split_color", "y_split_width")
    RANGE_KEYS = ("x_min", "x_max", "y_min", "y_max")

    def reset_axes(self, ask: bool = True) -> bool:
        """Axes' Reset: which way, log, the stretch and the ranges."""
        return self._reset_section(self.AXES_KEYS + self.RANGE_KEYS, "Axes", ask)

    def reset_axis_labels(self, ask: bool = True) -> bool:
        return self._reset_section(self.axis_label_keys(), "Axis labels", ask)

    def reset_grid(self, ask: bool = True) -> bool:
        return self._reset_section(self.GRID_KEYS, "Grid", ask)

    @staticmethod
    def _fit_names(card) -> None:
        names = card.__dict__.get("_row_names") or []
        try:
            need = max(lab.fontMetrics().horizontalAdvance(lab.text()) for lab in names) + 6
        except Exception:                      # noqa: BLE001 - (a stand-in Qt): as set
            return
        if need > 6:
            for lab in names:
                lab.setFixedWidth(min(ROW_LABEL_W, need))

    def _set_title(self, key: str, value):
        if self._syncing or self._titles.get(key) == value:
            return
        self._titles[key] = value
        # The box here and the ⚙ Titles window show the same text.
        edit = self.title_edits.get(key)
        if edit is not None and edit.text() != str(value or "") and not edit.hasFocus():
            edit.setText(str(value or ""))
        if self._title_dialog is not None:
            self._title_dialog.sync()
        if key.endswith("size"):
            self._show_title_sizes()           # (from the ⚙ Titles window, say)
        self._advanced_notes()
        self.changed.emit()

    def _set(self, key: str, value):
        if self._syncing or self._sec.get(key) == value:
            return
        self._sec[key] = value
        if key in ("xlabel", "ylabel"):
            # The box here and the ⚙ Axis labels window show the same text.
            edit = self.xlabel if key == "xlabel" else self.ylabel
            if edit.text() != str(value or "") and not edit.hasFocus():
                edit.setText(str(value or ""))
        if key.endswith(("_step", "_from", "_min", "_max")):
            self._show_levels()
        if key.startswith(("xlabel", "ylabel", "label_")):
            self._show_axis_sizes()
            if self._axes_dialog is not None:
                self._axes_dialog.sync()
            self._advanced_notes()
        self.changed.emit()

    def _no_axis_label(self, key: str, edit, on: bool):
        """No label: the box says NO_LABEL (none drawn); off: empty (automatic)."""
        from esdtools.render.defaults import NO_LABEL
        text = NO_LABEL if on else ""
        edit.setText(text)
        self._set(key, text)

    def _show_axis_sizes(self):
        """Each axis label's size box: its own size, or (grey) the shared one;
        No label on while the label is {none}."""
        from esdtools.render.defaults import is_no_label
        for key, chip in getattr(self, "axis_none", {}).items():
            chip.set_checked_silent(is_no_label(self._sec.get(key)))
        shared = float(self._sec.get("label_size") or 10.0)
        for key, field in getattr(self, "axis_sizes", {}).items():
            if not field.hasFocus():
                field.set_or_auto(self._sec.get(f"{key}_size"), shared)

    def _set_number(self, key: str, edit: QLineEdit):
        text = edit.text().strip()
        value: Optional[float] = None
        if text:
            try:
                value = float(text)
            except ValueError:
                edit.setText("" if self._sec.get(key) is None else f"{self._sec[key]:g}")
                return
        self._set(key, value)

    TITLE_PARTS = (("left", "Left"), ("center", "Center"), ("right", "Right"))
    AXIS_PARTS = (("xlabel", "Horizontal"), ("ylabel", "Vertical"))

    def _open_title_dialog(self):
        if self._title_dialog is None:
            from esdtools.ui.text_styles import TextPartsDialog
            self._title_dialog = TextPartsDialog(
                self, "Titles \u00B7 advanced", self.TITLE_PARTS, lambda: self._titles,
                self._set_title, texts=True,
                note="Each title can differ from the Bold, Italic and color set on the "
                     "Figure tab. Nudges are in points, from where the title would be.")
        self._title_dialog.sync()
        self._title_dialog.show()
        self._title_dialog.raise_()

    def _axis_values(self) -> Dict[str, Any]:
        from esdtools.render.section_render import axis_group
        return axis_group(self._sec)

    def _open_axes_dialog(self):
        if self._axes_dialog is None:
            from esdtools.ui.text_styles import TextPartsDialog
            self._axes_dialog = TextPartsDialog(
                self, "Axis labels \u00B7 advanced", self.AXIS_PARTS, self._axis_values,
                self._set, rotation="ylabel", texts=True,
                note="Each axis label can differ from the Bold, Italic and color set on the "
                     "Figure tab. Nudges are in points, from where the label would be.",
                extra=self._degree_formats(), on_sync=self._show_degree_formats)
        self._axes_dialog.sync()
        self._axes_dialog.show()
        self._axes_dialog.raise_()

    def _degree_formats(self) -> QWidget:
        """⚙ Axis labels: how the numbers along a latitude axis (30°S or -30)
        and a longitude axis (120°W or 240) read, as the map's ⚙ Gridlines &
        labels sets them for a map (render/section_render.degree_text)."""
        from esdtools.ui.widgets import divider
        C, T = self.C, self.T
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 4, 0, 0)
        col.setSpacing(6)
        col.addWidget(divider())
        col.addWidget(C.label("Numbers along a latitude or longitude axis", T.LABEL_STRONG))
        self.lat_format = C.Segmented([("30°S", "ns"), ("-30", "signed")], "signed",
                                      height=28, equal=True,
                                      tips=["Latitudes north and south of the Equator",
                                            "Latitudes as numbers, south negative (°N in "
                                            "the axis label)"])
        self.lat_format.changed.connect(lambda v: self._set("label_lat_format", v))
        self.lon_format = C.Segmented([("120°W", "ew"), ("240", "360")], "360",
                                      height=28, equal=True,
                                      tips=["Longitudes east and west of Greenwich, to 180°",
                                            "Longitudes from 0 to 360 east (°E in the axis "
                                            "label)"])
        self.lon_format.changed.connect(lambda v: self._set("label_lon_format", v))
        row = QHBoxLayout()
        row.setSpacing(10)
        for name, seg in (("Latitude", self.lat_format), ("Longitude", self.lon_format)):
            part = QVBoxLayout()
            part.setSpacing(3)
            part.addWidget(C.label(name, T.LABEL))
            part.addWidget(seg)
            row.addLayout(part, 1)
        col.addLayout(row)
        return box

    def _show_degree_formats(self):
        if getattr(self, "lat_format", None) is None:
            return
        self.lat_format.set_value("ns" if self._sec.get("label_lat_format") == "ns"
                                  else "signed")
        self.lon_format.set_value("ew" if self._sec.get("label_lon_format") == "ew"
                                  else "360")

    def _advanced_notes(self):
        from esdtools.ui.text_styles import summary
        for label, values, parts in ((self.title_note, self._titles, self.TITLE_PARTS),
                                     (self.axes_note, self._axis_values(), self.AXIS_PARTS)):
            text = summary(values, parts)
            label.setText(text)
            label.setVisible(bool(text))

    def show_ticks(self):
        from esdtools.tools.plotter.section_ticks import SectionTicksDialog
        if self._ticks_dialog is None:
            self._ticks_dialog = SectionTicksDialog(self)
        self._ticks_dialog.sync()
        self._ticks_dialog.show()
        self._ticks_dialog.raise_()

    def _pick_background(self):
        color = self._pick_text(self._sec.get("figure_color"), "Plot background")
        if color is False:
            return
        self._set("figure_color", color)
        self._show_background()

    def _show_background(self):
        from esdtools.render.section_render import _palette
        color = self._sec.get("figure_color")
        self.background.set_color(color or _palette({}).get("figure", "#FFFFFF"),
                                  auto=not color)

    def reset_background(self, ask: bool = True) -> bool:
        ok = self._reset_section(("figure_color",), "Plot background", ask)
        if ok:
            self._show_background()
        return ok

    def _pick_grid_color(self):
        from esdtools.ui import studio as studio_ui
        color = studio_ui.pick_color(self._sec.get("grid_color") or "#C9D2DE",
                                     "Grid lines", self, allow_auto=True)
        if color is None:
            return
        self._set("grid_color", color if color.startswith("#") or color == "none" else None)
        self._show_grid_color()

    def _show_grid_color(self):
        color = self._sec.get("grid_color")
        self.grid_color.set_color(color or "#C9D2DE", auto=not color)

    def _set_grid_alpha(self, value: Optional[float]):
        """The grid lines' opacity (None: automatic)."""
        if value is not None:
            value = min(max(float(value), 0.0), 1.0)
        self._set("grid_alpha", value)
        self._show_grid()

    def _set_invert(self, down: bool):
        """Vertical runs Down: on or off from the first click (until then
        automatic: downwards for depth and pressure)."""
        self._set("y_invert", "yes" if down else "no")
        self._show_invert()

    def _show_invert(self):
        mode = self._sec.get("y_invert", "auto")
        down = mode == "yes" or (mode not in ("yes", "no") and self._auto_down)
        self.invert.set_checked_silent(down)

    def _set_grid_shown(self, on: bool):
        """Show grid lines: on or off from the first click (until then
        automatic: on a line plot only)."""
        self._set("grid", "on" if on else "off")
        self._show_grid()

    def grid_shown(self) -> bool:
        grid = self._sec.get("grid", "auto")
        return grid in (True, "on", "yes") or (grid == "auto" and self._kind == "line")

    def _show_grid(self):
        """The Show button, the opacity (grey: the automatic one), the
        levels Every and From give (grey, in the levels boxes)."""
        self.grid.set_checked_silent(self.grid_shown())
        alpha = self._sec.get("grid_alpha")
        auto = 0.8 if self._kind == "line" else 0.5
        field = self.grid_alpha
        if alpha is None:
            field.set_value(auto)
            field.field.set_auto(auto)
        else:
            field.set_value(float(alpha))
        self._show_levels()

    def set_kind(self, kind: str, layers=()) -> None:
        """The plot drawn ("section" or "line") and its layers: what
        automatic means for the grid, and each axis' extent (for the levels
        Every and From give)."""
        self._kind = kind if kind in ("section", "line") else "section"
        from esdtools.render.section_render import _value_axis
        extent: Dict[str, Any] = {}
        for d in layers or ():
            try:
                axes = dict(zip("xy", _value_axis(d), strict=True))
            except Exception:                  # noqa: BLE001 - (not a drawn layer)
                continue
            for axis, a in axes.items():
                # (A line's values along the axis that has no dimension.)
                vals = getattr(a, "values", None) if a is not None else getattr(d, "z", None)
                lo_hi = _extent_of(vals)
                if lo_hi is not None:
                    old = extent.get(axis)
                    extent[axis] = lo_hi if old is None else (min(old[0], lo_hi[0]),
                                                              max(old[1], lo_hi[1]))
        self._extent = extent
        # A time along x (periods and dates are dates), and a line on the right.
        try:
            xs = [_value_axis(d)[0] for d in layers or ()]
            # (the first time axis's calendar: the dates typed are read in it)
            from esdtools.core import line_extras as LE
            self._x_is_time = next((LE.axis_time(a) for a in xs if LE.axis_time(a)), False)
            from esdtools.render.section_render import on_right_axis
            self.y2label_row.setVisible(any(on_right_axis(d) for d in layers or ()))
        except Exception:                      # noqa: BLE001 - (not drawn layers)
            pass
        try:
            from esdtools.render.section_render import y_inverted
            self._auto_down = bool(y_inverted(list(layers or ()), {"y_invert": "auto"}))
        except Exception:                      # noqa: BLE001 - (as before: up)
            self._auto_down = False
        self._show_invert()
        self._show_grid()

    #: The most levels shown in a grey levels box.
    SHOWN_LEVELS = 12

    def _levels_from_step(self, axis: str):
        """The levels Every and From give along `axis`, within its extent (the
        Ranges' when set), or None."""
        step = self._sec.get(f"{axis}_step")
        if not step or axis not in self._extent:
            return None
        lo, hi = self._extent[axis]
        lo = self._sec.get(f"{axis}_min") if self._sec.get(f"{axis}_min") is not None else lo
        hi = self._sec.get(f"{axis}_max") if self._sec.get(f"{axis}_max") is not None else hi
        lo, hi = min(lo, hi), max(lo, hi)
        step = abs(float(step))
        start = float(self._sec.get(f"{axis}_from") or 0.0)
        if step <= 0 or (hi - lo) / step > 200:
            return None
        import math
        first = start + math.ceil((lo - start) / step - 1e-9) * step
        out = []
        v = first
        while v <= hi + 1e-9 * max(1.0, abs(hi)):
            out.append(round(v, 10))
            v += step
        return out

    def _show_levels(self):
        for key, edit in getattr(self, "at_edits", {}).items():
            axis = key[0]
            levels = self._levels_from_step(axis)
            if levels:
                words = [f"{v:g}" for v in levels]
                if len(words) > self.SHOWN_LEVELS:
                    words = words[:self.SHOWN_LEVELS - 2] + ["…"] + words[-1:]
                shown = ", ".join(words)
            else:
                shown = "e.g. 0, 500, 1000 or -30:10:70"
            edit.setPlaceholderText(shown)
            self.levels_shown[key] = shown

    def _pick_split_color(self):
        from esdtools.ui import studio as studio_ui
        color = studio_ui.pick_color(self._sec.get("y_split_color") or "#888888",
                                     "Stretch line", self, allow_auto=True)
        if color is None:
            return
        self._set("y_split_color", color if color.startswith("#") or color == "none" else None)
        self._show_split_line()

    def _show_split_line(self):
        color = self._sec.get("y_split_color")
        self.split_color.set_color(color or "#888888", auto=not color)
        style = self._sec.get("y_split_style", "")
        self.split_style.setCurrentIndex(max(0, self.split_style.findData(style or "")))
        self.split_width.set_value(float(self._sec.get("y_split_width") or 0.8))

    def _set_split(self):
        """Stretch top to: a value (where the stretch changes), or empty (even)."""
        text = self.split_edit.text().strip()
        value: Optional[float] = None
        if text:
            try:
                value = float(text)
            except ValueError:
                value = self._sec.get("y_split")
            self.split_edit.setText("" if value is None else f"{value:g}")
        self._set("y_split", value)

    def _set_at(self, key: str, edit: QLineEdit):
        """Levels: numbers apart by commas (or spaces) and start:step:stop
        runs (render/levels.parse_levels), or empty. The box keeps what was
        typed ("<key>_text"); a mistake is said under the boxes."""
        from esdtools.render.levels import parse_levels
        text = edit.text().strip().replace(";", ",")
        values, problem = parse_levels(text) if text else ([], "")
        if problem:
            self.levels_note.setText(f"Levels: {problem}.")
            self.levels_note.setVisible(True)
            return
        self.levels_note.setVisible(False)
        if ":" not in text:
            # A plain list: tidied (a run stays as typed: -30:10:70).
            text = ", ".join(f"{v:g}" for v in values)
            edit.setText(text)
        if self._syncing:
            return
        self._sec[f"{key}_text"] = text
        self._set(key, values)

    def _set_step(self, key: str, edit: QLineEdit):
        """A spacing: a positive number, or empty (automatic). (_set shows
        the levels it gives.)"""
        text = edit.text().strip()
        value: Optional[float] = None
        if text:
            try:
                value = abs(float(text)) or None
            except ValueError:
                value = self._sec.get(key)
            edit.setText("" if value is None else f"{value:g}")
        self._set(key, value)

    # ------------------------------------------------------------------------------
    def titles(self) -> Dict[str, Any]:
        return copy.deepcopy(self._titles)

    def section(self) -> Dict[str, Any]:
        return copy.deepcopy(self._sec)

    def set_values(self, titles: Optional[Dict[str, Any]], section: Optional[Dict[str, Any]]):
        """Show saved values (a .pstudio file, Undo), without emitting."""
        self._syncing = True
        try:
            self._titles.update(titles or {})
            for k, v in (section or {}).items():
                if k in self._sec:
                    self._sec[k] = v
            for k, e in self.title_edits.items():
                e.setText(str(self._titles.get(k) or ""))
            self._show_title_sizes()
            self._show_text_colors()
            show_bold_italic(self.title_style, self._titles.get("weight"),
                             self._titles.get("style"))
            pad = self._titles.get("pad")
            self.title_pad.set_value(4.0 if pad is None else float(pad))
            self.title_pad_x.set_value(float(self._titles.get("pad_x") or 0.0))
            self._show_axis_sizes()
            show_bold_italic(self.label_style, self._sec.get("label_weight"),
                             self._sec.get("label_style"))
            pad = self._sec.get("label_pad")
            self.label_pad.set_value(4.0 if pad is None else float(pad))
            ypad = self._sec.get("ylabel_pad")
            self.ylabel_pad.set_value(float(4.0 if pad is None else pad) if ypad is None
                                      else float(ypad))
            self.tick_size.set_value(float(self._sec.get("tick_size") or 9))
            for dialog in (self._title_dialog, self._axes_dialog,
                           getattr(self, "_ticks_dialog", None)):
                if dialog is not None:
                    dialog.sync()
            self._advanced_notes()
            self.xlabel.setText(self._sec.get("xlabel") or "")
            self.ylabel.setText(self._sec.get("ylabel") or "")
            self.y2label.setText(self._sec.get("y2label") or "")
            for key, box in self.period_edits.items():
                if box.toPlainText() != str(self._sec.get(key) or ""):
                    box.blockSignals(True)
                    box.setPlainText(str(self._sec.get(key) or ""))
                    box.blockSignals(False)
            self._show_mark_colors()
            self._say_marks()
            self._show_invert()
            box = self.grid_style
            box.setCurrentIndex(max(0, box.findData(self._sec.get("grid_style"))))
            self._show_grid_color()
            self._show_background()
            self.grid_width.set_value(float(self._sec.get("grid_width") or 0.5))
            for k, e in list(self.step_edits.items()) + list(self.from_edits.items()):
                v = self._sec.get(k)
                e.setText("" if v is None else f"{v:g}")
            for k, e in self.at_edits.items():
                values = self._sec.get(k) or []
                typed_text = self._sec.get(f"{k}_text") or ""
                from esdtools.render.levels import parse_levels
                same = typed_text and parse_levels(typed_text)[0] == sorted(
                    round(float(v), 12) for v in values)
                e.setText(typed_text if same else ", ".join(f"{float(v):g}" for v in values))
            self._show_grid()
            self.ylog.set_checked_silent(bool(self._sec.get("y_log")))
            split = self._sec.get("y_split")
            self.split_edit.setText("" if split is None else f"{split:g}")
            self.split_share.set_value(100.0 * float(self._sec.get("y_split_share") or 0.5))
            self._show_split_line()
            self.xlog.set_checked_silent(bool(self._sec.get("x_log")))
            for k, e in self.range_edits.items():
                v = self._sec.get(k)
                e.setText("" if v is None else f"{v:g}")
        finally:
            self._syncing = False
