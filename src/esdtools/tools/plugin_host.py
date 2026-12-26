"""
plugin_host.py

Starts a companion app (Projection Studio, Colormap Studio) as a plug-in in
a window of its own, and listens for what it sends back. (The Studios
usually open inside Plot Studio's window instead: see studio_link.py.)

Each plug-in runs in its own process: Plot Studio hands it a JSON file to
start from, and reads one line per "Apply" from its standard output:

    ESDTOOLS_STATE {...}

A separate process, so a problem in a plug-in can never close Plot Studio.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QObject, QProcess, Signal

#: The plug-in scripts live next to this file, in the package's tools folder.
HERE = os.path.dirname(os.path.abspath(__file__))
PREFIX = "ESDTOOLS_STATE "
#: How much of the plug-in's error output to keep for a crash report.
STDERR_TAIL = 4000


class PluginHost(QObject):
    #: Something arrived from the plug-in (Apply, or Apply & close).
    received = Signal(object)
    #: Something worth telling the user: opened, closed, failed.
    message = Signal(str)
    #: The plug-in window opened (True) or closed (False).
    runningChanged = Signal(bool)

    def __init__(self, name: str, script: str, parent=None):
        super().__init__(parent)
        self.name = name
        self.script = os.path.join(HERE, script)
        self._proc: Optional[QProcess] = None
        self._buffer = ""
        self._stderr = ""
        self._state_file = ""
        self._received = 0
        #: Whatever the caller wants to remember about this launch (for
        #: example which layer a colormap is for).
        self.context: Any = None

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.state() != QProcess.NotRunning

    def launch(self, folder: Optional[str], payload: Dict[str, Any],
               extra_args: Optional[List[str]] = None, context: Any = None) -> bool:
        if self.is_running():
            self.message.emit(f"{self.name} is already open.")
            return False
        if folder is None:
            self.message.emit(f"{self.name} wasn't found.")
            return False
        fd, self._state_file = tempfile.mkstemp(prefix="esdtools_", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, default=str)

        self.context = context
        self._buffer, self._stderr, self._received = "", "", 0
        proc = QProcess(self)
        proc.setProgram(sys.executable)
        proc.setArguments([self.script, "--folder", folder, "--state", self._state_file]
                          + list(extra_args or []))
        proc.setWorkingDirectory(folder)
        proc.readyReadStandardOutput.connect(self._read_stdout)
        proc.readyReadStandardError.connect(self._read_stderr)
        proc.finished.connect(self._finished)
        proc.errorOccurred.connect(self._error)
        self._proc = proc
        proc.start()
        self.runningChanged.emit(True)
        self.message.emit(f"Opening {self.name}… Use Apply to send the result back.")
        return True

    def shutdown(self):
        """Close the plug-in with Plot Studio."""
        if self.is_running():
            self._proc.terminate()
            if not self._proc.waitForFinished(2000):
                self._proc.kill()

    # ------------------------------------------------------------------
    def _read_stdout(self):
        self._buffer += bytes(self._proc.readAllStandardOutput()).decode("utf-8", "replace")
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            line = line.strip()
            if not line.startswith(PREFIX):
                continue
            try:
                data = json.loads(line[len(PREFIX):])
            except ValueError:
                self.message.emit(f"{self.name} sent something Plot Studio couldn't read.")
                continue
            if isinstance(data, dict):
                self._received += 1
                self.received.emit(data)

    def _read_stderr(self):
        text = bytes(self._proc.readAllStandardError()).decode("utf-8", "replace")
        sys.stderr.write(text)                  # keep it visible in the terminal
        self._stderr = (self._stderr + text)[-STDERR_TAIL:]

    def _finished(self, code: int, _status):
        self._read_stdout()
        if self._state_file:
            try:
                os.remove(self._state_file)
            except OSError:
                pass
            self._state_file = ""
        self.runningChanged.emit(False)
        if code != 0 and not self._received:
            last = self._stderr.strip().splitlines()[-1:] or ["no details"]
            self.message.emit(f"{self.name} stopped with an error: {last[0]}")
        elif self._received:
            self.message.emit(f"{self.name} closed.")
        else:
            self.message.emit(f"{self.name} closed without applying, so nothing changed.")

    def _error(self, error):
        if error == QProcess.FailedToStart:
            self.runningChanged.emit(False)
            self.message.emit(f"Couldn't start {self.name} with {sys.executable}.")
