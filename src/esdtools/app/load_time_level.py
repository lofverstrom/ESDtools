"""
load_time_level.py

Load Data's Timestep and Level.
"""
from __future__ import annotations

from typing import Optional

from esdtools.core import data_model as dm
from esdtools.ui import theme as T
from esdtools.app.load_common import esc


class TimeLevelPart:
    """LayerEditor's Timestep and Level sections."""

    # ======================================================================
    # Timestep
    # ======================================================================
    def _refresh_time(self, var: Optional[dm.VarInfo]):
        dim = var.time_dim if var else None
        n = var.size_of(dim) if (var and dim) else 0
        key = (id(self.info), dim, n)
        # Only as many steps as the variable itself has.
        labels = list(self.info.time_labels(dim))[:n] if (self.info and dim) else []
        if key != self._time_filled_for:
            self._time_filled_for = key
            for w in (self.time_combo, self.time_spin):
                w.blockSignals(True)
            self.time_combo.clear()
            self.time_combo.addItems([self._time_text(i, lab) for i, lab in enumerate(labels)])
            self.time_spin.setRange(1, max(1, len(labels)))
            for w in (self.time_combo, self.time_spin):
                w.blockSignals(False)

        has_time = bool(labels)
        self.time_combo.setEnabled(has_time)
        self.time_spin.setEnabled(has_time)
        if not has_time:
            self.time_combo.setPlaceholderText(
                "No time dimension" if var else "Choose a variable first")
            self.time_combo.setCurrentIndex(-1)
            self.layer.time_index = 0
            self.time_info.set_text(
                f"{esc(var.name)} has no time axis.<br>It is plotted as it is." if var
                else "Timesteps appear once a variable is chosen.")
            return
        self._set_time_index(min(max(self.layer.time_index, 0), len(labels) - 1))

    @staticmethod
    def _time_text(i: int, label: dm.TimeLabel) -> str:
        day = f" (day {label.day_of_year})" if label.day_of_year else ""
        return f"Step {i + 1} – {label.text}{day}"

    def _set_time_index(self, index: int):
        for w in (self.time_combo, self.time_spin):
            w.blockSignals(True)
        self.time_combo.setCurrentIndex(index)
        self.time_spin.setValue(index + 1)
        for w in (self.time_combo, self.time_spin):
            w.blockSignals(False)
        self.layer.time_index = index
        self._update_time_info()

    def _on_time_combo(self, index: int):
        if index < 0:
            return
        self._set_time_index(index)
        self.timeChanged.emit()           # first, so synced layers follow this one
        self.changed.emit()

    def _on_time_spin(self, value: int):
        if self.time_combo.count():
            self._set_time_index(value - 1)
            self.timeChanged.emit()
            self.changed.emit()

    def _on_sync(self, on: bool):
        self.layer.sync_time = bool(on)
        self.syncToggled.emit(bool(on))

    def time_count(self) -> int:
        """How many timesteps the chosen variable has (0: no time axis)."""
        return self.time_combo.count() if self.time_combo.isEnabled() else 0

    def apply_time(self, index: int) -> bool:
        """Show another layer's timestep (Sync time). Returns True if it changed."""
        n = self.time_count()
        if n:
            index = min(max(int(index), 0), n - 1)
            if index == self.layer.time_index:
                return False
            self._set_time_index(index)
            return True
        if index != self.layer.time_index:
            self.layer.time_index = int(index)     # used once a variable is chosen
            return True
        return False

    def _update_time_info(self):
        var = self._current_var()
        if var is None or not var.time_dim or self.info is None:
            return
        labels = self.info.time_labels(var.time_dim)
        i = self.layer.time_index
        label = labels[i]
        what = "Date" if self.info.times_decoded else "Value"
        lines = [f"<b>Step {i + 1}</b> of {len(labels)}", f"{what}: {esc(label.text)}"]
        if label.day_of_year:
            lines.append(f"(day {label.day_of_year})")
        self.time_info.set_text("<br>".join(lines))

    # ======================================================================
    # Level
    # ======================================================================
    def _refresh_level(self, var: Optional[dm.VarInfo]):
        dim = var.level_dim if var else None
        scale = str(self.layer.processing.get("dim_scale", "")) if self.layer.processing else ""
        n = var.size_of(dim) if (var and dim) else 0
        key = (id(self.info), dim, n, scale)
        # Only the variable's own levels (a singleton depth offers one), in the
        # units the Pre-process page shows the dimension in.
        labels = dm.dim_labels(self.info, var, dim, self.layer.processing) \
            if (self.info and dim) else []
        if key != self._level_filled_for:
            self._level_filled_for = key
            self.level_combo.blockSignals(True)
            self.level_combo.clear()
            self.level_combo.addItems([f"{i + 1} — {lab}" if lab else f"{i + 1}"
                                       for i, lab in enumerate(labels)])
            self.level_combo.setCurrentIndex(-1)
            self.level_combo.blockSignals(False)
            # A level index means nothing on a different axis.
            if self.layer.level_index is not None and self.layer.level_index >= len(labels):
                self.layer.level_index = None

        self.level_combo.setEnabled(bool(labels))
        if not labels:
            self.layer.level_index = None
            self.level_combo.setCurrentIndex(-1)
            self.level_combo.setPlaceholderText("Select level…")
            self.level_title.set_note("(optional)")
            self.level_info.set_text(
                f"Level: not applicable<br>{esc(var.name)} has no vertical dimension." if var
                else "Level: 1 – N<br>(if applicable)")
            return

        if len(labels) == 1:
            # One value only: nothing to choose.
            self.layer.level_index = 0
            self.level_combo.blockSignals(True)
            self.level_combo.setCurrentIndex(0)
            self.level_combo.blockSignals(False)
            self.level_combo.setEnabled(False)
            self.level_title.set_note(f"({esc(dim)}: one value only)")
            self.level_info.set_text(f"{esc(var.name)} has a single {esc(dim)}"
                                     + (f" ({esc(labels[0])})" if labels[0] else "")
                                     + ": it is used as it is.")
            return
        self.level_title.set_note(f"({esc(dim)}, needed for this variable)")
        self.level_combo.blockSignals(True)
        self.level_combo.setCurrentIndex(-1 if self.layer.level_index is None else self.layer.level_index)
        self.level_combo.blockSignals(False)
        self._update_level_info()

    def _on_level_changed(self, index: int):
        self.layer.level_index = index if index >= 0 else None
        self._update_level_info()
        self.changed.emit()

    def _update_level_info(self):
        var = self._current_var()
        if var is None or not var.level_dim or self.info is None:
            return
        labels = dm.dim_labels(self.info, var, var.level_dim, self.layer.processing)
        lines = [f"Level: 1 – {len(labels)} "
                 f"<span style='color:{T.TEXT_FAINT}'>({esc(var.level_dim)})</span>"]
        if labels and labels[0]:
            lines.append(f"{esc(labels[0])} … {esc(labels[-1])}")
        state = "normal"
        i = self.layer.level_index
        if i is None:
            lines.append("Choose a level to plot.")
            state = "warning"
        else:
            lines.append(f"<b>Selected: {i + 1}</b>" + (f" ({esc(labels[i])})" if labels[i] else ""))
        self.level_info.set_text("<br>".join(lines), state)
