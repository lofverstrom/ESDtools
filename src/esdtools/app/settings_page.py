"""
settings_page.py

The Settings page: application-wide preferences, saved between sessions
(see app_settings.py).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QSpinBox,
    QVBoxLayout, QWidget,
)

from esdtools.app import app_settings as prefs
from esdtools.tools.theme_builder.link import ThemePicker
from esdtools.core import data_model as dm
from esdtools.ui import fonts
from esdtools.ui import theme as T
from esdtools.ui.widgets import (
    Card, DangerButton, GhostButton, SectionTitle, SegmentedControl, Switch, fit_fields,
    icon_label, make_dark,
)

#: The gap between buttons side by side, so each reads as one of its own.
BUTTON_GAP = 6
ROW_GAP = 10

FIELD_CMAPS = ("viridis", "magma", "plasma", "cividis", "turbo", "RdBu_r", "coolwarm",
               "Spectral_r", "BrBG", "PuOr", "Blues", "Reds")


class SettingsPage(QWidget):
    """Preferences. Emits `changed(key, value)` whenever one is set."""

    changed = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading = True
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        body.setObjectName("PageBody")
        self.col = QVBoxLayout(body)
        self.col.setContentsMargins(16, 12, 18, 12)
        self.col.setSpacing(10)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self._controls = {}

        header = Card()
        hl = QHBoxLayout(header)
        hl.setContentsMargins(18, 12, 12, 12)
        hl.setSpacing(12)
        hl.addWidget(icon_label("settings", T.TEXT, 28))
        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        hl.addWidget(title)
        note = QLabel("Saved as you go. Kept for next time if Remember settings is on.")
        note.setObjectName("Muted")
        hl.addWidget(note)
        hl.addStretch()
        reset = DangerButton("Restore defaults", "trash")
        reset.setToolTip("Every preference here back to its default (the theme stays)")
        reset.clicked.connect(self._reset)
        hl.addWidget(reset)
        self.col.addWidget(header)

        # -- session --------------------------------------------------------------
        grid = self._card("book", "Session")
        sw = Switch(False)
        sw.toggled.connect(lambda on: self._set("remember_settings", bool(on)))
        self._row(grid, "Remember settings", sw,
                  "Off: this page starts from its defaults each time. On: kept for next "
                  "time. (This switch and the theme are always kept.)")
        self._controls["remember_settings"] = sw
        sw = Switch(True)
        sw.toggled.connect(lambda on: self._set("private_paths", bool(on)))
        self._row(grid, "Private paths", sw,
                  "Saved plots, scripts and notebooks name data files relative to "
                  "themselves (or ~/...): your name and folders aren't shared.")
        self._controls["private_paths"] = sw
        sw = Switch(True)
        sw.toggled.connect(lambda on: self._set("problem_log", bool(on)))
        self._row(grid, "Problem log", sw,
                  "Keep a log of what went wrong, on this computer only, for About › "
                  "Report a problem….")
        self._controls["problem_log"] = sw
        sw = Switch(True)
        sw.toggled.connect(self._on_tooltips)
        self._row(grid, "Show tooltips", sw,
                  "The notes shown when the pointer rests on a control.")
        self._controls["tooltips"] = sw

        # -- appearance ---------------------------------------------------------
        grid = self._card("palette", "Appearance")
        from esdtools.tools.theme_builder.link import ThemeBuilderLink, ThemePicker
        box = ThemePicker(prefs.get("ui_theme"))
        box.changed.connect(self._on_theme)
        self._row(grid, "Interface theme", box,
                  "The colors of windows, sidebar and controls. Used from the next start.")
        self._controls["ui_theme"] = box
        self.theme_note = QLabel("")
        self.theme_note.setObjectName("Muted")
        self.theme_note.setWordWrap(True)
        # Theme Builder in the Studios' navy, Restart now in red: at the left,
        # under the theme they go with.
        builder = make_dark(GhostButton("Theme Builder"), "palette")
        builder.setFixedHeight(T.CTRL_H)
        builder.setToolTip("Make a theme of your own, light and dark")
        restart = DangerButton("Restart now")
        restart.setToolTip("Restart with the new theme; your plot comes back as it is")
        restart.clicked.connect(self._restart)
        self.theme_link = ThemeBuilderLink(self)
        self.theme_link.chosen.connect(self._on_built_theme)
        self.theme_link.message.connect(self.theme_note.setText)
        box.message.connect(self.theme_note.setText)
        builder.clicked.connect(self.open_theme_builder)
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(BUTTON_GAP)
        line.addWidget(builder)
        line.addWidget(restart)
        line.addSpacing(ROW_GAP)
        line.addWidget(self.theme_note, 1)
        holder = QWidget()
        holder.setLayout(line)
        grid.addWidget(holder, grid.rowCount(), 1, 1, 2)
        from esdtools.ui import zoom
        box = QComboBox()
        for percent in zoom.ZOOM_STEPS:
            box.addItem(zoom.label(percent) + ("  (default)" if percent == zoom.DEFAULT else ""),
                        percent)
        box.setFixedHeight(T.CTRL_H)
        box.setMinimumWidth(140)
        box.currentIndexChanged.connect(
            lambda _i, b=box: self._set("ui_zoom", int(b.currentData() or zoom.DEFAULT)))
        self._row(grid, "Interface zoom", box,
                  "Everything larger or smaller. Ctrl/⌘ + and − anywhere, Ctrl/⌘ 0 for "
                  "100 %. Used from the next start.")
        self._controls["ui_zoom"] = box

        # -- studios ------------------------------------------------------------
        grid = self._card("map", "Studios")
        self._seg(grid, "studios_open", "Studios open",
                  {"window": "In this window", "separate": "In its own window"},
                  "Colormap Studio, Projection Studio, Theme Builder and Climate Analysis: "
                  "a page here, or a program of their own.")
        self._seg(grid, "colormap_studio_surface", "Colormap Studio",
                  {"dark": "Dark", "theme": "Follow theme"},
                  "Dark gives colormaps the most contrast; Follow theme matches the other "
                  "apps (a softened light page, navy sidebar, outlined colors). Used from "
                  "the next start.")

        # -- map --------------------------------------------------------------
        grid = self._card("map", "Map")
        self._seg(grid, "map_style", "Background",
                  {"auto": "Auto", "dark": "Dark", "light": "Light"},
                  "The figure's colors (Auto follows the system). Applies now.")
        self._seg(grid, "map_background", "Fill",
                  {"none": "None", "fill": "Solid", "relief": "Relief"},
                  "What is under the data on a new map.")
        self._seg(grid, "map_detail", "Detail",
                  {"110m": "Low", "50m": "Medium", "10m": "High"},
                  "Coastlines and borders (Natural Earth). Low is fastest.")
        family = QComboBox()
        family.addItem("Default (matplotlib's)", "")
        for name in fonts.families():
            family.addItem(name, name)
        family.setMaxVisibleItems(20)
        family.setFixedHeight(T.CTRL_H)
        family.setMinimumWidth(220)
        family.currentIndexChanged.connect(
            lambda _i, b=family: self._set("font_family", b.currentData() or ""))
        self._row(grid, "Figure font", family,
                  "Every text in the figure (a colorbar label can have its own).")
        self._controls["font_family"] = family

        # -- layers -------------------------------------------------------------
        grid = self._card("layers", "Layers")
        box = QComboBox()
        box.addItems(FIELD_CMAPS)
        box.setFixedHeight(T.CTRL_H)
        box.setMinimumWidth(180)
        box.currentTextChanged.connect(lambda v: self._set("field_cmap", v))
        self._row(grid, "Colormap", box, "What a new filled or gridded layer starts with.")
        self._controls["field_cmap"] = box
        self._seg(grid, "vector_style", "Vectors as", dict(dm.VECTOR_STYLES),
                  "How a new vector layer is drawn.")
        sw = Switch(True)
        sw.toggled.connect(lambda on: self._set("vector_correct", bool(on)))
        self._row(grid, "Correct directions", sw,
                  "Turn east/north components into the map's frame, so arrows point the "
                  "right way away from the equator.")
        self._controls["vector_correct"] = sw
        self._seg(grid, "time_align", "Line up time",
                  {"hold": "Hold", "interp": "Interpolate", "step": "Step by step"},
                  "Layers at different time steps. Hold: each shows its latest step "
                  "(real data). Interpolate: a blend in between. Step by step: the same "
                  "number of steps each.")

        # -- controls -------------------------------------------------------------
        grid = self._card("chevron_down", "Scrolling")
        sw = Switch(True)
        sw.toggled.connect(lambda on: self._set("wheel_guard", bool(on)))
        self._row(grid, "Protect controls", sw,
                  "Scrolling moves the panel; a box under the pointer takes the scroll "
                  "only once clicked, or after the delay below.")
        self._controls["wheel_guard"] = sw
        spin = QSpinBox()
        spin.setRange(0, 5000)
        spin.setSingleStep(100)
        spin.setSuffix(" ms")
        spin.setFixedHeight(T.CTRL_H)
        spin.setFixedWidth(140)
        spin.valueChanged.connect(lambda v: self._set("wheel_delay_ms", int(v)))
        self._row(grid, "Rest delay", spin, "How long the pointer rests first.")
        self._controls["wheel_delay_ms"] = spin

        # -- window ---------------------------------------------------------------
        grid = self._card("chart", "Plot page")
        self._seg(grid, "plot_size", "Figure size", {"auto": "Automatic", "fixed": "Fixed"},
                  "Automatic fills the page; Fixed uses the size below (in screen pixels).")
        size_row = QWidget()
        sl = QHBoxLayout(size_row)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(8)
        for key, text in (("plot_width", "Width"), ("plot_height", "Height")):
            spin = QSpinBox()
            spin.setRange(200, 8000)
            spin.setSingleStep(50)
            spin.setSuffix(" px")
            spin.setKeyboardTracking(False)
            spin.setFixedHeight(T.CTRL_H)
            spin.setFixedWidth(120)
            spin.valueChanged.connect(lambda v, k=key: self._set(k, int(v)))
            sl.addWidget(QLabel(text))
            sl.addWidget(spin)
            self._controls[key] = spin
        sl.addStretch()
        self._row(grid, "Fixed size", size_row, "Used when Figure size is Fixed.")
        self._seg(grid, "cards", "Cards", {"open": "Open", "fold": "Foldable"},
                  "The boxes on the Map, Overlays, Figure and layer tabs. Foldable: click "
                  "a box's heading to fold it to one line (Fold all at the top of each "
                  "tab).")
        sw = Switch(False)
        sw.toggled.connect(lambda on: self._set("collapse_on_plot", bool(on)))
        self._row(grid, "Fold the sidebar", sw,
                  "Fold the sidebar away when the Plot page opens (« does it by hand).")
        self._controls["collapse_on_plot"] = sw
        sw = Switch(True)
        sw.toggled.connect(lambda on: self._set("map_mean", bool(on)))
        self._row(grid, "Area mean under the map", sw,
                  "The area-weighted mean of the top layer over the view, and how much of "
                  "the area its significance dots cover (in the layer list under the map).")
        self._controls["map_mean"] = sw
        sw = Switch(True)
        sw.toggled.connect(lambda on: self._set("tidy_units", bool(on)))
        self._row(grid, "Tidy units", sw,
                  "Units shown as m/s, W/m², °C rather than m s-1, W m-2, degC. The data "
                  "isn't changed.")
        self._controls["tidy_units"] = sw
        self._seg(grid, "unit_brackets", "Units in",
                  {"parens": "Parentheses (m/s)", "brackets": "Brackets [m/s]"},
                  "How units follow a name in colorbar and axis labels.")
        sw = Switch(True)
        sw.toggled.connect(lambda on: self._set("save_full", bool(on)))
        self._row(grid, "Save every point", sw,
                  "Saved figures use all the data, whatever the screen's Detail. (Format "
                  "and size are set in the Save figure window.)")
        self._controls["save_full"] = sw

        # -- speed -------------------------------------------------------------------
        grid = self._card("clock", "Speed")
        sw = Switch(True)
        sw.toggled.connect(lambda on: self._set("layered_redraw", bool(on)))
        self._row(grid, "Redraw only what changed", sw,
                  "Restyling one layer redraws only that layer. Turn off if something "
                  "ever looks out of step.")
        self._controls["layered_redraw"] = sw
        sw = Switch(False)
        sw.toggled.connect(lambda on: self._set("screen_fine", bool(on)))
        self._row(grid, "Finer detail on screen", sw,
                  "Retina screens: more points per pixel; slower, rarely visible.")
        self._controls["screen_fine"] = sw
        sw = Switch(True)
        sw.toggled.connect(lambda on: self._set("read_ahead", bool(on)))
        self._row(grid, "Read ahead", sw,
                  "While you step through time or play, the next few steps are read in "
                  "the background, so they show at once. Uses some memory. Turn off for "
                  "very large fields.")
        self._controls["read_ahead"] = sw
        sw = Switch(True)
        sw.toggled.connect(lambda on: self._set("read_in_pieces", bool(on)))
        self._row(grid, "Read big files in pieces", sw,
                  "Files of 1 GB or more, and web data, read a few timesteps at a time "
                  "with dask (if installed).")
        self._controls["read_in_pieces"] = sw
        sw = Switch(True)
        sw.toggled.connect(lambda on: self._set("hdf5_file_locking", bool(on)))
        self._row(grid, "Lock files while reading", sw,
                  "HDF5's file locking. Turn off when files on a network drive or an SSHFS "
                  "mount won't open (\u201cunable to lock file\u201d).")
        self._controls["hdf5_file_locking"] = sw
        sw = Switch(False)
        sw.toggled.connect(lambda on: self._set("timing_log", bool(on)))
        self._row(grid, "Timing log", sw,
                  "Write how long each step takes to the terminal and "
                  "~/PlotStudio-timing.log.")
        self._controls["timing_log"] = sw
        sw = Switch(False)
        sw.toggled.connect(lambda on: self._set("show_resources", bool(on)))
        self._row(grid, "CPU and memory", sw,
                  "Show how much CPU and memory Plot Studio uses, under the map "
                  "on the Plot page.")
        self._controls["show_resources"] = sw

        self.col.addStretch()
        self._loading = False
        self.load()
        fit_fields(self)

    # ----------------------------------------------------------------------
    def _card(self, icon_name: str, title: str) -> QGridLayout:
        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(T.CARD_PAD, 10, T.CARD_PAD, 10)
        lay.setSpacing(6)
        lay.addWidget(SectionTitle(icon_name, title))
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        grid.setColumnMinimumWidth(0, 150)
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)
        self.col.addWidget(card)
        return grid

    def _row(self, grid: QGridLayout, text: str, widget: QWidget, tip: str = ""):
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

    def _seg(self, grid, key: str, text: str, options, tip: str = ""):
        seg = SegmentedControl(options, spacing=BUTTON_GAP)
        seg.changed.connect(lambda v, k=key: self._set(k, v))
        self._row(grid, text, seg, tip)
        self._controls[key] = seg

    def _on_tooltips(self, on: bool):
        """Settings > Show tooltips (ui/tooltips.py reads the preference)."""
        self._set("tooltips", bool(on))
        if not on:
            from PySide6.QtWidgets import QToolTip
            QToolTip.hideText()

    def _on_theme(self, key: str):
        if self._loading:
            return
        self._set("ui_theme", key)
        same = key == T.CURRENT_THEME
        self.theme_note.setText("" if same else
                                f"{T.THEMES[key][0]} is used from the next start "
                                "(or Restart now).")

    def open_theme_builder(self):
        """Theme Builder: a page of this window (like Colormap Studio), or its
        own window (Settings > Studios open: In their own window)."""
        from esdtools.tools import registry
        from esdtools.tools.studio_link import in_window
        current = self._controls["ui_theme"].currentData() or T.CURRENT_THEME
        if in_window() and registry.show("theme_builder", payload={"theme": current},
                                         reply=self._theme_reply, back="settings"):
            return
        self.theme_link.launch(current)

    def _theme_reply(self, data, _context=None):
        """Theme Builder's Apply (in this window)."""
        from esdtools.ui import theme as TT
        key = str((data or {}).get("theme") or "")
        TT.load_user_themes()
        if key not in TT.THEMES:
            return
        self._on_built_theme(key)
        self.theme_note.setText(f"{TT.THEMES[key][0]} is installed and chosen: it is used "
                                "from the next start (Restart now keeps your plot).")
        if (data or {}).get("restart"):
            self._restart()

    def _on_built_theme(self, key: str):
        """Theme Builder's "Use this theme": list it, and show it chosen."""
        self._loading = True
        try:
            self._controls["ui_theme"].refresh(key)
        finally:
            self._loading = False

    def _restart(self):
        """Start Plot Studio again with the plot as it is (the window's
        restart_keeping_plot), then close this one."""
        from esdtools.tools import registry
        window = registry.host() or self.window()
        restart = getattr(window, "restart_keeping_plot", None)
        if callable(restart):
            restart()
            return
        import sys

        from PySide6.QtCore import QProcess
        from PySide6.QtWidgets import QApplication
        if QProcess.startDetached(sys.executable, sys.argv):
            QApplication.instance().closeAllWindows()
            QApplication.instance().quit()

    def _set(self, key: str, value):
        if self._loading:
            return
        prefs.put(key, value)
        self.changed.emit(key, value)

    def load(self):
        """Show the saved values."""
        self._loading = True
        try:
            for key, w in self._controls.items():
                value = prefs.get(key)
                if isinstance(w, SegmentedControl):
                    w.set_value(str(value))
                elif isinstance(w, Switch):
                    w.setChecked(bool(value))
                elif isinstance(w, ThemePicker):
                    w.set_value(str(value))
                elif isinstance(w, QComboBox):
                    i = w.findData(value) if key in ("font_family", "ui_theme", "ui_zoom") \
                        else w.findText(str(value))
                    w.setCurrentIndex(max(0, i))
                elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                    w.setValue(value)
        finally:
            self._loading = False

    def show_value(self, key: str, value):
        """Something else changed a preference (the Map tab's Style)."""
        w = self._controls.get(key)
        if isinstance(w, SegmentedControl):
            w.set_value(str(value))

    def _reset(self):
        prefs.reset_all()
        self.load()
        for key in prefs.DEFAULTS:
            self.changed.emit(key, prefs.get(key))
