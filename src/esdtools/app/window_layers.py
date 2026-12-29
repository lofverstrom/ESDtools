"""
window_layers.py

MainWindow's layer list (a mixin): the right-click menu on a layer row,
renaming, duplicating, moving and deleting layers, and the layers made from
the Plot page (a section along a line, a region's time series).
"""
from __future__ import annotations

import copy
from typing import Optional

from PySide6.QtWidgets import (
    QInputDialog,
    QMenu,
)


from esdtools.core import data_model as dm
from esdtools.ui.widgets import confirm


class WindowLayers:
    """The layer list's right-click menu: rename, duplicate, move, delete, and the layers made from the plot (sections, region means)."""

    # -- the right-click menu on a layer row -----------------------------------
    def _layer_menu(self, index: int, pos):
        n = len(self.layers)
        menu = QMenu(self)
        rename = menu.addAction("Rename…")
        duplicate = menu.addAction("Duplicate")
        menu.addSeparator()
        up = menu.addAction("Move up")
        up.setEnabled(index > 0)
        down = menu.addAction("Move down")
        down.setEnabled(index < n - 1)
        menu.addSeparator()
        analyse = menu.addAction("Analyse in Climate Analysis")
        from esdtools.core import features
        analyse.setEnabled(features.analysis_enabled() and not self.layers[index].is_empty())
        menu.addSeparator()
        remove = menu.addAction("Delete layer…")
        chosen = menu.exec(pos)
        if chosen is rename:
            self._rename(index)
        elif chosen is duplicate:
            self._duplicate(index)
        elif chosen is up:
            self._move(index, index - 1)
        elif chosen is down:
            self._move(index, index + 1)
        elif chosen is analyse:
            self.send_to_analysis(index)
        elif chosen is remove:
            self._remove(index)

    def _rename(self, index: int):
        """Load Data › a layer's right-click › Rename… (asked again, with the
        reason, while the name can't be used)."""
        spec = self.layers[index]
        text, note = spec.name, ""
        while True:
            text, ok = QInputDialog.getText(self, "Rename layer",
                                            (note + "\n\n" if note else "") + "Layer name:",
                                            text=text)
            if not ok:
                return
            note = self.rename_layer(index, text)
            if not note:
                return

    def rename_layer(self, index: int, name: str) -> str:
        """A layer named by hand (Load Data's Rename…, or a right-click on its
        button on the Plot page): the list, the form and the Plot page's
        buttons follow. "Layer 3" and the like: automatically named again.
        Returns why not ("" when done): no name, or another layer's."""
        why = dm.rename_problem(self.layers, index, name)
        if why:
            return why
        if dm.AUTO_NAME.match(name):
            self.layers[index].auto_named = True
            self._renumber()
        else:
            dm.rename_layers(self.layers, {index: " ".join(name.split())})
            for editor in self.editors:
                self._refresh_item(editor)
        page = self.__dict__.get("plot_page")    # (only once the Plot page is made)
        if page is not None:
            page.layer_renamed(index)
        return ""

    def _duplicate(self, index: int, select: bool = True):
        spec = dm.LayerSpec.from_dict(copy.deepcopy(self.layers[index].to_dict()))
        spec.uid = dm.LayerSpec().uid            # a layer of its own (formulas of layers)
        if not spec.auto_named:
            spec.name = f"{spec.name} copy"
        self._add_layer(spec, at=index + 1, select=select)

    def duplicate_layer_from_plot(self, spec) -> bool:
        """A layer's right-click › Duplicate layer (the Plot page): a copy after
        it, as Load Data's Duplicate, and the plot drawn again with it."""
        index = next((i for i, s in enumerate(self.layers) if s is spec), -1)
        if index < 0:
            return False
        self._duplicate(index, select=False)
        self.plot_page.set_layers(self.layers, self.store)
        return True

    def section_along(self, points) -> Optional[int]:
        """Overlays › a Line › "Section along this line": a new layer, the
        first map layer's data in a vertical cross-section along the line's
        points (core/path_section.py), put first so the Plot page shows it
        (the map's layers stay, below it). Returns its position, or None."""
        pts = [[float(p[0]), float(p[1])] for p in points or []]
        if len(pts) < 2:
            return None
        base, var = None, None
        for spec in self.layers:
            if spec.is_empty() or spec.combine or spec.view != "map":
                continue
            info = self.store.get(spec.path)
            v = info.variables.get(spec.variable) if info is not None else None
            if v is None or not v.lat_name or not v.lon_name:
                continue
            if base is None or (v.level_dim and v.size_of(v.level_dim) >= 2
                                and not (var.level_dim and var.size_of(var.level_dim) >= 2)):
                base, var = spec, v
        if base is None:
            self.statusBar().showMessage("A section along a line needs a map layer with "
                                         "latitude and longitude.", 8000)
            return None
        spec = dm.LayerSpec.from_dict(copy.deepcopy(base.to_dict()))
        spec.uid = dm.LayerSpec().uid
        spec.name, spec.auto_named = f"{base.name} along the line", False
        spec.view = "section"
        levels = bool(var.level_dim and var.size_of(var.level_dim) >= 2)
        spec.axes = {"x": "path", "y": var.level_dim if levels else ""}
        spec.where = {"mode": "path", "points": pts}
        spec.picks = {}
        if spec.plot_type == "vector":
            spec.plot_type, spec.v_variable = "filled", ""
        # (The map's own steps: a rank, a mask by region, aren't for a section.)
        spec.processing = {k: v for k, v in (spec.processing or {}).items()
                           if not k.startswith("rank")}
        self._add_layer(spec, at=0)
        self.go_to_plot()
        flash = getattr(self.plot_page, "_flash", None)
        if callable(flash):
            flash(f"“{spec.name}” is the first layer: a Section along the line"
                  f"{' (its levels up)' if levels else ''}. The map's layers are kept: switch "
                  "it off to see the map again.")
        return 0

    #: The colors region lines take, one each, so several regions read apart:
    #: the line's usual navy, then Okabe & Ito's colors for color-blind readers
    #: (https://jfly.uni-koeln.de/color/), skipping those other lines have.
    REGION_LINE_COLORS = ("#1B2638", "#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00",
                          "#56B4E9", "#000000")

    @staticmethod
    def _is_time_line(spec) -> bool:
        return (spec.view == "hovmoller" and not (spec.axes or {}).get("y")
                and spec.plot_type == "line")

    def region_line_layer(self, index: int, box, name: str = "") -> Optional[int]:
        """The region window's Add as a line layer: a new layer, layer
        `index`'s data as a line along time, its area mean over `box`
        (lon0, lon1, lat0, lat1) (core/slicing.py's region, the same numbers
        as the window's), put with the other time lines at the top so the Plot
        page shows them (the map's layers stay, below). Returns its position,
        or None."""
        from esdtools.core.regions import box_text
        if not (0 <= index < len(self.layers)):
            return None
        base = self.layers[index]
        if base.view != "map" or base.is_empty() or base.combine:
            return None                                 # (a map layer's data only)
        lon0, lon1, lat0, lat1 = (float(v) for v in box)
        where = {"mode": "region", "lon0": lon0, "lon1": lon1, "lat0": lat0, "lat1": lat1,
                 "lat": (lat0 + lat1) / 2.0, "lon": lon0}
        from esdtools.core.regions import shapes_of
        shapes = shapes_of(name)
        if shapes:
            where["shapes"] = shapes            # (a standard region: its polygon)
        for i, other in enumerate(self.layers):
            if (self._is_time_line(other) and other.path == base.path
                    and other.variable == base.variable and other.where == where):
                self.go_to_plot()
                self._flash_plot(f"“{other.name}” is that region's line already.")
                return i
        spec = dm.LayerSpec.from_dict(copy.deepcopy(base.to_dict()))
        spec.uid = dm.LayerSpec().uid
        label = base.variable if base.auto_named else base.name
        spec.name = f"{label} over {name or box_text(box)}"
        spec.auto_named = False
        spec.view, spec.axes, spec.where = "hovmoller", {"y": ""}, where
        spec.plot_type, spec.v_variable = "line", ""
        if base.plot_type == "vector":
            spec.variable = base.variable              # (the eastward part: say so)
        # The time line's own picks: every step along time; the rest as the map.
        info = self.store.get(base.path)
        var = info.variables.get(base.variable) if info is not None else None
        spec.picks = {d: p for d, p in (base.picks or {}).items()
                      if var is None or d != var.time_dim}
        # The map's own steps that aren't for a line along time: a rank, a time
        # mean that makes one map of many steps, a zonal mean. (Year by year
        # and monthly means keep a time axis: the line follows them, as the
        # window does.)
        proc = {k: v for k, v in (base.processing or {}).items() if not k.startswith("rank")}
        if proc.get("time_mean", "none") in ("all", "range", "months"):
            proc["time_mean"] = "none"
        proc.pop("zonal_mean", None)
        spec.processing = proc
        used = {str((s.settings or {}).get("color", self.REGION_LINE_COLORS[0])).upper()
                for s in self.layers if self._is_time_line(s)}
        color = next((c for c in self.REGION_LINE_COLORS if c.upper() not in used),
                     self.REGION_LINE_COLORS[len(used) % len(self.REGION_LINE_COLORS)])
        # Its legend entry: the region (with the variable when the lines are of
        # different variables), so several regions read apart.
        region = name or box_text(box)
        others = {s.variable for s in self.layers if self._is_time_line(s)}
        label = region if others <= {base.variable} else f"{base.variable}: {region}"
        spec.settings = {"color": color, "legend_label": label}
        at = 0
        while at < len(self.layers) and self._is_time_line(self.layers[at]):
            at += 1
        self._add_layer(spec, at=at)
        self.go_to_plot()
        legend_on = getattr(self.plot_page, "_on_legend_label", None)
        if callable(legend_on):
            legend_on()                                 # (Overlays › Legend › Show, if off)
        lines = sum(self._is_time_line(s) for s in self.layers)
        self._flash_plot(
            f"“{spec.name}” is a line layer: the area mean over the region, step by step"
            + (f", with the {lines - 1} other region line{'s' if lines > 2 else ''}."
               if lines > 1 else ". The map's layers are kept: switch the lines off to see "
                                 "the map again."))
        return at

    def _flash_plot(self, text: str) -> None:
        flash = getattr(self.plot_page, "_flash", None)
        if callable(flash):
            flash(text)

    def _move(self, src: int, dst: int):
        if not (0 <= dst < len(self.layers)):
            return
        for seq in (self.layers, self.editors, self.items):
            seq.insert(dst, seq.pop(src))
        editor, item = self.editors[dst], self.items[dst]
        self.editor_stack.removeWidget(editor)
        self.editor_stack.insertWidget(dst, editor)
        self.layer_list.removeWidget(item)
        self.layer_list.insertWidget(dst, item)
        self._renumber()
        self.select_layer(dst)

    def delete_layer_from_plot(self, spec) -> bool:
        """A layer tab's Delete layer (the Plot page): the layer deleted as
        Load Data's Delete layer does (asked first), and the plot drawn again
        without it."""
        index = next((i for i, s in enumerate(self.layers) if s is spec), -1)
        if index < 0:
            return False
        self._remove(index)
        if any(s is spec for s in self.layers):          # (Cancel)
            return False
        self.plot_page.set_layers(self.layers, self.store)
        return True

    def _remove(self, index: int, ask: bool = True):
        if not 0 <= index < len(self.layers):
            return
        spec = self.layers[index]
        what = f"{spec.name} ({spec.summary()})" if spec.variable else spec.name
        last = len(self.layers) == 1
        text = (f"Delete {what}?\n\nIts data choices and plot settings will be lost. "
                "This can't be undone.")
        if last:
            text += "\n\nIt's the only layer, so an empty Layer 1 takes its place."
        if ask and not confirm(self, "Delete layer", text, yes="Delete layer"):
            return
        if last:
            # Always keep one layer to fill in: put a fresh one in first.
            self._add_layer(self._new_spec(name="Layer 1"), at=1, select=False)
        self.layers.pop(index)
        editor = self.editors.pop(index)
        item = self.items.pop(index)
        self.editor_stack.removeWidget(editor)
        self.layer_list.removeWidget(item)
        editor.deleteLater()
        item.deleteLater()
        self.store.release_unused([spec.path for spec in self.layers])
        self._renumber()
        self.select_layer(min(index, len(self.layers) - 1))
