"""
pages.py

Climate Analysis's pages besides Home, Data and the analyses: Results,
Settings, and How to, About and How to cite.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QScrollArea, QVBoxLayout, QWidget,
)

from esdtools.app import app_settings as prefs

from esdtools.app import cp_citation as cite
from esdtools.tools.analysis import catalog as cat
from esdtools.tools.analysis import memory
from esdtools.tools.analysis.session import Session
from esdtools.ui import theme as T
from esdtools.ui.pages import AboutPage, CitationPage, HtmlHelper, HtmlPage, page_header
from esdtools.tools.analysis.widgets import ROW_GAP, ToggleRow
from esdtools.ui.widgets import (
    Card, DangerButton, GhostButton, InfoPanel, SectionTitle, SegmentedControl,
)

APP_NAME = "Climate Analysis"


class ResultsPage(QWidget):
    """What the analyses made, and where it can go next."""

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 12, 18, 12)
        col.setSpacing(10)
        col.addWidget(page_header("inbox", "Results",
                                  "What the analyses made. Each can go into another "
                                  "analysis, to Plot Studio, or to a NetCDF file."))
        row = QHBoxLayout()
        row.setSpacing(12)
        side = Card()
        side.setFixedWidth(300)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 10, 10, 10)
        sl.addWidget(SectionTitle("layers", "Results"))
        self.list = QListWidget()
        self.list.setFrameShape(QListWidget.NoFrame)
        self.list.currentRowChanged.connect(self._on_row)
        sl.addWidget(self.list, 1)
        row.addWidget(side)

        main = Card()
        ml = QVBoxLayout(main)
        ml.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        ml.setSpacing(10)
        ml.addWidget(SectionTitle("chart", "Preview"))
        self.info = InfoPanel("info")
        ml.addWidget(self.info)
        # More than one plot (an EOF's modes): all side by side, or one at a time.
        self.view_row = QWidget()
        vr = QHBoxLayout(self.view_row)
        vr.setContentsMargins(0, 0, 0, 0)
        vr.setSpacing(ROW_GAP)
        self.side_by_side = ToggleRow("Side by side", True,
                                      "On: every plot side by side. Off: one at a time, "
                                      "with ◀ ▶ to go between them.")
        self.side_by_side.toggled.connect(lambda _on: self._on_view())
        vr.addWidget(self.side_by_side)
        vr.addStretch()
        self.prev_btn = GhostButton("◀  Previous")
        self.prev_btn.setToolTip("The plot before (the Left arrow key too)")
        self.prev_btn.clicked.connect(lambda: self.step_plot(-1))
        self.plot_label = QLabel("")
        self.plot_label.setObjectName("FieldLabel")
        self.plot_label.setAlignment(Qt.AlignCenter)
        self.plot_label.setMinimumWidth(110)
        self.next_btn = GhostButton("Next  ▶")
        self.next_btn.setToolTip("The plot after (the Right arrow key too)")
        self.next_btn.clicked.connect(lambda: self.step_plot(1))
        for w in (self.prev_btn, self.plot_label, self.next_btn):
            vr.addWidget(w)
        self.view_row.setVisible(False)
        ml.addWidget(self.view_row)
        self.preview = QLabel("")
        self.preview.setObjectName("Muted")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview_scroll = QScrollArea()
        self.preview_scroll.setWidgetResizable(True)
        self.preview_scroll.setFrameShape(QScrollArea.NoFrame)
        self.preview_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.preview_scroll.setWidget(self.preview)
        ml.addWidget(self.preview_scroll, 1)
        self.map_note = QLabel("")
        self.map_note.setObjectName("Muted")
        self.map_note.setWordWrap(True)
        self.map_note.setVisible(False)
        ml.addWidget(self.map_note)
        self._plot_index = 0
        self._redraw = QTimer(self)
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(150)
        self._redraw.timeout.connect(lambda: self._show_preview(self.current_result()))
        buttons = QHBoxLayout()
        buttons.setSpacing(ROW_GAP)
        buttons.addStretch()
        self.plot_btn = GhostButton("Open in Plot Studio", "chart")
        self.plot_btn.setToolTip("A new layer in Plot Studio (started if it isn't open). "
                                 "No file of yours is needed: it goes across as a "
                                 "temporary copy, unless you saved it (Save as NetCDF…).")
        self.plot_btn.clicked.connect(self.open_in_plotter)
        self.save_btn = GhostButton("Save as NetCDF", "export")
        self.save_btn.clicked.connect(lambda: self.save_as())
        self.code_btn = GhostButton("Code", "code")
        self.code_btn.setToolTip("The code that made this result: a Python script that makes "
                                 "it again, or (expert) everything that runs, every function "
                                 "in full. To read, copy or save")
        self.code_btn.clicked.connect(lambda: self.show_code())
        self.remove_btn = DangerButton("Remove", "trash")
        self.remove_btn.setToolTip("Take this result out of the session (a NetCDF file it "
                                   "was saved to stays)")
        self.remove_btn.clicked.connect(self._remove)
        for b in (self.plot_btn, self.save_btn, self.code_btn, self.remove_btn):
            buttons.addWidget(b)
        ml.addLayout(buttons)
        row.addWidget(main, 1)
        col.addLayout(row, 1)
        session.resultsChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.list.clear()
        for r in self.session.results:
            a = cat.ANALYSES_BY_KEY.get(r.analysis)
            self.list.addItem(QListWidgetItem(f"{r.name}\n{a.title if a else r.analysis} "
                                              f"of {r.source}"))
        if self.session.results:
            self.list.setCurrentRow(len(self.session.results) - 1)
        self._on_row(self.list.currentRow())

    def _on_row(self, row: int):
        self._plot_index = 0
        has = 0 <= row < len(self.session.results)
        for b in (self.plot_btn, self.save_btn):
            b.setEnabled(has and self.session.results[row].data is not None)
        from esdtools.tools.analysis import runs
        self.code_btn.setEnabled(has and self.session.results[row].analysis in runs.RUNS)
        self.remove_btn.setEnabled(has)
        if not has:
            self.info.set_text("No results yet. Run an analysis: its result appears here.")
            self.preview.setText("")
            self.view_row.setVisible(False)
            return
        r = self.session.results[row]
        settings = ", ".join(f"{k}: {v}" for k, v in (r.settings.get("options") or {}).items())
        saved = f"<br>Saved: {r.path}" if r.path else ""
        self.info.set_text(f"<b>{r.name}</b><br>{r.summary or ''}<br>{settings}{saved}")
        self._show_preview(r)

    def current_result(self):
        row = self.list.currentRow()
        return self.session.results[row] if 0 <= row < len(self.session.results) else None

    # -- the preview ------------------------------------------------------------
    def _on_view(self):
        self._show_preview(self.current_result())

    def step_plot(self, by: int):
        """One at a time: the plot before (-1) or after (+1)."""
        from esdtools.tools.analysis.preview import result_plots
        r = self.current_result()
        n = result_plots(r) if r is not None else 0
        if n > 1:
            self._plot_index = (self._plot_index + by) % n
            self._show_preview(r)

    def keyPressEvent(self, event):
        if not self.side_by_side.isChecked() and event.key() in (Qt.Key_Left, Qt.Key_Right):
            self.step_plot(-1 if event.key() == Qt.Key_Left else 1)
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._redraw.start()              # drawn again for the new size, once it settles

    def _show_preview(self, r):
        """The picture, drawn for the room there is (crisp on high-density
        screens): all plots side by side, or the one picked."""
        from PySide6.QtGui import QPixmap

        from esdtools.tools.analysis.preview import plot_name, render_result, result_plots
        if r is None:
            self.view_row.setVisible(False)
            self.preview.setText("")
            return
        n = result_plots(r)
        together = self.side_by_side.isChecked()
        self.view_row.setVisible(n > 1)
        for w in (self.prev_btn, self.plot_label, self.next_btn):
            w.setVisible(n > 1 and not together)
        self._plot_index = min(self._plot_index, max(0, n - 1))
        if n > 1:
            self.plot_label.setText(f"{plot_name(r, self._plot_index)} of {n}")
        port = self.preview_scroll.viewport()
        w = max(420, port.width() - 8)
        h = max(320, port.height() - 8)
        rows = (n + 2) // 3 if together and n > 3 else 1
        if rows > 1:
            h = max(380, int(h * 0.75))                 # rows to scroll through
        try:
            dpr = float(self.devicePixelRatioF()) if hasattr(self, "devicePixelRatioF") else 1.0
        except Exception:                     # noqa: BLE001
            dpr = 1.0
        try:
            png = render_result(r, w, h, None if together else self._plot_index, dpr=dpr)
        except Exception as exc:              # noqa: BLE001 - said instead of the picture
            self.preview.setText(f"No preview: {exc}")
            return
        from esdtools.tools.analysis import preview as pv
        self.map_note.setText(pv.WORLD_PROBLEM)
        self.map_note.setVisible(bool(pv.WORLD_PROBLEM))
        pix = QPixmap()
        pix.loadFromData(png)
        if hasattr(pix, "setDevicePixelRatio"):
            pix.setDevicePixelRatio(dpr)
        self.preview.setPixmap(pix)

    def save_as(self, path: str = ""):
        from PySide6.QtWidgets import QFileDialog

        from esdtools.tools.analysis import results_io
        r = self.current_result()
        if r is None:
            return ""
        if not path:
            import os
            start = r.path or os.path.join(memory.last_dir(), results_io.file_name(r))
            path, _ = QFileDialog.getSaveFileName(self, "Save the result as NetCDF", start,
                                                  "NetCDF (*.nc)")
        if not path:
            return ""
        try:
            path = results_io.save(r, path)
        except Exception as exc:              # noqa: BLE001 - said on the page
            self.info.set_text(f"Couldn't save it: {exc}", "error")
            return ""
        self._on_row(self.list.currentRow())
        self._say(f"Saved to {path}")
        return path

    def show_code(self):
        """Code…: the code dialog (code_view.py) for the result."""
        from esdtools.tools.analysis import code_export
        r = self.current_result()
        if r is None:
            return None
        self.code_dialog = code_export.dialog(self.session, code_export.result_code(r),
                                              inputs=getattr(r, "inputs", None) or None,
                                              parent=self)
        self.code_dialog.show()
        return self.code_dialog

    def save_code(self, path: str = "") -> str:
        """A Python script that makes the result again (code_export.py)."""
        from esdtools.tools.analysis import code_export
        r = self.current_result()
        if r is None:
            return ""
        if not path:
            import os

            from PySide6.QtWidgets import QFileDialog
            start = os.path.join(memory.last_dir(), code_export.file_name(r.name))
            path, _ = QFileDialog.getSaveFileName(self, "Save the Python code", start,
                                                  "Python (*.py)")
        if not path:
            return ""
        if not path.endswith(".py"):
            path += ".py"
        try:
            text, to_save = code_export.for_result(self.session, r, path)
            made = code_export.write(text, to_save, path)
        except Exception as exc:              # noqa: BLE001 - said on the page
            self.info.set_text(f"Couldn't write the code: {exc}", "error")
            return ""
        self._say(f"Saved the Python code to {made[0]}")
        return made[0]

    def open_in_plotter(self):
        """The result as a new layer in Plot Studio (core/bridge.py)."""
        from esdtools.core import bridge
        from esdtools.tools.analysis import results_io
        r = self.current_result()
        if r is None:
            return ""
        try:
            msg = results_io.plotter_message(r)
        except Exception as exc:              # noqa: BLE001 - said on the page
            self.info.set_text(f"Couldn't save it for Plot Studio: {exc}", "error")
            return ""
        deliver = getattr(self, "deliver", None)       # app.py: inside Plot Studio too
        how = deliver(msg) if callable(deliver) else bridge.deliver(bridge.PLOTTER, msg)
        self._say({"sent": f"{r.name} sent to Plot Studio (a new layer).",
                   "started": f"Starting Plot Studio with {r.name}…",
                   "": "Couldn't reach or start Plot Studio."}[how])
        self._on_row(self.list.currentRow())
        return how

    def _say(self, text: str):
        bar = getattr(self.window(), "statusBar", None)
        if callable(bar):
            try:
                bar().showMessage(text, 8000)
            except Exception:                 # noqa: BLE001 - no status bar
                pass

    def _remove(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.session.results):
            self.session.remove_result(self.session.results[row])


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
class SettingsPage(QWidget):
    """As Plot Studio's Settings page: whether settings are kept between
    sessions, the interface theme (with Theme Builder and Restart now), and
    Reset everything — each a row of label, control and what it does."""

    changed = Signal(str, object)
    resetAllRequested = Signal()
    restartRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QGridLayout, QScrollArea

        from esdtools.ui.widgets import Switch, icon_label
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        body.setObjectName("PageBody")
        self.col = col = QVBoxLayout(body)
        col.setContentsMargins(16, 12, 18, 12)
        col.setSpacing(10)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self._QGridLayout = QGridLayout

        header = Card()
        hl = QHBoxLayout(header)
        hl.setContentsMargins(18, 12, 12, 12)
        hl.setSpacing(12)
        hl.addWidget(icon_label("settings", T.TEXT, 28))
        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        hl.addWidget(title)
        note = QLabel("Saved automatically. Kept for next time only if “Remember "
                      "settings” below is on (the interface theme is always kept).")
        note.setObjectName("Muted")
        hl.addWidget(note)
        hl.addStretch()
        # (Restore defaults is the page's red Reset, top right, as on every page.)
        col.addWidget(header)

        # -- session ----------------------------------------------------------------
        grid = self._grid_card("book", "Session")
        self.remember_switch = Switch(memory.remembering())
        self.remember_switch.toggled.connect(self._on_remember)
        self._row(grid, "Remember settings", self.remember_switch,
                  "Off (the default): every start is a fresh one: no datasets, every "
                  "page at its defaults. On: the datasets, every page's settings, the last "
                  "folder and the window are kept when the app closes, and back at the next "
                  "start. This choice itself is always kept, and so is the interface theme.")
        self.remember = self.remember_switch      # (as before: isChecked / setChecked)

        # -- appearance ---------------------------------------------------------------
        grid = self._grid_card("palette", "Appearance")
        from esdtools.tools.theme_builder.link import ThemeBuilderLink, ThemePicker
        self.theme = ThemePicker(prefs.get("ui_theme"))
        self.theme.changed.connect(self._on_theme)
        self._row(grid, "Interface theme", self.theme,
                  "The colors of the windows, sidebar and controls, shared with "
                  "Plot Studio and the Studios. Used from the next start (or Restart "
                  "now).")
        self.layout_choice = SegmentedControl(
            {"topics": "By topic", "each": "One by one"}, spacing=8,
            tips={"topics": "Five topics, each a page with a tab per analysis",
                  "each": "Every analysis its own page and tile"})
        self.layout_choice.set_value("topics" if prefs.get("analysis_topics") else "each")
        self.layout_choice.changed.connect(self._on_layout)
        self._row(grid, "Analyses", self.layout_choice,
                  "How Home and the sidebar list the analyses: by topic (Mean state & "
                  "variability, Time series & spectral analysis, ...: a tab for each "
                  "analysis), or every analysis on its own. Used from the next start (or "
                  "Restart now).")
        self.theme_note = QLabel("")
        self.theme_note.setObjectName("Muted")
        self.theme_note.setWordWrap(True)
        builder = GhostButton("Theme Builder", "palette")
        builder.setToolTip("Make a theme of your own, light and dark: click any part of a "
                           "preview and change its colors")
        self.theme_link = ThemeBuilderLink(self)
        self.theme_link.chosen.connect(lambda key: self.theme.refresh(key))
        self.theme_link.message.connect(self.theme_note.setText)
        self.theme.message.connect(self.theme_note.setText)
        builder.clicked.connect(lambda: self.theme_link.launch(self.theme.value() or ""))
        self.restart_btn = GhostButton("Restart now")
        self.restart_btn.setToolTip("Close and open Climate Analysis again with the new "
                                    "theme or layout. The datasets come back as they are "
                                    "now.")
        self.restart_btn.clicked.connect(self.restartRequested.emit)
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(ROW_GAP)
        line.addWidget(self.theme_note, 1)
        line.addWidget(builder)
        line.addWidget(self.restart_btn)
        holder = QWidget()
        holder.setLayout(line)
        grid.addWidget(holder, grid.rowCount(), 0, 1, 3)

        # -- reset everything -----------------------------------------------------------
        grid = self._grid_card("alert", "Reset")
        self.reset_all_btn = DangerButton("Reset everything", "trash")
        self.reset_all_btn.clicked.connect(self.resetAllRequested.emit)
        self._row(grid, "Everything", self.reset_all_btn,
                  "Every page back to its defaults: the datasets are closed, every analysis "
                  "page's settings reset, what was kept between sessions cleared, and "
                  "Remember settings turned off. The theme stays.")
        col.addStretch()

    # ----------------------------------------------------------------------
    def _grid_card(self, icon_name: str, title: str):
        """A card with a grid of rows (label, control, what it does), as
        Plot Studio's Settings page has."""
        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        lay.setSpacing(10)
        lay.addWidget(SectionTitle(icon_name, title))
        grid = self._QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        grid.setColumnMinimumWidth(0, 150)
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)
        self.col.addWidget(card)
        return grid

    @staticmethod
    def _row(grid, text: str, widget: QWidget, tip: str = ""):
        row = grid.rowCount()
        label = QLabel(text)
        label.setObjectName("FieldLabel")
        grid.addWidget(label, row, 0, Qt.AlignLeft | Qt.AlignVCenter)
        grid.addWidget(widget, row, 1, Qt.AlignLeft | Qt.AlignVCenter)
        if tip:
            note = QLabel(tip)
            note.setObjectName("Muted")
            note.setWordWrap(True)
            grid.addWidget(note, row, 2)
            widget.setToolTip(tip)

    @staticmethod
    def _card(icon_name: str, title: str):
        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        lay.setSpacing(10)
        lay.addWidget(SectionTitle(icon_name, title))
        return card, lay

    def _on_remember(self, on: bool):
        memory.set_remembering(on)
        self.changed.emit("remember", on)

    def _on_theme(self, key: str):
        if key:
            prefs.put("ui_theme", key)
            self.changed.emit("ui_theme", key)
            same = key == T.CURRENT_THEME
            self.theme_note.setText("" if same else
                                    f"{T.THEMES[key][0] if key in T.THEMES else key} is used "
                                    "from the next start (or Restart now).")

    def _on_layout(self, key: str):
        on = key == "topics"
        if on == bool(prefs.get("analysis_topics")):
            return
        prefs.put("analysis_topics", on)
        self.changed.emit("analysis_topics", on)
        self.theme_note.setText(("By topic" if on else "One by one")
                                + ": used from the next start (or Restart now).")

    def reset_settings(self):
        """This page's settings back to the defaults: not remembering. (The
        theme is left alone: it's shared with Plot Studio.)"""
        self.remember.setChecked(False)


# ---------------------------------------------------------------------------
# How to, About, How to cite
# ---------------------------------------------------------------------------
def how_to_html() -> str:
    h = HtmlHelper()
    s, ul = h.section, h.ul
    return "".join([
        s("The idea", ul(
            "<b>Home</b> shows the analyses by topic: <b>Mean state &amp; variability</b> "
            "(climatologies, anomalies, statistics, bootstrapping), <b>Time series &amp; "
            "spectral analysis</b> (time series, trends, filtering, spectra), <b>Modes of "
            "variability</b> (EOFs), <b>Correlation &amp; regression</b> and "
            "<b>Regridding &amp; interpolation</b>. A topic's page has a tab for each "
            "analysis; each keeps its own settings, and the dataset chosen goes with you "
            "from tab to tab. The sidebar has the same pages, so you can move between them "
            "without going back. (Settings: <b>Analyses</b>, One by one, gives every "
            "analysis its own tile and page instead.)",
            "Load data once on the <b>Data</b> page; every analysis can use any dataset, "
            "and any result (an EOF's PCs, say) can go into the next analysis.")),
        s("Data", ul(
            "A dataset is a file (or a pattern of files, or an OPeNDAP URL) and a variable, "
            "opened as Plot Studio opens them.",
            "<b>Variable</b>: as on Plot Studio's Load Data page: filter the list by "
            "number of dimensions (All, 2D, 3D, 4D...), or type a name in the box. "
            "<b>Several</b> picks more than one (tick them, or <b>Select all usable</b>), "
            "for analyses that run on each.",
            "<b>Time steps</b>: <b>All steps</b>, or a <b>Range</b>. From and To list each "
            "step's number and date; or type a step number (<i>19</i>) or a date "
            "(<i>1996-01-15</i>, <i>1996-01</i>, <i>1996</i>) and press Enter. A date "
            "between steps goes to the nearest step inside the range; a year as From or "
            "To takes its first or last step. With <b>Sync time</b> on, datasets share "
            "the range, matched by date.",
            "<b>Time axis from time_bnds</b> (on by default, for files with time bounds): "
            "each time is the middle of its interval. Off: the time variable as stored.",
            "<b>Move the dates by</b> N days: e.g. −15 for monthly means stamped at "
            "midnight on the 1st of the next month, so each date falls in its own month "
            "(as Plot Studio's Pre-process: Calendar).",
            "<b>From Plot Studio</b>: a layer's <b>Analyse…</b> button (Load Data) sends "
            "its file and variable here, with its level, units, region, time span and "
            "dates. The note at the top says where it came from and what didn't come "
            "across (anomalies and means: there are analyses for those here).",
            "<b>Units</b>: convert on the fly (K → °C, kg m⁻² s⁻¹ → mm/day, ...); the "
            "analyses see the converted data, the file is untouched.",
            "Choose the <b>level</b> to use, and a <b>region</b>.",
            "<b>Add dataset</b> for another file; <b>Same file, another variable</b> for a "
            "second variable of the one you're on.",
            "<b>Preview</b> (here and on every analysis page) opens a quick look: the "
            "time mean as a map, or the area-mean series.")),
        s("Regions and modes", ul(
            "Pick a mode of variability (Niño 3.4, NAO, PDO, SAM, ...) or a land or ocean "
            "region from the dropdown.",
            "Or type one: a name (<i>nao</i>), four numbers (<i>-170, -120, -5, 5</i> for "
            "lon0, lon1, lat0, lat1), or ranges (<i>170W-120W, 5S-5N</i>), then Enter.",
            "Or <b>Draw on map…</b>: turn on <b>Draw rectangle</b> and drag on the map. The "
            "four edges can always be typed in by hand.",
            "An East edge west of the West edge crosses the date line (Pacific boxes).")),
        s("Analyses", ul(*[f"<b>{a.title}</b>: {a.about}." for a in cat.ANALYSES])),
        s("Run and results", ul(
            "<b>Run</b> works on its own thread. The bar fills as it goes (% done), "
            "with what it is doing, the time taken and about how long is left. "
            "<b>Cancel</b> stops it (a decomposition under way finishes its step first; "
            "nothing is kept). The result goes to <b>Results</b>.",
            "<b>Climatologies</b>: each month's, season's or year's mean (or standard "
            "deviation, minimum, maximum, median) over the dataset's time span, or each day "
            "of the year's. Seasons and years are averaged from monthly means, weighted by "
            "the length of the month if asked (DJF takes the December before); <b>Only "
            "complete seasons / years</b> leaves out those missing a month.",
            "<b>Anomalies</b>: from each calendar month's (or day's) mean or the whole-"
            "period mean, from the zonal mean (along each latitude row), the meridional "
            "mean (cos-latitude weighted, along each column) or the domain's area mean; "
            "<b>Standardize</b> divides by the same group's standard deviation. The result "
            "keeps every step, ready for Plot Studio or the next analysis.",
            "<b>Statistics</b>: mean, median, mode, spread, moments, percentiles, extremes "
            "or counts over time (a map), the area (a series), along longitude (time × "
            "latitude), along latitude (time × longitude) or over everything (one number); "
            "area-weighted by cos(latitude) where latitude is averaged; for one season if "
            "asked. The covariance takes a second dataset on the same grid.",
            "<b>Bootstrapping</b>: a confidence interval for the mean, the standard "
            "deviation, the trend (per decade), or the correlation or regression slope with "
            "a predictor series (the second card), at every point, by resampling the steps "
            "(the same resamples everywhere). Blocks keep the autocorrelation; their length "
            "can follow the data's lag-1 autocorrelation. Percentile, basic or BCa "
            "intervals; the result has the estimate, the lower and upper ends and, for "
            "signed statistics, where the interval leaves out zero. A seed repeats a run "
            "exactly. The <b>difference of means</b> takes a second input (a dataset on the "
            "same grid, or a series): the two are resampled independently.",
            "<b>Time series</b>: the field's mean over its region (cos-latitude "
            "weighted) at every step, as stored or as monthly, seasonal or annual means "
            "(from monthly means weighted by the length of the month; only complete "
            "seasons and years; DJF takes the December before), one season if asked, and "
            "a centred running mean. Ready to go into a regression or correlation as the "
            "predictor.",
            "<b>Trends &amp; detrending</b>: the trend at every point (or of a series), "
            "per year, decade or century: least squares (p-value from Student's t, the "
            "standard error widened for autocorrelated residuals, Santer et al. 2000), "
            "Theil–Sen (the median slope between pairs of steps, robust to outliers, with "
            "the Mann–Kendall test) or a polynomial (its mean rate over the period, with "
            "an F-test). <b>Result</b>: the trend and its p-values, the detrended data "
            "(the fitted trend taken away, the time mean kept), or both.",
            "<b>Time filtering</b>: every point (or the area mean) low-pass, high-pass, "
            "band-pass or band-stop filtered, periods in steps, days, months or years. "
            "<b>Butterworth</b> (scipy; zero phase: forward and backward), <b>Lanczos</b> "
            "(Duchon 1979: little ringing; more weights, a sharper cut), <b>running "
            "mean</b> (as long as the cutoff; leaky), <b>FFT</b> (an exact cut that reaches "
            "the whole series) or <b>Savitzky–Golay</b> (its window from the cutoff, "
            "Schafer 2011). The seasonal cycle can be removed first. At the ends the "
            "series is reflected; the steps the filter reaches past the end (from its "
            "impulse response) can be left missing or trimmed instead. Gaps are filled "
            "linearly for the filter and missing again after. The result shows the "
            "filter's response, the area mean before and after, and the standard deviation "
            "left.",
            "<b>Spectral analysis</b>: how the variance of the area mean (or of every "
            "point, the spectra averaged, with a map of the share in a band of periods) is "
            "spread over time scales: the <b>periodogram</b> (optionally smoothed over "
            "neighbouring frequencies), <b>Welch</b> (overlapping segments), "
            "<b>multitaper</b> (Thomson 1982, Slepian tapers), the <b>wavelet</b> "
            "transform (Morlet, Paul or DOG; Torrence &amp; Compo 1998: power through time, "
            "its significance, the cone of influence and the global spectrum) and the "
            "<b>cross-spectrum</b> with a second input (coherence², phase, and the "
            "coherence that is significant). The spectra are densities that add up to the "
            "variance; the red-noise background is the AR(1) spectrum with the series' "
            "lag-1 autocorrelation (Gilman et al. 1963) and its confidence level from χ². "
            "<b>Spherical harmonics</b>: the variance of a global field (on a regular "
            "grid all the way round) by total wavenumber n, each step's field expanded "
            "in spherical harmonics (the departures from the time mean, or the field as "
            "it is); n is a wavelength of about 2πa/√(n(n+1)). <b>Wheeler–Kiladis</b> "
            "(1999): daily data in a band about the equator (15°S–15°N, say, all the way "
            "round) split into its parts symmetric and antisymmetric about the equator, "
            "the power by zonal wavenumber (eastward positive) and frequency in "
            "overlapping 96-day segments, over a smoothed background, with the dispersion "
            "curves of Matsuno's (1966) equatorial waves for equivalent depths of 12, 25 "
            "and 50 m.",
            "<b>Gradient &amp; Laplacian</b>: the eastward and northward derivatives "
            "(∂/∂x, ∂/∂y), the gradient's size and direction, or the Laplacian, per m, km "
            "or 100 km, on a sphere (the Earth's radius by default): the distance between "
            "grid points in metres follows the latitude. <b>Divergence &amp; "
            "vorticity</b>: of a wind or current, the input its eastward part (u) and the "
            "second input its northward part (v), on the same grid: the divergence, the "
            "relative vorticity, optionally the absolute vorticity (+ 2Ω sin φ) and the "
            "stretching, shearing and total deformation. On a <b>regular</b> grid: centred "
            "differences in the spherical forms (longitude wrapping round a global grid; "
            "one-sided, second order, at the edges and next to missing values). On a "
            "<b>curvilinear</b> grid (ocean and regional models): differences along the "
            "grid turned into east and north with each point's own grid geometry; "
            "velocities along the grid's axes can be turned to east and north first. On an "
            "<b>unstructured</b> mesh (ICON, MPAS, FESOM, ...), or any grid if chosen: a "
            "least-squares fit over each point's nearest neighbours. Vectors are carried "
            "as 3-D vectors on the sphere, so the curvature terms are included and the "
            "rows next to the poles keep their accuracy.",
            "<b>Circulation &amp; wave fluxes</b>. The fields these need besides the "
            "input (v, the temperature, ω, u) are found by their usual names (and CF "
            "standard names) in the input's file, else among the datasets on the Data "
            "page; or type a variable's name or a dataset's name under Options. They must "
            "be on the input's grid and levels (dates matched), on a regular "
            "latitude–longitude grid and, for the fluxes and the mass streamfunction, on "
            "pressure levels (interpolate model levels first). "
            "<b>Streamfunction &amp; velocity potential</b>: of the wind (the input u), ψ "
            "and χ with ∇²ψ = ζ and ∇²χ = δ, so the wind is the rotational wind k × ∇ψ "
            "plus the divergent wind ∇χ (both can be saved; the summary says how well they "
            "add up to the wind). Solved on the whole globe (no missing values): Fourier "
            "modes in longitude and finite volumes in latitude, one tridiagonal system per "
            "wavenumber; ψ and χ have a global mean of 0. Or the <b>geostrophic "
            "streamfunction</b> Φ/f of geopotential (a height in m is multiplied by g), "
            "with f = 2Ω sin φ (missing near the equator) or one f0. "
            "<b>Mass streamfunction</b>: Ψ = 2πa cos φ / g ∫ [v] dp of the northward wind "
            "on pressure levels, from the top (or from the lowest level); positive: "
            "clockwise with the north on the right (the northern Hadley cell). Levels under "
            "the ground (missing) add nothing. "
            "<b>Eliassen–Palm flux</b>: of the eddies (departures from the zonal mean, each "
            "step) of u, v, T (θ from it) and ω: (F<sub>φ</sub>, F<sub>p</sub>) in the "
            "primitive-equation form (Edmon, Hoskins &amp; McIntyre 1980; Andrews, Holton "
            "&amp; Leovy 1987) or the quasi-geostrophic one, the divergence ∇·F and the "
            "acceleration of the zonal-mean wind it drives, ∇·F/(a cos φ) in m s⁻¹ "
            "day⁻¹; also [u], [u′v′] and [v′θ′]. The arrows of the latitude–pressure plot "
            "are scaled as Jucker (2021) recommends, so that they spread out where the "
            "divergence is positive. "
            "<b>Wave-activity fluxes</b>: three-dimensional fluxes of geopotential (the "
            "input) on pressure levels, with ψ′ = Φ′/f (missing within 10° of the equator "
            "by default). <i>Takaya–Nakamura</i> (2001, eq. 38, stationary waves): of each "
            "step's anomaly (or the mean anomaly of the steps) from the monthly "
            "climatology (or the time mean), along the basic flow (U, V) of that "
            "climatology, left out where U is under 5 m/s. <i>Plumb</i> (1985): of the "
            "departures from the zonal mean (of each step, or of the time-mean field). "
            "The eastward, northward and upward (log-pressure height, H = 7 km) parts, "
            "their horizontal divergence and the full divergence with ∂F<sub>z</sub>/∂z, "
            "N² from the area-mean temperature of the basic state (from the geopotential, "
            "hydrostatically); with one level, the horizontal flux alone. The maps show "
            "the level nearest 250 hPa (Options). No code was borrowed for any of these: "
            "they follow the papers cited, and the Takaya–Nakamura flux has the same "
            "prefactors and masks as the widely used NCL script of S. Lubis "
            "(github.com/sandrolubis/TN01-Wave-Activity-Flux).",
            "<b>Correlation</b>: at every point, Pearson's r (or Spearman's ρ, of the "
            "ranks) of the field with <b>Correlate with</b>: the mean of the field over a "
            "region or mode, another dataset or result (point by point when it is a field "
            "on the same grid, else its area mean), or an EOF result's PC. Both are matched "
            "by date, made anomalies (monthly climatology, time mean or none), optionally "
            "detrended and shifted by a lag (positive: the second one leads). The result "
            "has <i>correlation</i>, <i>pvalue</i> (two-sided, Student's t, optionally with "
            "the effective sample size), <i>n_eff</i> and, for a series, the <i>index</i> "
            "as used.",
            "<b>Interpolation &amp; remapping</b>: the field (over its region) onto a "
            "<b>regular latitude–longitude grid</b> (a resolution, optionally another for "
            "latitude; over the globe or the data's own area) or onto <b>another "
            "dataset's grid</b> (or a result's: choose it in <b>Target grid</b>). "
            "<b>Bilinear</b> for smooth fields; <b>conservative</b> (area-weighted: each new "
            "cell the mean of the old cells it overlaps, so area totals are kept; for "
            "precipitation and fluxes, and onto coarser grids); <b>nearest neighbour</b> "
            "for categories and masks; <b>cubic</b> (scipy); <b>conservative, "
            "normalised</b> (the mean of whatever part of the cell has data); <b>patch</b> "
            "(smooth, its gradients too: ESMF's patch recovery with xESMF, else a quadratic "
            "fitted to the 4 × 4 points around each target point); <b>nearest, each "
            "source point to a target</b> (each target the mean of the source points "
            "nearest to it, missing where none: for coarsening). Missing values are left "
            "out where the cells with data make up at least half the weight. The "
            "<b>backend</b>: <i>numpy</i> (built in: bilinear, conservative and patch "
            "between regular grids, the nearest ones from any grid), <i>scipy</i> (bilinear and nearest from any grid, "
            "curvilinear and unstructured included; cubic from a regular one) or "
            "<i>xESMF</i> (ESMF's regridding: every method; install with "
            "<i>conda install -c conda-forge xesmf</i>); <i>Auto</i> takes the first of "
            "xESMF, scipy and numpy that is installed and has the method. The summary gives "
            "the area mean before and after (a check: conservative keeps it); the result "
            "shows the first step before and after on the same colours.",
            "<b>Vertical interpolation</b>: every level of the field (over its region) "
            "onto <b>pressure levels</b> (in hPa; the 21 mandatory levels by default) or "
            "onto <b>another dataset's levels</b> (pressure, or hybrid levels with this "
            "field's surface pressure; choose it in <b>Target levels</b>). The data's "
            "levels are found from the level coordinate's CF attributes (formula_terms) "
            "or the usual names: hybrid sigma–pressure (hyam, hybm, P0 and PS; a or ap, b "
            "and ps; ECMWF's lnsp), sigma (with ptop) or pressure; the names can be given "
            "under Options. Each column is interpolated linearly in pressure or in log "
            "pressure. <b>Extrapolate below the ground</b> fills the levels under the "
            "lowest model level: temperature and geopotential height with ECMWF's "
            "formulas (Trenberth, Berry &amp; Buja 1993, NCAR/TN-396; these need the "
            "surface geopotential, PHIS, and for geopotential the temperature), any other "
            "field with the lowest level's value. The method is borrowed from "
            "<a href='https://github.com/NCAR/geocat-comp/blob/main/geocat/comp/"
            "interpolation.py'>GeoCAT-comp</a> (NSF NCAR; Apache License 2.0), "
            "<i>interp_hybrid_to_pressure</i> and <i>interp_sigma_to_hybrid</i>, as NCL's "
            "vinth2p and vinth2p_ecmwf; it gives NCL's values on GeoCAT-comp's test data. "
            "See THIRD_PARTY_NOTICES.md.",
            "<b>Results go into the next analysis</b>: every input list offers the "
            "session's results (Result: …) as well as the datasets: anomalies into an EOF "
            "or a correlation, a Statistics area mean as a predictor, and so on.",
            "<b>Regression</b>: at every point, the field's series regressed on a "
            "<b>predictor</b> series: the mean of the field over a region or mode (Niño "
            "3.4, say), another dataset (its area mean when it is a field), or an EOF "
            "result's PC. Both are matched by date, made anomalies (monthly climatology, "
            "time mean, or none) and optionally detrended; a lag shifts the field. The "
            "result has <i>regression</i> (per unit or per standard deviation of the "
            "predictor), <i>pvalue</i> (two-sided, Student's t, optionally with the "
            "effective sample size for autocorrelation), <i>correlation</i>, "
            "<i>n_eff</i> and the <i>predictor</i> as used.",
            "<b>EOF analysis</b>: anomalies (from the monthly climatology, the time mean, "
            "or none), an optional trend removed, points missing at any step left out, "
            "√cos(latitude) weights, the covariance or correlation matrix, and the SVD. "
            "Patterns as regressions on the standardized PCs (in the data's units), "
            "correlations, or unit eigenvectors; optional Varimax rotation; North et al. "
            "(1982) errors say which modes aren't separated from their neighbours. Each "
            "pattern's sign makes its area mean positive. <b>Also regress the whole field "
            "on the PCs</b> adds each PC's pattern over the dataset's whole grid (beyond "
            "the EOF domain): eof_global.",
            "<b>Results</b> shows a picture of each mode (its pattern, the whole field on "
            "its PC, and the PC): <b>Side by side</b>, or one at a time with ◀ ▶ (or the "
            "arrow keys). Land and coastlines are drawn behind the maps (with Cartopy's "
            "Natural Earth data on disk). <b>Save as "
            "NetCDF…</b> writes it to a file of yours; <b>Open in Plot Studio</b> (and "
            "<b>Send to Plot Studio</b> on the analysis page) opens it there as a new "
            "layer, starting Plot Studio if needed. The two are separate programs, so "
            "the result goes across as a temporary copy (in the system's temporary files) "
            "unless you saved it: then your file is the one opened.",
            "<b>Plot Studio</b> (top right on Home) brings Plot Studio's window "
            "forward, or starts it.",
            "<b>Inside Plot Studio</b>: Plot Studio's <b>Analyze</b> and "
            "<b>Analyse…</b> open Climate Analysis as a page of its own window (Settings > "
            "Studios open \u201cIn this window\u201d, the default there): Climate "
            "Analysis's sidebar takes the place of Plot Studio's, <b>Back to "
            "Plot Studio</b> (top right of every page) returns to the page you came "
            "from, and results sent to Plot Studio arrive as new layers at once. The "
            "datasets and results stay while Plot Studio is open.",
            "<b>Code…</b> (next to Run, and on Results) shows the code, to read, copy or "
            "save, two ways. <b>Script</b>: a Python script that does what Run does: the "
            "settings, the data read as the Data page reads it, the analysis's own "
            "function from Plot Studio (copied into the script, so you can read and "
            "change it; it calls the calculation in esdtools/tools/analysis/"
            "compute/), then the result saved as NetCDF and drawn as PNG pictures. It "
            "needs Plot Studio's source, numpy, xarray and matplotlib, not Qt: "
            "<i>python my_analysis.py</i>. A result it reads (an EOF's PC, say) is saved "
            "next to it as NetCDF.",
            "<b>Everything that runs</b> (expert): the analysis run once more with "
            "Python's tracing on, and every function of Plot Studio it went through "
            "written out in full, in the order called: where each is (file and lines), "
            "how often it ran and from where, the numpy, xarray and scipy functions it "
            "called, and <i># ✗ not run</i> over the statements these settings skip. "
            "Nothing is summarised: it is the code that ran, for checking how a result "
            "is worked out or finding where to change it.")),
        s("Settings and reset", ul(
            "Nothing is kept between sessions unless <b>Remember settings between "
            "sessions</b> is on (Settings). The theme is always kept.",
            "<b>Reset</b> (top right of a page) puts that page's settings back to their "
            "defaults; on the Data page it closes every dataset.",
            "<b>Reset everything…</b> (Settings) does it for every page, clears what was "
            "kept, and turns Remember off.")),
        s("Keys", ul(
            "<b>Ctrl/⌘+O</b>: open a file on the Data page. <b>Ctrl/⌘+N</b>: add a dataset.",
            "<b>Home</b> (top right of every page) or <b>Ctrl/⌘+H</b>: Home. <b>Ctrl/⌘+B</b>: fold the sidebar.",
            "<b>Ctrl/⌘+Q</b>: quit, after asking (as in Plot Studio and the Studios).")),
        s("Starting it", h.pre(
            "climate-analysis                    (after pip install -e .)\n"
            "climate-analysis data.nc            (opens the file on the Data page)\n"
            "python -m esdtools.tools.analysis")),
    ])


def how_to_page() -> QWidget:
    return HtmlPage("book", "How to", f"Using {APP_NAME}", how_to_html())


def about_page() -> QWidget:
    return AboutPage(
        "info", APP_NAME, cite.APP_VERSION,
        "Climatologies, anomalies, trends, EOFs, correlations, regressions and "
        "regridding for climate data, built on Plot Studio: the same data loading, "
        "regions and map.\n\nVertical interpolation is borrowed from GeoCAT-comp (NSF "
        "NCAR, Apache License 2.0, github.com/NCAR/geocat-comp), with MetPy's way of "
        "interpolating a column (BSD 3-Clause); see THIRD_PARTY_NOTICES.md.",
        ("xarray", "numpy", "netCDF4", "cartopy", "matplotlib", "PySide6", "scipy",
         "xesmf"))


def cite_page() -> QWidget:
    return CitationPage(
        f"{APP_NAME} {cite.APP_VERSION}  ·  {cite.AUTHOR}, {cite.AFFILIATION}",
        cite.part_of(APP_NAME) + " The fields in capitals are placeholders until it is "
        "published.",
        [(cite.APP_NAME, cite.apa(), cite.bibtex())], [])
