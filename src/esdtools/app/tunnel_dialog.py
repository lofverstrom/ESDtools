"""
tunnel_dialog.py

Load Data › From the web… › Through an SSH tunnel…: data on a remote server
read through an SSH tunnel to a data server there (core/tunnel.py). The
server's name (or a Host from ~/.ssh/config), the data server's port there,
the port on this computer, and the path of the data on the data server; Connect
starts the computer's own ssh (keys from the SSH agent: nothing is typed or
kept here), and the address it gives is filled in on From the web….

    dlg = TunnelDialog(parent)
    if dlg.exec():
        dlg.address()        # http://127.0.0.1:8080/thredds/dodsC/…/file.nc

The server, ports and path are remembered (Settings); no password, key or
passphrase ever is.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QSpinBox, QVBoxLayout,
)

from esdtools.app import app_settings as prefs
from esdtools.core import tunnel as TN
from esdtools.ui import theme as T
from esdtools.ui.widgets import GhostButton, PrimaryButton

HOW = ("Reads data from a data server (THREDDS, Hyrax, xpublish …) that runs on the remote "
       "machine and listens only there (127.0.0.1), through a tunnel your computer's own "
       "ssh opens: only the parts you plot cross the network, and nothing on the server "
       "is opened to the network. Plot Studio never asks for or keeps a password: "
       "put your key in the SSH agent first (ssh-add), and connect once in a terminal "
       "to check the server's fingerprint.")


class TunnelDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Data through an SSH tunnel")
        self.setModal(True)
        self.resize(640, 460)
        self._address = ""
        self.tunnel = None
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 14, 16, 14)
        col.setSpacing(10)
        note = QLabel(HOW)
        note.setObjectName("Muted")
        note.setWordWrap(True)
        col.addWidget(note)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.host = QLineEdit(str(prefs.get("tunnel_host") or ""))
        self.host.setPlaceholderText("me@server.example.org, or a Host from ~/.ssh/config")
        self.host.setFixedHeight(T.CTRL_H)
        self.remote_port = self._port(int(prefs.get("tunnel_remote_port") or 8080),
                                      "The port the data server listens on, on the server")
        self.local_port = self._port(int(prefs.get("tunnel_local_port") or 8080),
                                     "The port on this computer (another is taken if it is "
                                     "in use); keep it the same so saved plots open again")
        self.path = QLineEdit(str(prefs.get("tunnel_path") or ""))
        self.path.setPlaceholderText("thredds/dodsC/my-data/file.nc")
        self.path.setFixedHeight(T.CTRL_H)
        for r, (label, w) in enumerate((("Server", self.host),
                                        ("Data server's port there", self.remote_port),
                                        ("Port on this computer", self.local_port),
                                        ("The data on it", self.path))):
            grid.addWidget(QLabel(label), r, 0)
            grid.addWidget(w, r, 1)
        grid.setColumnStretch(1, 1)
        col.addLayout(grid)
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        col.addWidget(self.status)
        head = QLabel("Tunnels open now (they close with Plot Studio)")
        col.addWidget(head)
        self.open_list = QListWidget()
        self.open_list.setFixedHeight(90)
        col.addWidget(self.open_list)
        row = QHBoxLayout()
        self.stop_btn = GhostButton("Stop the tunnel")
        self.stop_btn.clicked.connect(self._stop_selected)
        row.addWidget(self.stop_btn)
        row.addStretch(1)
        cancel = GhostButton("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        self.connect_btn = GhostButton("Connect")
        self.connect_btn.setToolTip("Open the tunnel (the computer's own ssh, keys from the "
                                    "SSH agent)")
        self.connect_btn.clicked.connect(self.connect_tunnel)
        row.addWidget(self.connect_btn)
        self.use_btn = PrimaryButton("Use this data", lead="", trail="")
        self.use_btn.setFixedHeight(T.BUTTON_H)
        self.use_btn.clicked.connect(self._use)
        row.addWidget(self.use_btn)
        col.addLayout(row)
        self._refresh()

    def _port(self, value: int, tip: str) -> QSpinBox:
        box = QSpinBox()
        box.setRange(1, 65535)
        box.setValue(value)
        box.setFixedHeight(T.CTRL_H)
        box.setToolTip(tip)
        return box

    # -- tunnels ---------------------------------------------------------------------
    def _refresh(self):
        self.open_list.clear()
        for t in TN.running():
            item = QListWidgetItem(t.describe())
            item.setData(Qt.UserRole, t.local_port)
            self.open_list.addItem(item)
        up = self._current() is not None
        self.use_btn.setEnabled(up)
        self.stop_btn.setEnabled(self.open_list.count() > 0)

    def _current(self):
        """The running tunnel for what is typed (the same server and port there)."""
        host, port = self.host.text().strip(), int(self.remote_port.value())
        return next((t for t in TN.running() if t.host == host and t.remote_port == port),
                    None)

    def connect_tunnel(self):
        """Connect: the checks here, then ssh on a thread of its own (it can take
        a few seconds); the status says how it went."""
        host = self.host.text().strip()
        problem = TN.check_host(host)
        if problem:
            self.status.setText(problem)
            return
        if self._current() is not None:
            self.status.setText("Already connected.")
            self._refresh()
            return
        t = TN.Tunnel(host, int(self.remote_port.value()), int(self.local_port.value()))
        self.status.setText(f"Connecting to {host} …")
        self.connect_btn.setEnabled(False)
        prefs.put("tunnel_host", host)
        prefs.put("tunnel_remote_port", int(self.remote_port.value()))

        def job():
            # Up, then: does a data server answer at the other end?
            problem = t.start()
            return problem, ("" if problem else t.check_server())

        def done(result, exc):
            self.connect_btn.setEnabled(True)
            problem, warning = result if exc is None else (str(exc), "")
            if problem:
                self.status.setText(f"Not connected. {problem}")
            else:
                self.tunnel = t
                if t.local_port != int(self.local_port.value()):
                    self.local_port.setValue(t.local_port)
                prefs.put("tunnel_local_port", t.local_port)
                self.status.setText(f"Connected: {t.describe()}."
                                    + (f" But: {warning}" if warning else
                                       " A data server answers there."))
            self._refresh()
        try:
            from esdtools.ui import background
            background.run(job, done, name="ssh-tunnel")
        except Exception as exc:              # noqa: BLE001 - here, then
            done(None, exc)

    @staticmethod
    def path_hint(path: str) -> str:
        """A path that looks like a file's place on the server's disk rather
        than its address on a data server: said, gently."""
        p = (path or "").strip().lstrip("/")
        if any(k in p for k in ("dodsC", "opendap", "dap", "zarr", "datasets")):
            return ""
        return ("This looks like where the file is on the server's disk. A data server "
                "gives it an address of its own: for THREDDS thredds/dodsC/…, for Hyrax "
                "opendap/… (its catalog page in a browser, through the tunnel, lists them).")

    def _stop_selected(self):
        item = self.open_list.currentItem() or self.open_list.item(0)
        if item is None:
            return
        port = item.data(Qt.UserRole)
        for t in TN.running():
            if t.local_port == port:
                t.stop()
        self.status.setText("Stopped.")
        self._refresh()

    def _use(self):
        t = self._current()
        if t is None:
            self.status.setText("Connect first.")
            return
        path = self.path.text().strip()
        if not path:
            self.status.setText("Type where the data is on the data server, e.g. "
                                "thredds/dodsC/my-data/file.nc.")
            return
        prefs.put("tunnel_path", path)
        hint = self.path_hint(path)
        if hint and not getattr(self, "_hinted", "") == path:
            self._hinted = path
            self.status.setText(hint + " Click Use this data again to open it anyway.")
            return
        self._address = t.url(path)
        self.accept()

    def address(self) -> str:
        return self._address
