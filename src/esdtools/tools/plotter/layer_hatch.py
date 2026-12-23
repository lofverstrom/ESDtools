"""
layer_hatch.py

The Hatching card: a pattern where the data meets a rule (above,
below, between ...), with its look (pattern, color, density, width, a shade
under the lines) in the card itself. Its settings window (⚙ Hatching,
HatchDialog) is REDUNDANT for now: kept, its button hidden, in case it comes
back.

A mixin of LayerPanel (layer_panel.py): it builds its controls into the
panel and reads and writes the layer's settings through the panel's self.s,
_set and small builders (_row, _edit, _swatch, _pick ...).
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional

import numpy as np

from PySide6.QtWidgets import QDialog, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from esdtools.render import map_render as mr
from esdtools.ui import studio as studio_ui

if TYPE_CHECKING:
    from esdtools.tools.plotter.layer_panel import LayerPanel


class HatchPart:
    """The Hatching card of a layer's tab. A mixin of LayerPanel."""

    # ======================================================================
    # Hatching where the data meets a rule
    # ======================================================================
    def _build_hatch(self):
        C, T = self.C, self.T
        card = C.Card("Hatching")
        keys = tuple(k for k in mr.settings_for(self.kind, {}) if k.startswith("hatch")) \
            + ("shading", "shading_auto")
        self.hatch_reset = self._card_reset(card, keys, "Hatching")
        # Row 1: the switch, and Hide colormap beside it.
        row = QHBoxLayout()
        row.setSpacing(8)
        self.hatch_chip = C.ToggleChip(
            "Hatch where the data is", False,
            "Draw hatching (and, if you like, a shade) over the parts of this layer "
            "where its data meets the rule below: above or below a value, between or "
            "outside two, or missing.")
        self.hatch_chip.toggled.connect(self._on_hatch)
        row.addWidget(self.hatch_chip, 3)
        # The colors themselves: off for a layer that is only hatching (say
        # where a p-value layer is below 0.05, over another layer's colors).
        self.hide_colors_chip = C.ToggleChip(
            "Hide colormap", False,
            "On: only the hatching is drawn, with no colors and no colorbar: e.g. a "
            "p-value layer hatched where p < 0.05, over another layer's colors. Off: the "
            "layer's colors, as usual. On by itself for a variable named like a p-value "
            "or t-value, or when “Hatching only” was set on Load Data or Pre-process.")
        self.hide_colors_chip.toggled.connect(
            lambda on: self._set_many(shading=not on, shading_auto=False))
        row.addWidget(self.hide_colors_chip, 2)
        card.body.addLayout(row)
        self.shading_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.shading_note.setVisible(False)
        card.body.addWidget(self.shading_note)
        # Where: the rule and its value(s).
        self.hatch_rule = C.Segmented(
            [(label, key) for key, label in mr.HATCH_RULES.items()], "above", height=28,
            tips=["Greater than the value", "Less than the value",
                  "From the first value to the second", "Below the first or above the second",
                  "Where there is no data"])
        self.hatch_rule.changed.connect(lambda v: self._set("hatch_rule", v))
        # The five words need the card's whole width (next to a row label they
        # were squeezed and clipped).
        C.fit_segmented(self.hatch_rule, T, font_px=T.UI_SMALL_FS)
        self.hatch_rule_row = QWidget()
        rule_box = QVBoxLayout(self.hatch_rule_row)
        rule_box.setContentsMargins(0, 0, 0, 0)
        rule_box.setSpacing(4)
        rule_box.addWidget(C.label("Where the data is", T.LABEL))
        rule_box.addWidget(self.hatch_rule)
        card.body.addWidget(self.hatch_rule_row)
        vals = QHBoxLayout()
        vals.setSpacing(8)
        self.hatch_v1 = self._edit("value")
        self.hatch_v1.editingFinished.connect(lambda: self._hatch_value("hatch_value",
                                                                        self.hatch_v1))
        self.hatch_and = C.label("and", T.LABEL_SMALL)
        self.hatch_v2 = self._edit("value")
        self.hatch_v2.editingFinished.connect(lambda: self._hatch_value("hatch_value2",
                                                                        self.hatch_v2))
        # The second value and "and" keep their room when hidden, so the first
        # box is always as wide as with Between (borrowed: QSizePolicy's
        # retainSizeWhenHidden, https://doc.qt.io/qt-6/qsizepolicy.html).
        for w in (self.hatch_and, self.hatch_v2):
            try:
                pol = w.sizePolicy()
                pol.setRetainSizeWhenHidden(True)
                w.setSizePolicy(pol)
            except Exception:                  # noqa: BLE001 - (a stand-in Qt)
                pass
        vals.addWidget(self.hatch_v1, 1)
        vals.addWidget(self.hatch_and)
        vals.addWidget(self.hatch_v2, 1)
        self.hatch_value_row = self._row(card, "Value", vals)
        # How it looks: pattern, color, density and width (the shade under the
        # lines is in ⚙ Hatching, with these too).
        self.hatch_look = QWidget()
        look = QVBoxLayout(self.hatch_look)
        look.setContentsMargins(0, 0, 0, 0)
        look.setSpacing(8)
        self.hatch_pattern = C.Segmented(
            [(g, c) for g, c in mr.HATCH_PATTERNS], "/", height=28,
            tips=["Diagonal /", "Diagonal \\", "Crossed diagonals", "Crossed", "Horizontal",
                  "Vertical", "Dots", "Rings", "Stars"])
        self.hatch_pattern.changed.connect(lambda v: self._set("hatch_pattern", v))
        C.fit_segmented(self.hatch_pattern, T, font_px=T.UI_SMALL_FS)
        look.addWidget(self.hatch_pattern)
        # The lines' color and the shade under them, side by side, each chip a
        # modest width (not the column's).
        # The lines' color and the shade under them: names above, each chip half
        # of the row (their hex codes whole).
        from PySide6.QtWidgets import QGridLayout
        cgrid = QGridLayout()
        cgrid.setContentsMargins(0, 0, 0, 0)
        cgrid.setHorizontalSpacing(10)
        cgrid.setVerticalSpacing(4)
        self.hatch_color_swatch = C.ColorSwatch(30)
        self.hatch_color_swatch.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.hatch_color_swatch.setToolTip("The hatch lines' color")
        self.hatch_color_swatch.clicked.connect(self._pick_hatch_color)
        self.hatch_face_swatch = C.ColorSwatch(30)
        self.hatch_face_swatch.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.hatch_face_swatch.setToolTip("A color over the hatched parts, under the lines. "
                                          "The dashed square means none.")
        self.hatch_face_swatch.clicked.connect(self._pick_hatch_face)
        for col, (name, chip) in enumerate((("Color", self.hatch_color_swatch),
                                            ("Shade", self.hatch_face_swatch))):
            cgrid.addWidget(C.label(name, T.LABEL), 0, col)
            cgrid.addWidget(chip, 1, col)
            cgrid.setColumnStretch(col, 1)
        look.addLayout(cgrid)
        # Density, Width and Shade opacity: each its name and box on a line,
        # the slider the row's whole width under them (as elsewhere).
        self.hatch_density = C.SliderField("Density", 3, 1, 6, decimals=0,
                                           tip="How close together the lines are (the "
                                               "pattern repeated this many times)")
        self.hatch_density.committed.connect(
            lambda v: self._set("hatch_density", int(round(v))))
        look.addWidget(self.hatch_density)
        self.hatch_width = C.SliderField("Width", 0.8, 0.1, 4.0, decimals=1, suffix=" pt",
                                         tip="How thick the hatch lines are")
        self.hatch_width.committed.connect(
            lambda v: self._set("hatch_width", round(float(v), 2)))
        look.addWidget(self.hatch_width)
        self.hatch_face_alpha = C.SliderField("Shade opacity", 0.3, 0.0, 1.0, decimals=2,
                                              tip="How strongly the shade covers the data")
        self.hatch_face_alpha.committed.connect(
            lambda v: self._set("hatch_face_alpha", round(float(v), 2)))
        look.addWidget(self.hatch_face_alpha)
        card.body.addWidget(self.hatch_look)
        self.hatch_note = C.label("", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.hatch_note)
        # How well the hatching shows over the colors it lies on, for every
        # kind of color vision — the same rating contour lines get. Good: a
        # line; otherwise a shaded box, as the Colormap card's, with a color
        # to preview on the figure (Apply keeps it, Back puts the old one back).
        self.hatch_cvd = C.label("", T.LABEL_SMALL, wrap=True)
        self.hatch_cvd.setVisible(False)
        card.body.addWidget(self.hatch_cvd)
        self._better_hatch = []
        self._hatch_preview_from = None
        self._build_hatch_cvd_box(card)
        # ⚙ Hatching (HatchDialog): REDUNDANT for now — everything it sets is in
        # the card itself. The button is kept, hidden, with the dialog's code,
        # in case it comes back (it would go in the card's lower right corner).
        gear = QHBoxLayout()
        gear.setContentsMargins(0, 0, 0, 0)
        gear.addStretch(1)
        self.hatch_style_btn = C.settings_button(
            "Hatching", self._open_hatch_dialog,
            "Settings for the hatching: pattern, how close the lines are, their color "
            "and width, and a shade under them", height=30, pad_x=12)
        gear.addWidget(self.hatch_style_btn)
        self.hatch_style_btn.setVisible(False)
        card.body.addLayout(gear)
        self.col.addWidget(card)

    def _build_hatch_cvd_box(self, card):
        """The shaded box for a hatch color that is hard to see: what is wrong,
        up to three colors to try, and Back / Apply."""
        from PySide6.QtWidgets import QFrame
        from esdtools.tools.plotter.layer_colormap import _tint
        C, T = self.C, self.T
        box = self.hatch_cvd_box = QFrame()
        box.setObjectName("HatchSuggest")
        box.setStyleSheet(
            f"QFrame#HatchSuggest {{ background: {_tint(T.WARNING, T.CARD, 0.16)}; "
            f"border: 1px solid {T.WARNING}; border-radius: 8px; }}")
        col = QVBoxLayout(box)
        col.setContentsMargins(10, 8, 10, 8)
        col.setSpacing(6)
        # (Written for QLabel only: a rule with no selector would reach the
        # labels' tooltips too, and make them see-through.)
        plain_rule = (f"color: {T.TEXT}; font-size: {T.UI_SMALL_FS}px; "
                      "background: transparent; border: none;")
        plain = "QLabel { " + plain_rule + " }"
        self.hatch_cvd_title = C.label("", T.LABEL_SMALL, wrap=True)
        self.hatch_cvd_title.setStyleSheet(plain)
        col.addWidget(self.hatch_cvd_title)
        # Up to three colors to try, side by side: each its name above a color
        # chip with its hex code (the usual chips), the names lined up with the
        # chips' left edges; Back and Apply always there (greyed until one is
        # previewed), so nothing moves when one is clicked.
        from PySide6.QtWidgets import QGridLayout
        tries = QGridLayout()
        tries.setContentsMargins(0, 0, 0, 0)
        tries.setHorizontalSpacing(8)
        tries.setVerticalSpacing(2)
        self.hatch_try_names, self.hatch_try_chips = [], []
        for i in range(self.HATCH_SUGGESTIONS):
            name = C.label("", T.LABEL_SMALL)
            name.setStyleSheet("QLabel " + "{ " + plain_rule + " }")
            chip = C.ColorSwatch(T.UI_CTRL_H - 4)
            chip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            chip.clicked.connect(lambda _c=False, k=i: self._preview_better_hatch(k))
            tries.addWidget(name, 0, i)
            tries.addWidget(chip, 1, i)
            tries.setColumnStretch(i, 1)
            self.hatch_try_names.append(name)
            self.hatch_try_chips.append(chip)
        col.addLayout(tries)
        prow = QHBoxLayout()
        prow.setContentsMargins(0, 0, 0, 0)
        prow.setSpacing(6)
        self.hatch_preview_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.hatch_preview_note.setStyleSheet(plain)
        prow.addWidget(self.hatch_preview_note, 1)
        self.hatch_back = C.ghost_button("Back", lambda _c=False: self.end_hatch_preview(False),
                                         "Put the hatch color that was there back")
        prow.addWidget(self.hatch_back)
        self.hatch_apply = C.primary_button("Apply",
                                            lambda _c=False: self.end_hatch_preview(True),
                                            "Keep the hatch color being previewed")
        prow.addWidget(self.hatch_apply)
        col.addLayout(prow)
        card.body.addWidget(box)
        box.setVisible(False)

    #: How many better hatch colors to offer.
    HATCH_SUGGESTIONS = 3

    def _pick_hatch_face(self):
        color = studio_ui.pick_color(self.s.get("hatch_face") or "#1B2638", "Shade color",
                                     self, allow_none=True)
        if color is None:
            return
        self._set("hatch_face", color if color.startswith("#") else None)

    def _pick_hatch_color(self):
        color = studio_ui.pick_color(self.s.get("hatch_color") or "#1B2638", "Hatch color",
                                     self, allow_none=False)
        if color and color.startswith("#"):
            self._hatch_preview_from = None
            self._set("hatch_color", color)

    def _data_guess(self) -> Optional[float]:
        """A round number in the middle of the data, to start a threshold at."""
        z = getattr(self.data, "z", None)
        if z is None:
            return None
        try:
            with np.errstate(all="ignore"):
                v = float(np.nanmedian(np.ma.filled(np.ma.asarray(z, dtype=float), np.nan)))
        except (TypeError, ValueError):
            return None
        if not math.isfinite(v):
            return None
        return float(f"{v:.2g}")

    def _on_hatch(self, on: bool):
        values = {"hatch": bool(on)}
        if on and self.s.get("hatch_value") is None:
            guess = self._data_guess()
            if guess is not None:
                values["hatch_value"] = guess
        self._set_many(**values)

    def _hatch_value(self, key: str, edit):
        text = edit.text().strip()
        if not text:
            self._set(key, None)
            return
        try:
            v = float(text)
        except ValueError:
            self.hatch_note.setText("Type a number, like 5 or -2.5e-3.")
            return
        if math.isfinite(v) and v != self.s.get(key):
            self._set(key, v)

    def _open_hatch_dialog(self):
        if getattr(self, "_hatch_dialog", None) is None:
            self._hatch_dialog = HatchDialog(self)
        self._hatch_dialog.sync(self.s)
        self._hatch_dialog.show()
        self._hatch_dialog.raise_()
        self._hatch_dialog.activateWindow()

    # -- color vision ---------------------------------------------------------
    #: The rating's look: symbol, and the theme color's name (as for lines).
    HATCH_LOOK = {"good": ("\u2713", "SUCCESS"), "limited": ("!", "WARNING"),
                  "poor": ("\u2715", "DANGER")}
    #: Words for the colors suggested instead.
    HATCH_COLOR_WORDS = {"#000000": "black", "#1B2638": "dark navy", "#404040": "dark grey",
                         "#FFFFFF": "white", "#D9D9D9": "light grey"}

    def _hatch_t(self, s, value: float) -> Optional[float]:
        """Where `value` sits along the layer's colormap (0 to 1), as its
        levels and norm place it; None without data or levels."""
        found = self.current_levels() if hasattr(self, "current_levels") else None
        if not found or found[0] is None or len(found[0]) < 2:
            return None
        levels = np.asarray(found[0], dtype=float)
        lo, hi = float(np.nanmin(levels)), float(np.nanmax(levels))
        if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo:
            return None
        try:
            z = getattr(self.data, "z", None)
            norm = mr.make_norm(mr.settings_for(self.kind, self.layer.settings), lo, hi, z)
            t = float(np.ma.filled(np.ma.asarray(norm(value), dtype=float), np.nan))
        except Exception:                      # noqa: BLE001 - a linear place instead
            t = (value - lo) / (hi - lo)
        if not math.isfinite(t):
            return None
        return min(1.0, max(0.0, t))

    def hatch_spans(self, s):
        """[(start, end)] fractions along the layer's colormap the hatching
        lies over (from its rule and values), or None when that can't be
        said (no hatching, no values yet, no data, or the "missing" rule)."""
        spec = mr.hatch_spec(s)
        if spec is None or spec["rule"] == "missing" or spec["value"] is None:
            return None
        t1 = self._hatch_t(s, spec["value"])
        if t1 is None:
            return None
        rule = spec["rule"]
        if rule in ("between", "outside"):
            if spec["value2"] is None:
                return None
            t2 = self._hatch_t(s, spec["value2"])
            if t2 is None:
                return None
            t1, t2 = sorted((t1, t2))
            spans = [(t1, t2)] if rule == "between" else [(0.0, t1), (t2, 1.0)]
        else:
            spans = [(t1, 1.0)] if rule == "above" else [(0.0, t1)]
        if s.get("reverse"):                  # the colormap runs the other way
            spans = [(1.0 - b, 1.0 - a) for a, b in spans]
        return spans

    def hatch_companion(self, s):
        """The hatching as a color drawn over part of this layer's colormap,
        for its color vision check (vision.Companion), or None."""
        spec = mr.hatch_spec(s)
        spans = self.hatch_spans(s)
        if spec is None or not spans or not str(spec["color"]).startswith("#"):
            return None
        return ("Hatching", spec["color"], "line",
                {"spans": spans, "face": spec["face"], "alpha": spec["face_alpha"]})

    def _update_hatch_cvd(self, s):
        """Under the hatching: good / limited / poor — how well its lines
        show over the colors they lie on (with the shade under them, if any),
        for every kind of color vision; and a color that would do better."""
        if not hasattr(self, "hatch_cvd"):
            return
        from esdtools.core import cvd
        spec = mr.hatch_spec(s)
        rating = better = None
        colors, spans = [], None
        if s.get("shading", True) is False:
            spec = None                        # over other layers' colors: not rated here
        if spec is not None and str(spec["color"]).startswith("#"):
            if spec["rule"] == "missing":
                missing = s.get("missing_color")
                if isinstance(missing, str) and missing.startswith("#"):
                    colors, spans = [missing[:7]] * 2, [(0.0, 1.0)]
            else:
                spans = self.hatch_spans(s)
                try:
                    anchors = self._cvd_subject(s)[0] if getattr(self, "cm", None) else []
                    if len(anchors) >= 2:
                        colors = self.cm.cu.interpolate_hex_list(anchors, self.cm.cu.CHECK_N)
                except Exception:              # noqa: BLE001 - no rating rather than no card
                    colors = []
        line = str(spec["color"])[:7] if spec is not None else ""
        if spans and len(colors) >= 2:
            try:
                rating = cvd.hatch_rating(colors, line, spans, spec["face"],
                                          spec["face_alpha"])
                if rating is not None and rating.rating != "good":
                    better = cvd.better_hatch_colors(colors, line, spans, spec["face"],
                                                     spec["face_alpha"],
                                                     n=self.HATCH_SUGGESTIONS)
            except Exception:                  # noqa: BLE001
                rating = None
        previewing = self._hatch_preview_from is not None
        if not previewing:
            self._better_hatch = list(better or [])
        if rating is None and not previewing:
            self.hatch_cvd.setVisible(False)
            self.hatch_cvd_box.setVisible(False)
            return
        T = self.T
        if rating is not None and rating.rating == "good" and not previewing:
            symbol, color_name = self.HATCH_LOOK["good"]
            color = getattr(T, color_name, T.MUTED)
            self.hatch_cvd.setStyleSheet(f"color: {color}; font-size: {T.UI_SMALL_FS}px;")
            self.hatch_cvd.setText(f"{symbol}  Hatching color: good for every kind of "
                                   "color vision.")
            self.hatch_cvd.setToolTip(self.HATCH_TIP)
            self.hatch_cvd.setVisible(True)
            self.hatch_cvd_box.setVisible(False)
            return
        self.hatch_cvd.setVisible(False)
        if previewing:
            was = self._hatch_preview_from
            words = self.HATCH_COLOR_WORDS.get(was, was)
            self.hatch_cvd_title.setText(
                f"\u26A0  The {words} hatching was hard to see for some readers. Colors "
                "that stand out better (click one to see it on the figure):")
            self.hatch_preview_note.setText(f"Apply keeps it; Back puts {words} back.")
        else:
            who = ("for anyone" if rating.vision == "normal" else "for "
                   + cvd.vision_name(rating.vision).split(" (")[0].lower() + " readers")
            where = ("over the missing-data color" if spec["rule"] == "missing" else
                     f"over {rating.share:.0%} of the colors it covers {who} "
                     f"(from {rating.where()} of the colormap)")
            self.hatch_cvd_title.setText(
                f"\u26A0  Hatching color: {cvd.LINE_WORDS[rating.rating].lower()} \u2014 hard "
                f"to see {where}." + (" Colors that stand out better (click one to see it "
                                      "on the figure):" if self._better_hatch else ""))
            self.hatch_preview_note.setText("Click a color to try it." if self._better_hatch
                                            else "")
        self.hatch_cvd_title.setToolTip(self.HATCH_TIP)
        current = (s.get("hatch_color") or "").upper()
        T = self.T
        for i, (name, chip) in enumerate(zip(self.hatch_try_names, self.hatch_try_chips, strict=False)):
            shown = i < len(self._better_hatch)
            if shown:
                c = self._better_hatch[i]
                chosen = previewing and c.upper() == current
                name.setText(("\u25B8 " if chosen else "") + self.HATCH_COLOR_WORDS.get(c, c))
                name.setStyleSheet(f"QLabel {{ color: {T.TEXT}; font-size: {T.UI_SMALL_FS}px; "
                                   f"background: transparent; border: none; "
                                   f"font-weight: {600 if chosen else 400}; }}")
                chip.set_color(c)
                chip.setToolTip(f"Try {c} for the hatching on the figure; Apply keeps it")
            name.setVisible(shown)
            chip.setVisible(shown)
        for b in (self.hatch_back, self.hatch_apply):
            b.setEnabled(previewing)
        self.hatch_cvd_box.setVisible(True)

    #: The hatching rating's tooltip.
    HATCH_TIP = ("How well the hatching's lines stand out over the part of the colormap "
                 "they lie on (and the shade under them, if any): the share of it they have "
                 "less than 2:1 contrast with, for the worst kind of color vision (good: 10% "
                 "or less; poor: more than 30%). The same rating as contour lines.")

    def _preview_better_hatch(self, index: int = 0):
        """Show suggested hatch color `index` on the figure, not kept yet
        (another one may be clicked meanwhile; Apply or Back ends it)."""
        if not 0 <= index < len(self._better_hatch or []):
            return
        if self._hatch_preview_from is None:
            self._hatch_preview_from = self.s.get("hatch_color") or "#1B2638"
        self._set("hatch_color", self._better_hatch[index])

    def end_hatch_preview(self, apply: bool) -> None:
        """Keep the previewed hatch color (Apply), or put the old one back (Back)."""
        was = self._hatch_preview_from
        if was is None:
            return
        self._hatch_preview_from = None
        if apply:
            self._update_hatch_cvd(self.s)
        else:
            self._set("hatch_color", was)

    def _sync_hatch(self, s):
        on = bool(s.get("hatch"))
        shading = s.get("shading", True) is not False
        self.hide_colors_chip.set_checked_silent(not shading)
        if shading:
            note = ""
        elif on:
            note = ("Hatching only: no colors, no colorbar. The Colormap and Colorbar "
                    "cards wait until the colormap is back.")
        else:
            note = ("The colormap is hidden and there's no hatching: this layer draws "
                    "nothing. Turn on “Hatch where the data is…”, or show the colormap.")
        self.shading_note.setText(note)
        self.shading_note.setVisible(bool(note))
        rule = s.get("hatch_rule") if s.get("hatch_rule") in mr.HATCH_RULES else "above"
        self.hatch_chip.set_checked_silent(on)
        self.hatch_rule.set_value(rule)
        two = rule in ("between", "outside")
        for w in (self.hatch_and, self.hatch_v2):
            w.setVisible(two)
        self.hatch_value_row.setVisible(rule != "missing")
        for edit, key in ((self.hatch_v1, "hatch_value"), (self.hatch_v2, "hatch_value2")):
            if not edit.hasFocus():
                v = s.get(key)
                edit.setText("" if v is None else f"{float(v):g}")
        for w in (self.hatch_rule_row, self.hatch_value_row, self.hatch_style_btn,
                  self.hatch_look):
            w.setEnabled(on)
        self.hatch_pattern.set_value(s.get("hatch_pattern") or "/")
        self.hatch_color_swatch.set_color(s.get("hatch_color") or "#1B2638")
        if not self.hatch_density.hasFocus():
            self.hatch_density.set_value(float(s.get("hatch_density") or 3))
        if not self.hatch_width.hasFocus():
            self.hatch_width.set_value(float(s.get("hatch_width") or 0.8))
        self.hatch_face_swatch.set_color(s.get("hatch_face") or "none")
        if not self.hatch_face_alpha.hasFocus():
            self.hatch_face_alpha.set_value(float(s.get("hatch_face_alpha") or 0.3))
        self.hatch_face_alpha.setEnabled(on and bool(s.get("hatch_face")))
        dialog = getattr(self, "_hatch_dialog", None)
        if dialog is not None and dialog.isVisible():
            dialog.sync(s)
        spec = mr.hatch_spec(s)
        if spec is None:
            note = "Off." if not on else ""
        elif spec["rule"] != "missing" and (spec["value"] is None or (
                two and spec["value2"] is None)):
            note = "Type the value" + ("s" if two else "") + " to hatch."
        else:
            note = ""
        self.hatch_note.setText(note)
        self.hatch_note.setVisible(bool(note))
        if not on and self._hatch_preview_from is not None:
            self._hatch_preview_from = None    # (hatching off: nothing to preview)
        self._update_hatch_cvd(s)


class HatchDialog(QDialog):
    """REDUNDANT for now (the Hatching card has all of this; its ⚙ button is
    hidden), kept in case it comes back.

    How a layer's hatching looks: the pattern, how close its lines are,
    their color and width, and a shade under them. Changes apply as made."""

    def showEvent(self, event):
        # Enter in a field only commits it (see controls.enter_stays_in_fields).
        self.panel.C.enter_stays_in_fields(self)
        super().showEvent(event)

    def __init__(self, panel: "LayerPanel"):
        super().__init__(panel)
        self.panel = panel
        C, T = panel.C, panel.T
        self.setWindowTitle(f"Hatching · {panel.layer.name}")
        self.setStyleSheet(T.APP)
        self.setMinimumWidth(400)
        self._syncing = False
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 14, 16, 14)
        col.setSpacing(10)

        card = C.Card("Lines")
        self.pattern = C.Segmented([(g, c) for g, c in mr.HATCH_PATTERNS], "/", height=30,
                                   tips=["Diagonal /", "Diagonal \\", "Crossed diagonals",
                                         "Crossed", "Horizontal", "Vertical", "Dots",
                                         "Rings", "Stars"])
        self.pattern.changed.connect(lambda v: self._set("hatch_pattern", v))
        card.body.addWidget(self.pattern)
        self.density = C.SliderField("Density", 3, 1, 6, decimals=0, inline=True,
                                     tip="How close together the lines are (the "
                                         "pattern repeated this many times)")
        self.density.committed.connect(lambda v: self._set("hatch_density", int(round(v))))
        card.body.addWidget(self.density)
        self.hatch_w = C.SliderField("Width", 0.8, 0.1, 4.0, decimals=1, suffix=" pt",
                                   inline=True, tip="How thick the hatch lines are")
        self.hatch_w.committed.connect(lambda v: self._set("hatch_width", round(float(v), 2)))
        card.body.addWidget(self.hatch_w)
        row = QHBoxLayout()
        row.addWidget(C.label("Color", T.LABEL))
        self.color = C.ColorSwatch(30)
        self.color.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.color.clicked.connect(lambda: self._pick("hatch_color", "Hatch color", False))
        row.addWidget(self.color, 1)
        card.body.addLayout(row)
        col.addWidget(card)

        card = C.Card("Shade under the lines")
        row = QHBoxLayout()
        row.addWidget(C.label("Color", T.LABEL))
        self.face = C.ColorSwatch(30)
        self.face.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.face.setToolTip("A color over the hatched parts, under the lines. The "
                             "dashed square means none.")
        self.face.clicked.connect(lambda: self._pick("hatch_face", "Shade color", True))
        row.addWidget(self.face, 1)
        card.body.addLayout(row)
        self.face_alpha = C.SliderField("Opacity", 0.3, 0.0, 1.0, decimals=2, inline=True,
                                        tip="How strongly the shade covers the data")
        self.face_alpha.committed.connect(
            lambda v: self._set("hatch_face_alpha", round(float(v), 2)))
        card.body.addWidget(self.face_alpha)
        col.addWidget(card)

        buttons = QHBoxLayout()
        buttons.addWidget(C.danger_style(C.ghost_button(
            "Reset", self._reset, "The hatching's look back to its default", height=30,
            pad_x=12)))
        buttons.addStretch(1)
        buttons.addWidget(C.primary_button("Done", self.accept))
        col.addLayout(buttons)

    def _set(self, key, value):
        if not self._syncing:
            self.panel._set(key, value)

    def _pick(self, key: str, title: str, allow_none: bool):
        s = self.panel.s
        color = studio_ui.pick_color(s.get(key) or "#1B2638", title, self,
                                     allow_none=allow_none)
        if color is None:
            return
        self.panel._set(key, color if color.startswith("#") or color == "none" else None)
        self.sync(self.panel.s)

    def _reset(self):
        d = mr.DEFAULTS["filled"]
        self.panel._set_many(**{k: d[k] for k in ("hatch_pattern", "hatch_density",
                                                  "hatch_color", "hatch_width", "hatch_face",
                                                  "hatch_face_alpha")})
        self.sync(self.panel.s)

    def sync(self, s):
        self._syncing = True
        try:
            self.pattern.set_value(s.get("hatch_pattern") or "/")
            self.density.set_value(float(s.get("hatch_density") or 3))
            self.hatch_w.set_value(float(s.get("hatch_width") or 0.8))
            self.color.set_color(s.get("hatch_color") or "#1B2638")
            self.face.set_color(s.get("hatch_face") or "none")
            self.face_alpha.set_value(float(s.get("hatch_face_alpha") or 0.3))
            self.face_alpha.setEnabled(bool(s.get("hatch_face")))
        finally:
            self._syncing = False
