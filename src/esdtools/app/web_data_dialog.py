"""
web_data_dialog.py

Load Data › From the web…: a dataset from the list (core/web_data.py:
public data on NOAA PSL's server), or any OPeNDAP address, opened for the
layer. Only the parts plotted are downloaded.

    WebDataDialog(current="", parent=None).address() -> the address, once Open
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout,
)

from esdtools.core import web_data as W
from esdtools.ui import theme as T
from esdtools.ui.widgets import GhostButton, PrimaryButton


class WebDataDialog(QDialog):
    def __init__(self, current: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Data from the web")
        self.setModal(True)
        self.resize(720, 560)
        self._address = ""
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 14, 16, 14)
        col.setSpacing(10)
        note = QLabel("Read over the internet (OPeNDAP): only the parts you plot are "
                      "downloaded. Pick a dataset, or paste the address of another one: an "
                      "OPeNDAP address, or a THREDDS catalog or download link.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        col.addWidget(note)
        self.list = QListWidget()
        group = None
        for g, title, url, about in W.DATASETS:
            if g != group:
                head = QListWidgetItem(g.upper())
                head.setFlags(Qt.NoItemFlags)
                col_font = head.font()
                col_font.setBold(True)
                head.setFont(col_font)
                self.list.addItem(head)
                group = g
            item = QListWidgetItem(f"    {title}")
            item.setData(Qt.UserRole, url)
            item.setToolTip(f"{about}\n{url}")
            self.list.addItem(item)
        self.list.currentItemChanged.connect(self._on_pick)
        self.list.itemDoubleClicked.connect(lambda _i: self._open())
        col.addWidget(self.list, 1)
        self.about = QLabel("")
        self.about.setObjectName("Muted")
        self.about.setWordWrap(True)
        col.addWidget(self.about)
        row = QHBoxLayout()
        row.addWidget(QLabel("Address"))
        self.url = QLineEdit(current if W.is_web(current) else "")
        self.url.setFixedHeight(T.CTRL_H)
        self.url.setPlaceholderText("https://…/thredds/dodsC/…/file.nc")
        self.url.returnPressed.connect(self._open)
        self.url.textChanged.connect(self._on_typed)
        row.addWidget(self.url, 1)
        col.addLayout(row)
        self.problem = QLabel("")
        self.problem.setObjectName("Muted")
        self.problem.setWordWrap(True)
        col.addWidget(self.problem)
        buttons = QHBoxLayout()
        tunnel = GhostButton("Through an SSH tunnel")
        tunnel.setToolTip("Data on a remote server, from a data server there reached through "
                          "an SSH tunnel (your computer's own ssh; keys from the SSH agent)")
        tunnel.clicked.connect(self._through_tunnel)
        buttons.addWidget(tunnel)
        cite = QLabel("Please cite each dataset as its provider asks.")
        cite.setObjectName("Muted")
        buttons.addWidget(cite, 1)
        cancel = GhostButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.open_btn = PrimaryButton("Open", lead="", trail="")
        self.open_btn.setFixedHeight(T.BUTTON_H)
        self.open_btn.clicked.connect(self._open)
        buttons.addWidget(self.open_btn)
        col.addLayout(buttons)
        self._on_typed(self.url.text())

    def _through_tunnel(self):
        from esdtools.app.tunnel_dialog import TunnelDialog
        dlg = TunnelDialog(self)
        if dlg.exec() and dlg.address():
            self.url.setText(dlg.address())
            self.about.setText("Through the SSH tunnel (it closes with Plot Studio).")

    def _on_pick(self, item, _old=None):
        url = item.data(Qt.UserRole) if item is not None else None
        if not url:
            return
        self.url.setText(url)
        about = next((a for _g, _t, u, a in W.DATASETS if u == url), "")
        self.about.setText(about)

    def _on_typed(self, text: str):
        text = text.strip()
        ok = W.is_web(text)
        self.open_btn.setEnabled(ok)
        fixed = W.web_address(text) if ok else ""
        if text and not ok:
            self.problem.setText("A web address starts with https:// (or http://).")
        elif ok and fixed != text:
            self.problem.setText(f"Opens as the OPeNDAP address {fixed}")
        else:
            self.problem.setText("")

    def _open(self):
        text = self.url.text().strip()
        if not W.is_web(text):
            return
        self._address = W.web_address(text)
        self.accept()

    def address(self) -> str:
        return self._address
