"""
layer_significance.py

The Significance card: dots (or another pattern) where the layer's anomaly
is significant, or where it isn't. The test itself is chosen on
Pre-process > Anomaly > Significance (core/significance.py); this card
only says what it found and how the dots look.

A mixin of LayerPanel (layer_panel.py), as the Hatching card is.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget, QVBoxLayout

from esdtools.render.fields import SIG_MARKS
from esdtools.ui import studio as studio_ui

#: The patterns offered for the dots: (glyph, matplotlib hatch character).
SIG_PATTERNS = (("•", "."), ("○", "o"), ("╱", "/"), ("╳", "x"))


class SignificancePart:
    """The Significance card of a layer's tab. A mixin of LayerPanel."""

    def _build_significance(self):
        C, T = self.C, self.T
        card = C.Card("Significance")
        self.sig_none = C.label(
            "No test. Pre-process › Anomaly › Significance tests an anomaly in time "
            "(from the time mean, or the monthly or seasonal climatology) and marks "
            "the result here with dots.", T.LABEL_SMALL, wrap=True)
        card.body.addWidget(self.sig_none)
        self.sig_controls = QWidget()
        col = QVBoxLayout(self.sig_controls)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        self.sig_chip = C.ToggleChip(
            "Show the dots", True,
            "Dots over the parts of the map where the anomaly is significant (or where "
            "it isn't), at the level chosen on Pre-process › Anomaly")
        self.sig_chip.toggled.connect(lambda on: self._set("sig_show", bool(on)))
        col.addWidget(self.sig_chip)
        col.addWidget(C.label("Dots where the anomaly is", T.LABEL))
        self.sig_mark = C.Segmented(
            [(label, key) for key, label in SIG_MARKS.items()], "significant", height=28,
            tips=["Mark what is significant (the usual way)",
                  "Mark what isn't: the rest is left clear, so the significant parts "
                  "show their colors untouched"])
        self.sig_mark.changed.connect(lambda v: self._set("sig_mark", v))
        col.addWidget(self.sig_mark)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(C.label("Pattern", T.LABEL))
        self.sig_pattern = C.Segmented([(g, c) for g, c in SIG_PATTERNS], ".", height=28,
                                       tips=["Dots", "Rings", "Diagonal lines",
                                             "Crossed lines"])
        self.sig_pattern.changed.connect(lambda v: self._set("sig_pattern", v))
        row.addWidget(self.sig_pattern, 1)
        col.addLayout(row)
        self.sig_density = C.SliderField("Density", 3, 1, 6, decimals=0, inline=True,
                                         tip="How close together the dots are")
        self.sig_density.committed.connect(lambda v: self._set("sig_density", int(round(v))))
        col.addWidget(self.sig_density)
        row = QHBoxLayout()
        row.addWidget(C.label("Color", T.LABEL))
        self.sig_color = C.ColorSwatch(30)
        self.sig_color.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.sig_color.clicked.connect(self._pick_sig_color)
        row.addWidget(self.sig_color, 1)
        col.addLayout(row)
        self.sig_words = C.label("", T.LABEL_SMALL, wrap=True)
        col.addWidget(self.sig_words)
        card.body.addWidget(self.sig_controls)
        self.col.addWidget(card)

    def _pick_sig_color(self):
        color = studio_ui.pick_color(self.s.get("sig_color") or "#1B2638", "Dot color", self,
                                     allow_none=True)
        if color and (color.startswith("#") or color == "none"):
            self._set("sig_color", color)
            self.sig_color.set_color(color)

    def significance_summary(self) -> str:
        """'34% of the points are significant (Welch's t-test ...).' or ''."""
        d = self.data
        sig = getattr(d, "sig", None)
        if d is None or sig is None or getattr(d, "pvalue", None) is None:
            return ""
        whole = getattr(d, "whole", d)
        p = np.asarray(whole.pvalue, dtype=float)
        z = np.ma.filled(np.ma.masked_invalid(np.ma.asarray(whole.z, dtype=float)), np.nan)
        tested = np.isfinite(p) & np.isfinite(z) if p.shape == z.shape else np.isfinite(p)
        n = int(tested.sum())
        if not n:
            return f"No point could be tested ({sig.words})."
        share = float((sig.significant(p) & tested).sum()) / n
        return f"{share:.0%} of the points are significant: {sig.words}."

    def _sync_significance(self, s):
        has = getattr(self.data, "sig", None) is not None
        self.sig_none.setVisible(not has)
        self.sig_controls.setVisible(has)
        if not has:
            return
        on = bool(s.get("sig_show", True))
        self.sig_chip.set_checked_silent(on)
        self.sig_mark.set_value(s.get("sig_mark") if s.get("sig_mark") in SIG_MARKS
                                else "significant")
        codes = [c for _g, c in SIG_PATTERNS]
        self.sig_pattern.set_value(s.get("sig_pattern") if s.get("sig_pattern") in codes
                                   else ".")
        self.sig_density.set_value(float(s.get("sig_density") or 3))
        self.sig_color.set_color(s.get("sig_color") or "#1B2638")
        for w in (self.sig_mark, self.sig_pattern, self.sig_density, self.sig_color):
            w.setEnabled(on)
        self.sig_words.setText(self.significance_summary())

