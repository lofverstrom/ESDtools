"""
section_ticks.py

The Figure tab's ⚙ Ticks window for a Section, Hovmöller or line plot (as
the Map tab's ⚙ Gridlines is for a map): for each axis on its own, the tick
marks (which way they point, how long and thick, along the top or up the
right too), minor ticks between the numbered ones (none, matplotlib's, or
so many) and grid lines on them too. Kept in the figure options' "section"
(render/defaults.py), drawn by render/section_render._tick_marks.

    Horizontal axis
      Marks       [Out] [In] [Both]
      Size        Length [3.5 pt]  Width [0.8 pt]
      Also on     [Top]
      Minor ticks [Off] [Automatic] [Count]
                  Between each [4]  Length [2 pt]
      Grid at     [Numbered ticks] [Minor ticks too]
    ---------------------------------------------------
    Vertical axis (as the horizontal one until changed)
      ... Also on [Right] ...
                                                [Close]

The horizontal axis' values are the keys the window always had (tick_dir,
minor ...); the vertical axis' are the same keys with "y_" in front, None
meaning "as the horizontal axis" (render/section_render.tick_value).
"""
from __future__ import annotations

from typing import Any, Dict

from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout

from esdtools.render.section_render import tick_value
from esdtools.ui import studio as studio_ui


class SectionTicksDialog(QDialog):
    """See the module. `panel` is the Figure tab (its _sec and _set)."""

    def __init__(self, panel):
        super().__init__(panel)
        S = studio_ui.studio()
        C, T = S.C, S.T
        self.C, self.T = C, T
        self.panel = panel
        self._syncing = False
        self.setWindowTitle("Ticks")
        self.setStyleSheet(T.APP)
        self.setMinimumWidth(480)
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 16, 18, 14)
        col.setSpacing(10)
        self.blocks: Dict[str, Dict[str, Any]] = {}
        from esdtools.ui.widgets import divider
        col.addWidget(C.label("Horizontal axis", T.LABEL_STRONG))
        col.addLayout(self._block("x", "ticks_top", "Top", "Ticks along the top too"))
        col.addWidget(divider())
        col.addWidget(C.label("Vertical axis", T.LABEL_STRONG))
        col.addWidget(C.label("As the horizontal axis until you change it here.",
                              T.LABEL_SMALL, wrap=True))
        col.addLayout(self._block("y", "ticks_right", "Right",
                                  "Ticks up the right-hand side too"))
        foot = QHBoxLayout()
        foot.addStretch(1)
        self.close_btn = C.ghost_button("Close", self.accept, height=30)
        C.danger_style(self.close_btn)
        foot.addWidget(self.close_btn)
        col.addLayout(foot)
        # The horizontal axis' controls by their old names too.
        for name, w in self.blocks["x"].items():
            setattr(self, name, w)
        self.top = self.blocks["x"]["side"]
        self.right = self.blocks["y"]["side"]
        self.sync()

    def _block(self, axis: str, side_key: str, side_text: str, side_tip: str) -> QGridLayout:
        C, T = self.C, self.T
        pre = "" if axis == "x" else "y_"
        w: Dict[str, Any] = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        def pt(key, default, lo, hi, tip):
            f = C.FloatField(default, lo, hi, decimals=1, suffix=" pt", width=84)
            f.setToolTip(tip)
            f.valueEdited.connect(lambda v, k=pre + key: self._set(k, round(v, 2)))
            return f

        def pair(*parts):
            row = QHBoxLayout()
            row.setSpacing(8)
            for text, field in parts:
                row.addWidget(C.label(text, T.LABEL_SMALL))
                row.addWidget(field)
            row.addStretch(1)
            return row

        w["direction"] = C.Segmented([("Out", "out"), ("In", "in"), ("Both", "inout")], "out",
                                     height=30, equal=True,
                                     tips=["The marks point out of the plot",
                                           "The marks point into the plot",
                                           "The marks cross the axis"])
        w["direction"].changed.connect(lambda v: self._set(pre + "tick_dir", v))
        grid.addWidget(C.label("Marks", T.LABEL), 0, 0)
        grid.addWidget(w["direction"], 0, 1)
        w["length"] = pt("tick_length", 3.5, 0.0, 30.0, "How long the numbered ticks are")
        w["width"] = pt("tick_width", 0.8, 0.0, 10.0, "How thick the ticks are")
        grid.addWidget(C.label("Size", T.LABEL), 1, 0)
        grid.addLayout(pair(("Length", w["length"]), ("Width", w["width"])), 1, 1)
        side = C.ToggleChip(side_text, False, side_tip, height=30)
        # As wide as its word at the one button size (sharing its row with a
        # stretch it was squeezed, and its word made smaller).
        side.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        try:
            C.refit_text(side)
        except Exception:                      # noqa: BLE001 - (refit on show anyway)
            pass
        side.toggled.connect(lambda on: self._set(side_key, bool(on)))
        w["side"] = side
        row = QHBoxLayout()
        row.addWidget(side)
        row.addStretch(1)
        grid.addWidget(C.label("Also on", T.LABEL), 2, 0)
        grid.addLayout(row, 2, 1)
        w["minor"] = C.Segmented([("Off", "off"), ("Automatic", "auto"), ("Count", "count")],
                                 "off", height=30, equal=True,
                                 tips=["No minor ticks", "matplotlib's own",
                                       "So many between each pair of numbered ticks"])
        w["minor"].changed.connect(lambda v: self._set(pre + "minor", v))
        grid.addWidget(C.label("Minor ticks", T.LABEL), 3, 0)
        grid.addWidget(w["minor"], 3, 1)
        w["minor_n"] = C.FloatField(4, 1, 20, decimals=0, width=64)
        w["minor_n"].setToolTip("Minor ticks between each pair of numbered ones")
        w["minor_n"].valueEdited.connect(lambda v: self._set(pre + "minor_n", int(v)))
        w["minor_length"] = pt("minor_length", 2.0, 0.0, 30.0, "How long the minor ticks are")
        grid.addLayout(pair(("Between each", w["minor_n"]), ("Length", w["minor_length"])),
                       4, 1)
        w["grid_minor"] = C.Segmented([("Numbered ticks", "major"),
                                       ("Minor ticks too", "both")], "major", height=30,
                                      equal=True,
                                      tips=["Grid lines at the numbered ticks",
                                            "Grid lines at the minor ticks too, fainter"])
        w["grid_minor"].changed.connect(lambda v: self._set(pre + "grid_minor", v == "both"))
        grid.addWidget(C.label("Grid lines at", T.LABEL), 5, 0)
        grid.addWidget(w["grid_minor"], 5, 1)
        grid.setColumnStretch(1, 1)
        self.blocks[axis] = w
        return grid

    def _set(self, key, value):
        if not self._syncing:
            self.panel._set(key, value)
            self.sync()

    def sync(self):
        sec = self.panel._sec
        self._syncing = True
        try:
            for axis, side_key in (("x", "ticks_top"), ("y", "ticks_right")):
                w = self.blocks[axis]

                def get(key, a=axis):
                    return tick_value(sec, key, a)
                w["direction"].set_value(get("tick_dir") or "out")
                w["length"].set_value(float(get("tick_length") or 3.5))
                w["width"].set_value(float(get("tick_width") or 0.8))
                w["side"].set_checked_silent(bool(sec.get(side_key)))
                minor = get("minor") or "off"
                w["minor"].set_value(minor)
                w["minor_n"].set_value(float(get("minor_n") or 4))
                w["minor_length"].set_value(float(get("minor_length") or 2.0))
                w["minor_n"].setEnabled(minor == "count")
                w["minor_length"].setEnabled(minor != "off")
                w["grid_minor"].set_value("both" if get("grid_minor") else "major")
                w["grid_minor"].setEnabled(minor != "off")
        finally:
            self._syncing = False
