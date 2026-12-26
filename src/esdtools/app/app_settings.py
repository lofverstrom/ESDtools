"""
app_settings.py

Application-wide preferences (the Settings page), kept with QSettings so they
last between sessions, and the scroll guard that stops a trackpad from
changing dropdowns, number boxes and sliders by accident.
"""
from __future__ import annotations

import time
import weakref
from typing import Any, Dict

from PySide6.QtCore import QEvent, QObject, QSettings
from PySide6.QtWidgets import (
    QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QScrollBar,
    QTabBar, QWidget,
)

from esdtools import SETTINGS_ID  # noqa: E402
ORG, APP = SETTINGS_ID

#: Every preference with its default. The Settings page lists them.
DEFAULTS: Dict[str, Any] = {
    "remember_settings": False,      # keep these preferences for next time; off (the default)
                                      # forgets them all and starts from this list again
    "ui_theme": "afterglow",         # the interface's look (theme.THEMES), from the next start
    "ui_zoom": 100,                  # interface zoom in percent (ui/zoom.py), from the next start
    "colormap_studio_surface": "dark",   # dark | theme: Colormap Studio's own window
    "analysis_topics": True,         # Climate Analysis: analyses grouped by topic (from the next start)
    "studios_open": "window",        # window (pages of the main window) | separate (own windows)
    "map_style": "light",            # auto | dark | light (the figure's colors)
    "map_background": "none",        # none | fill | relief, for new maps
    "map_detail": "110m",            # 110m | 50m | 10m
    "field_cmap": "RdBu_r",          # starting colormap for filled and gridded layers
    "vector_style": "quiver",        # quiver | streamlines | barbs, for new vector layers
    "font_family": "",               # the figure's font; "" = matplotlib's default
    "vector_correct": True,          # east/north components turned into the map's frame
    "time_align": "hold",            # layers with different time steps: hold | interp | step
    "wheel_guard": True,             # scrolling doesn't change controls by accident
    "wheel_delay_ms": 700,
    "collapse_on_plot": True,        # fold the sidebar away when the Plot page opens
    "cards": "open",                 # the tabs' boxes: open | fold (ui/folding.py)
    # Paths in saved plots, scripts and notebooks: relative or ~/... (private),
    # not the full path with your user name (core/private_paths.py)
    "private_paths": True,
    # A log of what went wrong, kept on this computer (core/problem_log.py)
    "problem_log": True,
    "save_full": True,               # saved figures use every point (not Detail's thinning)
    "save_width_in": 10.0,
    "save_dpi": 200,
    "save_format": "png",
    "frames_dir": "",                # the time bar's "Save frames": where
    "frames_pattern": "{var}_{date}_step{step}",   # their names (timeline.py)
    "frames_format": "png",
    "frames_transparent": False,     # no background behind the map (not JPEG)
    "frames_tight": False,           # the empty margins trimmed
    "frames_part": "all",            # all | map (without colorbars)
    "frames_fields_image": False,    # PDF/SVG: shaded fields as one image (draw.save)
    "plot_size": "auto",             # the Plot page's figure: auto (fills the page) | fixed
    "plot_width": 1200,              # fixed: its size on screen, in pixels
    "plot_height": 800,
    "layered_redraw": True,          # restyling a layer redraws only that layer
    "screen_fine": False,            # the Plot page: as many points as device pixels (Retina)
    "timing_log": False,             # write how long each step takes (perf.py)
    "show_resources": False,         # CPU and memory under the map (core/resources.py)
    "read_ahead": True,              # the next time steps read while one is shown
    "read_in_pieces": True,          # big files and web data read in pieces with dask
    "tooltips": True,                # show tooltips (ui/tooltips.py)
    "map_mean": True,                # the area-weighted mean in the layer list under the map
    "tidy_units": True,              # units shown tidied: m s-1 as m/s (core/unit_text.py)
    "unit_brackets": "parens",       # units after a name: (m/s) | [m/s] (core/unit_text.py)
    # HDF5's file locking (off for files on network or SSHFS mounts that can't lock:
    # core/data_model.set_file_locking)
    "hdf5_file_locking": True,
    # Load Data › From the web › Through an SSH tunnel: the last server and ports (no secrets)
    "tunnel_host": "", "tunnel_remote_port": 8080, "tunnel_local_port": 8080,
    "tunnel_path": "",
}


def _qs() -> QSettings:
    return QSettings(ORG, APP)


def get(key: str) -> Any:
    default = DEFAULTS[key]
    value = _qs().value(f"prefs/{key}", default)
    try:
        if isinstance(default, bool):
            return value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes")
        if isinstance(default, int):
            return int(float(value))
        if isinstance(default, float):
            return float(value)
    except (TypeError, ValueError):
        return default
    return value


def put(key: str, value: Any) -> None:
    _qs().setValue(f"prefs/{key}", value)
    ScrollGuard.refresh()


def reset_all() -> None:
    qs = _qs()
    for key in DEFAULTS:
        qs.remove(f"prefs/{key}")
    ScrollGuard.refresh()


#: Kept across the "forget settings" reset regardless of "remember_settings":
#: the choice itself has to survive the reset it controls, and the interface
#: theme can only be changed with a restart, so forgetting it on every start
#: would make it impossible to actually change (Colormap Studio's surface goes
#: with it).
_ALWAYS_KEPT = {"remember_settings", "ui_theme", "colormap_studio_surface", "studios_open",
                "analysis_topics", "ui_zoom", "cards", "private_paths", "problem_log"}


def apply_startup_policy() -> None:
    """Forget last session's preferences unless "Remember settings" is on.

    Called once, at the very start of main.py, before theme.py (or anything
    else) reads a saved preference — so a forgotten map style and so on are
    gone from the very first frame, not just from the next Settings page
    visit. _ALWAYS_KEPT preferences are never forgotten this way.
    """
    if bool(get("remember_settings")):
        return
    qs = _qs()
    for key in DEFAULTS:
        if key not in _ALWAYS_KEPT:
            qs.remove(f"prefs/{key}")


# ---------------------------------------------------------------------------
# Scroll guard
# ---------------------------------------------------------------------------
class ScrollGuard(QObject):
    """Scroll the page, not the control under the pointer, unless it is meant.

    A dropdown, number box, slider or tab bar takes the scroll wheel (or a
    two-finger trackpad swipe) only when

    * it has the keyboard focus, because it was clicked or tabbed to; or
    * the pointer has rested on it for a moment (wheel_delay_ms) and the page
      has not been scrolled in that time.

    Otherwise the scroll goes to the page around it. So a swipe that scrolls a
    settings panel keeps scrolling it, momentum included, however many
    controls pass under the pointer on the way.
    """

    _instance: "ScrollGuard" = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.enabled = True
        self.delay = 0.7
        self._entered: "weakref.WeakKeyDictionary[QWidget, float]" = weakref.WeakKeyDictionary()
        self._last_page_scroll = 0.0
        ScrollGuard._instance = self
        self._load()

    @classmethod
    def install(cls, app: QApplication) -> "ScrollGuard":
        guard = cls(app)
        app.installEventFilter(guard)
        return guard

    @classmethod
    def refresh(cls):
        if cls._instance is not None:
            cls._instance._load()

    def _load(self):
        self.enabled = bool(get("wheel_guard"))
        self.delay = max(0, int(get("wheel_delay_ms"))) / 1000.0

    @staticmethod
    def _guarded(obj) -> bool:
        if isinstance(obj, QScrollBar):
            return False
        return isinstance(obj, (QComboBox, QAbstractSpinBox, QAbstractSlider, QTabBar))

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Enter and self._guarded(obj):
            self._entered[obj] = time.monotonic()
        elif kind == QEvent.Wheel and self.enabled and self._guarded(obj):
            return self._on_wheel(obj, event)
        elif kind == QEvent.Wheel and isinstance(obj, QWidget) and (
                isinstance(obj, QScrollBar) or isinstance(obj.parentWidget(), QAbstractScrollArea)):
            # The page itself is scrolling (the wheel reached a scroll area's
            # viewport or scrollbar): controls wait before taking the wheel.
            self._last_page_scroll = time.monotonic()
        return False

    def _on_wheel(self, widget: QWidget, event) -> bool:
        now = time.monotonic()
        if widget.hasFocus():
            return False                       # clicked into: it may scroll
        rested = now - self._entered.get(widget, now) >= self.delay
        page_quiet = now - self._last_page_scroll >= self.delay
        if rested and page_quiet:
            return False
        area = self._scroll_area(widget)
        if area is None:
            # Nothing to scroll instead; just don't change the control.
            event.accept()
            return True
        self._last_page_scroll = now
        # Restart the rest timer: the pointer is moving with the page.
        self._entered[widget] = now
        bar = area.verticalScrollBar()
        if event.angleDelta().x() and not event.angleDelta().y():
            bar = area.horizontalScrollBar()
        QApplication.sendEvent(bar, event)
        return True

    @staticmethod
    def _scroll_area(widget: QWidget):
        w = widget.parentWidget()
        while w is not None:
            if isinstance(w, QAbstractScrollArea) and not isinstance(w, QComboBox):
                bar = w.verticalScrollBar()
                if bar is not None and bar.maximum() > 0:
                    return w
            w = w.parentWidget()
        return None

