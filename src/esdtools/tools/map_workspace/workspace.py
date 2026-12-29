"""
workspace.py

A map workspace: the interactive map on the left and, on the right, the
deck (whose settings are open, on the navigation sidebar's darker colors so
its buttons are never mistaken for settings) over the settings themselves:

* Map: the projection and its parameters at the top, then the view, the
  map's content, fills, lines, gridlines and labels, titles and axis titles
  (map_panel.py);
* Overlays: markers, text, arrows, shapes and tables on the map; cities; day
  and night (overlay_panel.py);
* Views: saved views, kept between sessions (views.py).

With undo and redo, Save figure, the map's code (copy, or export with the
saved views), and the relief and night images kept on disk (map_panel.py).

The Plot page (tools/plotter/plot_page.py) is a map workspace with data
layers; Projection Studio is one on its own. A subclass adds to it through
the hooks marked "hook" below: what it draws on the map (_render_layers),
what goes above the settings in the deck (_build_deck_top), the buttons of
the top bar (_topbar_actions), what goes under the map (_build_below_map),
and what else undo, redo and saved plots keep (_snapshot, _restore_extra,
figure_state, _apply_figure_extra).
"""
from __future__ import annotations

import copy
import os
import traceback
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QGuiApplication, QKeySequence, QPainter, QShortcut,
)
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

from esdtools.core import settings as prefs
from esdtools.core import map_bridge as mb
from esdtools.render import map_render
from esdtools.render import overlays as ov
from esdtools.ui import studio as studio_ui
from esdtools.ui import theme as CT
from esdtools.ui.widgets import sized_font
from esdtools.tools.map_workspace.deck import (  # noqa: F401
    _deck_button_qss, _deck_danger_qss, _deck_field_qss, _deck_line_colors, _deck_qss,
    _hidden_key, _menu_qss, _mix, _tab_qss, deck_col_width, DECK_COLS, DeckButton, DeckTabs,
    elide, LOCK_GOLD, PS, RESET_ICON_W, SIDE_W, tab_reset_width,
)
from esdtools.tools.map_workspace.jobs import (  # noqa: F401
    _Bridge, _JobBridge, BackgroundJobs, FigureSaver,
)
from esdtools.tools.map_workspace.save_dialog import (  # noqa: F401
    _add_fields_choice, _add_part_choice, make_save_dialog, save_geometry, SCREEN_PX_PER_IN,
)
from esdtools.tools.map_workspace.workspace_history import (  # noqa: F401
    WorkspaceHistory, HISTORY_DELAY_MS, HISTORY_MAX,
)
from esdtools.tools.map_workspace.workspace_saving import (  # noqa: F401
    WorkspaceSaving,
)

#: Layer settings changes (slider drags) are gathered for this long before redrawing.
CONTENT_DELAY_MS = 150
SHOW_COLS = 4          # chips per row in "Show layers"
#: Stored relief and night images are tidied this long after start.
TIDY_DELAY_MS = 4000


#: The status line under the map: one line of 13 px text, whatever it says.
STATUS_LINE_H = 18


class MessagePanel(QWidget):
    """Stands in for the map when it can't be drawn at all (no Cartopy)."""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._text = text
        self.setMinimumSize(320, 240)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(sized_font(self.font(), 14, QFont.Normal))
        p.setPen(QColor(PS["MUTED"]))
        p.drawText(QRectF(self.rect()).adjusted(40, 40, -40, -40),
                   Qt.AlignCenter | Qt.TextWordWrap, self._text)


# ---------------------------------------------------------------------------
# The workspace
# ---------------------------------------------------------------------------
class MapWorkspace(WorkspaceHistory, WorkspaceSaving, QWidget):
    """The map and its settings. See the module docstring for what a
    subclass adds, and how."""

    #: The map's style (auto / dark / light) changed on the Map tab.
    mapStyleChanged = Signal(str)
    #: The page's name in its top bar.
    PAGE_TITLE = "Map"
    #: Data layers go on this map (the Map tab then shows their drawing order).
    HAS_LAYERS = False
    #: The Map tab's "Open in Projection Studio…" button.
    STUDIO_BUTTON = False
    #: Saved views as a tab in the deck. Off: Save current view and the saved
    #: views are a card at the bottom of the Map tab (views_panel is made
    #: either way; Projection Studio also lists them on a page of its own).
    VIEWS_TAB = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._show_map = True
        self._map_chip = None
        #: The Overlays tab's shapes (markers, lines, arrows...); the panel
        #: (built later) is the editor, this list is what gets drawn and saved.
        self._annotations: List[Dict[str, Any]] = []
        #: "Show > Overlays": draw them (they're kept either way).
        self._show_overlays = True
        self._overlays_chip = None
        #: Files being saved, in order (the "Saving …" indicator).
        self._saving: List[str] = []
        #: Undo and redo: snapshots of what this page edits, and where we are in them.
        self._history: List[Dict[str, Any]] = []
        self._history_pos = -1
        self._history_ids: Optional[List[int]] = None
        self._restoring = False
        self._history_timer = QTimer(self)
        self._history_timer.setSingleShot(True)
        self._history_timer.setInterval(HISTORY_DELAY_MS)
        self._history_timer.timeout.connect(self._record_history)
        #: The Map and Overlays boxes' "2 changed" (show_tab_changes), soon after a change.
        self._changes_timer = QTimer(self)
        self._changes_timer.setSingleShot(True)
        self._changes_timer.setInterval(250)
        self._changes_timer.timeout.connect(self.show_tab_changes)
        #: Stored relief and night images: being tidied on a thread.
        self._tidying = False
        self._init_state()

        self._map_ok, self._map_why = mb.available()
        self.S = None
        if self._map_ok:
            try:
                self.S = studio_ui.studio()
            except RuntimeError as exc:
                self._map_ok, self._map_why = False, str(exc)
        T = self.S.T if self.S else None
        if T is not None:
            PS.update(BG=T.BG, CARD=T.CARD, BORDER=T.BORDER, TEXT=T.TEXT, MUTED=T.MUTED,
                      FAINT=T.FAINT, ACCENT=T.ACCENT, DANGER=T.DANGER)
            self.setStyleSheet(T.APP + _tab_qss(T))
            self._follow_system_style()
        else:
            self.setStyleSheet(f"QWidget#page {{ background: {PS['BG']}; }}"
                               f"QLabel {{ color: {PS['TEXT']}; }}")

        col = QVBoxLayout(self)
        # No margin at the bottom: the layer list under the map and the deck
        # both reach the bottom of the window (no empty band under them).
        col.setContentsMargins(20, 14, 20, 0)
        col.setSpacing(12)
        col.addLayout(self._build_topbar())

        body = QHBoxLayout()
        body.setSpacing(16)
        self.view = None
        if self._map_ok:
            try:
                from esdtools.tools.map_workspace.canvas import make_map_view
                self.view = make_map_view()
            except Exception as exc:              # noqa: BLE001 - shown instead of the map
                traceback.print_exc()
                self._map_ok, self._map_why = False, f"the map canvas couldn't start ({exc})"
        map_col = QVBoxLayout()
        map_col.setSpacing(6)
        if self.view is not None:
            # In a scroll area, so a fixed size (Settings) bigger than the page scrolls.
            self.map_scroll = QScrollArea()
            self.map_scroll.setFrameShape(QFrame.NoFrame)
            self.map_scroll.setAlignment(Qt.AlignCenter)
            self.map_scroll.setWidget(self.view)
            self.map_scroll.setStyleSheet("QScrollArea { background: transparent; }")
            self.map_scroll.viewport().setAutoFillBackground(False)
            map_col.addWidget(self.map_scroll, 1)
            self._apply_plot_size()
        else:
            holder = QFrame()
            holder.setObjectName("plotcard")
            hl = QVBoxLayout(holder)
            hl.addWidget(MessagePanel(f"The map can't be drawn: {self._map_why}"))
            map_col.addWidget(holder, 1)
        # The status line (messages, how long the map took) under the map,
        # not across the whole page, so nothing sits under the deck.
        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        self.status = QLabel()
        self.status.setStyleSheet(f"color: {PS['MUTED']}; font-size: 13px;")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        # One line, always (empty or not): a message coming and going must not
        # move the map and the time bar.
        self.status.setFixedHeight(STATUS_LINE_H)
        status_row.addWidget(self.status, 1)
        #: How long the last map took to draw (as in Projection Studio).
        self.render_info = QLabel()
        self.render_info.setStyleSheet(f"color: {PS['FAINT']}; font-size: 12px;")
        status_row.addWidget(self.render_info)
        self._status_row = status_row
        self._build_below_map(map_col)
        if not getattr(self, "_status_placed", False):
            map_col.addLayout(status_row)           # (a subclass may place it itself)
        body.addLayout(map_col, 1)

        side = QWidget()
        side.setObjectName("page")
        side.setFixedWidth(SIDE_W)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(8)
        sl.addWidget(self._build_deck())
        # Whose settings are open: a grid of buttons in the deck (see DeckTabs),
        # the settings themselves below it.
        self.tabs = DeckTabs(T)
        self.tabs.menu_for = lambda w, b, pos: self._deck_menu(w, b, pos)
        self.tabs.eye_for = self._deck_eye
        self.tabs.lock_click = self.toggle_lock     # (a locked tab's corner lock: unlock)
        # Draw order on the layers' buttons (a page with layers: _deck_badge, _deck_drop).
        if callable(getattr(self, "_deck_badge", None)):
            self.tabs.badge_for = self._deck_badge
            self.tabs.drop_onto = self._deck_drop
        self.tabs.setDocumentMode(True)
        self.tabs.setAutoFillBackground(False)
        one_row = bool(getattr(self, "ONE_ROW_DECK", False)) and self._deck_has_top
        if self._deck_has_top and not one_row:
            rule = QFrame()
            rule.setObjectName("deckrule")
            rule.setFixedHeight(1)
            self._deck_lay.addSpacing(2)
            self._deck_lay.addWidget(rule)
        # SETTINGS FOR, and at its right the open tab's Reset (Reset map,
        # Reset overlays, Reset Layer 1 ...): one width whichever it is.
        settings_row = QHBoxLayout()
        settings_row.setSpacing(6)
        settings_row.addWidget(self._deck_label(
            "SETTINGS FOR", "Pick whose settings to edit below"
                            + (": the map, the figure, the overlays or one layer. Showing "
                               "and hiding is done above." if self._deck_has_top else ".")))
        # Beside it, the open layer's plot type ("Line plot"); empty for the
        # Map, the Overlays and the Figure (update_tab_reset).
        self.tab_type_label = QLabel("")
        self.tab_type_label.setStyleSheet(
            f"QLabel {{ color: {CT.SIDEBAR_TEXT}; background: transparent; "
            f"font-size: 12px; padding: 2px 0 0 4px; }}")
        self.tab_type_label.setToolTip("How the layer whose settings are open is drawn")
        if not one_row:
            settings_row.addWidget(self.tab_type_label)
        settings_row.addStretch(1)
        self.tab_reset_btn = DeckButton("Reset", "", checkable=False)
        self.tab_reset_btn.setStyleSheet(_deck_danger_qss())
        self.tab_reset_btn.setFixedWidth(tab_reset_width())
        try:                                   # ↺, red, and white on the red hover
            from esdtools.ui.hover_icon import HoverIcon
            from esdtools.ui import theme as UT
            HoverIcon(self.tab_reset_btn, "rotate", _mix(UT.DANGER, "#FFFFFF", 0.3), "#FFFFFF")
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass
        self.tab_reset_btn.clicked.connect(lambda _c=False: self._reset_open_tab())
        if one_row:
            # One row of buttons (ONE_ROW_DECK: the Plot page): no SETTINGS FOR
            # row; the Reset where the page keeps a place for it (_reset_slot),
            # the buttons where it says (after _grid_after).
            self._reset_slot.addWidget(self.tab_reset_btn)
            after = self._deck_lay.indexOf(getattr(self, "_grid_after", None))
            if after >= 0:
                self._deck_lay.insertWidget(after + 1, self.tabs.grid)
            else:
                self._deck_lay.addWidget(self.tabs.grid)
        else:
            settings_row.addWidget(self.tab_reset_btn)
            self._deck_lay.addLayout(settings_row)
            self._deck_lay.addWidget(self.tabs.grid)
        # A layer tab left for later (plot_page.LayerPanel, lazy): its cards
        # built when it is first opened, before anything asks it.
        if hasattr(self, "_build_shown_tab"):
            self.tabs.currentChanged.connect(self._build_shown_tab)
        self.tabs.currentChanged.connect(lambda _i: self.update_tab_reset())
        sl.addWidget(self.tabs, 1)
        body.addWidget(side)
        col.addLayout(body, 1)

        self.map_panel = None
        if self._map_ok:
            from esdtools.tools.map_workspace.map_panel import MapPanel
            self.map_panel = MapPanel(with_layers=self.HAS_LAYERS,
                                      studio_button=self.STUDIO_BUTTON)
            self.map_panel.set_state(self._initial_map_state())
            self.map_panel.default_state = self._initial_map_state
            self.map_panel.stateChanged.connect(self._on_map_changed)
            self.map_panel.overlayChanged.connect(lambda _o: self._push_content())
            self.map_panel.axesChanged.connect(lambda _a: self._push_content())
            self.map_panel.titlesChanged.connect(lambda _t: self._push_content())
            self.map_panel.titleSuggestionRequested.connect(self._suggest_titles)
            self.map_panel.orderRequested.connect(self._on_order_requested)
            self.map_panel.studioRequested.connect(self._on_studio_requested)
            self.map_panel.lockChanged.connect(self.set_map_locked)
            self.map_panel.loadMapRequested.connect(self.load_map_file)
            self.map_panel.message.connect(self._flash)
            self.tabs.addTab(self.map_panel, "Map")
            self.tabs.setTabToolTip(0, "Projection, view, map features, and fills")
        else:
            self.tabs.addTab(self._message_tab(self._map_why), "Map")
        self._add_tabs_after_map()
        if self.save_btn is not None:
            self.save_btn.setEnabled(self._map_ok)

        # Markers, text, arrows and shapes on the map; cities; day and night.
        self.overlay_panel = None
        if self.S is not None:
            from esdtools.tools.map_workspace.overlay_panel import OverlaysPanel
            self.overlay_panel = OverlaysPanel()
            self.overlay_panel.changed.connect(self._on_annotations_changed)
            self.overlay_panel.selectionChanged.connect(self._sync_overlay_editing)
            self.overlay_panel.contentChanged.connect(self._on_overlay_content)
            self.overlay_panel.message.connect(self._flash)
            self.overlay_panel.legendChanged.connect(self._on_legend_changed)
            if hasattr(self.overlay_panel, "regionsChanged"):
                self.overlay_panel.regionsChanged.connect(self._on_regions_changed)
            if hasattr(self.overlay_panel, "marksChanged"):
                self.overlay_panel.marksChanged.connect(self._on_legend_changed)
            if hasattr(self, "sectionAlongRequested"):
                self.overlay_panel.sectionRequested.connect(self.sectionAlongRequested.emit)
            if self.map_panel is not None:
                self.overlay_panel.sync_content(self.map_panel.state()["content"])
                self.map_panel.attach_overlays(self.overlay_panel)
            self._overlay_tab = self.overlay_panel
        else:
            self._overlay_tab = self._message_tab(self._map_why)
        self.tabs.addTab(self._overlay_tab, "Overlays")
        self.tabs.setTabToolTip(self.tabs.indexOf(self._overlay_tab),
                                "Markers, text, arrows and shapes on the map; cities; "
                                "day and night")

        # Saved views, shared with Projection Studio.
        self.views_panel = None
        if self.map_panel is not None:
            from esdtools.tools.map_workspace.views import ViewsPanel
            self.views_panel = ViewsPanel(self.S, self.map_panel.state)
            self.views_panel.openRequested.connect(self.open_view)
            # The Map tab's Load ▾ lists them too.
            self.map_panel.views_source = lambda: [
                (str(st.get("name") or f"View {i + 1}"),
                 lambda k=i: self.open_saved_view(k))
                for i, st in enumerate(self.views_panel.views)]
            self.views_panel.exportRequested.connect(lambda: self.export_code(True))
            self.views_panel.message.connect(self._flash)
            self._views_tab = self.views_panel
            if not self.VIEWS_TAB:
                self.map_panel.add_bottom(self._build_views_card())
        else:
            self._views_tab = self._message_tab(self._map_why)
        if self.VIEWS_TAB:
            self.tabs.addTab(self._views_tab, "Views")
            self.tabs.setTabToolTip(self.tabs.indexOf(self._views_tab),
                                    "Saved views: keep the maps you like, and export them "
                                    "together as one script")
        else:
            self._views_tab = self._overlay_tab     # the last tab of the deck
        self.update_tab_reset()

        if self.view is not None:
            canvas = self.view.canvas
            canvas.stateEdited.connect(self._on_canvas_edit)
            canvas.labelsDropped.connect(
                lambda: self._flash("Gridline labels can't be drawn on this projection."))
            if hasattr(canvas, "noteRaised"):
                canvas.noteRaised.connect(self._flash)
            if hasattr(canvas, "rendered"):
                canvas.rendered.connect(self._on_rendered)
            if hasattr(canvas, "vectorsDrawn") and hasattr(self, "_on_vectors_drawn"):
                canvas.vectorsDrawn.connect(self._on_vectors_drawn)
            self.view.saveRequested.connect(self.save_figure)
            if hasattr(canvas, "meanDrawn") and hasattr(self, "_on_mean_drawn"):
                # The area-weighted mean of each full drawing (the Plot page
                # shows it in the layer list under the map).
                canvas.meanDrawn.connect(self._on_mean_drawn)
            if hasattr(self.view, "statsRequested"):
                if hasattr(self, "show_statistics"):
                    self.view.statsRequested.connect(self.show_statistics)
                else:                           # no layers here: no statistics
                    self.view.stats_btn.hide()
                    self.view.tools.remove(self.view.stats_btn)
            if hasattr(self.view, "swipeRequested"):
                if hasattr(self, "show_swipe"):
                    self.view.swipeRequested.connect(self.show_swipe)
                else:                           # no layers here: nothing to compare
                    self.view.swipe_btn.hide()
                    self.view.tools.remove(self.view.swipe_btn)
            if hasattr(self.view, "snap_btn"):
                if hasattr(self, "_hook_snapshot_button"):
                    self._hook_snapshot_button()
                else:                           # no layers here: no snapshots
                    self.view.snap_btn.hide()
                    self.view.tools.remove(self.view.snap_btn)
            if hasattr(self.view, "point_btn"):
                if hasattr(self, "show_point_series"):
                    canvas.pointPicked.connect(self.show_point_series)
                if hasattr(self, "show_region_series") and hasattr(canvas, "regionPicked"):
                    canvas.regionPicked.connect(self.show_region_series)
                else:                           # no layers here: no time series
                    self.view.point_btn.hide()
                    self.view.tools.remove(self.view.point_btn)
            canvas.show_state(self.map_panel.state())
            op = self.overlay_panel
            if op is not None:
                op.toolRequested.connect(canvas.set_overlay_tool)
                op.greatDefaultChanged.connect(self._on_great_default)
                op.set_center_provider(canvas.view_center)
                if hasattr(self, "find_fields"):
                    op.set_field_provider(self.find_fields)
                canvas.overlayToolChanged.connect(op.set_tool)
                canvas.shapeDrawn.connect(op.add_drawn)
                canvas.overlayPlaced.connect(op.add_drawn)
                canvas.overlayEdited.connect(op.replace_item)
                canvas.overlayClicked.connect(self._on_overlay_clicked)
                if getattr(op, "lock_chip", None) is not None:
                    op.lock_chip.toggled.connect(
                        lambda on, o=op: self.set_tab_locked(o, bool(on)))
                canvas.overlayDeleteRequested.connect(op.delete_item)
                if hasattr(canvas, "legendPlaced") and hasattr(op, "show_legend_place"):
                    canvas.legendPlaced.connect(op.show_legend_place)
                if hasattr(canvas, "sectionBoxDrawn") and hasattr(op, "find_in_plot"):
                    # Find extremes on a Section or Hovmöller: a box on the plot.
                    op.plotBoxRequested.connect(canvas.set_section_box)
                    canvas.sectionBoxEnded.connect(op.plot_box_ended)
                    canvas.sectionBoxDrawn.connect(op.find_in_plot)
                    op.wholePlotRequested.connect(
                        lambda: op.find_in_plot(canvas.plot_limits()))

        self.saver = FigureSaver(self)
        self.saver.saved.connect(self._on_saved)
        self._content_timer = QTimer(self)
        self._content_timer.setSingleShot(True)
        self._content_timer.setInterval(CONTENT_DELAY_MS)
        self._content_timer.timeout.connect(self._push_content_now)
        self._finish_build()
        self._update_subtitle()
        if self.map_panel is not None:
            # Bring the stored images in line with the chosen size once the map is up.
            QTimer.singleShot(TIDY_DELAY_MS, self.map_panel.tidy_images)

    # ======================================================================
    # Hooks (a subclass replaces these)
    # ======================================================================
    def _init_state(self):
        """hook: the subclass's own attributes, before anything is built."""

    def _initial_map_state(self) -> Dict[str, Any]:
        """hook: the map to start from."""
        return mb.default_state(prefs.get("map_style"), prefs.get("map_background"),
                                prefs.get("map_detail"))

    def _topbar_actions(self, bar: QHBoxLayout, C) -> None:
        """hook: the top bar's buttons after Undo and Redo."""
        bar.addWidget(self._make_save_button(C))

    def _build_below_map(self, map_col: QVBoxLayout) -> None:
        """hook: anything under the map (the Plot page's time bar)."""

    def _build_deck_top(self, lay: QVBoxLayout) -> bool:
        """hook: controls above SETTINGS FOR in the deck; True if any."""
        return False

    def _add_tabs_after_map(self) -> None:
        """hook: settings tabs between Map and Overlays."""

    def _finish_build(self) -> None:
        """hook: the last step of building the page."""
        self._start_history()

    def _start_history(self):
        self._history_ids = []
        self._record_history()
        self._changes_timer.start()

    def _render_layers(self) -> list:
        """hook: the data layers to draw on the map (none here)."""
        return []

    def _before_draw(self) -> None:
        """hook: just before the map is drawn again."""

    def _restore_extra(self, snap: Dict[str, Any]) -> None:
        """hook: undo / redo: what the subclass keeps in a snapshot."""

    def _apply_figure_extra(self, figure: Dict[str, Any], opts: Dict[str, Any]) -> None:
        """hook: a saved plot's settings the subclass keeps (apply_state)."""

    def _after_state_applied(self) -> None:
        """hook: after apply_state."""

    def _on_studio_requested(self):
        """hook: the Map tab's Projection Studio button."""

    def apply_map(self, map_state: Dict[str, Any], source: str = "") -> bool:
        """A map from elsewhere (Projection Studio's Apply, or a saved map):
        its projection, view and map content. The figure's titles, overlays
        and layers stay as they are."""
        if self.map_panel is None or not isinstance(map_state, dict):
            return False
        try:
            st = self.S.cg.normalize(copy.deepcopy(map_state))
        except Exception as exc:              # noqa: BLE001 - not a map
            self._flash(f"That isn't a map Plot Studio can use: {exc}")
            return False
        st["content"]["shapes"] = list(self.map_panel.state()["content"].get("shapes") or [])
        st["name"] = ""
        self._set_map_state(st)
        if source:
            self._flash(f"Map applied from {source}.")
        return True

    def load_map_file(self, path: str = "") -> bool:
        """"Load projection": a map saved from Projection Studio (Save map…),
        a map state (.json), or the map of a saved plot (.pstudio)."""
        if not path:
            from PySide6.QtWidgets import QFileDialog
            path, _ = QFileDialog.getOpenFileName(
                self, "Load a projection", "",
                "Maps (*.json *.pstudio);;Projection Studio map (*.json);;"
                "Plot Studio plot (*.pstudio);;All files (*)")
            if not path:
                return False
        from esdtools.tools.projection_studio.app import read_start
        try:
            start = read_start(path)
        except Exception as exc:              # noqa: BLE001 - said on the page
            self._flash(f"Couldn't read {os.path.basename(path)}: {exc}")
            return False
        if not start or not isinstance(start[0], dict) or "projection" not in start[0]:
            self._flash(f"{os.path.basename(path)} has no map in it.")
            return False
        return self.apply_map(start[0], os.path.basename(path))

    def _suggest_titles(self):
        """hook: titles from the data (the Plot page's layers)."""
        self._flash("There are no layers to take a title from.")

    def _on_order_requested(self, _group: str, _above: bool):
        """hook: layers over or under the fills (the Plot page's layers)."""
        self._flash("There are no layers to put over or under the fills.")

    # ======================================================================
    # Construction
    # ======================================================================
    def _build_topbar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.topbar = bar
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel(self.PAGE_TITLE)
        title.setStyleSheet(f"color: {PS['TEXT']}; font-size: 20px; font-weight: 600;")
        title.setTextFormat(Qt.RichText)
        self.page_title = title
        # Reset plot: every setting on the page's tabs back to its default (the
        # data stays), beside the page's name, as far left as can be.
        # (In a widget of its own, kept: a loose layout put in another loose
        # layout was deleted by Python when this function returned, taking the
        # title and the button out from under Qt's application-wide event
        # filter: a crash opening Projection Studio.)
        self._name_box = QWidget()
        name_row = QHBoxLayout(self._name_box)
        name_row.setContentsMargins(0, 0, 0, 0)
        name_row.setSpacing(12)
        name_row.addWidget(title)
        self.reset_all_btn = None
        if self.S is not None:
            C, T = self.S.C, self.S.T
            self.reset_all_btn = C.ghost_button(
                self.RESET_WORDS, lambda _c=False: self.reset_everything(),
                "Every setting on the tabs beside the map (the map, the overlays"
                + (", the figure and each layer" if self.HAS_LAYERS else "")
                + ") back to its default. The data stays loaded; Undo brings the "
                "settings back. You are asked first.", height=26, pad_x=10)
            self.reset_all_btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
            C.danger_style(self.reset_all_btn)
            C.fit_text(self.reset_all_btn, 10)
            name_row.addWidget(self.reset_all_btn, 0, Qt.AlignVCenter)
        # (Delete layer is on a layer's right-click menu: its button in the deck,
        # and its line under the map; no longer in the top bar.)
        self.delete_layer_btn = None
        name_row.addStretch(1)
        titles.addWidget(self._name_box)
        self.subtitle = QLabel()
        self.subtitle.setStyleSheet(f"color: {PS['MUTED']}; font-size: 13px;")
        self.subtitle.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        titles.addWidget(self.subtitle)
        bar.addLayout(titles, 1)
        self.save_btn = None
        if self.S is not None:
            C = self.S.C
            self.undo_btn = C.ghost_button("↶  Undo", self.undo,
                                           "Undo the last change on this page  (Ctrl/⌘+Z)")
            self.redo_btn = C.ghost_button("↷  Redo", self.redo,
                                           "Redo what was undone  (Ctrl/⌘+Shift+Z)")
            # Undo says what it undoes ("Undo Opacity"), as wide whatever it says;
            # ▾ beside it lists the last steps by name, to go back several at once.
            for w in (self.undo_btn, self.redo_btn):
                w.setFixedWidth(self.UNDO_W)
                w._esd_plain = w.text()        # (named: _name_button)
            self.steps_btn = self._make_steps_button(C)
            undo_pair = QHBoxLayout()
            undo_pair.setSpacing(2)
            undo_pair.addWidget(self.undo_btn)
            if self.steps_btn is not None:
                undo_pair.addWidget(self.steps_btn)
            bar.addLayout(undo_pair)
            bar.addWidget(self.redo_btn)
            bar.addSpacing(10)
            self._topbar_actions(bar, C)
            for keys, slot in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo)):
                sc = QShortcut(QKeySequence(keys), self)
                sc.setContext(Qt.WidgetWithChildrenShortcut)
                sc.activated.connect(slot)
            self._update_history_buttons()
        else:
            self.undo_btn = self.redo_btn = None
            self._topbar_actions_plain(bar)
        return bar

    #: The top bar's reset (beside the page's name).
    RESET_WORDS = "Reset all"

    def reset_everything(self, ask: bool = True) -> bool:
        """Reset plot: the Map and Overlays tabs (and a subclass's own:
        _reset_more) back to their defaults, as one step to undo."""
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Reset every setting",
                           "Put every setting on the tabs beside the map (the map, the "
                           "overlays" + (", the figure and each layer" if self.HAS_LAYERS
                                         else "") + ") back to its default?\n\n"
                           "The data stays loaded. Undo brings the settings back.",
                           yes=self.RESET_WORDS):
                return False
        if self.map_panel is not None:
            self.map_panel.reset_all(ask=False)
        if self.overlay_panel is not None and hasattr(self.overlay_panel, "reset_all"):
            self.overlay_panel.reset_all(ask=False)
        self._reset_more()
        self._push_content()
        self._flash("Every setting is back to its default. Undo brings them back.")
        return True

    def _reset_more(self) -> None:
        """hook: the subclass's own tabs back to their defaults (Reset plot)."""

    def _topbar_actions_plain(self, bar: QHBoxLayout) -> None:
        """The top bar when the map can't be drawn (no Cartopy)."""
        from esdtools.ui.widgets import GhostButton
        self.save_btn = GhostButton("Save figure", "file")
        self.save_btn.clicked.connect(self.save_figure)
        bar.addWidget(self.save_btn)

    def _make_save_button(self, C):
        self.save_btn = C.ghost_button("⤓  Save figure", self.save_figure,
                                       "Save the map as PNG, PDF, SVG or JPEG")
        return self.save_btn

    def _build_deck(self) -> QWidget:
        """The deck: whose settings are open (and, from a subclass, what is
        shown), in the navigation sidebar's colors, so it reads as controls,
        not as settings."""
        box = QFrame()
        box.setObjectName("deck")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(12, 8, 12, 10)
        lay.setSpacing(6)
        self._deck_lay = lay
        self._deck_has_top = bool(self._build_deck_top(lay))
        return box


    def set_map_locked(self, on: bool) -> None:
        """Lock map: the map's view can't be changed on the map itself; a
        padlock on Map in the deck."""
        self._map_locked = bool(on)
        canvas = getattr(self.view, "canvas", None) if self.view is not None else None
        if canvas is not None:
            canvas.view_locked = bool(on)
        if self.map_panel is not None:
            # Its settings greyed too, as a locked layer's (not its head row).
            from esdtools.ui import locks
            locks.set_panel_locked(self.map_panel, on)
            self.tabs.set_tab_icon(self.map_panel, "lock" if on else "")
            if self.map_panel.lock_chip.isChecked() != bool(on):
                self.map_panel.lock_chip.set_checked_silent(bool(on))
        self._flash("The map is locked: its settings, and dragging and zooming on it, leave "
                    "it as it is." if on else "The map is unlocked.")
        self.update_tab_reset()

    def _reset_open_tab(self) -> None:
        w = self.tabs.currentWidget()
        reset = getattr(w, "reset_all", None)
        if callable(reset):
            reset()

    def layer_number(self, layer):
        """A layer's number, as the sidebar's L1, L2 ... (None: not one)."""
        layers = getattr(self, "_layers", None) or []
        for k, other in enumerate(layers, start=1):
            if other is layer:
                return k
        return None

    def _delete_open_layer(self) -> None:
        """hook: Delete layer (the top bar) for the layer tab that is open."""

    def update_tab_reset(self) -> None:
        """The deck's Reset names the open tab: Reset map, Reset overlays,
        Reset figure, Reset Layer 1 (a long name cut with …, whole in the
        tip); greyed for a tab with nothing to reset."""
        btn = getattr(self, "tab_reset_btn", None)
        if btn is None:
            return
        i = self.tabs.currentIndex()
        if not 0 <= i < self.tabs.count():
            i = -1
        w = self.tabs.widget(i) if i >= 0 else None
        from esdtools.ui import locks
        can = callable(getattr(w, "reset_all", None)) and not locks.is_locked(w)
        name = self.tabs.tabText(i) if i >= 0 else ""
        words = ""
        if getattr(w, "layer", None) is None:
            name = name.lower()                 # map, overlays, figure
        elif hasattr(self.tabs, "tab_subtitle"):
            words = self.tabs.tab_subtitle(w)
        type_label = getattr(self, "tab_type_label", None)
        if type_label is not None:
            type_label.setText(words)
        full = f"Reset {name}" if can and name else "Reset"
        btn.setText(elide(full, DeckButton.FONT_PX, tab_reset_width() - 16 - RESET_ICON_W))
        btn.setEnabled(can)
        btn.setToolTip(f"{full}: every setting on this tab back to its default (you are "
                       "asked first)" if can else "Nothing to reset on this tab")
        delete = getattr(self, "delete_layer_btn", None)
        if delete is not None:
            layer = getattr(w, "layer", None)
            delete.setEnabled(layer is not None and not locks.is_locked(w))
            number = self.layer_number(layer) if layer is not None else None
            delete.setText(f"Delete layer {number}" if number else "Delete layer")
            delete.setToolTip(f"Delete {layer.name} from the plot, as Load Data's Delete "
                              "layer (you are asked first)" if layer is not None else
                              "Delete layer: open a layer's settings (Settings for) first")

    def _deck_label(self, text: str, tip: str = "", small: bool = True) -> QLabel:
        label = QLabel(text)
        # (A QLabel selector: plain declarations would reach the tooltip too.)
        label.setStyleSheet(
            f"QLabel {{ color: {CT.SIDEBAR_MUTED}; background: transparent; "
            + ("font-size: 11px; font-weight: 700; letter-spacing: 1px; padding: 2px 2px 0 2px;"
               if small else "font-size: 13px;") + " }")
        if tip:
            label.setToolTip(tip)
        return label

    def _even(self, chip, text: str):
        """A deck chip: its column's width exactly (all the same), its text
        shortened with … when it doesn't fit (the whole name is in the tip)."""
        chip.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        chip.setMinimumWidth(0)
        short = elide(text, DeckButton.FONT_PX, deck_col_width())
        if short != text:
            chip.setText(short)

    def _follow_system_style(self):
        """'Auto' map style follows the system's appearance, as in Projection Studio."""
        hints = QGuiApplication.styleHints()
        scheme = getattr(hints, "colorScheme", None)
        style = "dark"
        if scheme is not None:
            try:
                if scheme() == Qt.ColorScheme.Light:
                    style = "light"
            except Exception:                  # noqa: BLE001
                pass
        self.S.cg.set_auto_style(style)

    @staticmethod
    def _message_tab(text: str) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(4, 8, 4, 8)
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {PS['MUTED']}; font-size: 13px;")
        lay.addWidget(label)
        lay.addStretch()
        return page

    # ======================================================================
    # Plot states (the map and the figure settings)
    # ======================================================================
    def figure_state(self) -> Dict[str, Any]:
        """What this page keeps besides the map (and the subclass's own)."""
        mp = self.map_panel
        return {"show_map": self._show_map, "show_overlays": self._show_overlays,
                "overlay": mp.overlay() if mp else {},
                "axes": mp.axis_labels() if mp else {},
                "titles": mp.titles() if mp else {},
                "legend": self.legend_options(), "marks": self.marks_options(),
                "regions": self.regions_options(), "inset": self.inset_options(),
                "annotations": self._annotations}

    def apply_state(self, map_state: Dict[str, Any], figure: Dict[str, Any]):
        """Show a saved map and figure settings."""
        if self.map_panel is None:
            return
        opts = map_render.options_for(figure)
        self._show_map = opts["show_map"]
        self._show_overlays = opts["show_overlays"]
        self._apply_figure_extra(figure, opts)
        self.map_panel.set_overlay(opts["overlay"])
        self.map_panel.set_axis_labels(opts["axes"])
        self.map_panel.set_titles_silent(opts["titles"])
        self._annotations = ov.normalize_all(opts["annotations"])
        if map_state:
            map_state = self._absorb_studio_shapes(map_state)
        if self.overlay_panel is not None:
            self.overlay_panel.set_items(self._annotations)
            if hasattr(self.overlay_panel, "set_legend"):
                self.overlay_panel.set_legend(figure.get("legend") if figure else None)
                if hasattr(self, "_sync_legend_show"):
                    self._sync_legend_show()
            if hasattr(self.overlay_panel, "set_marks"):
                self.overlay_panel.set_marks((figure or {}).get("marks") or [])
            if hasattr(self.overlay_panel, "set_regions"):
                self.overlay_panel.set_regions((figure or {}).get("regions"))
            if hasattr(self.overlay_panel, "set_inset"):
                self.overlay_panel.set_inset((figure or {}).get("inset"))
        self._sync_overlay_editing()
        if map_state:
            self._set_map_state(map_state)
        self._after_state_applied()
        self._update_subtitle()
        if hasattr(self, "_sync_show_buttons"):
            self._sync_show_buttons()           # (the Plot page's All / None)
        self._push_content()

    def map_state(self) -> Optional[Dict[str, Any]]:
        return self.map_panel.state() if self.map_panel else None

    def figure_options(self) -> Dict[str, Any]:
        mp = self.map_panel
        return map_render.options_for({
            "show_map": self._show_map, "show_overlays": self._show_overlays,
            "overlay": mp.overlay() if mp is not None else {},
            "axes": mp.axis_labels() if mp is not None else {},
            "titles": mp.titles() if mp is not None else {},
            "font_family": str(prefs.get("font_family") or ""),
            "legend": self.legend_options(), "marks": self.marks_options(),
            "regions": self.regions_options(), "inset": self.inset_options(),
            "annotations": self._drawn_annotations()})

    def _drawn_annotations(self, items=None) -> List[Dict[str, Any]]:
        """The overlays as drawn: the gridline labels placed by hand (the Map
        tab's By hand) only while Gridline labels is By hand, labels on."""
        items = self._annotations if items is None else items
        hand = False
        if self.map_panel is not None:
            c = self.map_panel.state()["content"]
            hand = bool(c.get("gridlines") and c.get("labels")) and \
                self.map_panel.cg.label_spec(c)["place"] == "hand"
        if hand:
            return items
        return [dict(it, visible=False) if it.get("kind") == "text" and it.get("grid") else it
                for it in items]

    def _save_options(self) -> Dict[str, Any]:
        opts = self.figure_options()
        if prefs.get("save_full"):
            opts["thin"], opts["stride"] = False, 1     # the final figure: every point
        return opts

    # ======================================================================
    # Showing and hiding
    # ======================================================================
    def set_map_visible(self, on: bool):
        self._show_map = bool(on)
        if self._map_chip is not None:
            self._map_chip.set_checked_silent(self._show_map)
        self._mark_hidden_tabs()
        self._update_subtitle()
        self._push_content()

    def _mark_hidden_tabs(self) -> None:
        """The Map and Overlays not shown: their deck buttons struck through
        (as a hidden layer's), in Show layers and Settings for."""
        for chip, panel, shown in ((self._map_chip, self.map_panel, self._show_map),
                                   (self._overlays_chip, self.overlay_panel,
                                    self._show_overlays)):
            if chip is not None and hasattr(chip, "set_hidden"):
                chip.set_hidden(not shown)
            if panel is not None and hasattr(self.tabs, "set_tab_hidden_layer"):
                self.tabs.set_tab_hidden_layer(panel, not shown)

    # -- Lock map / overlays / figure / layer (ui/locks.py) --------------------------
    def toggle_lock(self, panel) -> None:
        """A right-click's Lock / Unlock on a deck button: its tab's lock."""
        chip = getattr(panel, "lock_chip", None)
        if chip is not None:
            chip.setChecked(not chip.isChecked())   # (its toggled does the rest)

    def set_tab_locked(self, panel, on: bool) -> None:
        """Lock overlays / figure / layer: the tab's settings greyed (not its
        head row), a padlock on its button in Settings for."""
        from esdtools.ui import locks
        if panel is self.map_panel:
            self.set_map_locked(on)
            return
        locks.set_panel_locked(panel, on)
        self.tabs.set_tab_icon(panel, "lock" if on else "")
        chip = getattr(panel, "lock_chip", None)
        if chip is not None and chip.isChecked() != bool(on):
            chip.set_checked_silent(bool(on))
        if panel is self.overlay_panel and on:
            self.overlay_panel.select(-1)      # (nothing on the map to drag)
        name = getattr(getattr(panel, "layer", None), "name", "") or (
            "The overlays" if panel is self.overlay_panel else "The figure")
        self._flash(f"{name} locked: its settings can't be changed until unlocked."
                    if on else f"{name} unlocked.")
        self.update_tab_reset()

    def _deck_menu(self, panel, button, pos) -> None:
        """Right-click on a deck button (Show layers or Settings for): the
        page's own items (_deck_menu_items: Rename… a layer), then Lock /
        Unlock its tab, then the page's last ones (_deck_menu_last: Delete)."""
        from PySide6.QtWidgets import QMenu
        menu = QMenu(button)
        self._deck_menu_items(menu, panel)
        chip = getattr(panel, "lock_chip", None)
        if chip is not None:
            words = chip.text().replace("&", "")
            act = menu.addAction(("Unlock" + words[4:]) if chip.isChecked() else words)
            act.triggered.connect(lambda _c=False, p=panel: self.toggle_lock(p))
        self._deck_menu_last(menu, panel)
        if menu.isEmpty():
            return
        menu.exec(button.mapToGlobal(pos))

    def _deck_eye(self, widget):
        """hook: (shown, toggle) for a tab whose thing can be shown or hidden
        from its deck button's eye (ONE_ROW_DECK), else None."""
        return None

    def _deck_menu_items(self, menu, panel) -> None:
        """hook: a page's own items at the top of a deck button's menu."""

    def _deck_menu_last(self, menu, panel) -> None:
        """hook: a page's items at the very end of a deck button's menu, after
        Lock (Delete layer…, set apart)."""

    def _hook_deck_menu(self, button, panel) -> None:
        if button is None or panel is None:
            return
        try:
            button.setContextMenuPolicy(Qt.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda pos, b=button, p=panel: self._deck_menu(p, b, pos))
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass

    def set_overlays_visible(self, on: bool):
        self._show_overlays = bool(on)
        if self._overlays_chip is not None:
            self._overlays_chip.set_checked_silent(self._show_overlays)
        self._mark_hidden_tabs()
        self._sync_overlay_editing()
        self._update_subtitle()
        self._note_change()
        self._push_content()

    # ======================================================================
    # Settings from elsewhere
    # ======================================================================
    # -- What did I change? (the Map and Overlays tabs, as a layer's tab) --------------
    def show_tab_changes(self) -> None:
        """Each box of the Map and Overlays tabs: how many of its settings are
        not as a new map has them ("2 changed", named in the tooltip; a click
        its Reset, which asks first). tools/map_workspace/map_changes.py."""
        mp, op = self.__dict__.get("map_panel"), self.__dict__.get("overlay_panel")
        if mp is None:
            return
        from esdtools.render import map_render as mr
        from esdtools.tools.map_workspace import map_changes as mc
        try:
            found = mc.changes(mp.state(), self._initial_map_state(), self.figure_options(),
                               mr.DEFAULT_OPTIONS,
                               op.all_items() if op is not None else ())
        except Exception:                      # noqa: BLE001 - (being built)
            return
        if self.__dict__.get("_caption_own"):
            found["CAPTION"] = ["Edited by you"]
        resets = {"PARAMETERS": mp._reset_params, "VIEW": mp._reset_view,
                  "MAP CONTENT": mp._reset_content_card,
                  "GRIDLINES & LABELS": mp._reset_lines_card, "TITLES": mp._reset_titles,
                  "AXIS LABELS": mp._reset_axes,
                  "PLOT BACKGROUND": lambda: mp._set_edge(figure_color=None)}
        if op is not None:
            resets.update({"LEGEND": op.reset_legend, "STANDARD REGIONS": op.reset_regions})
        for panel in (mp, op):
            folds = getattr(panel, "folds", None) if panel is not None else None
            for card in (folds.cards if folds is not None else ()):
                title = card.title().upper()
                names = found.get(title, [])
                card.set_changed(len(names), names, on_click=resets.get(title),
                                 compact=bool(card.__dict__.get("_crowded")))

    def apply_map_options(self, projection: str = "", region: str = "") -> List[str]:
        """--projection and --region from the command line. Returns warnings."""
        warnings: List[str] = []
        if not (projection or region):
            return warnings
        if self.map_panel is None:
            return [f"--projection/--region ignored: {self._map_why}"]
        state = self.map_panel.state()
        if projection:
            key = mb.find_projection(projection)
            if key is None:
                names = ", ".join(label for _c, _k, label in mb.projection_names())
                warnings.append(f"unknown projection '{projection}'. Choose from: {names}")
            else:
                state = mb.with_projection(state, key)
        if region:
            name = mb.find_region(region)
            if name is None:
                warnings.append(f"unknown region '{region}'")
            else:
                try:
                    state = mb.with_region(state, name)
                except Exception as exc:        # noqa: BLE001
                    warnings.append(f"couldn't fit {name}: {exc}")
        self._set_map_state(state)
        return warnings

    def _apply_plot_size(self):
        """Settings' plot size: fill the page (auto), or a fixed width x height."""
        if self.view is None:
            return
        if prefs.get("plot_size") == "fixed":
            w = max(200, int(prefs.get("plot_width") or 1200))
            h = max(150, int(prefs.get("plot_height") or 800))
            self.map_scroll.setWidgetResizable(False)
            self.view.setMinimumSize(0, 0)
            self.view.setFixedSize(w, h)
        else:
            self.view.setMinimumSize(0, 0)
            self.view.setMaximumSize(16777215, 16777215)
            self.map_scroll.setWidgetResizable(True)

    def apply_preference(self, key: str, value):
        """A preference changed on the Settings page."""
        if key in ("plot_size", "plot_width", "plot_height"):
            self._apply_plot_size()
            return
        if self.map_panel is None:
            return
        if key == "map_mean":
            if hasattr(self, "_update_layer_info"):
                self._update_layer_info()
            return
        if key == "layered_redraw":
            if self.view is not None:
                self.view.canvas.set_layered(bool(value))
            self._push_content()
            return
        if key in ("font_family", "vector_correct", "screen_fine"):
            self._push_content()
            return
        if key in ("tidy_units", "unit_brackets"):
            # every layer's labels change: nothing drawn before is kept
            if self.view is not None:
                self.view.canvas.set_layered(bool(prefs.get("layered_redraw")))
            self._push_content()
            return
        content_keys = {"map_style": "style", "map_background": "background",
                        "map_detail": "scale"}
        if key in content_keys:
            state = self.map_panel.state()
            if state["content"].get(content_keys[key]) == value:
                return
            state["content"][content_keys[key]] = value
            if key == "map_background":
                state["content"]["relief_scale"] = None
            self._set_map_state(state)

    def shutdown(self):
        if self.view is not None:
            self.view.canvas.shutdown()

        self._update_history_buttons()

    # ======================================================================
    # Drawing
    # ======================================================================
    def _push_content(self):
        """Layers or figure options changed: redraw soon (changes are gathered)."""
        self._content_timer.start()
        self._note_change()

    def _push_content_now(self):
        self._content_timer.stop()
        self._before_draw()
        if self.view is not None:
            self.view.canvas.set_content(self._render_layers(), self.figure_options())

    def _set_map_state(self, state: Dict[str, Any]):
        """A new map from anywhere but the canvas: show it in the tab and draw it."""
        if self.map_panel is None:
            return
        self.map_panel.set_state(state)
        self._on_map_changed(self.map_panel.state())

    def _on_map_changed(self, state):
        self._note_change()
        if getattr(self, "overlay_panel", None) is not None:
            self.overlay_panel.sync_content(state["content"])
        if self.view is not None:
            self.view.canvas.show_state(state)
        # The gridline labels placed by hand show only with By hand chosen.
        shown = [it.get("visible", True) for it in self._drawn_annotations()]
        if shown != getattr(self, "_hand_shown", shown):
            self._sync_overlay_editing()
            self._push_content()
        self._hand_shown = shown
        self._update_subtitle()
        if getattr(self, "views_panel", None) is not None:
            self.views_panel.refresh(state)
        style = state["content"].get("style")
        if style and style != prefs.get("map_style"):
            prefs.put("map_style", style)
            self.mapStyleChanged.emit(style)

    def legend_options(self) -> Dict[str, Any]:
        """The Overlays tab's Legend card (figure options › legend)."""
        op = self.overlay_panel
        return op.legend() if op is not None and hasattr(op, "legend") else {}

    def marks_options(self) -> List[Dict[str, Any]]:
        """Find extremes' marks on a Section or Hovmöller (figure options › marks)."""
        op = self.overlay_panel
        return op.marks() if op is not None and hasattr(op, "marks") else []

    def regions_options(self) -> Dict[str, Any]:
        """The Overlays tab's Standard regions (render/region_outlines.py)."""
        op = self.overlay_panel
        return op.regions_options() if op is not None and hasattr(op, "regions_options") \
            else {}

    def inset_options(self) -> Dict[str, Any]:
        """The Overlays tab's Map inset (render/insets.py)."""
        op = self.overlay_panel
        return op.inset_options() if op is not None and hasattr(op, "inset_options") else {}

    def _on_regions_changed(self):
        self._note_change()
        self._push_content()

    def _on_legend_changed(self):
        if hasattr(self, "_sync_legend_show"):
            self._sync_legend_show()           # (the layers' Legend cards › Show)
        self._note_change()
        self._push_content()

    def _on_annotations_changed(self):
        if self.overlay_panel is None:
            return
        self._annotations = self.overlay_panel.items()
        self._sync_overlay_editing()
        self._note_change()
        self._push_content()

    def _sync_overlay_editing(self):
        """Show the Overlays tab's items on the map for editing: the selected
        one gets its handles."""
        if self.view is not None and self.overlay_panel is not None:
            if self._show_overlays:
                self.view.canvas.set_overlays(
                    self._drawn_annotations(self.overlay_panel.items()),
                    self.overlay_panel.selected_index())
            else:                               # hidden: nothing to click or drag
                self.view.canvas.set_overlays([], -1)

    def _on_overlay_clicked(self, index: int):
        """An overlay was clicked on the map (or the empty map, to let go)."""
        if self.overlay_panel is None:
            return
        items = self.overlay_panel.items()
        from esdtools.ui import locks
        if locks.is_locked(self.overlay_panel) and 0 <= index < len(items) \
                and not items[index].get("grid"):
            # Lock overlays: nothing on the map to choose, move or change.
            self.overlay_panel.select(-1)
            self._flash("The overlays are locked: unlock them (Overlays tab, or a "
                        "right-click on Overlays above) to change them.")
            return
        self.overlay_panel.select(index)
        items = self.overlay_panel.items()
        if 0 <= index < len(items) and items[index].get("grid") and self.map_panel is not None:
            # A gridline label placed by hand: its row in the Map tab's list.
            self.tabs.setCurrentWidget(self.map_panel)
        elif index >= 0:
            self.tabs.setCurrentWidget(self.overlay_panel)

    def _on_great_default(self, on: bool):
        if self.view is not None:
            self.view.canvas.great_circle_default = bool(on)

    def _on_overlay_content(self, path: str, value, commit: bool):
        """Cities or day & night changed on the Overlays tab: they are part of
        the map (its content), so they go into its state."""
        if self.map_panel is None:
            return
        st = copy.deepcopy(self.map_panel.state())
        updates = value.items() if path == "content" else [(path, value)]
        for key_path, new in updates:
            target = st["content"]
            keys = key_path.split(".")
            for key in keys[:-1]:
                target = target.setdefault(key, {})
            target[keys[-1]] = copy.deepcopy(new)
        st = mb.normalize(st)
        if st["content"] == self.map_panel.state()["content"]:
            return
        # Night lights in high detail are a large download: ask first.
        st = self.map_panel.confirm_downloads(st)
        self._set_map_state(st)

    def _absorb_studio_shapes(self, state: Dict[str, Any],
                              replace: bool = False) -> Dict[str, Any]:
        """Shapes that came in as part of a map (a saved view, Projection
        Studio's old window, an older plot) become Overlays items; the map
        itself keeps none, so they aren't drawn twice."""
        content = state.get("content") or {}
        if "shapes" not in content:
            return state
        st = copy.deepcopy(state)
        shapes = st["content"].pop("shapes", None) or []
        great = bool(st["content"].pop("shapes_great_circle", False))
        st["content"]["shapes"] = []
        if shapes or replace:
            try:
                self._annotations = ov.merge_studio_shapes(self._annotations, shapes, great)
            except Exception:                      # noqa: BLE001 - keep the map anyway
                traceback.print_exc()
            if self.overlay_panel is not None:
                self.overlay_panel.set_items(self._annotations)
            self._sync_overlay_editing()
            self._push_content()
        return st

    def _on_canvas_edit(self, state, commit: bool):
        """The map was dragged, zoomed or reset on the canvas itself."""
        if self.map_panel is not None:
            self.map_panel.set_state(state)
        self.view.canvas.show_state(state, fast=not commit)
        if commit:
            self._update_subtitle()
            self._note_change()
            if self.views_panel is not None:
                self.views_panel.refresh(state)

    def _on_rendered(self, seconds: float, fast: bool):
        if not fast:
            self.render_info.setText(f"drawn in {seconds:.2f} s")
        hook = getattr(self, "_show_auto_shape", None)
        if callable(hook):                     # (the Plot page's Aspect ratio, Auto)
            hook()

    def _update_subtitle(self):
        if self.map_panel is None:
            self.subtitle.setText("")
            return
        bits = [mb.summary(self.map_panel.state())]
        if not self._show_map:
            bits.append("map hidden")
        if not self._show_overlays and self._annotations:
            bits.append("overlays hidden")
        self.subtitle.setText("  ·  ".join(bits))

    def _flash(self, text: str):
        self.status.setText(text)
        QTimer.singleShot(8000, lambda: self.status.setText("")
                          if self.status.text() == text else None)

