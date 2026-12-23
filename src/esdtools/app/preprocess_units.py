"""
preprocess_units.py

The Pre-process page's Units card: from and to, a unit typed, the
water's density, coordinates in radians, and what the change does.
"""
from __future__ import annotations

import html
from typing import Optional

from esdtools.core import preprocess as P
from esdtools.core import steps
from esdtools.core import slicing
from esdtools.core import units as U
from esdtools.app.preprocess_common import ANOMALY_CHOICES, OWN_CARDS, RADIANS, _unit_name


class UnitsPart:
    """PreprocessPage's Units card."""

    def _on_density(self, value: float):
        """A density typed: Fresh water on when it is fresh water's."""
        if self._syncing:
            return
        self.fresh_water.blockSignals(True)
        self.fresh_water.setChecked(float(value) == U.FRESHWATER_DENSITY)
        self.fresh_water.blockSignals(False)
        self._put("density", float(value))

    def _on_fresh_water(self, on: bool):
        """Fresh water (1000 kg/m³), or sea water (1025) again."""
        if self._syncing:
            return
        value = U.FRESHWATER_DENSITY if on else U.SEAWATER_DENSITY
        self.density.blockSignals(True)
        self.density.setValue(value)
        self.density.blockSignals(False)
        self._put("density", value)

    def _fill_targets(self, src: Optional[str], current: str):
        self.dst_combo.clear()
        self.dst_combo.addItem("Keep the units", "")
        for key in U.targets(src):
            self.dst_combo.addItem(_unit_name(key), key)
        i = self.dst_combo.findData(current) if current else 0
        self.dst_combo.setCurrentIndex(max(0, i))
        self.dst_combo.setEnabled(bool(src))
        transport = bool(src) and U.UNITS.get(src) is not None and \
            U.UNITS[src].quantity == "transport"
        for w in self.density_widgets:
            w.setVisible(transport)

    def _update_info(self):
        var, spec = self._var(), self._spec()
        if var is None or spec is None:
            return
        p = P.settings(spec.processing)
        hint = self._hint(var)
        scale, offset, label, problem = P.unit_map(var.units, p, hint)
        lines = [f"<b>{html.escape(spec.name)}</b>: {html.escape(var.name)}"
                 + (f" ({html.escape(var.long_name)})" if var.long_name else ""),
                 f"Units in the file: {html.escape(var.units or 'none')}"]
        done = []
        if (scale, offset) != (1.0, 0.0):
            sign = "+" if offset >= 0 else "−"
            done.append(f"value × {scale:.6g} {sign} {abs(offset):.6g} → {html.escape(label)}")
        if P.range_text(p):
            done.append("values: " + P.range_text(p))
        equal = P.equal_values(p)
        if equal:
            done.append("values equal to " + ", ".join(f"{v:g}" for v in equal) + " hidden")
        if p["mask_var"]:
            where = "" if not p["mask_file"] else f" in {html.escape(p['mask_file'])}"
            rule = P.MASK_RULES.get(p["mask_rule"], "").lower()
            if p["mask_rule"] != "valid":
                rule = rule.replace("threshold", f"{float(p['mask_threshold']):g}")
            done.append(f"masked by {html.escape(p['mask_var'])}{where}: {rule}")
        if p.get("mask_layer"):
            ref = next((layer for layer in self.layers if layer.uid == p["mask_layer"]), None)
            done.append(f"filtered as {html.escape(ref.name)}" if ref is not None else
                        "filtered as a layer since removed")
        if p["anomaly"] in ("monthly", "seasonal") and p["time_mean"] != "none":
            done.append(f"minus the {slicing.month_set_name(p['anom_months'] or range(1, 13))} "
                        "climatology")
        elif p["anomaly"] != "none":
            done.append("a field subtracted" if p["anomaly"] == "field" else
                        ANOMALY_CHOICES[p["anomaly"]].lower() + " removed")
        if p["time_mean"] == "monthly":
            done.append("a monthly climatology (by month)")
        elif p["time_mean"] != "none":
            done.append("a time mean")
        done += [html.escape(step.title) for step in steps.all_steps()
                 if step.card not in OWN_CARDS and step.active(p)]
        lines.append("Steps: " + ("; ".join(done) if done else "none, the data is drawn "
                                                               "as it is"))
        state = "normal"
        if problem:
            lines.append(f"Problem: {html.escape(problem)}")
            state = "warning"
        self.info.set_text("<br>".join(lines), state)
        self._show_calc_state()

    def _on_source(self, _i: int):
        if self._syncing:
            return
        src_key = self.src_combo.currentData() or ""
        self._put("unit_from", src_key)
        var = self._var()
        spec = self._spec()
        if var is None or spec is None:
            return
        src = P.source_unit(var.units, P.settings(spec.processing), self._hint(var))
        target = P.settings(spec.processing)["unit_to"]
        self._syncing = True
        try:
            self._fill_targets(src, target if target in U.targets(src) else "")
        finally:
            self._syncing = False
        if target and target not in U.targets(src):
            self._put("unit_to", "")

    def _on_target(self, _i: int):
        if not self._syncing:
            self._put("unit_to", self.dst_combo.currentData() or "")

    def _on_custom(self):
        def number(edit, default):
            text = edit.text().strip()
            if not text:
                return default
            try:
                return float(text)
            except ValueError:
                edit.setText("" if default in (0.0, 1.0) else f"{default:g}")
                return default
        spec = self._spec()
        if spec is None:
            return
        p = P.settings(spec.processing)
        scale = number(self.scale, p["scale"])
        offset = number(self.offset, p["offset"])
        label = self.units_label.text().strip()
        for key, value in (("scale", scale), ("offset", offset), ("units_label", label)):
            if p[key] != value:
                self._put(key, value)

    def _set_radians(self, on: bool, sync: bool = False):
        """Pre-process › Coordinates & dimensions › In radians, on or off.
        The coordinates belong to the file, so every layer of the file says
        the same (off said, not left out: a layer that says nothing takes the
        file's as it is, and the file's would stay in radians)."""
        spec = self._spec()
        if spec is None:
            return
        for i, layer in enumerate(self.layers):
            if layer is spec or (layer.path and layer.path == spec.path):
                layer.processing = dict(layer.processing or {}, **{RADIANS: bool(on)})
                if layer is not spec:
                    self.changed.emit(i)
        if sync:
            self._sync()
        self.changed.emit(self.index)
