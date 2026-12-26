"""
studio_link.py

How the Plot page opens a Studio and hears back from it, wherever the Studio
runs:

* inside Plot Studio's window (the default): the Studio's page is shown
  (colormap_tool.py) with what to start from, and its Apply calls back
  straight away;
* in a window of its own (Settings > Studios: "In its own window"):
  the Studio runs as a separate program (plugin_host.py) and each Apply
  comes back as a line on its output.

Either way the Plot page sees the same thing: `launch(folder, payload,
context=...)`, then `received(dict)` for each Apply, with `context` telling
it what the result is for (for example which layer a colormap goes to).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from esdtools import SETTINGS_ID as _SETTINGS_ID
from PySide6.QtCore import QObject, Signal

from esdtools.tools import registry
from esdtools.tools.plugin_host import PluginHost

#: Preference (Settings page): where the Studios open.
PREF_KEY = "studios_open"


def in_window() -> bool:
    """True when the Studios open inside the main window (Settings)."""
    try:
        from PySide6.QtCore import QSettings
        value = QSettings(*_SETTINGS_ID).value(f"prefs/{PREF_KEY}", "window")
    except Exception:                          # noqa: BLE001 - no settings: the default
        value = "window"
    return str(value or "window") != "separate"


#: About how long a Studio in a window of its own takes to appear.
STUDIO_START_MS = 4000


def busy_hold_ms() -> int:
    """How long an "Open … Studio" button stays busy once its click is
    handled: none when the Studio opens inside this window (it is showing by
    then), a few seconds when it starts as a program of its own."""
    return 0 if in_window() else STUDIO_START_MS


class StudioLink(QObject):
    #: Something arrived from the Studio (Apply, or Apply & close).
    received = Signal(object)
    #: Something worth telling the user: opened, closed, failed.
    message = Signal(str)

    def __init__(self, tool_key: str, name: str, script: str, parent=None):
        super().__init__(parent)
        self.tool_key = tool_key
        self.name = name
        self.process = PluginHost(name, script, self)
        self.process.received.connect(self.received.emit)
        self.process.message.connect(self.message.emit)
        #: What the last launch was for (the caller's own note).
        self.context: Any = None

    def launch(self, folder: Optional[str], payload: Dict[str, Any],
               extra_args: Optional[List[str]] = None, context: Any = None) -> bool:
        self.context = context
        if in_window() and registry.get(self.tool_key) is not None \
                and registry.host() is not None:
            shown = registry.show(self.tool_key, payload=payload, reply=self._reply,
                                  context=context)
            if shown:
                return True
            # The page couldn't open (its Studio failed to load): try its own window.
        return self.process.launch(folder, payload, extra_args, context)

    def _reply(self, data: Dict[str, Any], context: Any = None):
        if context is not None:
            self.context = context
        self.received.emit(data)

    def is_running(self) -> bool:
        return self.process.is_running()

    def shutdown(self):
        self.process.shutdown()
