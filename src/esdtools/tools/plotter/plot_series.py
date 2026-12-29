"""
plot_series.py

The Plot page's time series: at a point (core/point_series.py) and of a
region (core/region_series.py), the statistics window, and contour labels
placed by clicking.
"""
from __future__ import annotations

from PySide6.QtCore import Qt

from esdtools.core import timeline


class SeriesPart:
    """PlotPage's time series, statistics and contour labels placed by hand."""

    # -- time series at a point (core/point_series.py) ------------------------------
    def point_layer(self, lon: float, lat: float):
        """(LayerData, its LayerSpec, grid index) of the top shown map layer
        with a value at (lon, lat) and a time axis; None when there is none."""
        from esdtools.render.layer_data import probe
        for d in reversed(self._shown()):               # the top layer first
            if getattr(d, "view", "map") != "map" or not 0 <= d.index < len(self._layers):
                continue
            spec = self._layers[d.index]
            info = self._store.get(spec.path) if self._store is not None else None
            var = info.variables.get(spec.variable) if info is not None else None
            if var is None or not var.time_dim or var.size_of(var.time_dim) < 2:
                continue
            try:
                found = probe(d.whole, lon, lat)
            except Exception:                           # noqa: BLE001 - not this layer
                found = None
            if found is not None:
                return d, spec, found[1]
        return None

    def place_contour_labels(self, panel, on: bool) -> bool:
        """Contour labels › Place by hand: while on, a click on the map puts
        one of `panel`'s labels there (the map's point tool, clicks sent to
        the panel instead of a time series). Esc, or the chip, stops."""
        canvas = getattr(getattr(self, "view", None), "canvas", None)
        old = getattr(self, "_label_placer", None)
        if old is not None and old is not panel and hasattr(old, "set_label_placing"):
            old.set_label_placing(False)
        self._label_placer = panel if on else None
        if canvas is None or not hasattr(canvas, "set_point_tool"):
            if on and hasattr(panel, "set_label_placing"):
                panel.set_label_placing(False)
            self._label_placer = None
            return False
        if not getattr(self, "_placer_hooked", False) and hasattr(canvas, "pointToolChanged"):
            canvas.pointToolChanged.connect(self._on_point_tool_for_labels)
            if hasattr(canvas, "pickToolChanged"):
                canvas.pickToolChanged.connect(self._on_point_tool_for_labels)
            self._placer_hooked = True
        where = "map" if getattr(self, "_kind", "map") == "map" else "plot"
        # The pick tool, not the time-series one (its button lit, a drag a
        # region's series, was the mistake): clicks only, to the panel.
        try:
            canvas.set_point_tool(bool(on), pick=True,
                                  note=f"Click the {where}: contour labels.    Esc  stop")
        except TypeError:                       # (a canvas without the pick tool)
            canvas.set_point_tool(bool(on))
        if on and getattr(panel, "_label_click", "add") == "remove":
            self._flash(f"Click a contour label on the {where} to take it away. Esc stops.")
        elif on and getattr(panel, "_label_click", "add") == "move":
            self._flash(f"Click a contour label on the {where}, then where it goes. Esc "
                        "stops.")
        elif on:
            self._flash(f"Click the {where} where a contour label goes (on or near its "
                        "line). Esc stops.")
        return True

    def _on_point_tool_for_labels(self, on: bool):
        if not on and getattr(self, "_label_placer", None) is not None:
            placer, self._label_placer = self._label_placer, None
            if hasattr(placer, "set_label_placing"):
                placer.set_label_placing(False)

    def show_point_series(self, lon: float, lat: float):
        """The map clicked with "Time series at a point" on: that point's
        record, climatology and anomaly, for the top layer there; or, while a
        contour layer's labels are placed by hand, one more label there."""
        placer = getattr(self, "_label_placer", None)
        if placer is not None:
            placer.add_label_spot(lon, lat)
            return
        if getattr(self, "_kind", "map") != "map":
            return                             # (a plot's x, y: no record there)
        from PySide6.QtWidgets import QApplication
        from esdtools.core import point_series as PSER
        from esdtools.ui.point_series_dialog import PointSeriesDialog
        dlg = getattr(self, "_point_dialog", None)
        if dlg is None:
            dlg = self._point_dialog = PointSeriesDialog(self.window())
            dlg.stepRequested.connect(lambda step: self._series_step("_point_index", step))
        found = self.point_layer(lon, lat)
        if found is None:
            dlg.show_message(f"No layer has a record at {PSER.where_words(lon, lat)}: the "
                             "point is outside the data, or no layer on the map has more "
                             "than one timestep.")
            return dlg
        d, spec, index = found
        # What the map shows there (the hover readout's value): the record is
        # checked against it.
        try:
            from esdtools.render.layer_data import probe
            shown = probe(d.whole, lon, lat)
            map_value = shown[0] if shown is not None else None
        except Exception:                               # noqa: BLE001 - not checked then
            map_value = None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            series = PSER.point_series(spec, self._store, index, lon, lat, map_value)
        except Exception as exc:                        # noqa: BLE001 - said in the window
            dlg.show_message(f"The record at {PSER.where_words(lon, lat)} couldn't be read: "
                             f"{exc}")
            return dlg
        finally:
            QApplication.restoreOverrideCursor()
        self._point_index = d.index
        dlg.show_series(series)
        return dlg

    def _series_step(self, which: str, step: int) -> None:
        """A step clicked in a time-series window: the map goes there (every
        moving layer by as many steps as that layer, as the time bar moves them)."""
        index = getattr(self, which, None)
        if index is None or not 0 <= index < len(self._layers) or self._store is None:
            return
        # In the time bar's steps (Year by year: one a year), not the file's.
        delta = timeline.delta_to(self._times(), index, int(step))
        if delta is None:
            self._flash("This layer doesn't move in time on the map.")
            return
        if delta:
            self.step_time(delta)

    def _sync_series_windows(self) -> None:
        """The map moved: each open time-series window marks the step it shows."""
        for dlg_name, which in (("_point_dialog", "_point_index"),
                                ("_region_dialog", "_region_index")):
            dlg, index = getattr(self, dlg_name, None), getattr(self, which, None)
            if dlg is None or index is None or not 0 <= index < len(self._layers):
                continue
            try:
                if dlg.isVisible():
                    dlg.set_current_step(int(self._layers[index].time_index))
            except RuntimeError:                       # (closed)
                pass

    # -- time series of a region (core/region_series.py) -----------------------------
    def region_layer(self, box):
        """(LayerData, its LayerSpec, its index) of the top shown map layer
        with a time axis and data in the box; else, when the Plot page shows
        no map (region lines on top), (None, LayerSpec, index) of the first
        map layer in the list with a time axis; None when there is none."""
        import numpy as np
        from esdtools.core import area_mean as AM
        for d in reversed(self._shown()):               # the top layer first
            if getattr(d, "view", "map") != "map" or not 0 <= d.index < len(self._layers):
                continue
            if d.kind not in ("filled", "gridded", "contour", "vector"):
                continue
            spec = self._layers[d.index]
            info = self._store.get(spec.path) if self._store is not None else None
            var = info.variables.get(spec.variable) if info is not None else None
            if var is None or not var.time_dim or var.size_of(var.time_dim) < 2:
                continue
            whole = d.whole
            try:
                lon, lat = np.asarray(whole.lon, float), np.asarray(whole.lat, float)
                if lon.ndim == 1 and lat.ndim == 1 and var.grid != "unstructured":
                    lon, lat = np.meshgrid(lon, lat)
                if not AM.in_box(lon, lat, box).any():
                    continue
            except Exception:                           # noqa: BLE001 - not this layer
                continue
            return d, spec, d.index
        if any(getattr(d, "view", "map") == "map" for d in self._shown()):
            return None                                 # (a map, but nothing in the box)
        # No map on the Plot page (region lines first): the map layers kept below
        # them, read without the drawn one (core/region_series: its coordinates
        # come from the file).
        for i, spec in enumerate(self._layers):
            if spec.view != "map" or not spec.visible or spec.is_empty() or spec.combine:
                continue
            if spec.plot_type not in ("filled", "gridded", "contour", "vector"):
                continue
            info = self._store.get(spec.path) if self._store is not None else None
            var = info.variables.get(spec.variable) if info is not None else None
            if var is not None and var.time_dim and var.size_of(var.time_dim) >= 2 \
                    and var.lat_name and var.lon_name:
                return None, spec, i
        return None

    def region_dialog(self):
        from esdtools.ui.region_series_dialog import RegionSeriesDialog
        dlg = getattr(self, "_region_dialog", None)
        if dlg is None:
            dlg = self._region_dialog = RegionSeriesDialog(self.window())
            dlg.regionRequested.connect(self._region_from_dialog)
            dlg.analysisRequested.connect(self._region_to_analysis)
            dlg.layerRequested.connect(self._region_to_layer)
            dlg.stepRequested.connect(lambda step: self._series_step("_region_index", step))
        return dlg

    def _region_from_dialog(self, box, name: str):
        if self.view is not None:
            self.view.canvas.set_region_mark(box)
        self.show_region_series(box, name)

    def show_region_series(self, box, name: str = ""):
        """A box dragged on the map with the time-series tool on (or a region
        picked in the window): its area mean's record, climatology, anomaly
        and trend, for the top layer there. Read on a thread: a long record
        over a big region takes a moment."""
        if getattr(self, "_label_placer", None) is not None:
            return                                  # (placing contour labels: no series)
        from esdtools.core import region_series as RSeries
        from esdtools.core.regions import box_text
        from esdtools.ui import background
        dlg = self.region_dialog()
        box = tuple(float(v) for v in box)
        if not name:                                # a named region's box, dragged
            from esdtools.core.regions import area_mean_boxes
            name = next((n for n, b in area_mean_boxes(standard=False)   # (a box is a box)
                         if tuple(float(v) for v in b) == box), "")
        found = self.region_layer(box)
        if found is None:
            dlg._show_region(box, name)
            dlg.show_message(f"No layer has a record over {box_text(box)}: the region is "
                             "outside the data, or no layer on the map has more than one "
                             "timestep.")
            return dlg
        d, spec, index = found
        dlg.show_busy(box, name)
        store = self._store
        self._region_job = job_id = getattr(self, "_region_job", 0) + 1

        def work():
            from esdtools.core import perf
            with perf.job(f"region series {name or box_text(box)}"):
                return RSeries.region_series(spec, store, box, map_layer=d, name=name)

        def done(series, error):
            if job_id != getattr(self, "_region_job", 0):
                return                              # a newer region was asked for
            if error is not None:
                dlg.show_message(f"The record over {box_text(box)} couldn't be read: "
                                 f"{error}")
                dlg._show_region(box, name)
                return
            self._region_index = index
            dlg.show_series(series)

        background.run(work, done, name="region-series")
        return dlg

    def _region_to_analysis(self, box, name: str):
        index = getattr(self, "_region_index", None)
        if index is None:
            found = self.region_layer(box)
            index = found[2] if found is not None else None
        if index is not None:
            self.analysisRegionRequested.emit(int(index), (tuple(box), name))

    def _region_to_layer(self, box, name: str):
        """The window's Add as a line layer: the layer it reads (looked up
        again: a line added at the top moves the map's layers down), the region."""
        found = self.region_layer(box)
        if found is not None:
            self._region_index = found[2]
            self.regionLayerRequested.emit(int(found[2]), tuple(box), name or "")

    def show_swipe(self):
        """The toolbar's Swipe compare (swipe_window.py): one window, kept;
        opened again it starts afresh from the plot as it is now."""
        if not any(getattr(s, "path", "") or getattr(s, "combine", None)
                   for s in self._layers):
            self._flash("Nothing to compare yet: plot some data first.")
            return None
        from esdtools.tools.plotter.swipe_window import SwipeWindow
        win = self.__dict__.get("_swipe_window")
        if win is not None:
            try:
                win.close()
                win.deleteLater()
            except RuntimeError:               # (already gone)
                pass
        win = self._swipe_window = SwipeWindow(self, self.window())
        win.show()
        win.raise_()
        return win

    def show_statistics(self):
        """The toolbar's Statistics & histogram: for the layer whose tab is
        open, else the first layer shown that has levels."""
        current = self.tabs.currentWidget()
        panel = current if hasattr(current, "_show_numbers") else None
        if panel is None:
            shown = {d.index for d in self._shown()}
            panel = next((p for p in self._panels if hasattr(p, "_show_numbers")
                          and p.layer in self._layers
                          and self._layers.index(p.layer) in shown), None)
        if panel is None:
            self._flash("No layer with values to count: plot a filled, gridded or "
                        "contour layer.")
            return None
        return panel._show_numbers()
