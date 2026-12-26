"""
report_dialog.py

About › Report a problem…: what to send with a problem (core/problem_log.py:
the versions, the system and the end of the log kept on this computer, the
home folder written as ~), to copy into an e-mail or an issue. Nothing is
sent from here.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from esdtools.core import problem_log
from esdtools.ui import theme as T

#: The libraries listed in a report.
PACKAGES = ("numpy", "xarray", "netCDF4", "h5py", "cftime", "dask", "matplotlib", "cartopy",
            "shapely", "pyproj", "scipy", "PySide6")


class ReportDialog(QDialog):
    def __init__(self, app_version: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Report a problem")
        self.resize(720, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        head = QLabel(
            "To report a problem, copy this and paste it into your message, with what you "
            "did and what happened. It lists the versions and the end of the problem log "
            "kept on this computer (your home folder written as ~). Nothing is sent from "
            "here.")
        head.setWordWrap(True)
        lay.addWidget(head)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setPlainText(problem_log.report(app_version, PACKAGES))
        self.text.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        lay.addWidget(self.text, 1)
        self.where = QLabel(f"The log: {problem_log.scrub(problem_log.log_path())}")
        self.where.setObjectName("Muted")
        self.where.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.where.setWordWrap(True)
        lay.addWidget(self.where)
        row = QHBoxLayout()
        folder = QPushButton("Open the log's folder")
        folder.setObjectName("Ghost")
        folder.setFixedHeight(T.CTRL_H)
        folder.clicked.connect(self.open_folder)
        row.addWidget(folder)
        row.addStretch(1)
        self.copy_btn = QPushButton("Copy")
        self.copy_btn.setObjectName("Primary")
        self.copy_btn.setFixedHeight(T.CTRL_H)
        self.copy_btn.clicked.connect(self.copy)
        row.addWidget(self.copy_btn)
        close = QPushButton("Close")
        close.setObjectName("Ghost")
        close.setFixedHeight(T.CTRL_H)
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)

    def copy(self):
        QApplication.clipboard().setText(self.text.toPlainText())
        self.copy_btn.setText("Copied")

    def open_folder(self):
        import os
        from PySide6.QtGui import QDesktopServices
        folder = problem_log.log_dir()
        os.makedirs(folder, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
