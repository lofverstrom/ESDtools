#!/usr/bin/env python3
"""
colormap_plugin.py

Runs Colormap Studio (tools/colormap_studio) as a Plot Studio
plug-in, in its own process (see plugin_host.py):

    python colormap_plugin.py --folder /path/to/colormap_studio --state start.json

Colormap Studio opens as usual, with two extra buttons at the end of its
toolbar:

* Apply: send the colormap to the layer and keep working;
* Apply & close: send it and close the window.

What goes back, as one "ESDTOOLS_STATE {...}" line on standard output:
the colormap's name, its continuous colors (at the preview's resolution N),
the discrete colors, and the whole Colormap Studio project. Plot Studio
keeps the project with the layer and hands it back next time, so reopening
Colormap Studio from that layer carries on exactly where you left off.

This is the Studio in a window of its own (Settings > Studios open: "In
their own window"). Usually it opens inside Plot Studio's window instead
(colormap_tool.py); both use window_class() below. Colormap Studio itself is
not modified: this subclasses its window.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

PREFIX = "ESDTOOLS_STATE "
#: Pixels of air between the toolbar's Exit button and the window's right edge.
EXIT_RIGHT_GAP = 12


def _args(argv):
    p = argparse.ArgumentParser(description="Colormap Studio as a Plot Studio plug-in")
    p.add_argument("--folder", required=True, help="the colormap_studio folder")
    p.add_argument("--state", default="", help="JSON file: {'project': ..., 'layer': ...}")
    return p.parse_args(argv)


def embed_look(window, studio) -> None:
    """Colormap Studio's colors on its menus and toolbar when it sits inside
    Plot Studio's window. Its style sheet sets their backgrounds, but the
    text of menu bar items and menu entries comes from the palette, which is
    Plot Studio's (dark text on a light theme): dark on near black."""
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QMenu, QMenuBar, QToolBar
    pal = getattr(studio, "_pal", lambda c: c)
    text, muted, dim = pal("#EDEDF2"), pal("#8E8E99"), pal("#55555F")
    base, raised = pal("#1D1E23"), pal("#2C2D33")
    palette = QPalette(window.palette())
    for role in (QPalette.WindowText, QPalette.ButtonText, QPalette.Text,
                 QPalette.BrightText, QPalette.HighlightedText):
        palette.setColor(role, QColor(text))
    for role in (QPalette.Window, QPalette.Button, QPalette.Base):
        palette.setColor(role, QColor(base))
    for role in (QPalette.WindowText, QPalette.ButtonText, QPalette.Text):
        palette.setColor(QPalette.Disabled, role, QColor(dim))
    window.setPalette(palette)
    for widget in (window.findChildren(QMenuBar) + window.findChildren(QMenu)
                   + window.findChildren(QToolBar)):
        widget.setPalette(palette)
    window._embed_qss = (
        f"QMenuBar {{ color: {text}; }}"
        f"QMenuBar::item {{ color: {text}; background: transparent; }}"
        f"QMenuBar::item:selected, QMenuBar::item:pressed {{ background: {raised}; }}"
        f"QMenu {{ color: {text}; background: {base}; }}"
        f"QMenu::item {{ color: {text}; }}"
        f"QMenu::item:disabled {{ color: {muted}; }}"
        f"QMenu::item:selected {{ background: {raised}; color: {text}; }}")


def window_class(studio, embedded: bool = False):
    """Colormap Studio's window (`studio` is its main module) with a way back
    to Plot Studio: Apply and Apply & close at the end of its toolbar.

    PluginWindow(start, send, done): `start` is {"layer": name, "project":
    Colormap Studio project or None}, `send(payload)` is called on each Apply
    (name, colors, discrete colors, levels and the project), and `done()`
    after Apply & close (default: close the window). Without `send` the Apply
    buttons are off (nothing to apply to). `embedded` gives the variant that
    lives inside Plot Studio's window (see colormap_tool.py).
    """
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QToolBar

    from esdtools.ui import studio_theme as _st

    class PluginWindow(studio.MainWindow):
        """Colormap Studio's window, with a way back to Plot Studio."""

        #: Inside Plot Studio's window (its sidebar has All apps already).
        EMBEDDED = embedded

        def _build_menu(self):
            # Inside Plot Studio's window: a plain widget, not a window.
            # (No menu bar any more: Colormap Studio's shortcuts are on the
            # window, its menus' items on the toolbar.)
            if embedded:
                from PySide6.QtCore import Qt
                self.setWindowFlags(Qt.Widget)
            super()._build_menu()

        def __init__(self, start=None, send=None, done=None):
            super().__init__()
            self._send = send
            self._done = done
            self._apply_actions = []
            if embedded:
                self.setMinimumSize(0, 0)
                embed_look(self, studio)
            self._add_plugin_actions()
            self.load(start or {})

        def load(self, start: dict, fresh: bool = False):
            """Open the layer's project; with none, `fresh` starts every tab
            over (a different layer than last time)."""
            layer = start.get("layer") or "the layer"
            if not embedded:
                self.setWindowTitle(f"Colormap Studio — colormap for {layer} in Plot Studio")
            project = start.get("project")
            import values as _values
            if isinstance(project, dict) or fresh:
                # Another colormap (or layer): its own scale, not the last one's,
                # and boxes that follow its levels (unless its project says not).
                _values.SCALE.__init__()
                self._boxes_follow = True
                self._levels_seen = None
            if isinstance(project, dict):
                self.load_project_data(project)
            # The layer's levels and how they map onto the colormap now (they
            # may have changed since the project was saved): the Scale bar's
            # Data values (values.py). Kept from an imported table otherwise.
            vals = start.get("values")
            if isinstance(vals, dict) and _values.SCALE.origin != "import":
                _values.SCALE.load(dict(vals, origin="plot", on=True))
                _values.changed()
            elif fresh and not isinstance(project, dict):
                # (starting over, with no project: a project just opened stays)
                self._boxes_setting = True     # (starting over: not "changed by hand")
                try:
                    for _key, page in self._tab_pages():
                        reset = getattr(page, "reset", None)
                        if callable(reset):
                            reset()
                finally:
                    self._boxes_setting = False
                self.name_edit.setText("my_colormap")
                self.preview_panel.load_vision_state(None)
                self._sync_preview_to_page()
            # The Values pop-up: these are this layer's levels (changing them
            # there changes the plot's, after a warning: value_bar.py).
            try:
                import value_bar as _vb
                _vb.PLOT_LAYER = str(layer) if start.get("layer") or vals else ""
                self.value_chip.popup._confirmed = False
                self.value_chip.popup.confirm_box.setVisible(False)
            except Exception:                  # noqa: BLE001 - (no pop-up)
                pass
            # Opened from Plot Studio: Match levels on (one box per band of
            # the layer's levels), whatever an earlier visit left it at.
            self._boxes_follow = True
            self._levels_seen = None
            try:
                self._follow_levels()
                self._show_match()
            except Exception:                  # noqa: BLE001 - the boxes stay as they are
                pass
            self.set_target(self._send, layer if start.get("layer") else "")

        def set_target(self, send, layer: str = ""):
            """Where Apply sends the colormap (None: nowhere, the buttons are off)."""
            self._send = send
            self._layer = layer
            on = send is not None
            for action in self._apply_actions:
                action.setEnabled(on)
            if self._apply_actions:
                self._apply_actions[0].setToolTip(
                    f"Send this colormap to {layer or 'the layer'} and keep working" if on else
                    "Open Colormap Studio with the Colormap Studio button of a layer's Colormap "
                    "card (Plot page) to send "
                    "a colormap to that layer")

        def _add_plugin_actions(self):
            bars = self.findChildren(QToolBar)
            if not bars:
                return
            bar = bars[0]
            bar.addSeparator()
            send = QAction("Apply", self)
            send.triggered.connect(self.send_colormap)
            bar.addAction(send)
            done = QAction("✓  Apply && " + ("go back" if embedded else "close"), self)
            done.setToolTip("Send this colormap to Plot Studio and "
                            + ("go back to the Plot page" if embedded
                               else "close Colormap Studio"))
            done.triggered.connect(self.apply_and_close)
            bar.addAction(done)
            self._apply_actions = [send, done]
            # "Applied …": said next to the buttons, where the eye is.
            from PySide6.QtWidgets import QLabel
            self.applied_note = QLabel("")
            self.applied_note.setStyleSheet(
                f"color: {_st.ACCENT_LIGHT}; font-size: 14px; font-weight: 600; "
                "padding: 0 10px; background: transparent;")
            bar.addWidget(self.applied_note)
            # Exit at the far right, well away from Apply, and in the same red
            # as New (the toolbar's own danger style, in Colormap Studio's
            # colors): it drops the changes.
            from PySide6.QtWidgets import QSizePolicy, QWidget as _Spacer
            spacer = _Spacer()
            spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            spacer.setStyleSheet("background: transparent;")
            bar.addWidget(spacer)
            leave = QAction("✕  Exit", self)
            leave.setToolTip("Leave Colormap Studio without applying: the layer keeps its "
                             "colormap" + (" (back to the Plot page)" if embedded else ""))
            leave.triggered.connect(self.exit_without_applying)
            bar.addAction(leave)
            # A little air between Exit and the window's right edge.
            gap = _Spacer()
            gap.setFixedWidth(EXIT_RIGHT_GAP)
            gap.setStyleSheet("background: transparent;")
            bar.addWidget(gap)
            self.exit_action = leave
            exit_button = bar.widgetForAction(leave)
            if exit_button is not None:
                exit_button.setStyleSheet(getattr(studio, "TOOLBAR_DANGER", ""))
            button = bar.widgetForAction(done)
            if button is not None:
                button.setStyleSheet(
                    f"QToolButton {{ background: {_st.ACCENT}; color: white; font-weight: 600;"
                    " border: none; border-radius: 8px; padding: 8px 14px; font-size: 15px; }"
                    f"QToolButton:hover {{ background: {_st.ACCENT_HOVER}; }}"
                    f"QToolButton:pressed {{ background: {_st.ACCENT_DARK}; }}"
                    f"QToolButton:disabled {{ background: {_st.BORDER}; color: {_st.MUTED}; }}")

        def load_project_data(self, data: dict):
            """What File > Open does, from a dict instead of a file."""
            tabs = data.get("tabs")
            colors = [c for c in data.get("colors", []) if isinstance(c, str)]
            self.name_edit.setText(str(data.get("name", "my_colormap")))
            self._boxes_setting = True         # (the project's own count: not "by hand")
            try:
                for key, setter in (("n_levels", self.preview_panel.boxes_slider.setValue),
                                    ("resolution", self.preview_panel.set_resolution)):
                    if key in data:
                        try:
                            setter(int(data[key]))
                        except (TypeError, ValueError):
                            pass
            finally:
                self._boxes_setting = False
            # What the colormap is checked as comes with it (Automatic if the
            # project doesn't say): a choice made for another colormap earlier
            # in this window must not carry over.
            self.preview_panel.load_vision_state(data.get("vision"))
            self.load_extras(data)
            if isinstance(tabs, dict):
                for key, page in self._tab_pages():
                    state = tabs.get(key)
                    if isinstance(state, dict):
                        # (a project's own box counts: not "changed by hand")
                        self._boxes_setting = True
                        try:
                            page.load_project_state(state)
                        finally:
                            self._boxes_setting = False
                # A Rebalance built on another tab of this project reads it
                # again, now that every tab is loaded.
                self.rebalance_mode.reload_if_from_project()
                self._nav_buttons()[self._tab_index_from(data)].setChecked(True)
            elif len(colors) >= 2:
                self.discretize_mode.load_colors(colors)
                self.nav_discretize.setChecked(True)
            # Checking a nav button that is already checked changes nothing,
            # so the preview is pulled from the tab explicitly.
            self._sync_preview_to_page()

        def send_colormap(self) -> bool:
            if self._send is None or not self._require_colors():
                return False
            name = self.colormap_name()
            payload = {
                "name": self.colormap_name(),
                "colors": self.preview_panel.continuous_colors(),
                "discrete": self.preview_panel.discrete_colors(),
                "n_levels": self.preview_panel.n_boxes(),
                "project": self._project_data(),
            }
            # A colormap from an imported color table: its values go too, so
            # the layer's levels can be the table's (layer_colormap.py).
            import values as _values
            scale = _values.SCALE
            # Or levels typed in the Values pop-up (after its warning): the
            # plot's levels change to them.
            if scale.active() and scale.origin in ("import", "typed") \
                    and len(scale.levels) >= 2:
                payload["levels"] = list(scale.levels)
                payload["levels_how"] = scale.how
            self._send(payload)
            self.say_applied(name)
            return True

        def say_applied(self, name: str):
            """Tell the user the colormap went to the plot."""
            where = getattr(self, "_layer", "") or "the layer"
            text = f"✓  “{name}” applied to {where} in the plot window"
            try:
                from esdtools.ui.widgets import show_toast
                show_toast(self.centralWidget(), text)
            except Exception:                  # noqa: BLE001 - the note says it anyway
                pass
            note = getattr(self, "applied_note", None)
            if note is not None:
                from PySide6.QtCore import QTimer
                note.setText(text)
                self._note_seq = getattr(self, "_note_seq", 0) + 1
                seq = self._note_seq
                QTimer.singleShot(8000, lambda: seq == self._note_seq and note.setText(""))

        def exit_without_applying(self):
            if self._done is not None:
                self._done()
            else:
                self.close()

        def apply_and_close(self):
            if self.send_colormap():
                if self._done is not None:
                    self._done()
                else:
                    self.close()

    return PluginWindow


def main(argv=None) -> int:
    args = _args(sys.argv[1:] if argv is None else argv)
    folder = os.path.abspath(args.folder)
    # Colormap Studio's folder goes first, so `import main` finds its own.
    # Its look comes from Plot Studio's shared kit (its _kit.py finds src/).
    sys.path.insert(0, folder)
    os.chdir(folder)

    start = {}
    if args.state:
        try:
            with open(args.state, encoding="utf-8") as fh:
                start = json.load(fh) or {}
        except (OSError, ValueError) as exc:
            print(f"[colormap_plugin] Couldn't read {args.state}: {exc}", file=sys.stderr)

    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication, QMessageBox

    # Colormap Studio keeps its dark surface on a light theme unless Settings >
    # Appearance says to follow the theme: colormaps need that contrast.
    import _kit  # noqa: F401  (Colormap Studio's: finds esdtools)
    from esdtools.ui import palette as _palette
    from esdtools.ui import theme as _theme
    _palette.request_surface(_theme.colormap_studio_dark())

    import main as studio          # Colormap Studio's main.py
    PluginWindow = window_class(studio)

    def send(payload):
        sys.stdout.write(PREFIX + json.dumps(payload) + "\n")
        sys.stdout.flush()

    # The same start-up as Colormap Studio's own main().
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Colormap Studio")
    from esdtools.ui.shell import install_quit_key
    install_quit_key(app)                      # Ctrl/⌘+Q quits
    app.setStyleSheet(studio.APP_QSS)
    # Colormap Studio asks for Segoe UI (Windows); elsewhere use the first font
    # that is installed, so Qt doesn't spend time looking for a missing one.
    from PySide6.QtGui import QFontDatabase
    installed = set(QFontDatabase.families())
    family = next((f for f in ("Segoe UI", "SF Pro Text", ".AppleSystemUIFont",
                               "Helvetica Neue", "Inter", "Arial") if f in installed), None)
    if family:
        app.setFont(QFont(family, 10))
    try:
        window = PluginWindow(start, send=send)
    except Exception as exc:                  # noqa: BLE001
        QMessageBox.critical(None, "Colormap Studio", f"Couldn't start: {exc}")
        raise
    window.show()
    window.raise_()
    window.activateWindow()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
