"""
plot_page.py

The Plot page: a map workspace (tools/map_workspace: the interactive map,
the Map and Overlays tabs, undo, save figure, the map's code) with
the data on it. What this page adds:

* the data layers, read on a worker thread, each with its own settings tab
  (layer_panel.py), and the Figure tab for Sections, Hovmöllers and lines;
* the top of the deck: which layers are shown, and how much detail;
* the time bar: stepping through time, playing, holding the colors, saving
  each frame;
* Load… and Export ▾ (the whole plot as a .pstudio file or a Python script,
  and the map's own code), and Back to layers;
* Colormap Studio for a layer's colormap (studio_link.py), and "Open this
  map in Projection Studio" (the map on its own, in that app).
"""
from __future__ import annotations

import copy
import html
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QGridLayout, QSizePolicy, QVBoxLayout,
)

from esdtools.app import app_settings as prefs
from esdtools.core import data_model as dm
from esdtools.core import map_bridge as mb
from esdtools.core import timeline
from esdtools.render import map_render
from esdtools.tools.map_workspace.workspace import (  # noqa: F401  (elide: tests)
    PS, SHOW_COLS, BackgroundJobs, DeckButton, MapWorkspace, _deck_field_qss, _menu_qss,
    elide,
)
from esdtools.tools.plotter import read_ahead
from esdtools.tools.studio_link import StudioLink
from esdtools.ui import theme as CT  # noqa: F401
# Every helper of the page's, here too as before (from ... import keeps working).
from esdtools.tools.plotter.plot_common import (
    LAYER_INFO_FONT_PX, LAYER_INFO_LINES, LAYER_INFO_LINE_H, LEVELLED, _tint, _works_out,
    export_menu,
)
from esdtools.tools.plotter.plot_series import SeriesPart
from esdtools.tools.plotter.plot_held import HeldPart
from esdtools.tools.plotter.plot_time import TimePart
from esdtools.tools.plotter.plot_text import FigureTextPart
from esdtools.tools.plotter.plot_panels import PanelPart


class PlotPage(SeriesPart, HeldPart, TimePart, FigureTextPart, PanelPart, MapWorkspace):
    PAGE_TITLE = "Plot"
    HAS_LAYERS = True
    STUDIO_BUTTON = True
    backRequested = Signal()
    #: A layer tab's Delete layer: the window deletes that layer (asking).
    layerDeleteRequested = Signal(object)
    #: A layer's vector style changed here; the Load Data form should follow.
    layerStyleChanged = Signal(int)
    #: "Load…" / "Export ▾" (the window owns the layers, so it does these).
    openStateRequested = Signal(str)       # "pstudio" or "py"
    saveStateRequested = Signal(str)
    #: "＋ Add to figure": keep this plot as a panel of the Multi-panel page.
    addToFigureRequested = Signal()
    #: "Open in Climate Analysis…" in the region series: (layer index, (box, name)).
    analysisRegionRequested = Signal(int, object)
    #: "Make a series…": this plot as the template of a series of figures
    #: (each month, season, step, file or level; core/series.py).
    makeSeriesRequested = Signal()
    #: "⟳ Update panel": put this plot back in place of the panel it was
    #: opened from (Multi-panel page, Open on the Plot page); and "✕": stop.
    updatePanelRequested = Signal()
    stopEditingRequested = Signal()
    #: Overlays › a Line › "Section along this line": its points [[lon, lat], ...].
    sectionAlongRequested = Signal(object)
    #: The time bar moved the layers in time: the Load Data forms should follow.
    timeChanged = Signal()
    #: Detail (thin, stride) changed here from the Show box; the Load Data
    #: page's own Detail controls, wired to the same setting, should follow.
    detailChanged = Signal(bool, int)

    # ======================================================================
    # Building (the workspace's hooks)
    # ======================================================================
    def _init_state(self):
        self._layers: List[dm.LayerSpec] = []
        self._store: Optional[dm.DatasetStore] = None
        self._data: List[map_render.LayerData] = []
        self._panels: List[Any] = []
        #: "Seen as" (the Colormap cards): how the figure is shown on screen.
        self._vision = ("normal", 1.0)
        self._chips: Dict[int, Any] = {}      # layer index -> its on/off chip
        #: Layers already read, by what they read (map_render.prepare_layers).
        self._prepared: Dict[str, map_render.LayerData] = {}
        #: The next time steps, read while this one is shown (_read_ahead;
        #: Settings › Speed › Read ahead).
        self.ahead = read_ahead.ReadAhead()
        self._last_step = 0
        #: Reading data and writing scripts, off the GUI thread.
        self.jobs = BackgroundJobs(self)
        self._read_seq = 0
        self._read_pending = False
        #: Stepping through time (the time bar): colors held, by layer.
        self._hold = True
        self._held: Dict[Tuple[int, str], Tuple[float, float]] = {}
        #: Arrow layers with "Lock across time steps": the scale and
        #: reference length held (same keys as _held), and those last drawn.
        self._held_vec: Dict[Tuple[int, str], Dict[str, float]] = {}
        self._vec_seen: Dict[int, Dict[str, float]] = {}
        self._autosave = False
        self._save_this_frame = False
        self._queued_steps = 0
        #: Detail: fit to the view, and every N-th point.
        self._thin = True
        self._stride = 1
        self._all_btn = self._none_btn = None
        self.time_bar = None
        self.figure_panel = None
        self._kind = "map"

    def _topbar_actions(self, bar: QHBoxLayout, C) -> None:
        load_btn = C.ghost_button("Load", lambda: self.openStateRequested.emit(""),
                                  "Load a saved plot: a Plot Studio plot (.pstudio), or a "
                                  "Python script or notebook (read for the plot it makes)")
        # One Export menu: the whole plot, in either format, and the map's own code.
        export_btn = C.ghost_button("Export  ▾", None,
                                    "Export the whole plot (layers, map, figure) as a "
                                    "Plot Studio plot (.pstudio), a Python script or a "
                                    "Jupyter notebook (simple, for learning, or using ESD "
                                    "tools: the exact plot), or the map on its own as code; "
                                    "Load… reads a .pstudio or a script using ESD tools back")
        export_btn.setMenu(export_menu(export_btn, self.saveStateRequested.emit, self))
        export_btn.setStyleSheet(export_btn.styleSheet()
                                 + "QPushButton::menu-indicator { image: none; width: 0; }")
        # Back to layers: last, and in the sidebar's dark colors, as a way
        # to another page (as Go to Plot is), so it stands apart.
        back = C.dark_button("‹  Back to layers", lambda: self.backRequested.emit(),
                                "Go back to the Load Data page")
        add_btn = C.ghost_button("＋ Add to figure", lambda: self.addToFigureRequested.emit(),
                                 "Keep this plot as a panel of a multi-panel figure (the "
                                 "Multi-panel page): its data, map, titles and colors as they are "
                                 "now, drawn again when the figure is made")
        series_btn = C.ghost_button("Make a series", lambda: self.makeSeriesRequested.emit(),
                                    "Make many figures from this one: each month, each season "
                                    "and the annual mean, chosen time steps, other files or "
                                    "levels, all with this plot's settings, as one multi-panel "
                                    "figure or a file each")
        self.series_btn = series_btn
        # While a panel of the multi-panel figure is open here: update it in place.
        self.update_panel_btn = C.primary_button(
            "⟳ Update panel", lambda: self.updatePanelRequested.emit(),
            "Put this plot back in the multi-panel figure in place of the panel it was "
            "opened from: same place, same letter")
        self.stop_editing_btn = C.ghost_button(
            "✕", lambda: self.stopEditingRequested.emit(),
            "Stop editing that panel (the multi-panel figure keeps it as it was)",
            pad_x=10)
        for w in (self.update_panel_btn, self.stop_editing_btn):
            w.setVisible(False)
        # The Multi-panel page is UNDER DEVELOPMENT (core/features.py): its two
        # buttons here are hidden with it (kept, for PLOTSTUDIO_MULTIPANEL=1).
        from esdtools.core import features
        self.add_figure_btn = add_btn
        for w in (add_btn, series_btn):
            w.setVisible(features.multipanel_enabled())
        for w in (load_btn, export_btn, add_btn, series_btn, self.update_panel_btn,
                  self.stop_editing_btn, self._make_save_button(C)):
            bar.addWidget(w)
        bar.addSpacing(10)
        bar.addWidget(back)

    # -- "Seen as": the whole figure as a color-blind reader sees it ----------
    # The controls are on each filled or gridded layer's Colormap card
    # (layer_colormap.py); they all show, and change, this one setting.
    def set_vision(self, vision: str, severity: float = 1.0):
        """Show the figure as seen with `vision` (one of cvd.VISIONS) at
        `severity` (0..1): on screen only."""
        from esdtools.core import cvd
        vision = vision if vision in cvd.VISIONS else "normal"
        severity = 1.0 if vision == "normal" else float(severity)
        self._vision = (vision, severity)
        canvas = getattr(self.view, "canvas", None) if self.view is not None else None
        if canvas is not None and hasattr(canvas, "set_vision"):
            canvas.set_vision(vision, severity)
        simulated = vision != "normal"
        words = cvd.vision_name(vision, severity)
        if self.view is not None and hasattr(self.view, "set_vision_note"):
            self.view.set_vision_note(
                f"Seen as: {words} \u2014 saved figures keep the real colors" if simulated
                else "")
        for panel in self._panels:
            if hasattr(panel, "show_vision"):
                panel.show_vision(vision, severity)

    def _topbar_actions_plain(self, bar: QHBoxLayout) -> None:
        super()._topbar_actions_plain(bar)
        from esdtools.ui.widgets import GhostButton
        back = GhostButton("Back to layers", "arrow_left")
        back.clicked.connect(lambda: self.backRequested.emit())
        bar.addWidget(back)

    def _build_below_map(self, map_col: QVBoxLayout) -> None:
        if self.view is not None:
            from esdtools.app.time_bar import TimeBar
            self.time_bar = TimeBar()
            self.time_bar.stepRequested.connect(self.step_time)
            self.time_bar.jumpRequested.connect(self.jump_time)
            self.time_bar.playToggled.connect(self._on_play)
            self.time_bar.speedChanged.connect(self._on_speed)
            self.time_bar.holdToggled.connect(self._on_hold)
            self.time_bar.autosaveToggled.connect(self._on_autosave)
            self.time_bar.autosaveSetupRequested.connect(self.setup_frame_saving)
            self.time_bar.infoRequested.connect(self.show_time_info)
            self.time_bar.setVisible(False)
            map_col.addWidget(self.time_bar)
            self._play_timer = QTimer(self)
            self._play_timer.timeout.connect(self._play_tick)
            self._on_speed(self.time_bar.speed_fps())
            for keys, slot in (("Ctrl+Right", lambda: self.step_time(1)),
                               ("Ctrl+Left", lambda: self.step_time(-1)),
                               ("Ctrl+Shift+Right",
                                lambda: self.step_time(self.time_bar.step_size())),
                               ("Ctrl+Shift+Left",
                                lambda: self.step_time(-self.time_bar.step_size())),
                               ("Ctrl+P", lambda: self.time_bar.play_btn.toggle())):
                sc = QShortcut(QKeySequence(keys), self)
                sc.setContext(Qt.WidgetWithChildrenShortcut)
                sc.activated.connect(slot)
        # What each layer shows, under the map rather than in the figure.
        self.layer_info = QLabel()
        self.layer_info.setWordWrap(True)
        self.layer_info.setTextFormat(Qt.RichText)
        self.layer_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.layer_info.setStyleSheet(f"color: {PS['MUTED']}; font-size: {LAYER_INFO_FONT_PX}px;"
                                      " padding: 0 4px;")
        # More than LAYER_INFO_LINES lines: they scroll (a long list of layers
        # mustn't push the map up).
        from PySide6.QtWidgets import QScrollArea
        self.layer_info_scroll = QScrollArea()
        self.layer_info_scroll.setWidgetResizable(True)
        self.layer_info_scroll.setFrameShape(QFrame.NoFrame)
        self.layer_info_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.layer_info_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.layer_info_scroll.setWidget(self.layer_info)
        self.layer_info_scroll.setStyleSheet("QScrollArea { background: transparent; }")
        # The page's own background shows through (a viewport fills itself
        # with the window color otherwise: a grey box under the map).
        self.layer_info_scroll.viewport().setAutoFillBackground(False)
        self.layer_info.setAutoFillBackground(False)
        self.layer_info_scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        # The status line between the time bar and the layer list, so the
        # list sits at the very bottom of the window, under the map.
        status_row = getattr(self, "_status_row", None)
        if status_row is not None:
            self._build_resource_info(status_row)
            # The status line is the strip's header: its own band (a touch of
            # tint) with a thin line under it, apart from the layer list.
            strip = self.status_strip = QFrame()
            strip.setObjectName("statusStrip")
            status_row.setContentsMargins(8, 2, 8, 2)
            strip.setLayout(status_row)
            strip.setStyleSheet(
                f"QFrame#statusStrip {{ background: {_tint(PS['BG'], PS['BORDER'])};"
                f" border: none; border-bottom: 1px solid {PS['BORDER']};"
                " border-top-left-radius: 6px; border-top-right-radius: 6px; }")
            map_col.addWidget(strip)
            self._status_placed = True
        map_col.addWidget(self.layer_info_scroll)
        map_col.addSpacing(4)

    def _build_deck_top(self, lay: QVBoxLayout) -> bool:
        """The top of the deck: what is drawn (the map, the overlays, each
        ready layer, switched on or off, and how much detail)."""
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(self._deck_label(
            "SHOW LAYERS", "What is drawn. A hidden layer keeps its settings, and is left "
                           "out of saved figures too."))
        head.addStretch(1)
        self._all_btn = self._none_btn = None
        if self.S is not None:
            for text, on, tip in (("All", True, "Show the map and every layer"),
                                  ("None", False, "Hide every data layer (the map stays)")):
                btn = DeckButton(text, tip, checkable=False)
                btn.clicked.connect(lambda _=False, v=on: self.set_all_visible(v))
                head.addWidget(btn)
                if on:
                    self._all_btn = btn
                else:
                    self._none_btn = btn
            # Detail, in the same row: fit to the screen, and every N-th point.
            sep = QFrame()
            sep.setObjectName("deckrule")
            sep.setFixedSize(1, 18)
            head.addWidget(sep)
            self.thin_chip = DeckButton(
                "Fit to view", "Detail: draw only the part of each layer that is on "
                "screen, and no finer than the screen can show. Much faster when zoomed "
                "in or on fine grids; looks the same. Saved figures use every point "
                "unless the Settings page says otherwise.", checked=True)
            self.thin_chip.toggled.connect(self._on_thin)
            head.addWidget(self.thin_chip)
            head.addWidget(self._deck_label("1/", "Detail: use every N-th grid point, in "
                                                  "both directions (1/1 uses them all)",
                                            small=False))
            self.stride_field = self.S.C.FloatField(1, 1, 1000, decimals=0, width=46)
            self.stride_field.setFixedHeight(DeckButton.H)
            self.stride_field.setToolTip("Detail: use every N-th grid point, in both "
                                         "directions. 1 uses them all. Handy while trying "
                                         "settings on a big field.")
            self.stride_field.setStyleSheet(_deck_field_qss())
            self.stride_field.valueEdited.connect(self._on_stride)
            head.addWidget(self.stride_field)
        lay.addLayout(head)
        self._chip_grid = QGridLayout()
        self._chip_grid.setHorizontalSpacing(6)
        self._chip_grid.setVerticalSpacing(6)
        for c in range(SHOW_COLS):
            self._chip_grid.setColumnStretch(c, 1)     # equal columns
        lay.addLayout(self._chip_grid)
        self._show_note = QLabel()
        self._show_note.setWordWrap(True)
        self._show_note.setStyleSheet(f"color: {CT.SIDEBAR_MUTED}; font-size: 12px; "
                                      "background: transparent;")
        lay.addWidget(self._show_note)
        if self.S is not None:
            lay.addLayout(self._build_shape_row())
        return True

    # -- the figure's shape (width : height) ------------------------------------------
    #: The numbers the Shape fields start with (a usual widescreen shape).
    SHAPE_START = (16.0, 9.0)

    def _build_shape_row(self) -> QHBoxLayout:
        """SHAPE  [Auto]  W [16] : H [9]: the figure's width to height. Auto
        fills the space beside the deck; numbers give that shape (centred),
        and Save figure and movies take it too. Useful for a tall Section or
        a long Hovmöller above all, but for any figure."""
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self._deck_label(
            "ASPECT RATIO", "Width to height. Auto: the figure fills the space it has (the "
                     "boxes show the ratio that gives, in grey). Numbers "
                     "(e.g. 2 : 1): a map's figure takes that shape; a Section's, "
                     "Hovmöller's or line's plot does (its titles, axis titles and "
                     "colorbar go round it). Saved figures and movies too."))
        row.addStretch(1)
        self._aspect: Optional[Tuple[float, float]] = None
        self.shape_auto = DeckButton("Auto", "The figure fills the space it has (its shape "
                                             "follows the window)", checked=True)
        self.shape_auto.toggled.connect(self._on_shape_auto)
        row.addWidget(self.shape_auto)
        self.shape_fields = []
        for n, (start, tip) in enumerate(zip(self.SHAPE_START, ("Width", "Height"), strict=True)):
            if n:
                row.addWidget(self._deck_label(":", "", small=False))
            f = self.S.C.FloatField(start, 0.1, 100.0, decimals=None, width=52)
            f.setFixedHeight(DeckButton.H)
            f.setToolTip(f"{tip}: the figure's {tip.lower()} in proportion to its "
                         f"{'height' if n == 0 else 'width'} (any numbers: 16 : 9, 2 : 1, "
                         "1 : 1.5)")
            f.setStyleSheet(_deck_field_qss())
            f.valueEdited.connect(lambda _v: self._on_shape_numbers())
            row.addWidget(f)
            self.shape_fields.append(f)
        return row

    def _shape_numbers(self) -> Tuple[float, float]:
        if any(f.is_auto() for f in self.shape_fields):
            # Auto switched off: the shape the figure has now, to start from.
            return getattr(self, "_auto_shape", None) or self.SHAPE_START
        w, h = (float(f.value()) for f in self.shape_fields)
        return (w if w > 0 else self.SHAPE_START[0]), (h if h > 0 else self.SHAPE_START[1])

    def _show_auto_shape(self):
        """With Auto on, the boxes show (grey) the aspect ratio the figure has
        now, the space it fills: e.g. 1.62 : 1."""
        if self._aspect is not None or not getattr(self, "shape_fields", None):
            return
        canvas = getattr(self.view, "canvas", None) if self.view is not None else None
        try:
            w, h = float(canvas.width()), float(canvas.height())
        except Exception:                      # noqa: BLE001
            return
        if not (w > 0 and h > 0):
            return
        ratio = round(w / h, 2)
        self._auto_shape = (ratio, 1.0)
        for f, v in zip(self.shape_fields, self._auto_shape, strict=True):
            if not f.hasFocus():
                f.set_auto(v)

    def _on_shape_numbers(self):
        """A number typed: that shape (Auto off)."""
        self.shape_auto.set_checked_silent(False)
        self.set_aspect(self._shape_numbers())

    def _on_shape_auto(self, on: bool):
        self.set_aspect(None if on else self._shape_numbers())

    def aspect(self) -> Optional[Tuple[float, float]]:
        return getattr(self, "_aspect", None)

    def set_aspect(self, aspect, record: bool = True):
        """The figure's shape: (width, height), or None (Auto)."""
        try:
            w, h = (float(v) for v in aspect) if aspect else (0.0, 0.0)
        except (TypeError, ValueError):
            w = h = 0.0
        self._aspect = (w, h) if w > 0 and h > 0 else None
        if hasattr(self, "shape_auto"):
            self.shape_auto.set_checked_silent(self._aspect is None)
            if self._aspect is not None:
                for f, v in zip(self.shape_fields, self._aspect, strict=True):
                    f.set_value(v)
            else:
                self._show_auto_shape()
        self._apply_aspect()
        if record:
            self._push_content()

    def _apply_aspect(self):
        """A map: the figure takes the Shape (the canvas, centred). A Section,
        Hovmöller or line: the plot itself does (its box, figure_options'
        box_aspect), the canvas filling the space, so titles, axis titles
        and colorbars go round it without changing its shape."""
        a = self.aspect()
        on_map = getattr(self, "_kind", "map") == "map"
        if self.view is not None and hasattr(self.view, "set_aspect"):
            self.view.set_aspect(a[0] / a[1] if (a and on_map) else None)

    def _add_tabs_after_map(self) -> None:
        # Sections, Hovmöllers and lines: titles and axes here instead of the Map tab.
        if self.S is not None:
            from esdtools.tools.plotter.figure_panel import FigurePanel
            self.figure_panel = FigurePanel()
            self.figure_panel.changed.connect(self._push_content)
            self.figure_panel.lock_chip.toggled.connect(
                lambda on: self.set_tab_locked(self.figure_panel, bool(on)))
            self.tabs.insertTab(1, self.figure_panel, "Figure")
            self.tabs.setTabToolTip(1, "Titles and axes of a Section, Hovmöller or line")
            self.tabs.setTabVisible(1, False)

    def _finish_build(self) -> None:
        self.colormap_host = StudioLink("colormap_studio", "Colormap Studio",
                                        "colormap_plugin.py", self)
        self.colormap_host.received.connect(self._on_colormap)
        self.colormap_host.message.connect(self._flash)
        # Projection Studio, in this window (or its own): its Apply comes back here.
        self.projection_host = StudioLink("projection_studio", "Projection Studio",
                                          "projection_plugin.py", self)
        self.projection_host.received.connect(self._on_projection)
        self.projection_host.message.connect(self._flash)
        self._rebuild_chips()
        # Undo starts once there are layers to show (set_layers).

    def _on_studio_requested(self):
        self.open_projection_studio()

    def _before_draw(self) -> None:
        if self.map_panel is not None and hasattr(self.map_panel, "set_order_state"):
            self.map_panel.set_order_state(self._order_state())
        self._update_kind()
        if self.figure_panel is not None and getattr(self, "_kind", "map") != "map":
            # What "automatic" means for the grid and the vertical axis, and
            # the axes' extent (the levels Every and From give).
            self.figure_panel.set_kind(self._kind, self._shown())

    # -- plot states ------------------------------------------------------------------
    def figure_state(self) -> Dict[str, Any]:
        """Everything on this page that isn't a layer or the map, for a .pstudio file."""
        out = super().figure_state()
        fp = self.figure_panel
        out.update(thin=self._thin, stride=self._stride,
                   section=fp.section() if fp is not None else {},
                   section_titles=fp.titles() if fp is not None else {},
                   aspect=list(self.aspect()) if self.aspect() else None)
        return out

    def _apply_figure_extra(self, figure: Dict[str, Any], opts: Dict[str, Any]) -> None:
        self._thin, self._stride = opts["thin"], opts["stride"]
        if hasattr(self, "thin_chip"):
            self.thin_chip.set_checked_silent(self._thin)
            self.stride_field.set_value(self._stride)
        self.detailChanged.emit(self._thin, self._stride)
        if self.figure_panel is not None:
            self.figure_panel.set_values(figure.get("section_titles") or {},
                                         figure.get("section") or {})
        self.set_aspect(figure.get("aspect"), record=False)

    #: The top bar's reset, beside "Plot".
    RESET_WORDS = "Reset plot"

    def _delete_open_layer(self) -> None:
        """The top bar's Delete layer: the layer whose tab is open (Load
        Data's Delete layer, which asks first)."""
        panel = self.tabs.currentWidget()
        if getattr(panel, "layer", None) is not None:
            self.layerDeleteRequested.emit(panel.layer)

    def _reset_more(self) -> None:
        """Reset plot: the Figure tab and every layer's tab too."""
        from esdtools.render import map_render as mr
        if self.figure_panel is not None:
            self.figure_panel.set_values(copy.deepcopy(mr.DEFAULT_OPTIONS["titles"]),
                                         copy.deepcopy(mr.DEFAULT_OPTIONS["section"]))
            self.figure_panel.changed.emit()
        for panel in list(self._panels):
            if hasattr(panel, "reset_all"):
                panel.reset_all(ask=False)
        self.set_aspect(None, record=False)

    def _after_state_applied(self) -> None:
        self._rebuild_chips()

    def _snapshot(self) -> Dict[str, Any]:
        """What this page edits: each layer's style and visibility, the map
        and the figure options (not the data choices on Load Data)."""
        snap = super()._snapshot()
        snap["layers"] = [{"settings": copy.deepcopy(layer.settings),
                           "vector_style": layer.vector_style,
                           "visible": layer.visible} for layer in self._layers]
        return snap

    def _restore_extra(self, snap: Dict[str, Any]) -> None:
        for layer, saved in zip(self._layers, snap.get("layers", []), strict=False):
            layer.settings.clear()
            layer.settings.update(copy.deepcopy(saved["settings"]))
            layer.vector_style = saved["vector_style"]
            layer.visible = saved["visible"]
        for panel in self._panels:
            panel.reload()
            self._on_layer_settings(panel)
            self._on_layer_style(panel)
        self._retitle_tabs()

    # ----------------------------------------------------------------------
    # CPU and memory (Settings): on the status line, left of "drawn in"
    # ----------------------------------------------------------------------
    RESOURCE_MS = 2000                         # how often the readout updates

    def _build_resource_info(self, status_row) -> None:
        self.resource_info = QLabel()
        self.resource_info.setStyleSheet(f"color: {PS['FAINT']}; font-size: 12px;")
        self.resource_info.setToolTip(
            "How much of the computer Plot Studio is using: its share of all the "
            "CPU, and its memory (with the map's drawing processes). Settings > CPU "
            "and memory turns this off.")
        try:
            at = status_row.indexOf(self.render_info)
            status_row.insertWidget(max(0, at), self.resource_info)
            status_row.insertSpacing(max(0, at) + 1, 16)
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            status_row.addWidget(self.resource_info)
        self._resource_timer = QTimer(self)
        self._resource_timer.setInterval(self.RESOURCE_MS)
        self._resource_timer.timeout.connect(self._show_resources)
        self._set_resources(bool(prefs.get("show_resources")))

    def _set_resources(self, on: bool) -> None:
        self.resource_info.setVisible(on)
        if on:
            self._show_resources()
            self._resource_timer.start()
        else:
            self._resource_timer.stop()
            self.resource_info.setText("")

    def _show_resources(self) -> None:
        if not self.isVisible() and self.resource_info.text():
            return                             # (another page is showing)
        from esdtools.core import resources
        try:
            self.resource_info.setText(resources.text())
        except Exception:                      # noqa: BLE001 - never in the way
            self.resource_info.setText("")

    def open_legend_settings(self):
        """A layer's Legend card ⚙: the Overlays tab's legend settings in a window."""
        if self.overlay_panel is not None and hasattr(self.overlay_panel, "open_legend_dialog"):
            return self.overlay_panel.open_legend_dialog(self)
        return None

    def _legend_rows(self):
        """Overlays › Legend's label boxes: (layer index, "Layer 1 (tas filled)",
        its Legend label) for each layer tab."""
        rows = []
        for panel in getattr(self, "_panels", []) or []:
            layer = panel.layer
            if layer not in self._layers or not hasattr(panel, "set_legend_label"):
                continue
            what = " ".join(w for w in (layer.variable or "", panel.kind or "") if w)
            name = f"{layer.name} ({what})" if what else layer.name
            rows.append((self._layers.index(layer), name,
                         str(layer.settings.get("legend_label") or "")))
        return rows

    def _refresh_legend_rows(self):
        op = getattr(self, "overlay_panel", None)
        if op is not None and hasattr(op, "set_legend_layers"):
            op.set_legend_layers(self._legend_rows(), self._on_legend_box)

    def _on_legend_box(self, index: int, text: str):
        """A label typed in Overlays › Legend: the layer's own (its tab's box too)."""
        for panel in self._panels:
            if 0 <= index < len(self._layers) and panel.layer is self._layers[index]:
                if str(panel.layer.settings.get("legend_label") or "") != text:
                    panel.set_legend_label(text)
                return

    def _on_legend_show(self, on: bool):
        """A layer's Legend card › Show: the same as Overlays › Legend › Show."""
        op = self.overlay_panel
        if op is not None and hasattr(op, "_set_legend"):
            op._set_legend("show", "auto" if on else "off")
            self._sync_legend_show()

    def _sync_legend_show(self):
        """Every layer's Legend card › Show as the legend is (shown or not)."""
        op = getattr(self, "overlay_panel", None)
        on = bool(op is not None and hasattr(op, "legend")
                  and op.legend().get("show", "off") != "off")
        for panel in getattr(self, "_panels", []) or []:
            if hasattr(panel, "show_legend_state"):
                panel.show_legend_state(on)

    def _on_legend_label(self):
        """A layer was given a Legend label: the legend is shown (Overlays ›
        Legend › Show), if it was off."""
        op = self.overlay_panel
        if op is not None and hasattr(op, "show_legend_on") and op.show_legend_on():
            self._flash("Legend switched on (Overlays › Legend › Show).")

    def apply_preference(self, key: str, value):
        if key == "show_resources":
            if getattr(self, "resource_info", None) is not None:
                self._set_resources(bool(value))
            return
        if key == "time_align":
            self._update_time_bar()
            return
        if key == "read_ahead":
            if not value:
                self._stop_reading_ahead()
            return
        super().apply_preference(key, value)

    def shutdown(self):
        self.colormap_host.shutdown()
        self.projection_host.shutdown()
        super().shutdown()

    # ======================================================================
    # Detail
    # ======================================================================
    def _on_thin(self, on: bool):
        self._thin = bool(on)
        self._update_subtitle()
        self._push_content()
        self.detailChanged.emit(self._thin, self._stride)

    def _on_stride(self, value: float):
        self._stride = max(1, int(round(value)))
        self._update_subtitle()
        self._push_content()
        self.detailChanged.emit(self._thin, self._stride)

    def detail(self) -> Tuple[bool, int]:
        return self._thin, self._stride

    def set_detail(self, thin: bool, stride: int):
        """Detail set from the Load Data page: follow it here too."""
        self._thin, self._stride = bool(thin), max(1, int(stride))
        if hasattr(self, "thin_chip"):
            self.thin_chip.set_checked_silent(self._thin)
            self.stride_field.set_value(self._stride)
        self._update_subtitle()
        self._push_content()

    def _rebuild_chips(self):
        while self._chip_grid.count():
            item = self._chip_grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._chips = {}
        self._map_chip = None
        ready = [d.index for d in self._data]
        if self.S is not None:
            # "Map" (coastlines, borders, fills, gridlines) only on a map: a
            # Section, Hovmöller or line has none of them, so no chip there.
            on_map = getattr(self, "_kind", "map") == "map"
            first = 1 if on_map else 0
            if on_map:
                self._map_chip = DeckButton("Map", "Coastlines, borders, fills and gridlines. "
                                                   "Off leaves just the data (in the map's "
                                                   "frame).", checked=self._show_map)
                self._map_chip.toggled.connect(self.set_map_visible)
                self._even(self._map_chip, "Map")
                self._hook_deck_menu(self._map_chip, self.map_panel)
                self._map_chip.set_hidden(not self._show_map)
                self._chip_grid.addWidget(self._map_chip, 0, 0)
            self._overlays_chip = DeckButton(
                "Overlays", "Markers, text, arrows and shapes from the Overlays tab. Off "
                "keeps them (and their settings) but leaves them out of the map and saved "
                "figures.", checked=self._show_overlays)
            self._overlays_chip.toggled.connect(self.set_overlays_visible)
            self._even(self._overlays_chip, "Overlays")
            self._hook_deck_menu(self._overlays_chip, self.overlay_panel)
            self._overlays_chip.set_hidden(not self._show_overlays)
            self._chip_grid.addWidget(self._overlays_chip, 0, first)
            for n, index in enumerate(ready, start=first + 1):
                layer = self._layers[index]
                chip = DeckButton(layer.name, f"Show or hide {layer.name}: {layer.summary()}",
                                  checked=layer.visible)
                chip.toggled.connect(lambda on, i=index: self.set_layer_visible(i, on))
                self._even(chip, layer.name)
                chip.set_hidden(not layer.visible)
                self._hook_deck_menu(chip, next(
                    (p for p in self._panels if p.layer is layer), None))
                self._chip_grid.addWidget(chip, n // SHOW_COLS, n % SHOW_COLS)
                self._chips[index] = chip
        waiting = len([layer for layer in self._layers if not layer.is_empty()]) - len(ready)
        if not ready:
            note = ("No data yet: this is the map on its own. Set it up here, and add "
                    "layers on the Load Data page whenever you're ready.")
        elif waiting > 0:
            note = (f"{waiting} layer{'s' if waiting != 1 else ''} not ready yet "
                    "(see Load Data), so not listed.")
        else:
            note = ""
        self._show_note.setText(note)
        self._show_note.setVisible(bool(note))
        for btn in (self._all_btn, self._none_btn):
            if btn is not None:
                btn.setVisible(len(ready) > 0)
        self._sync_show_buttons()

    def _sync_show_buttons(self):
        """"All" lights up when everything is shown (the map, the overlays
        and every layer), "None" when every data layer is hidden."""
        layers = [self._layers[i] for i in self._chips if i < len(self._layers)]
        all_on = bool(layers) and all(layer.visible for layer in layers) \
            and (self._show_map or getattr(self, "_map_chip", None) is None) and self._show_overlays
        none_on = bool(layers) and not any(layer.visible for layer in layers)
        for btn, lit in ((self._all_btn, all_on), (self._none_btn, none_on)):
            if btn is not None:
                btn._restyle(lit)
                btn.lit = lit

    def set_map_visible(self, on: bool):
        super().set_map_visible(on)
        self._sync_show_buttons()

    def set_overlays_visible(self, on: bool):
        super().set_overlays_visible(on)
        self._sync_show_buttons()

    # ======================================================================
    # Showing and hiding
    # ======================================================================
    def set_layer_visible(self, index: int, on: bool):
        if not 0 <= index < len(self._layers):
            return
        self._layers[index].visible = bool(on)
        chip = self._chips.get(index)
        if chip is not None:
            chip.set_checked_silent(bool(on))
        if on and self._store is not None and self._needs_reading(index):
            # Kept while hidden: read now, at the step shown (the others are
            # read already, so only this one is).
            self.set_layers(self._layers, self._store)
        self._retitle_tabs()
        self._update_subtitle()
        self._push_content()
        self._refresh_cvd()                    # contour lines shown or hidden
        self._sync_show_buttons()

    # -- renaming a layer (a right-click on its button) ---------------------------------
    def _deck_menu_items(self, menu, panel) -> None:
        layer = getattr(panel, "layer", None)
        index = next((k for k, other in enumerate(self._layers) if other is layer), None)
        if index is None:
            return
        act = menu.addAction("Rename…")
        act.setToolTip("Give this layer a name of its own: its buttons here and its "
                       "entry on Load Data change with it")
        act.triggered.connect(lambda _c=False, i=index: self.ask_rename(i))
        menu.addSeparator()

    def ask_rename(self, index: int) -> None:
        """Rename… (a layer's Show layers or Settings for button): ask for
        the name (again, with the reason, while it can't be used)."""
        from PySide6.QtWidgets import QInputDialog
        text = self._layers[index].name if 0 <= index < len(self._layers) else ""
        note = ""
        while 0 <= index < len(self._layers):
            text, ok = QInputDialog.getText(self, "Rename layer",
                                            (note + "\n\n" if note else "") + "Layer name:",
                                            text=text)
            if not ok:
                return
            note = self.rename_layer(index, text)
            if not note:
                return

    #: The window's rename (app/pages.py sets it), so Load Data follows; on
    #: its own the page renames the layer itself.
    renamer = None

    def rename_layer(self, index: int, name: str) -> str:
        """Name the layer at `index` `name` (spaces tidied). Returns why not
        ("" when done): no name, or another layer's. "Layer 3" and the like
        make it automatically named again (renumbered with the others)."""
        if callable(self.renamer):
            return self.renamer(index, name)
        why = dm.rename_problem(self._layers, index, name)
        if why:
            return why
        if dm.AUTO_NAME.match(name):
            dm.rename_layers(self._layers, {index: f"Layer {index + 1}"}, by_hand=False)
            self._layers[index].auto_named = True
        else:
            dm.rename_layers(self._layers, {index: " ".join(name.split())})
        self.layer_renamed(index)
        return ""

    def layer_renamed(self, index: int) -> None:
        """A layer has a new name (renamed here or on Load Data): its Show
        layers and Settings for buttons, tips and Reset / Delete words follow."""
        if self.S is None:
            return
        self._rebuild_chips()
        for panel in self._panels:
            at = self.tabs.indexOf(panel)
            if at >= 0:
                self.tabs.setTabToolTip(at, f"Settings for {panel.layer.name}: "
                                            f"{panel.layer.summary()}")
        self._retitle_tabs()
        self.update_tab_reset()
        self._update_subtitle()
        self._push_content()

    def set_all_visible(self, on: bool):
        for index, chip in self._chips.items():
            self._layers[index].visible = bool(on)
            chip.set_checked_silent(bool(on))
        if on and self._store is not None and any(
                self._needs_reading(i) for i in range(len(self._layers))):
            self.set_layers(self._layers, self._store)   # (those kept while hidden)
        self._refresh_cvd()
        if on:
            self._show_map = True
            if self._map_chip is not None:
                self._map_chip.set_checked_silent(True)
            self._show_overlays = True
            if self._overlays_chip is not None:
                self._overlays_chip.set_checked_silent(True)
            self._sync_overlay_editing()
        self._retitle_tabs()
        self._update_subtitle()
        self._push_content()
        self._sync_show_buttons()

    def _retitle_tabs(self):
        """Name the layer tabs (a layer shown, hidden or renamed); the layer
        lists elsewhere follow."""
        if getattr(self, "overlay_panel", None) is not None:
            self.overlay_panel.refresh_find_layers()
            self._refresh_legend_rows()
            self._sync_legend_show()
        for panel in self._panels:
            if hasattr(panel, "refresh_level_sources"):
                panel.refresh_level_sources()
        for panel in self._panels:
            i = self.tabs.indexOf(panel)
            if i >= 0:
                # Hidden: the name struck through with an eye-off icon (the
                # words "(hidden)" after it were cut off).
                self.tabs.setTabText(i, panel.layer.name)
                if hasattr(self.tabs, "set_tab_hidden_layer"):
                    self.tabs.set_tab_hidden_layer(panel, not panel.layer.visible)
        for index, chip in getattr(self, "_chips", {}).items():
            if index < len(self._layers) and hasattr(chip, "set_hidden"):
                chip.set_hidden(not self._layers[index].visible)

    # -- View › Shape › As the data -------------------------------------------------
    def data_ring(self) -> list:
        """The outline of the top shown map layer's grid, [[lon, lat], ...]
        (render/outline.data_ring), or [] (none, a global grid, a mesh)."""
        from esdtools.render.outline import data_ring
        for d in self._shown():
            if getattr(d, "view", "map") != "map" or d.lon is None or d.lat is None:
                continue
            try:
                return data_ring(d.lon, d.lat, getattr(d, "grid", ""))
            except Exception:                  # noqa: BLE001 - no shape from this one
                return []
        return []

    def _keep_data_ring(self) -> None:
        """As the data: the map's edge follows the layers (another file, a
        layer switched off); asked for by the Map tab (data_ring_source)."""
        if self.map_panel is None:
            return
        self.map_panel.data_ring_source = self.data_ring
        state = self.map_panel.state()
        edge = self.S.cg.edge_spec(state.get("content") or {})
        if edge["shape"] != "data":
            return
        ring = self.data_ring()
        if self.S.cg.edge_spec({"edge": dict(edge, ring=ring)})["ring"] == edge["ring"]:
            return
        st = copy.deepcopy(state)
        st["content"]["edge"] = dict(edge, ring=ring)
        self._set_map_state(st)

    def _shown(self) -> List[map_render.LayerData]:
        """The layers drawn: those switched on, of the same kind as the first
        (a map, a Section, or a line: they can't share one figure)."""
        on = [d for d in self._data
              if d.index < len(self._layers) and self._layers[d.index].visible]
        if not on:
            return on
        kind = getattr(on[0], "view", "map")
        return [d for d in on if getattr(d, "view", "map") == kind]

    def find_fields(self) -> List[Tuple[str, map_render.LayerData]]:
        """The layers Overlays' FIND EXTREMES can search: fields drawn on the
        map, or on a Section or Hovmöller (not a line plot)."""
        return [(self._layers[d.index].name if d.index < len(self._layers) else d.name, d)
                for d in self._shown()
                if getattr(d, "view", "map") != "line" and d.z is not None
                and d.kind in ("filled", "gridded", "contour")
                and (getattr(d, "view", "map") == "map" or getattr(d.z, "ndim", 0) == 2)]

    def _left_out(self) -> List[str]:
        """Layers switched on but not drawn, because they're of another kind."""
        on = [d for d in self._data
              if d.index < len(self._layers) and self._layers[d.index].visible]
        shown = {id(d) for d in self._shown()}
        return [d.name for d in on if id(d) not in shown]

    def _update_kind(self):
        """Map, or not: the Map tab or the Figure tab, map tools or none."""
        shown = self._shown()
        kind = getattr(shown[0], "view", "map") if shown else "map"
        if kind == self._kind:
            return
        self._kind = kind
        section = kind != "map"
        if self.figure_panel is not None:
            # A Section, Hovmöller or line: the Figure tab instead of the Map tab
            # (hidden, not just greyed out), and back for a map.
            # (Each tab shown before it is chosen, and left before it is hidden.)
            if section:
                self.tabs.setTabVisible(1, True)
                if self.tabs.currentIndex() == 0:
                    self.tabs.setCurrentIndex(1)
                self.tabs.setTabVisible(0, False)
            else:
                self.tabs.setTabVisible(0, True)
                if self.tabs.currentIndex() == 1:
                    self.tabs.setCurrentIndex(0)
                self.tabs.setTabVisible(1, False)
        if self.view is not None and hasattr(self.view, "set_static"):
            self.view.set_static(section)
        self._rebuild_chips()                  # (the Map chip: on a map only)
        self._mark_hidden_tabs()
        if getattr(self, "overlay_panel", None) is not None:
            self.overlay_panel.refresh_find_layers()   # (map regions, or a box on the plot)
        self._apply_aspect()                   # (the figure's shape, or the plot's)

    def _render_layers(self) -> List[map_render.LayerData]:
        """The layers to draw: those shown, with the color ranges held while
        stepping through time (see "Hold colors")."""
        out = []
        for d in self._shown():
            held = self._held.get(self._held_key(d.index)) if self._hold else None
            if held is not None and d.kind in ("filled", "gridded", "contour"):
                d = copy.copy(d)
                d.settings = dict(d.settings, _held_range=held)
            if d.kind == "vector":
                d = self._with_held_arrows(d)
            out.append(d)
        return out

    def figure_options(self) -> Dict[str, Any]:
        overlay = self.map_panel.overlay() if self.map_panel is not None else {}
        axes = self.map_panel.axis_labels() if self.map_panel is not None else {}
        titles = self.map_panel.titles() if self.map_panel is not None else {}
        section = self.figure_panel.section() if self.figure_panel is not None else {}
        if self._kind != "map" and self.figure_panel is not None:
            titles = self.figure_panel.titles()
        return map_render.options_for({"show_map": self._show_map,
                                       "show_overlays": self._show_overlays, "overlay": overlay,
                                       "axes": axes, "titles": titles,
                                       "thin": self._thin, "stride": self._stride,
                                       "font_family": str(prefs.get("font_family") or ""),
                                       "vector_correct": bool(prefs.get("vector_correct")),
                                       "screen_fine": bool(prefs.get("screen_fine")),
                                       "frame": self._frame_words(), "section": section,
                                       "legend": self.legend_options(),
                                       "marks": self.marks_options(),
                                       "annotations": self._drawn_annotations(),
                                       "box_aspect": (self.aspect()[1] / self.aspect()[0]
                                                      if self.aspect() and self._kind != "map"
                                                      else None)})

    def _frame_words(self) -> Dict[str, str]:
        """{date}, {step}, ... for the titles (see timeline.frame_tokens)."""
        if self._store is None:
            return {}
        try:
            return timeline.frame_tokens(self._layers, self._times())
        except Exception:                          # noqa: BLE001 - titles only
            return {}

    def _suggest_titles(self):
        shown = self._shown()
        if not shown:
            self._flash("No layers to take a title from yet.")
            return
        fields = [d for d in shown if d.kind in ("filled", "gridded")]
        top = fields[0] if fields else shown[-1]
        right = top.when
        try:
            moving = self._store is not None and timeline.lead(self._times()) is not None
        except Exception:                          # noqa: BLE001 - the date as it is
            moving = False
        if moving:
            # Filled in for each step (timeline.fill), so the title follows the
            # time bar; "({time})" is left out for steps without a time of day.
            right = "{date} ({time})"
        self.map_panel.set_titles(left=top.label, right=right)

    def _on_mean_drawn(self, mean) -> None:
        """The area-weighted mean of a full drawing (core/area_mean.AreaMean, or
        None): shown on its layer's line under the map."""
        self._mean = mean
        self._update_layer_info()

    def _mean_words(self, d) -> str:
        """", area mean (whole field) +1.23 °C, dots on 34 % of it" for the
        layer the mean is of ("" for the others, or when switched off)."""
        m = getattr(self, "_mean", None)
        if m is None or getattr(m, "index", -1) != d.index or not prefs.get("map_mean"):
            return ""
        from esdtools.core.unit_text import shown
        u = shown(m.units)
        where = "whole field" if m.region == "the whole field" else m.region
        text = (f"  ·  <span style='color:{PS['TEXT']}'>area mean ({html.escape(where)}): "
                f"<b>{html.escape(m.value_text())}{' ' + html.escape(u) if u else ''}</b>"
                "</span>")
        if m.sig_fraction is not None:
            text += f", dots on {100.0 * m.sig_fraction:.0f} % of it"
        return text

    def _update_layer_info(self):
        rows = []
        for d in self._data:
            layer = self._layers[d.index] if d.index < len(self._layers) else None
            hidden = layer is not None and not layer.visible
            what = html.escape(d.label) + (f"  ·  {html.escape(d.when)}" if d.when else "")
            name = html.escape(d.name)
            rows.append(f"<span style='color:{PS['FAINT'] if hidden else PS['TEXT']}'>{name}</span>"
                        f"  {what}{'  (hidden)' if hidden else ''}"
                        f"{'' if hidden else self._mean_words(d)}")
        m = getattr(self, "_mean", None)
        self.layer_info.setToolTip(m.tooltip() if m is not None and prefs.get("map_mean")
                                   else "")
        left_out = self._left_out()
        if left_out:
            rows.append(f"<span style='color:{PS['DANGER']}'>Not drawn: "
                        f"{html.escape(', '.join(left_out))}: a map, a Section and a line "
                        "can't share one figure. The first layer switched on decides; switch "
                        "it off (Show layers) to see the others.</span>")
        self.layer_info.setText("<br>".join(rows))
        self.layer_info.setVisible(bool(rows))
        scroll = getattr(self, "layer_info_scroll", None)
        if scroll is not None:
            scroll.setVisible(bool(rows))
            # Its height follows the number of lines it lists (with one spare
            # for a line that wraps), never the text: stepping through time
            # changes the words (a date, an area mean) and must not move the
            # map and the time bar under the pointer. Up to LAYER_INFO_LINES
            # lines, measured in the list's own font; more scroll.
            line = self._layer_info_line_h()
            shown = max(1, min(len(rows) + 1, LAYER_INFO_LINES))
            scroll.setFixedHeight(shown * line + 4)
            self.layer_info_rows = len(rows)

    def _layer_info_line_h(self) -> int:
        """The height of one line of the layer list (12 px text)."""
        try:
            from PySide6.QtGui import QFont, QFontMetrics
            font = QFont(self.layer_info.font())
            font.setPixelSize(LAYER_INFO_FONT_PX)
            h = QFontMetrics(font).lineSpacing()
            if isinstance(h, (int, float)) and 8 <= h <= 40:
                return int(h)
        except Exception:                         # noqa: BLE001 - the plain estimate
            pass
        return LAYER_INFO_LINE_H

    def _on_order_requested(self, group: str, above: bool):
        """Put every contour and vector layer ("lines"), or every filled and
        gridded one ("fields"), over or under the land and ocean fills."""
        kinds = ("contour", "vector") if group == "lines" else ("filled", "gridded")
        changed = 0
        for panel in self._panels:
            if panel.layer.plot_type in kinds:
                panel.layer.settings["above_fill"] = bool(above)
                panel.reload()
                self._on_layer_settings(panel)
                changed += 1
        where = "over" if above else "under"
        what = "contour and vector" if group == "lines" else "filled and gridded"
        self._flash(f"{changed} {what} layer{'s' if changed != 1 else ''} now drawn {where} "
                    "the fills." if changed else f"There are no {what} layers yet.")

    # ======================================================================
    # Layers
    # ======================================================================
    def set_layers(self, layers: List[dm.LayerSpec], store: dm.DatasetStore,
                   wait: bool = False):
        """Show these layers. Their data is read on a worker thread, so the
        window stays responsive with big files; layers already read (same
        file, variable, step and pre-processing) show at once. With `wait`,
        return only once everything is shown (for the script export)."""
        layers = list(layers)
        # Several filled / gridded layers: one colorbar unless asked (data_model).
        dm.default_colorbars(layers)
        dm.link_levels_by_uid(layers)          # (layers from a script: links by name)
        self._reading_layers = layers
        self._read_seq += 1
        seq = self._read_seq
        # Hidden layers keep the data they were last shown with (another time
        # step's, say): they aren't read or pre-processed until shown again.
        hidden = self._kept_data()
        needed = map_render.needed_now(layers)
        ready = all(map_render._prepare_key(layer) in self._prepared
                    or self.ahead.has(map_render._prepare_key(layer))
                    or map_render.kept_while_hidden(i, layer, hidden, needed) is not None
                    for i, layer in enumerate(layers)
                    if not layer.is_empty() and not layer.combine)

        def read():
            self._adopt_ahead(layers)
            return map_render.prepare_layers(layers, store, self._prepared, hidden)

        if ready and not wait and not self._read_pending \
                and not getattr(self, "_prefetching", False):
            # Everything read already (this step read ahead, say): shown at
            # once, without waiting for the worker (which may be reading the
            # step after). Nothing is read from a file here.
            with self.ahead.lock:
                self.ahead.take(layers, self._prepared)
                data, problems = map_render.prepare_layers(layers, store, self._prepared,
                                                           hidden)
            self._reading(False)
            self._show_layers(layers, store, data, problems)
            return
        if wait or ready:
            data, problems = self.jobs.call(read)
            self._read_pending = False
            self._reading(False)
            self._show_layers(layers, store, data, problems)
            return
        self._read_pending = True
        self._reading(True)

        def done(result, error):
            if seq != self._read_seq:
                return                            # newer layers were asked for since
            self._read_pending = False
            self._reading(False)
            if error is not None:
                self._flash(f"Couldn't read the data: {error}")
                result = ([], [])
            self._show_layers(layers, store, *result)

        self.jobs.submit(read, done)

    def _kept_data(self) -> Dict[int, map_render.LayerData]:
        """The data shown now, by layer position: what a hidden layer keeps."""
        return {d.index: d for d in (self._data or [])}

    def _needs_reading(self, index: int) -> bool:
        """Whether a layer just shown has only data kept while it was hidden
        (or none): then it is read at the step shown."""
        if not 0 <= index < len(self._layers) or self._layers[index].is_empty():
            return False
        d = next((d for d in (self._data or []) if d.index == index), None)
        return d is None or bool(getattr(d, "stale", False))

    def _adopt_ahead(self, layers: List[dm.LayerSpec]):
        """(Worker.) Steps read ahead that are now asked for join the cache."""
        with self.ahead.lock:
            self.ahead.take(layers, self._prepared)

    def _read_ahead(self, delta: int):
        """Read the next few steps (`delta`, 2 delta, ... on: the way the time
        bar is going) on the worker while this one is shown, so the next
        step, or the next frame while playing, doesn't wait for the file
        (read_ahead.py). Each step is its own background job: a read the
        page asks for goes first. Settings › Speed › Read ahead: off, nothing
        is read before it's asked for."""
        if not prefs.get("read_ahead"):
            self._stop_reading_ahead()
            return
        if not delta or self._store is None or not self._layers:
            return
        try:
            wanted = read_ahead.plans(self._layers, self._times(), delta, self.ahead.steps)
        except Exception:                         # noqa: BLE001 - only a head start
            return
        store = self._store
        hidden = self._kept_data()                # (hidden layers: not read ahead)
        for keys, layers in self.ahead.want(wanted, self._prepared):
            self.jobs.submit(
                lambda k=keys, a=layers: self.ahead.run(k, a, store, self._prepared, hidden),
                None, background=True)

    def _stop_reading_ahead(self):
        """Nothing more read ahead, and what was let go (the switch off)."""
        self.jobs.drop_background()
        self.ahead.clear()

    def prefetch(self, layers: List[dm.LayerSpec], store: dm.DatasetStore, on_done):
        """Read (and pre-process) these layers on the worker, into the cache
        the page draws from, without showing them: the Pre-process page's
        Calculate. on_done(problems, error) on the GUI thread."""
        layers = list(layers)
        self._prefetching = True

        def read():
            return map_render.prepare_layers(layers, store, self._prepared)

        def done(result, error):
            self._prefetching = False
            on_done(list(result[1]) if result else [], error)

        self.jobs.submit(read, done)

    def has_data(self, layer: dm.LayerSpec) -> bool:
        """Whether this layer, as it is set now, is already read (and worked out)."""
        return map_render._prepare_key(layer) in self._prepared

    def _reading(self, on: bool):
        """The "Reading data…" sign on the map ("Calculating averages and
        anomalies…" when a layer has them to work out)."""
        if self.view is not None:
            busy = "Reading data…"
            if on and any(_works_out(layer) for layer in getattr(self, "_reading_layers", [])):
                busy = "Calculating averages and anomalies…"
            self.view.set_saving(busy if on else "")
        if not on and self._saving:
            self._show_saving()

    def _show_layers(self, layers: List[dm.LayerSpec], store: dm.DatasetStore,
                     data: List[map_render.LayerData], problems: List[str]):
        self._layers, self._store = list(layers), store
        self._data = data
        self._mean = None                      # (the next drawing's comes with it)
        self._keep_data_ring()
        current = self.tabs.currentWidget()
        current_layer = getattr(current, "layer", None)
        first_layer_tab = self.tabs.indexOf(self._views_tab) + 1
        if self._reuse_panels(layers):
            # The same layers (another time step, say): the tabs stay as they
            # are, each given its new data, instead of being built anew.
            self._after_panels(problems)
            return
        # Tabs that still fit their layer (the other layers, when one is
        # switched from Filled to Gridded, say) are kept and given their new
        # data; only the others are built anew: building a tab is the slow
        # part, and the kept ones keep their scroll position and folds.
        from esdtools.tools.plotter.layer_panel import LayerPanel
        old = {}
        for p in list(getattr(self, "_panels", []) or []):
            old.setdefault(p.built_for(), p)
        try:
            self.tabs.setUpdatesEnabled(False)
        except Exception:                      # noqa: BLE001
            pass
        keep = set(id(p) for p in old.values())
        while self.tabs.count() > first_layer_tab:
            w = self.tabs.widget(first_layer_tab)
            self.tabs.removeTab(first_layer_tab)
            if id(w) not in keep:              # (a message tab, say)
                w.deleteLater()
        self._panels = []
        if self.S is not None:
            for d in self._data:              # a tab for each layer that can be drawn
                layer = layers[d.index]
                label = d.label + (f"  ·  {d.when}" if d.when else "")
                kept = old.pop(LayerPanel.would_build(layer, d), None)
                if kept is not None:
                    kept.refresh_data(d, label)
                    self.tabs.addTab(kept, layer.name)
                    self.tabs.setTabToolTip(self.tabs.count() - 1,
                                            f"Settings for {layer.name}: {layer.summary()}")
                    self._panels.append(kept)
                    if layer is current_layer:
                        self.tabs.setCurrentWidget(kept)
                    continue
                # (lazy: its cards are built when the tab is first shown)
                panel = LayerPanel(layer, label, data=d, lazy=True)
                panel.changed.connect(lambda p=panel: self._on_layer_settings(p))
                panel.legendSettingsRequested.connect(self.open_legend_settings)
                panel.legendLabelSet.connect(self._on_legend_label)
                panel.legendShowRequested.connect(self._on_legend_show)
                panel.styleChanged.connect(lambda p=panel: self._on_layer_style(p))
                if hasattr(panel, "plotTypeRequested"):
                    panel.plotTypeRequested.connect(
                        lambda key, p=panel: self.set_plot_type(p, key))
                panel.colormapStudioRequested.connect(self.open_colormap_studio)
                panel.deleteRequested.connect(
                    lambda p=panel: self.layerDeleteRequested.emit(p.layer))
                if getattr(panel, "lock_chip", None) is not None:
                    panel.lock_chip.toggled.connect(
                        lambda on, p=panel: self.set_tab_locked(p, bool(on)))
                # (set on every tab: used by those with a colormap, or lines)
                panel.cvd_companions = lambda p=panel: self._cvd_companions(p)
                panel.cvd_beneath = lambda p=panel: self._cvd_beneath(p)
                panel.visionRequested.connect(self.set_vision)
                if hasattr(panel, "labelPlaceRequested"):
                    panel.labelPlaceRequested.connect(
                        lambda on, p=panel: self.place_contour_labels(p, on))
                if hasattr(panel, "moveRequested"):
                    panel.stack_source = lambda p=panel: self.stack_rows(p)
                    panel.moveRequested.connect(lambda delta, p=panel: self.move_in_stack(p, delta))
                panel.show_vision(*self._vision)
                self.tabs.addTab(panel, layer.name)
                self.tabs.setTabToolTip(self.tabs.count() - 1,
                                        f"Settings for {layer.name}: {layer.summary()}")
                self._panels.append(panel)
                if layer is current_layer:
                    self.tabs.setCurrentWidget(panel)
            # "Levels of": every other layer with levels, for each layer's Levels card.
            for panel in self._panels:
                if panel.kind in LEVELLED:
                    panel.level_sources = lambda p=panel: [
                        (q.layer.name, q) for q in self._panels
                        if q is not p and q.kind in ("filled", "gridded", "contour")
                        and hasattr(q, "current_levels")]
                    panel.refresh_level_sources()
            self._sync_level_links()           # data of another time step, say
        for p in old.values():                 # tabs no layer needs now
            p.deleteLater()
        self._build_shown_tab()
        try:
            self.tabs.setUpdatesEnabled(True)
        except Exception:                      # noqa: BLE001
            pass
        self._after_panels(problems)

    def _build_shown_tab(self, *_args) -> None:
        """The layer tab shown: its cards built now, if left for later (the
        other layers' tabs are built when they are first opened)."""
        panel = self.tabs.currentWidget() if getattr(self, "tabs", None) is not None else None
        build = getattr(type(panel), "ensure_built", None)
        if build is not None:
            build(panel, "the tab shown")

    def _reuse_panels(self, layers) -> bool:
        """Give each layer tab its new data when the tabs are for exactly
        these layers (same layer, kind, view and variables, in order): True
        when done, False when the tabs must be built again."""
        panels = list(getattr(self, "_panels", []) or [])
        if self.S is None or not panels or len(panels) != len(self._data):
            return False
        from esdtools.tools.plotter.layer_panel import LayerPanel
        for panel, d in zip(panels, self._data, strict=True):
            if not 0 <= d.index < len(layers) or \
                    panel.built_for() != LayerPanel.would_build(layers[d.index], d):
                return False
        for i, (panel, d) in enumerate(zip(panels, self._data, strict=True)):
            layer = layers[d.index]
            panel.refresh_data(d, d.label + (f"  ·  {d.when}" if d.when else ""))
            at = self.tabs.indexOf(panel)
            if at >= 0:
                self.tabs.setTabText(at, layer.name)
                self.tabs.setTabToolTip(at, f"Settings for {layer.name}: {layer.summary()}")
        for panel in panels:
            if panel.kind in LEVELLED:
                panel.refresh_level_sources()
        self._sync_level_links()
        return True

    def _after_panels(self, problems) -> None:
        """What follows (re)filling the layer tabs."""
        self._refresh_stacks()                 # (every tab's stack of layers)
        self._refresh_cvd()
        self._rebuild_chips()
        self._retitle_tabs()
        self.update_tab_reset()                # (the deck's Reset Layer 1: renamed, say)
        clash = dm.clash_note(self._layers)
        shaded = {id(layer) for layer in dm.shaded_layers(self._layers)}
        for panel in self._panels:
            if hasattr(panel, "set_clash_note"):
                panel.set_clash_note(clash if id(panel.layer) in shaded else "")
        ids_now = [id(layer) for layer in self._layers]
        if problems:
            self._flash("; ".join(problems))
        elif clash and ids_now != self._history_ids:
            self._flash(clash)                    # once, when these layers first show
        self._update_subtitle()
        self._push_content_now()
        ids = [id(layer) for layer in self._layers]
        if ids != self._history_ids:          # other layers: a fresh history
            self._history_ids = ids
            self._history, self._history_pos = [], -1
            self._held.clear()                # and colors held afresh
            self._held_vec.clear()            # and arrows
            self._vec_seen.clear()
        self._record_history()
        self._after_frame()

    def _order_state(self) -> Dict[str, Any]:
        """Whether every contour and vector layer ("lines"), and every filled
        and gridded one ("fields"), is drawn over the fills (True), under
        them (False), or some each way / none there (None)."""
        out: Dict[str, Any] = {}
        for group, kinds in (("lines", ("contour", "vector")), ("fields", ("filled", "gridded"))):
            flags = {map_render.layer_zorder(p.layer.plot_type, p.layer.settings)
                     == map_render.ZORDER_OVER_FILL[p.layer.plot_type]
                     for p in self._panels if p.layer.plot_type in kinds}
            out[group] = flags.pop() if len(flags) == 1 else None
        return out

    def _on_layer_settings(self, panel):
        self._refresh_legend_rows()            # (a Legend label typed on the tab)
        layer = panel.layer
        index = self._layers.index(layer) if layer in self._layers else -1
        for d in self._data:
            if d.index == index:
                d.settings = map_render.layer_settings(d, layer.settings)
                d.vector_style = layer.vector_style
        if not getattr(self, "_linking", False):
            self._sync_level_links()
        self._push_content()
        self._refresh_cvd(skip=panel)
        self._refresh_stacks()

    # -- drawing order: the stack of layers -----------------------------------------
    def _map_data(self, panel=None) -> list:
        """The layers drawn together with `panel`'s (shown or hidden), in the
        layer list's order: those on the map, or on the section / Hovmöller
        plot (whose data are all "section")."""
        view = getattr(panel, "view", "map") if panel is not None else "map"
        want = "map" if view == "map" else "section"
        return [d for d in (self._data or []) if getattr(d, "view", "map") == want
                and d.kind in map_render.DRAW_KIND_WORDS and 0 <= d.index < len(self._layers)]

    def stack_rows(self, panel) -> list:
        """The layers top down as they are drawn (each layer's Drawing order
        card shows them): name, kind, whether it is `panel`'s, its place."""
        from esdtools.render.fields import layer_zorder
        data = self._map_data(panel)
        placed = map_render.draw_order(data)
        rows = []
        for k in map_render.stack(data):
            d, spec = data[k], self._layers[data[k].index]
            rows.append({"name": spec.name, "kind": d.kind, "this": spec is panel.layer,
                         "hidden": not spec.visible,
                         "z": layer_zorder(placed[k].kind, placed[k].settings or {})})
        return rows

    def move_in_stack(self, panel, delta: int) -> bool:
        """▲ (+1) / ▼ (-1) on a layer's Drawing order: it changes places with
        the layer above (below) it. Every layer then keeps its place by hand
        (Manual), so the order is the one shown. True when it moved."""
        data = self._map_data(panel)
        order = map_render.stack(data)                   # top down, positions in data
        mine = next((n for n, k in enumerate(order)
                     if self._layers[data[k].index] is panel.layer), None)
        if mine is None:
            return False
        other = mine - int(delta)
        if not 0 <= other < len(order) or other == mine:
            return False
        order[mine], order[other] = order[other], order[mine]
        places = map_render.manual_places(data, order)
        for k, z in places.items():
            spec = self._layers[data[k].index]
            spec.settings["draw_order"], spec.settings["draw_z"] = "manual", z
            data[k].settings = map_render.layer_settings(data[k], spec.settings)
        for p in self._panels:
            p.reload()
        self._push_content()
        self._refresh_stacks()
        return True

    def _refresh_stacks(self):
        for p in getattr(self, "_panels", []) or []:
            if hasattr(p, "show_stack"):
                p.show_stack()

    def _sync_level_links(self):
        """Layers following another layer's levels ("Copy levels") take
        its levels again when they changed there (a chain: until settled)."""
        panels = {p.layer.uid: p for p in self._panels if hasattr(p, "current_levels")}
        self._linking = True
        try:
            for _round in range(len(panels) + 1):
                changed = False
                for p in panels.values():
                    if hasattr(p, "sync_level_link"):
                        changed = p.sync_level_link(panels) or changed
                if not changed:
                    break
        finally:
            self._linking = False

    # -- color vision -------------------------------------------------------
    def _cvd_companions(self, panel) -> list:
        """The colors other layers draw over `panel`'s colormap on the same
        figure: each shown contour layer drawn in one color (its lines)."""
        out = []
        for other in self._panels:
            layer = other.layer
            if other is panel or not layer.visible or layer.plot_type != "contour":
                continue
            if getattr(layer, "view", "map") != getattr(panel.layer, "view", "map"):
                continue
            s = layer.settings or {}
            if s.get("cmap"):                  # lines colored by a colormap
                continue
            out.append((f"Contour lines of {layer.name}", s.get("color") or "#1B2638", "line"))
        return out

    def _cvd_beneath(self, panel) -> list:
        """[(name, colormap colors)] of the filled and gridded layers shown on
        the same figure as contour layer `panel`: what its lines are drawn over."""
        out = []
        for other in self._panels:
            layer = other.layer
            if other is panel or not layer.visible or layer.plot_type not in ("filled", "gridded"):
                continue
            if getattr(layer, "view", "map") != getattr(panel.layer, "view", "map"):
                continue
            if getattr(other, "cm", None) is None:
                continue
            colors = other._cvd_subject(other.s)[0]
            if len(colors) >= 2:
                out.append((layer.name, colors))
        return out

    def _refresh_cvd(self, skip=None):
        """Check every colormap again against what is drawn with it."""
        for p in self._panels:
            if p is not skip and hasattr(p, "refresh_cvd"):
                try:
                    p.refresh_cvd()
                except Exception:              # noqa: BLE001 - a note, never a failure
                    pass

    def set_plot_type(self, panel, key: str) -> None:
        """The chips at the top of a layer tab: draw it as `key` (filled,
        gridded, contour). Its data is the same (read once for every kind of
        field), so it is drawn again at once and its tab built for the new
        kind; Load Data shows the new type too (layerStyleChanged)."""
        layer = panel.layer
        if key not in dm.PLOT_TYPES or key == "vector" or layer not in self._layers \
                or self._store is None:
            return
        layer.plot_type = key
        self._on_layer_style(panel)
        self.set_layers(self._layers, self._store)

    def _on_layer_style(self, panel):
        if panel.layer in self._layers:
            i = self._layers.index(panel.layer)
            tab = self.tabs.indexOf(panel)
            if tab >= 0:
                self.tabs.setTabToolTip(tab, f"Settings for {panel.layer.name}: "
                                             f"{panel.layer.summary()}")
            self.layerStyleChanged.emit(i)

    def _update_subtitle(self):
        if self.map_panel is None:
            self.subtitle.setText("")
            return
        n, shown = len(self._data), len(self._shown())
        if not n:
            layers = "map only: no data layers yet"
        elif shown == n:
            layers = f"{n} layer{'s' if n != 1 else ''}"
        else:
            layers = f"{shown} of {n} layers shown"
        if not self._show_map:
            layers += "  ·  map hidden"
        if not self._show_overlays and self._annotations:
            layers += "  ·  overlays hidden"
        if self._stride > 1:
            layers += f"  ·  1 in {self._stride} points"
        self._update_layer_info()
        where = mb.summary(self.map_panel.state()) if self._kind == "map" else \
            {"section": "Section", "line": "Line plot"}.get(self._kind, "")
        self.subtitle.setText(f"{where}  ·  {layers}")

    def hideEvent(self, event):
        # Playing stops when the page is left: otherwise every step would
        # still be read and drawn behind the page now shown, slowing it down.
        timer = getattr(self, "_play_timer", None)
        if timer is not None and timer.isActive():
            self._stop_playing()
        super().hideEvent(event)










