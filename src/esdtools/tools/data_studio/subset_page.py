"""
subset_page.py

Data Studio's Subset page (core/nc_subset.py does the work): a smaller
netCDF file cut from one: some variables, a region, a span of time (every
Nth step), some levels; or a point's record or a region's area mean as a
CSV table. New files only.

    left      a preview: the first variable kept, at the first step kept, the
              box outlined (in two pieces across the date line), coastlines
    right     VARIABLES, REGION, TIME, LEVELS, SAVE (compression, size before
              and after), AS A TABLE (a point's record, or the region's mean)
"""
from __future__ import annotations

import os
from typing import List, Optional

import numpy as np
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget,
)

from esdtools.core import htmltext as H
from esdtools.core import nc_subset as S
from esdtools.core import regions as R
from esdtools.core.nc_edit import human_bytes
from esdtools.tools.data_studio import common as K
from esdtools.ui import controls as C
from esdtools.ui import studio_theme as ST
from esdtools.ui import theme as T
from esdtools.ui.widgets import Switch, show_toast

OPEN_FILTER = "netCDF (*.nc *.nc4 *.cdf *.netcdf);;All files (*)"
#: Every Nth step.
EVERY = (("Every step", 1), ("Every 2nd", 2), ("Every 3rd", 3), ("Every 4th", 4),
         ("Every 6th", 6), ("Every 12th", 12))
#: The preview waits this long after a change (typing a box).
PREVIEW_MS = 250


class SubsetPage(QWidget):
    """See the module. `opened(path)`: a file was opened."""

    opened = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Page")
        self.ds = None
        self.path = ""
        self._follow = ""
        self._checks: List[QCheckBox] = []
        self._filling = False
        col = QVBoxLayout(self)
        col.setContentsMargins(12, 10, 12, 10)
        col.setSpacing(10)
        col.addWidget(self._build_bar())
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._build_preview(), 1)
        area, self.column = K.settings_column()
        self._build_variables()
        self._build_region()
        self._build_time()
        self._build_levels()
        self._build_save()
        self._build_table()
        self.column.addStretch(1)
        body.addWidget(area)
        col.addLayout(body, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(PREVIEW_MS)
        self._timer.timeout.connect(self._draw)
        self._refresh()

    # ------------------------------------------------------------------
    # Building
    # ------------------------------------------------------------------
    def _build_bar(self):
        bar, row = K.top_bar()
        row.addWidget(C.ghost_button("Open netCDF…", self.choose))
        self.file = K.file_label()
        row.addWidget(self.file, 1)
        self.save_btn = C.primary_button("Save as…", self.save_as,
                                         "A new file with what is kept (the original stays "
                                         "as it is)")
        row.addWidget(self.save_btn)
        return bar

    def _build_preview(self):
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
        from matplotlib.figure import Figure
        card = C.Card("Preview")
        self.figure = Figure(figsize=(6, 4), dpi=100)
        self.canvas = FigureCanvas(self.figure)
        card.body.addWidget(self.canvas, 1)
        self.kept = K.note()
        card.body.addWidget(self.kept)
        self.empty = K.note("Open a netCDF file to cut a smaller one from it: some "
                            "variables, a region, a span of time, some levels. Or save a "
                            "point's record or a region's mean as a table.")
        card.body.addWidget(self.empty)
        return card

    def _card(self, title: str) -> C.Card:
        card = C.Card(title)
        self.column.addWidget(card)
        return card

    def _build_variables(self):
        card = self.vars_card = self._card("Variables")
        self.var_rows = QVBoxLayout()
        self.var_rows.setSpacing(4)
        card.body.addLayout(self.var_rows)
        card.body.addLayout(K.row(C.ghost_button("All", lambda: self._tick_all(True),
                                                 height=28, pad_x=12),
                                  C.ghost_button("None", lambda: self._tick_all(False),
                                                 height=28, pad_x=12)))

    def _build_region(self):
        card = self.region_card = self._card("Region")
        self.region_how = C.Segmented([("Whole file", "all"), ("A box", "box")], "all",
                                      tips=["Every grid point", "Only the points in a box "
                                                                "(it can cross the date line)"])
        self.region_how.changed.connect(lambda _v: self._changed())
        card.body.addWidget(self.region_how)
        self.named = C.combo([("A named region …", "")] +
                             [(n, n) for n, _b in R.area_mean_boxes()])
        self.named.setMinimumWidth(240)
        self.named.activated.connect(lambda _i: self._on_named())
        card.body.addWidget(K.above("Named", self.named))
        self.box_edit = QLineEdit()
        self.box_edit.setStyleSheet(ST.EDIT)
        self.box_edit.setFixedHeight(ST.UI_CTRL_H)
        self.box_edit.setPlaceholderText("170W-120W, 5S-5N   or   lon0, lon1, lat0, lat1")
        self.box_edit.setText("170W-120W, 5S-5N")
        self.box_edit.editingFinished.connect(self._changed)
        card.body.addWidget(K.above("Box", self.box_edit, stretch=True))
        self.region_note = K.note()
        card.body.addWidget(self.region_note)

    def _build_time(self):
        card = self.time_card = self._card("Time")
        self.t_from = C.combo([])
        self.t_to = C.combo([])
        for box in (self.t_from, self.t_to):
            box.setMinimumWidth(150)
            box.currentIndexChanged.connect(lambda _i: self._changed())
        both = QWidget()
        row = QHBoxLayout(both)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addWidget(K.above("From", self.t_from))
        row.addWidget(K.above("To", self.t_to))
        row.addStretch(1)
        card.body.addWidget(both)
        self.every = C.combo(EVERY, 1)
        self.every.setMinimumWidth(150)
        self.every.currentIndexChanged.connect(lambda _i: self._changed())
        card.body.addWidget(K.above("Steps", self.every))

    def _build_levels(self):
        card = self.levels_card = self._card("Levels")
        self.z_from = C.combo([])
        self.z_to = C.combo([])
        both = QWidget()
        row = QHBoxLayout(both)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        for name, box in (("From", self.z_from), ("To", self.z_to)):
            box.setMinimumWidth(130)
            box.currentIndexChanged.connect(lambda _i: self._changed())
            row.addWidget(K.above(name, box))
        row.addStretch(1)
        card.body.addWidget(both)

    def _build_save(self):
        card = self.save_card = self._card("Save")
        self.compress = Switch(True, "zlib compression (netCDF-4): a smaller file, the same "
                                     "values")
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(self.compress)
        line.addWidget(C.label("Compress", ST.LABEL_SMALL))
        line.addStretch(1)
        card.body.addLayout(line)
        self.size_note = K.note()
        card.body.addWidget(self.size_note)

    def _build_table(self):
        card = self.table_card = self._card("As a table")
        self.table_how = C.Segmented([("A point's record", "point"),
                                      ("The region's mean", "region")], "point",
                                     tips=["The record of the grid cell nearest a "
                                           "latitude and longitude",
                                           "The area mean over the box (Region), step by "
                                           "step"])
        self.table_how.changed.connect(lambda _v: self._table_rows())
        card.body.addWidget(self.table_how)
        self.table_var = C.combo([])
        self.table_var.setMinimumWidth(180)
        card.body.addWidget(K.above("Variable", self.table_var))
        self.lat_edit = QLineEdit("51.5")
        self.lon_edit = QLineEdit("-0.1")
        point = QWidget()
        row = QHBoxLayout(point)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        for name, edit in (("Latitude", self.lat_edit), ("Longitude", self.lon_edit)):
            edit.setStyleSheet(ST.EDIT)
            edit.setFixedHeight(ST.UI_CTRL_H)
            edit.setFixedWidth(110)
            row.addWidget(K.above(name, edit))
        row.addStretch(1)
        self.point_row = point
        card.body.addWidget(point)
        self.csv_btn = C.ghost_button("Save as CSV…", self.save_table)
        card.body.addLayout(K.row(self.csv_btn))
        self.table_note = K.note()
        card.body.addWidget(self.table_note)

    # ------------------------------------------------------------------
    # Opening
    # ------------------------------------------------------------------
    def choose(self):
        path = K.open_file(self, "Open a netCDF file", OPEN_FILTER)
        if path:
            self.open(path)

    def follow(self, path: str):
        """A netCDF file opened on another page: opened here too when this
        page shows with no file of its own."""
        self._follow = path

    def showEvent(self, event):
        super().showEvent(event)
        if self.ds is None and self._follow and os.path.splitext(self._follow)[1].lower() in (
                ".nc", ".nc4", ".cdf", ".netcdf"):
            self.open(self._follow)

    def open(self, path: str) -> bool:
        try:
            ds = S.open_file(path)
        except Exception as exc:                # noqa: BLE001 - said, not raised
            K.say(self, f"Couldn't open {os.path.basename(path)}: {exc}", 9000)
            return False
        if self.ds is not None:
            self.ds.close()
        self.ds, self.path = ds, path
        self._fill()
        self.opened.emit(path)
        return True

    def _fill(self):
        self._filling = True
        try:
            for cb in self._checks:
                cb.setParent(None)
                cb.deleteLater()
            self._checks = []
            for name in S.data_vars(self.ds):
                v = self.ds[name]
                dims = " × ".join(str(d) for d in v.dims)
                cb = QCheckBox(f"{name}  ·  {dims}")
                cb.setProperty("var_name", name)
                cb.setChecked(True)
                cb.setStyleSheet(f"QCheckBox {{ color: {ST.TEXT}; font-size: "
                                 f"{ST.UI_SMALL_FS}px; }}")
                long = v.attrs.get("long_name", "")
                if long:
                    cb.setToolTip(str(long))
                cb.toggled.connect(lambda _on: self._changed())
                self.var_rows.addWidget(cb)
                self._checks.append(cb)
            labels = S.time_labels(self.ds)
            for box, at in ((self.t_from, 0), (self.t_to, len(labels) - 1)):
                box.blockSignals(True)
                box.clear()
                for i, text in enumerate(labels):
                    box.addItem(text, i)
                box.setCurrentIndex(max(0, at))
                box.blockSignals(False)
            z = S.level_dim(self.ds)
            values = list(self.ds[z].values) if z else []
            units = str(self.ds[z].attrs.get("units", "")) if z else ""
            for box, at in ((self.z_from, 0), (self.z_to, len(values) - 1)):
                box.blockSignals(True)
                box.clear()
                for i, v in enumerate(values):
                    box.addItem(f"{float(v):g} {units}".strip(), i)
                box.setCurrentIndex(max(0, at))
                box.blockSignals(False)
            self.table_var.clear()
            t = S.time_dim(self.ds)
            for name in S.data_vars(self.ds):
                if t and t in self.ds[name].dims:
                    self.table_var.addItem(name, name)
        finally:
            self._filling = False
        self._refresh()

    # ------------------------------------------------------------------
    # The plan
    # ------------------------------------------------------------------
    def _tick_all(self, on: bool):
        self._filling = True
        for cb in self._checks:
            cb.setChecked(on)
        self._filling = False
        self._changed()

    def _on_named(self):
        name = self.named.currentData()
        found = R.find_named(name) if name else None
        if found is not None:
            self.box_edit.setText(R.box_text(tuple(found[1])))
            # A standard region (AR6, CMIP7): its outline for the area mean.
            self._shapes = R.shapes_of(name)
            self._shape_box = self.box_edit.text()
            self.region_how.set_value("box")
            self._changed()

    def shapes(self):
        """The standard region picked (its key), while the box is still its own."""
        if getattr(self, "_shapes", None) and self.box_edit.text() == \
                getattr(self, "_shape_box", None):
            return list(self._shapes)
        return []

    def box(self):
        """The typed box, or None (and why) when it can't be read."""
        box, why = R.parse_box(self.box_edit.text())
        return (tuple(float(v) for v in box), "") if box is not None else (None, why)

    def plan(self) -> S.Plan:
        names = [cb.property("var_name") for cb in self._checks if cb.isChecked()]
        box = self.box()[0] if self.region_how.value() == "box" else None
        z = S.level_dim(self.ds) if self.ds is not None else None
        return S.Plan(names or ["__none__"], box,
                      int(self.t_from.currentData() or 0),
                      int(self.t_to.currentData() if self.t_to.currentData() is not None
                          else -1),
                      int(self.every.currentData() or 1),
                      int(self.z_from.currentData()) if z and self.z_from.count() else None,
                      int(self.z_to.currentData()) if z and self.z_to.count() else None)

    def _changed(self):
        if self._filling:
            return
        self._refresh()

    def _refresh(self):
        has = self.ds is not None
        for w in (self.vars_card, self.region_card, self.save_card, self.table_card,
                  self.canvas, self.kept):
            w.setVisible(has)
        self.empty.setVisible(not has)
        self.save_btn.setEnabled(has)
        if not has:
            self.file.setText("No netCDF file open")
            self.time_card.setVisible(False)
            self.levels_card.setVisible(False)
            return
        self.time_card.setVisible(bool(S.time_labels(self.ds)))
        self.levels_card.setVisible(S.level_dim(self.ds) is not None)
        kind = S.grid_kind(self.ds)
        self.region_card.setVisible(bool(kind))
        self.file.setText(K.file_words(self.path, f"{len(S.data_vars(self.ds))} variables"
                                                  + (f" · {kind} grid" if kind else "")))
        names = [cb.property("var_name") for cb in self._checks if cb.isChecked()]
        problem = ""
        if not names:
            problem = "Tick a variable to keep."
        box, why = self.box()
        self.box_edit.setEnabled(self.region_how.value() == "box")
        self.named.setEnabled(self.region_how.value() == "box")
        if self.region_how.value() == "box":
            if box is None:
                problem = problem or why
                self.region_note.setText(H.escape(why))
            else:
                n = S.region_cells(self.ds, box)
                note = f"{n:,} grid cells in the box" if n else "No grid cells in the box."
                if n and self.shapes():
                    from esdtools.core import ref_regions as RR
                    note += (f": the box holding {RR.words_of(self.shapes())}. A file cut "
                             "keeps the whole box; the area mean (As a table) counts only "
                             "the cells inside its outline.")
                self.region_note.setText(H.escape(note))
                if not n:
                    problem = problem or "No grid cells in the box."
        else:
            self.region_note.setText("")
        if problem:
            self.size_note.setText(H.escape(problem))
            self.kept.setText(H.escape(problem))
            self.save_btn.setEnabled(False)
        else:
            try:
                before, after = S.sizes(self.ds, self.plan())
                _out, notes = S.cut(self.ds, self.plan())
                self.size_note.setText(
                    f"The data now: <b>{human_bytes(before)}</b><br>Kept: about "
                    f"<b>{human_bytes(after)}</b> ({100.0 * after / max(before, 1):.1f} %)"
                    + ("; less with compression" if self.compress.isChecked() else ""))
                self.kept.setText(H.escape("Kept: " + ("; ".join(notes) if notes else
                                                       "everything") + "."))
                self.save_btn.setEnabled(True)
            except Exception as exc:            # noqa: BLE001 - said
                self.size_note.setText(H.escape(str(exc)))
                self.save_btn.setEnabled(False)
        self._table_rows()
        self._timer.start()

    def _table_rows(self):
        point = self.table_how.value() == "point"
        self.point_row.setVisible(point)
        if not point and self.region_how.value() != "box":
            self.table_note.setText("The region's mean takes the box under Region.")
        elif self.table_var.count() == 0:
            self.table_note.setText("No variable with a time to make a record of.")
        else:
            self.table_note.setText("")
        self.csv_btn.setEnabled(self.table_var.count() > 0 and
                                (point or (self.region_how.value() == "box"
                                           and self.box()[0] is not None)))

    # ------------------------------------------------------------------
    # The preview
    # ------------------------------------------------------------------
    def _map_variable(self, names) -> Optional[str]:
        """The first kept variable on the grid's latitude and longitude."""
        lat, lon = S.latlon(self.ds)
        if lat is None:
            return None
        horiz = set(self.ds[lat].dims) | set(self.ds[lon].dims)
        return next((n for n in names if horiz <= set(self.ds[n].dims)), None)

    def _draw(self):
        self.figure.clear()
        if self.ds is None:
            self.canvas.draw_idle()
            return
        plan = self.plan()
        names = [n for n in plan.variables if n in self.ds.data_vars]
        name = self._map_variable(names)
        try:
            import cartopy.crs as ccrs
            ax = self.figure.add_subplot(111, projection=ccrs.PlateCarree())
            kw = {"transform": ccrs.PlateCarree()}
        except Exception:                       # noqa: BLE001 - no Cartopy: plain axes
            ax = self.figure.add_subplot(111)
            kw = {}
        if name is not None:
            lat, lon = S.latlon(self.ds)
            kind = S.grid_kind(self.ds)
            da = self.ds[name]
            t, z_dim = S.time_dim(self.ds), S.level_dim(self.ds)
            horiz = set(self.ds[lat].dims) | set(self.ds[lon].dims)
            sel = {}
            for d in da.dims:
                if d in horiz:
                    continue
                sel[d] = plan.time_from if d == t else \
                    (plan.level_from or 0) if d == z_dim else 0
            field = da.isel(sel)
            la = np.asarray(self.ds[lat].values, float)
            lo = ((np.asarray(self.ds[lon].values, float) + 180.0) % 360.0) - 180.0
            if kind == "regular":
                z = np.asarray(field.transpose(self.ds[lat].dims[0],
                                               self.ds[lon].dims[0]).values, float)
                order = np.argsort(lo)
                ax.pcolormesh(lo[order], la, z[:, order], shading="auto", cmap="viridis",
                              **kw)
            else:
                z = np.asarray(field.values, float).ravel()
                step = max(1, z.size // 40000)
                ax.scatter(lo.ravel()[::step], la.ravel()[::step], c=z[::step], s=4,
                           cmap="viridis", **kw)
            ax.set_title(name, fontsize=10, loc="left")
        if kw:
            try:
                ax.coastlines(linewidth=0.6)
            except Exception:                   # noqa: BLE001 - no Natural Earth files
                pass
            ax.set_global()
        if plan.box is not None:
            self._draw_box(ax, plan.box, kw)
        self.figure.tight_layout()
        self.canvas.draw_idle()

    @staticmethod
    def _draw_box(ax, box, kw):
        from matplotlib.patches import Rectangle
        lo0, lo1, la0, la1 = box
        lo0 = ((lo0 + 180) % 360) - 180
        width = (lo1 - box[0]) % 360 or 360
        la0, la1 = sorted((la0, la1))
        pieces = [(lo0, min(width, 180 - lo0))]
        if lo0 + width > 180:
            pieces.append((-180.0, lo0 + width - 180))
        for x, w in pieces:
            ax.add_patch(Rectangle((x, la0), w, la1 - la0, fill=False, edgecolor=T.DANGER,
                                   linewidth=2, zorder=10, **kw))

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------
    def save_as(self):
        if self.ds is None:
            return
        path = K.save_file(self, "Save the subset as", self.path, ("netCDF (*.nc)",),
                           suffix="_subset")
        if not path:
            return
        if K.same_file(path, self.path):
            K.say(self, "Save as a new file: the original is kept as it is", 8000)
            return
        try:
            what = S.save(self.ds, self.plan(), path, self.compress.isChecked(), self.path)
        except Exception as exc:                # noqa: BLE001
            K.say(self, f"Couldn't save: {exc}", 9000)
            return
        show_toast(self, f"Saved {os.path.basename(path)}")
        K.say(self, f"Saved {os.path.basename(path)} ({human_bytes(os.path.getsize(path))}): "
                    f"{what}", 9000)

    def table(self):
        """(DataFrame, words) the As a table card asks for."""
        var = self.table_var.currentData()
        if self.table_how.value() == "point":
            lat = float(self.lat_edit.text())
            lon = float(self.lon_edit.text())
            return S.point_table(self.ds, var, lat, lon)
        box = self.box()[0]
        if box is None:
            raise ValueError("Type a box under Region first")
        return S.region_table(self.ds, var, box, self.shapes())

    def save_table(self):
        if self.ds is None:
            return
        try:
            table, words = self.table()
        except Exception as exc:                # noqa: BLE001 - said
            self.table_note.setText(H.escape(str(exc)))
            return
        stem = os.path.splitext(self.path)[0] + f"_{self.table_var.currentData()}"
        path = K.save_file(self, "Save the table as", stem + ".csv", ("CSV (*.csv)",),
                           suffix="_" + self.table_how.value())
        if not path:
            return
        header = (f"# {self.table_var.currentData()} from {os.path.basename(self.path)}: "
                  f"{words}. Made with ESD tools Data Studio.\n")
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(header)
            table.to_csv(fh, index=False)
        self.table_note.setText(H.escape(f"Saved {os.path.basename(path)}: {words}."))
        show_toast(self, f"Saved {os.path.basename(path)}")
