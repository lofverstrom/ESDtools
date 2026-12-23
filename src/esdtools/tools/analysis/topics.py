"""
topics.py

A topic page: several analyses that answer one kind of question (catalog.TOPICS),
on one page with a tab for each. Home and the sidebar list the topics, not the
twelve analyses. Each tab is the analysis's own page (analysis_page.AnalysisPage,
without its title card), made when it is first opened. Switching tabs keeps
the dataset chosen, so the data is picked once for the topic.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QStackedWidget, QVBoxLayout, QWidget

from esdtools.tools.analysis import catalog as cat
from esdtools.ui.pages import page_header
from esdtools.ui.widgets import SegmentedControl

#: The gap between the tab buttons.
TAB_GAP = 8


class TopicPage(QWidget):
    """`make(analysis)` builds an analysis's page (wired up by the window).
    `tabChanged(key)`: another analysis is showing."""

    tabChanged = Signal(str)

    def __init__(self, topic: cat.Topic, make: Callable[[cat.Analysis], QWidget],
                 parent=None):
        super().__init__(parent)
        self.topic = topic
        self._make = make
        self.analyses: List[cat.Analysis] = [cat.ANALYSES_BY_KEY[k] for k in topic.analyses]
        self.pages: Dict[str, QWidget] = {}
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 12, 18, 12)
        col.setSpacing(10)
        col.addWidget(page_header(topic.icon, topic.title, topic.about))
        tips = {a.key: a.about + ("" if a.ready else "  (Coming soon: the settings can be "
                                                    "tried; Run comes later.)")
                for a in self.analyses}
        self.tabs = SegmentedControl({a.key: a.title for a in self.analyses}, tips=tips,
                                     spacing=TAB_GAP)
        self.tabs.setToolTip("The analyses of this topic: each keeps its own settings; "
                             "the dataset chosen goes with you")
        self.tabs.changed.connect(self.show_tab)
        col.addWidget(self.tabs)
        self.about = QLabel("")
        self.about.setObjectName("Muted")
        self.about.setWordWrap(True)
        col.addWidget(self.about)
        self.stack = QStackedWidget()
        col.addWidget(self.stack, 1)
        self.current = ""
        self.show_tab(self.analyses[0].key)

    # -- tabs ---------------------------------------------------------------------
    def page(self, key: str) -> Optional[QWidget]:
        """Analysis `key`'s page (made now if it wasn't yet), or None."""
        if key in self.pages:
            return self.pages[key]
        analysis = cat.ANALYSES_BY_KEY.get(key)
        if analysis is None or key not in self.topic.analyses:
            return None
        page = self._make(analysis)
        self.pages[key] = page
        self.stack.addWidget(page)
        return page

    def current_page(self) -> Optional[QWidget]:
        return self.pages.get(self.current)

    def show_tab(self, key: str) -> bool:
        before = self.current_page()
        page = self.page(key)
        if page is None:
            return False
        if before is not None and before is not page:
            # The dataset goes with you: picked once for the topic.
            name = before.input_combo.currentData()
            if isinstance(name, str) and hasattr(page, "select_input"):
                page.select_input(name)
        self.current = key
        self.stack.setCurrentWidget(page)
        if self.tabs.value() != key:
            self.tabs.set_value(key)
        a = cat.ANALYSES_BY_KEY[key]
        self.about.setText(a.about if a.ready else
                           f"{a.about}  Coming soon: the settings can be tried; Run comes "
                           "in a later step.")
        self.tabChanged.emit(key)
        return True

    def select_input(self, name: str) -> None:
        page = self.current_page()
        if page is not None:
            page.select_input(name)

    # -- settings -------------------------------------------------------------------
    def settings_by_analysis(self) -> Dict[str, object]:
        """Each opened tab's settings, by analysis key (kept between sessions)."""
        return {key: page.settings() for key, page in self.pages.items()}

    def reset_settings(self):
        """The tab showing back to its defaults (Reset at the top right)."""
        page = self.current_page()
        if page is not None:
            page.reset_settings()

    def reset_all_settings(self):
        """Every tab back to its defaults (Settings: Reset everything)."""
        for page in self.pages.values():
            page.reset_settings()
