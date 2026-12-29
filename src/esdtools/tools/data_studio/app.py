"""
app.py

Data Studio: a look inside data files before plotting them, and tidied
copies (never the original). Pages: Tables, netCDF, Check, and How to,
About, How to cite, in the look of the project's other apps.

    data-studio [file]                                (after pip install -e .)
    python -m esdtools.tools.data_studio [file]
    python -m esdtools.tools.launch data_studio [file]
"""
from __future__ import annotations

import os
import sys
from typing import List, Optional

APP_NAME = "Data Studio"
GROUPS = ("work", "app", "help")


def page_for(path: str) -> str:
    """The page a file opens on: tables on Tables, netCDF on netCDF, others
    (GRIB, NumPy ...) on Check."""
    from esdtools.core import readers
    ext = os.path.splitext(path)[1].lower()
    if ext in readers.TABLE + readers.EXCEL:
        return "tables"
    if ext in (".nc", ".nc4", ".cdf", ".netcdf", ".h5", ".hdf5"):
        return "netcdf"
    return "check"


def build_window(path: str = ""):
    from PySide6.QtGui import QIcon
    from esdtools.tools.registry import Registry, Tool
    from esdtools.ui import icons
    from esdtools.ui import theme as T
    from esdtools.ui.shell import AppShell

    class DataStudio(AppShell):
        APP_KEY = "data_studio"

        def __init__(self, path: str = ""):
            super().__init__()
            self.setWindowTitle(APP_NAME)
            self.setWindowIcon(QIcon(icons.pixmap("database", T.ACCENT, 64)))
            self.setMinimumSize(1180, 700)
            self.setAcceptDrops(True)
            reg = Registry(GROUPS)
            reg.register(Tool("tables", "Tables", "grid", "work", 10, self._build_tables,
                              tip="CSV, text and Excel tables: missing values, find and "
                                  "replace, how Plot Studio reads them"))
            reg.register(Tool("netcdf", "netCDF", "datafile", "work", 20, self._build_netcdf,
                              tip="Attributes, types, fill values and compression"))
            reg.register(Tool("subset", "Subset", "filter", "work", 22, self._build_subset,
                              tip="A smaller file: some variables, a region, a span of "
                                  "time, some levels; or a point's record as a table"))
            reg.register(Tool("join", "Join", "merge", "work", 24, self._build_join,
                              tip="Files joined along time into one"))
            reg.register(Tool("check", "Check", "check", "work", 30, self._build_check,
                              tip="Every variable checked before plotting"))
            reg.register(Tool("howto", "How to", "book", "help", 10, self._build_howto,
                              lazy=True))
            reg.register(Tool("about", "About", "info", "help", 20, self._build_about,
                              lazy=True))
            reg.register(Tool("cite", "How to cite", "quote", "help", 30, self._build_cite,
                              lazy=True))
            self.build_shell(APP_NAME, reg.tools(), logo="database")
            self.resize(1560, 940)
            self.show_tool("tables")
            if path and os.path.exists(path):
                self.open_path(path)

        # The pages ------------------------------------------------------
        def _build_tables(self, _host):
            from esdtools.tools.data_studio.tables_page import TablesPage
            self.tables = TablesPage()
            self.tables.opened.connect(self._opened)
            return self.tables

        def _build_netcdf(self, _host):
            from esdtools.tools.data_studio.netcdf_page import NetcdfPage
            self.netcdf = NetcdfPage()
            self.netcdf.opened.connect(self._opened)
            return self.netcdf

        def _build_subset(self, _host):
            from esdtools.tools.data_studio.subset_page import SubsetPage
            self.subset = SubsetPage()
            self.subset.opened.connect(self._opened)
            return self.subset

        def _build_join(self, _host):
            from esdtools.tools.data_studio.join_page import JoinPage
            self.joiner = JoinPage()
            return self.joiner

        def _build_check(self, _host):
            from esdtools.tools.data_studio.check_page import CheckPage
            self.checker = CheckPage()
            self.checker.openIn.connect(self._open_in)
            return self.checker

        def _build_howto(self, _host):
            from esdtools.tools.data_studio.pages import how_to_page
            return how_to_page()

        def _build_about(self, _host):
            from esdtools.tools.data_studio.pages import about_page
            return about_page()

        def _build_cite(self, _host):
            from esdtools.tools.data_studio.pages import cite_page
            return cite_page()

        # Files -----------------------------------------------------------
        def _opened(self, path: str):
            for key in ("check", "subset"):
                page = self.page(key)
                if page is not None and hasattr(page, "follow"):
                    page.follow(path)

        def _open_in(self, key: str, path: str):
            page = self.page(key)
            if page is None:
                return
            if not K_same(getattr(getattr(page, "doc", None), "path", ""), path):
                if not page.open(path):
                    return
            self.show_tool(key)

        def open_path(self, path: str) -> bool:
            key = page_for(path)
            page = self.page(key)
            if page is None:
                return False
            ok = page.check(path) if key == "check" else page.open(path)
            self.show_tool(key)
            return ok is not False

        def dragEnterEvent(self, event):
            if event.mimeData().hasUrls():
                event.acceptProposedAction()

        def dropEvent(self, event):
            for url in event.mimeData().urls():
                if url.isLocalFile():
                    self.open_path(url.toLocalFile())
                    break

        def closeEvent(self, event):
            for key in ("tables", "netcdf"):
                page = self.page(key) if key in self._by_key else None
                doc = getattr(page, "doc", None)
                if doc is not None and doc.dirty and not page.can_leave():
                    event.ignore()
                    return
            super().closeEvent(event)

    def K_same(a: str, b: str) -> bool:
        return bool(a and b) and os.path.abspath(a) == os.path.abspath(b)

    return DataStudio(path)


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        print("data-studio [table.csv | file.nc]")
        return 0
    from PySide6.QtWidgets import QApplication

    from esdtools import SETTINGS_ORG
    from esdtools.core import citation as cite
    from esdtools.ui.shell import prepare_application
    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationVersion(cite.APP_VERSION)
    QApplication.setOrganizationName(SETTINGS_ORG)
    app = QApplication(sys.argv[:1])
    prepare_application(app)
    from esdtools.ui.scroll_guard import ScrollGuard
    ScrollGuard.install(app)
    window = build_window(os.path.abspath(args[0]) if args else "")
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
