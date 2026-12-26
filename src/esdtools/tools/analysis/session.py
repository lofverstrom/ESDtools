"""
session.py

What Climate Analysis is working on: the datasets loaded on the Data page
(each a file and a variable, with the time span, level and region to use)
and the results the analyses make. Every page reads from here, so a dataset
loaded once can go into any analysis, and a result can go into the next one.

The work itself is in session_core.py (no Qt, so a script exported with
"Python code" can use it too); this adds the Qt signals the pages listen to.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from esdtools.tools.analysis.session_core import (  # noqa: F401 - re-exported
    RESULT_PREFIX, Input, Result, SessionCore,
)


class Session(QObject, SessionCore):
    datasetsChanged = Signal()
    resultsChanged = Signal()

    def __init__(self, parent=None):
        QObject.__init__(self, parent)
        SessionCore.__init__(self)

    def _datasets_changed(self) -> None:
        self.datasetsChanged.emit()

    def _results_changed(self) -> None:
        self.resultsChanged.emit()
