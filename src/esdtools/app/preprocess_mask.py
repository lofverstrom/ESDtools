"""
preprocess_mask.py

The Pre-process page's Mask card (a mask from a file or another layer,
its time step and rule) and Hide values (a range, values equal to).
"""
from __future__ import annotations

from typing import List

from PySide6.QtWidgets import QFileDialog

from esdtools.core import data_model as dm
from esdtools.core import preprocess as P


class MaskPart:
    """PreprocessPage's Mask and Hide values."""

    # -- the mask ----------------------------------------------------------------
    def _mask_var(self, spec, p):
        """(DatasetInfo, VarInfo) of the mask variable, or (None, None)."""
        if not p.get("mask_var"):
            return None, None
        try:
            info = self.store.open(p.get("mask_file") or spec.path)
        except Exception:                      # noqa: BLE001 - the list says why
            return None, None
        return info, info.variables.get(p["mask_var"])

    def _sync_mask_time(self, spec, var, p):
        """Show the mask's timestep row: only for a mask variable with a time axis."""
        info, mvar = self._mask_var(spec, p)
        has_time = bool(mvar is not None and mvar.time_dim)
        for w in (self.mask_time_label, self.mask_time, self.mask_sync, self.mask_sync_label,
                  self.mask_time_note):
            w.setVisible(has_time)
        if not has_time:
            return
        labels = info.time_labels(mvar.time_dim)
        self.mask_time.clear()
        self.mask_time.addItems([f"Step {i + 1} – {lab.text}" for i, lab in enumerate(labels)])
        self.mask_sync.setChecked(bool(p.get("mask_sync", True)))
        same_length = bool(var.time_dim) and len(labels) == var.size_of(var.time_dim)
        synced = bool(p.get("mask_sync", True)) and same_length
        if synced:
            index = spec.time_index
            note = "Using the layer's timestep (change it on Load Data)."
        else:
            index = int(p.get("mask_time") or 0)
            note = ("The mask's time axis isn't as long as the layer's, so its timestep is "
                    "chosen here." if p.get("mask_sync", True) and not same_length else "")
        self.mask_time.setCurrentIndex(min(max(index, 0), len(labels) - 1))
        self.mask_time.setEnabled(not synced)
        self.mask_time_note.setText(note)
        self.mask_time_note.setVisible(bool(note))

    def _on_mask_var(self, _i: int):
        if self._syncing:
            return
        data = self.mask_var.currentData()
        path, name = data if isinstance(data, tuple) else ("", data or "")
        spec = self._spec()
        if spec is not None and name:
            # A variable from another open file: the mask's file follows it.
            same = not path or dm.normalize_path(path) == dm.normalize_path(spec.path)
            new_file = "" if same else path
            if (P.settings(spec.processing)["mask_file"] or "") != new_file:
                self._put("mask_file", new_file)
                self._syncing = True
                try:
                    self.mask_file.setText(new_file)
                finally:
                    self._syncing = False
        self._put("mask_var", name)
        self._on_mask_sync(self.mask_sync.isChecked())

    def _on_mask_time(self, index: int):
        if self._syncing or index < 0:
            return
        self._put("mask_time", int(index))

    def _on_mask_sync(self, on: bool):
        if self._syncing:
            return
        if P.settings((self._spec() or dm.LayerSpec()).processing)["mask_sync"] != bool(on):
            self._put("mask_sync", bool(on))
        spec, var = self._spec(), self._var()
        if spec is not None and var is not None:
            self._syncing = True
            try:
                self._sync_mask_time(spec, var, P.settings(spec.processing))
            finally:
                self._syncing = False

    def mask_files(self, path: str = "") -> List[str]:
        """The files a mask can come from: this layer's, every other layer's,
        every file open in Plot Studio, and `path` (one browsed to), each
        once, this layer's first."""
        spec = self._spec()
        out: List[str] = []
        candidates = [spec.path if spec is not None else ""]
        candidates += [layer.path for layer in self.layers]
        paths = getattr(self.store, "paths", None)
        candidates += list(paths()) if callable(paths) else []
        candidates.append(path)
        seen = set()
        for c in candidates:
            if not c:
                continue
            key = dm.normalize_path(c)
            if key not in seen:
                seen.add(key)
                out.append(c)
        return out

    def _fill_mask_vars(self, path: str, current: str):
        """The mask's File list (this layer's file and every other file open in
        Plot Studio) showing `path`, and its Variable list: that file's
        variables. An entry's data is (the file, "" for this layer's own; the
        variable)."""
        spec = self._spec()
        own_path = spec.path if spec is not None else ""
        own = dm.normalize_path(own_path) if own_path else ""
        chosen = dm.normalize_path(path) if path else own
        mine = chosen == own
        self.mask_file.set_files(self.mask_files(path), own_path, "" if mine else path)
        self.mask_var.clear()
        self.mask_var.addItem("No mask variable", ("", ""))
        try:
            info = self.store.open(path or own_path) if (path or own_path) else None
        except Exception as exc:              # noqa: BLE001 - shown in the list
            self.mask_var.addItem(f"Couldn't open the file: {exc}", ("", ""))
            info = None
        if info is not None:
            for name, var in info.variables.items():
                if not var.plottable or (spec is not None and mine and name == spec.variable):
                    continue
                dims = " × ".join(f"{d} {n}" for d, n in zip(var.dims, var.shape, strict=True))
                self.mask_var.addItem(f"{name}   ({dims})", ("" if mine else path, name))
        i = 0
        if current:
            for j in range(self.mask_var.count()):
                data = self.mask_var.itemData(j)
                if isinstance(data, tuple) and data[1] == current:
                    i = j
                    break
        self.mask_var.setCurrentIndex(i)

    def _filter_layers(self, spec) -> List[dm.LayerSpec]:
        """The layers this one can take a filter from: every other layer read
        from a file."""
        return [layer for layer in self.layers
                if layer is not spec and not layer.combine and not layer.is_empty()]

    def _fill_mask_layers(self, spec, p):
        """Mask › Or as another layer's filter: None, then "Filter from …"
        for each other layer; the note says what that layer's masks are."""
        current = p.get("mask_layer") or ""
        self.mask_layer.clear()
        self.mask_layer.addItem("None", "")
        others = self._filter_layers(spec)
        for layer in others:
            self.mask_layer.addItem(f"Filter from {layer.name}  ({layer.variable})", layer.uid)
        if current and all(layer.uid != current for layer in others):
            self.mask_layer.addItem("Filter from a layer since removed", current)
        i = self.mask_layer.findData(current)
        self.mask_layer.setCurrentIndex(max(0, i))
        self.mask_layer.setEnabled(bool(others) or bool(current))
        self._show_mask_layer_note(current)

    def _show_mask_layer_note(self, uid: str):
        spec = self._spec()
        ref = next((layer for layer in self.layers if layer.uid == uid), None) if uid else None
        if not uid:
            text = ("" if spec is not None and self._filter_layers(spec) else
                    "Add another layer to use its filter here.")
        elif ref is None:
            text = "That layer is no longer in the plot: choose another, or None."
        else:
            words = P.mask_words(P.settings(ref.processing))
            text = (f"Keeps the data where {ref.name}'s masks keep theirs: "
                    f"{'; '.join(words)}. At {ref.name}'s own time step; the layers need "
                    "the same grid." if words else
                    f"{ref.name} has no masks yet, so nothing is hidden: set them on its "
                    "Pre-process page (choose it in the layer list).")
        self.mask_layer_note.setText(text)
        self.mask_layer_note.setVisible(bool(text))

    def _on_mask_layer(self, _i: int):
        if self._syncing:
            return
        uid = self.mask_layer.currentData() or ""
        self._put("mask_layer", uid)
        self._show_mask_layer_note(uid)

    def _on_mask_file(self):
        if self._syncing:
            return
        spec = self._spec()
        if spec is None:
            return
        text = self.mask_file.text()
        path = dm.normalize_path(text) if text else ""
        if path == (P.settings(spec.processing)["mask_file"] or ""):
            return
        self._put("mask_file", "" if path == spec.path else path)
        self._syncing = True
        try:
            self._fill_mask_vars(path or spec.path, "")
        finally:
            self._syncing = False
        self._put("mask_var", "")
        self._on_mask_sync(self.mask_sync.isChecked())

    def _browse_mask(self):
        from esdtools.app.load_common import FILE_FILTER
        path, _ = QFileDialog.getOpenFileName(self, "Open the mask's file", "", FILE_FILTER)
        if path:
            self.mask_file.setText(path)
            self._on_mask_file()

    def _on_mask_rule(self, _i: int):
        rule = self.mask_rule.currentData() or "ge"
        self.mask_threshold.setEnabled(rule != "valid")
        self._put("mask_rule", rule)

    def _on_mask_threshold(self):
        try:
            value = float(self.mask_threshold.text())
        except ValueError:
            spec = self._spec()
            if spec is not None:
                self.mask_threshold.setText(f"{P.settings(spec.processing)['mask_threshold']:g}")
            return
        self._put("mask_threshold", value)

    def _on_cutoffs(self):
        """The range's two ends; typed the wrong way round (1 to -1), put in
        order (-1 to 1)."""
        ends = []
        for edit in (self.mask_below, self.mask_above):
            text = edit.text().strip()
            try:
                ends.append(float(text) if text else None)
            except ValueError:
                edit.setText("")
                ends.append(None)
        lo, hi = ends
        if lo is not None and hi is not None and lo > hi:
            lo, hi = hi, lo
            self.mask_below.setText(f"{lo:g}")
            self.mask_above.setText(f"{hi:g}")
        self._put("mask_below", lo)
        self._put("mask_above", hi)

    def _on_equal(self):
        """Hide values equal to: the numbers typed, or what's wrong with them."""
        values, problem = P.parse_equal_values(self.mask_equal.text())
        if problem:
            self.mask_equal_note.setText(problem)
            return
        self.mask_equal_note.setText("")
        self._put("mask_equal", values)
