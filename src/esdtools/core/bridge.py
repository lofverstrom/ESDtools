"""
bridge.py

Plot Studio and Climate Analysis hand data to each other:

    Plot Studio → Climate Analysis   a layer's file and variable, with what
                                        of it to use ("dataset"), filled in on
                                        Climate Analysis's Data page;
    Climate Analysis → Plot Studio   a result saved as NetCDF ("layer"),
                                        opened as a new layer.

Each app listens on a local socket of its own (QLocalServer, named for the app
and the user). A message is one line of JSON. When the other app isn't
running, it is started with the message in a file:

    python -m esdtools --receive /tmp/....json
    python -m esdtools.tools.analysis --receive /tmp/....json

The JSON parts (messages, payload files, the command line) need no Qt; the
sockets do (QtNetwork), imported when used.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from esdtools.core import lazy

# Imported on first use (core/lazy.py): only sending a message needs subprocess.
subprocess = lazy.module("subprocess")

PLOTTER, ANALYSIS = "plotter", "analysis"
APP_TITLES = {PLOTTER: "Plot Studio", ANALYSIS: "Climate Analysis"}
RECEIVE_ARG = "--receive"
#: What a message can be.
KINDS = ("dataset", "layer", "open")      # open: just show the app (its Home)
VERSION = 1
#: How long a send waits for the other app to answer (ms).
SEND_TIMEOUT_MS = 2000
SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


#: Where Climate Analysis puts a result on its way to Plot Studio when it
#: hasn't been saved: a folder in the system's temporary files.
HANDOVER_FOLDER = "ClimateAnalysis-handover"


def handover_folder(make: bool = True) -> str:
    folder = os.path.join(tempfile.gettempdir(), HANDOVER_FOLDER)
    if make:
        os.makedirs(folder, exist_ok=True)
    return folder


def is_handover(path: str) -> bool:
    """Whether `path` is a temporary hand-over copy (it may be deleted later)."""
    if not path:
        return False
    try:
        folder = os.path.realpath(handover_folder(make=False))
        return os.path.commonpath([os.path.realpath(path), folder]) == folder
    except (ValueError, OSError):
        return False


def keep_name(path: str) -> str:
    """A hand-over copy's file name without its unique suffix: EOF_of_T.nc."""
    stem, ext = os.path.splitext(os.path.basename(path))
    stem = re.sub(r"-[0-9a-f]{8}$", "", stem)
    return f"{stem}{ext or '.nc'}"


def server_name(app: str) -> str:
    # getpass.getuser's own first look, the environment, without importing
    # getpass (borrowed: https://github.com/python/cpython/blob/main/Lib/getpass.py,
    # getuser); getpass itself is asked only when none of these is set.
    user = next((os.environ[k] for k in ("LOGNAME", "USER", "LNAME", "USERNAME")
                 if os.environ.get(k)), "")
    if not user:
        try:
            import getpass
            user = getpass.getuser()
        except Exception:                      # noqa: BLE001 - no user name
            user = "user"
    return re.sub(r"[^A-Za-z0-9_.-]", "_", f"esdtools-{app}-{user}")


def message(kind: str, **fields) -> Dict[str, Any]:
    if kind not in KINDS:
        raise ValueError(f"unknown message kind {kind!r}")
    return {"kind": kind, "version": VERSION, **fields}


def check(msg: Any) -> Optional[Dict[str, Any]]:
    """The message if it is one this version understands, else None."""
    if not isinstance(msg, dict) or msg.get("kind") not in KINDS:
        return None
    return msg


def encode(msg: Dict[str, Any]) -> bytes:
    return (json.dumps(msg, default=str) + "\n").encode("utf-8")


def decode(data: bytes) -> Optional[Dict[str, Any]]:
    try:
        return check(json.loads(bytes(data).decode("utf-8").strip() or "null"))
    except (ValueError, UnicodeDecodeError):
        return None


# ---------------------------------------------------------------------------
# Starting the other app with a message
# ---------------------------------------------------------------------------
def pop_receive_arg(args: List[str]) -> Tuple[List[str], str]:
    """(args without "--receive FILE", FILE or "")."""
    out, path, skip = [], "", False
    for i, a in enumerate(args):
        if skip:
            skip = False
            continue
        if a == RECEIVE_ARG and i + 1 < len(args):
            path, skip = args[i + 1], True
        elif a.startswith(RECEIVE_ARG + "="):
            path = a.split("=", 1)[1]
        else:
            out.append(a)
    return out, path


def write_payload(msg: Dict[str, Any]) -> str:
    fd, path = tempfile.mkstemp(prefix="esdtools-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(msg, f, default=str)
    return path


def read_payload(path: str, remove: bool = True) -> Optional[Dict[str, Any]]:
    """The message in a payload file (which goes once read)."""
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            msg = check(json.load(f))
    except (OSError, ValueError):
        return None
    if remove:
        try:
            os.remove(path)
        except OSError:
            pass
    return msg


def launch_command(app: str, payload: str) -> List[str]:
    """The command that starts `app` with the message in file `payload`."""
    target = {PLOTTER: "from esdtools.app.window import main",
              ANALYSIS: "from esdtools.tools.analysis.app import main"}[app]
    code = f"import sys; sys.path.insert(0, {SRC!r}); {target}; sys.exit(main())"
    return [sys.executable, "-c", code, RECEIVE_ARG, payload]


def launch(app: str, msg: Dict[str, Any]) -> bool:
    """Start `app` (a program of its own) with `msg`."""
    payload = write_payload(msg)
    try:
        kw: Dict[str, Any] = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
                              "stdin": subprocess.DEVNULL}
        if os.name == "nt":
            kw["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) \
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kw["start_new_session"] = True
        subprocess.Popen(launch_command(app, payload), **kw)
        return True
    except OSError:
        try:
            os.remove(payload)
        except OSError:
            pass
        return False


# ---------------------------------------------------------------------------
# Sockets
# ---------------------------------------------------------------------------
def send(app: str, msg: Dict[str, Any], timeout_ms: int = SEND_TIMEOUT_MS) -> bool:
    """Hand `msg` to `app` if it is running: True once it has said it got it."""
    try:
        from PySide6.QtNetwork import QLocalSocket
    except ImportError:
        return False
    sock = QLocalSocket()
    sock.connectToServer(server_name(app))
    if not sock.waitForConnected(timeout_ms):
        return False
    sock.write(encode(msg))
    sock.flush()
    sock.waitForBytesWritten(timeout_ms)
    ok = sock.waitForReadyRead(timeout_ms) and bytes(sock.readAll()).startswith(b"ok")
    sock.disconnectFromServer()
    return bool(ok)


def is_running(app: str, timeout_ms: int = 60) -> bool:
    """Whether `app` is up and listening (a connection, no message)."""
    try:
        from PySide6.QtNetwork import QLocalSocket
    except ImportError:
        return False
    sock = QLocalSocket()
    sock.connectToServer(server_name(app))
    up = bool(sock.waitForConnected(timeout_ms))
    if up:
        sock.disconnectFromServer()
    return up


def deliver(app: str, msg: Dict[str, Any]) -> str:
    """To `app`, running or not: "sent" (it was running), "started" (it is
    being started with the message), or "" (neither worked)."""
    if send(app, msg):
        return "sent"
    return "started" if launch(app, msg) else ""


def _listener_class():
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtNetwork import QLocalServer, QLocalSocket

    class Listener(QObject):
        """Listens for messages to this app: `received(dict)` for each."""

        received = Signal(object)

        def __init__(self, parent=None):
            super().__init__(parent)
            self.server = QLocalServer(self)
            self.server.newConnection.connect(self._on_connection)
            self._buffers: Dict[Any, bytes] = {}

        def start(self, app: str) -> bool:
            """Listen as `app`. False when another window of it already does
            (it gets the messages) or the socket can't be made."""
            name = server_name(app)
            probe = QLocalSocket()
            probe.connectToServer(name)
            if probe.waitForConnected(300):
                probe.disconnectFromServer()
                return False
            QLocalServer.removeServer(name)       # a socket left by a crash
            return bool(self.server.listen(name))

        def _on_connection(self):
            while self.server.hasPendingConnections():
                sock = self.server.nextPendingConnection()
                self._buffers[sock] = b""
                sock.readyRead.connect(lambda s=sock: self._on_ready(s))
                sock.disconnected.connect(lambda s=sock: self._buffers.pop(s, None))

        def _on_ready(self, sock):
            data = self._buffers.get(sock, b"") + bytes(sock.readAll())
            if b"\n" not in data:
                self._buffers[sock] = data
                return
            line, _rest = data.split(b"\n", 1)
            self._buffers[sock] = b""
            msg = decode(line)
            sock.write(b"ok\n" if msg is not None else b"no\n")
            sock.flush()
            if msg is not None:
                self.received.emit(msg)

    return Listener


def listener(parent=None):
    """A Listener (see _listener_class), or None without QtNetwork."""
    try:
        return _listener_class()(parent)
    except Exception:                          # noqa: BLE001 - no QtNetwork: no listening
        return None


# ---------------------------------------------------------------------------
# The messages themselves
# ---------------------------------------------------------------------------
def dataset_message(spec, store) -> Dict[str, Any]:
    """Plot Studio → Climate Analysis: a layer's file and variable, and what
    of them to use, as Climate Analysis's Data page has it (session.Input):
    the level, the units, the region (the Pre-process region, kept inside),
    the time span (a time mean's range) and the file's time axis (from its
    bounds, the dates moved). What can't go across (anomalies, means, masks by
    value or variable, × and +) is listed in the note: Climate Analysis has
    analyses of its own for those."""
    from esdtools.core import preprocess as P
    from esdtools.core import units as U
    info = store.open(spec.path)
    var = info.variables[spec.variable]
    p = P.settings(spec.processing)
    names = [spec.variable] + ([spec.v_variable] if spec.plot_type == "vector"
                               and spec.v_variable else [])
    msg = message("dataset", sender=APP_TITLES[PLOTTER], name=spec.name, path=info.path,
                  variable=spec.variable, variables=names if len(names) > 1 else [],
                  time_mode="all", time_start=0, time_stop=None, sync_time=False,
                  level_index=None, unit_from="", unit_to="", region=None,
                  region_name="Whole domain",
                  time_from_bounds=bool(info.time_from_bounds),
                  time_shift_days=float(info.time_shift_days or 0.0))
    get = getattr(store, "formulas_for", None)
    if get is not None and get(spec.path):
        msg["formulas"] = get(spec.path)       # (made again there, core/formula.py)
    carried, left = [], []
    n = var.size_of(var.time_dim) if var.time_dim else 0
    if var.level_dim and spec.level_index is not None:
        msg["level_index"] = int(spec.level_index)
        levels = info.level_labels(var.level_dim)
        if 0 <= spec.level_index < len(levels):
            carried.append(f"level {levels[spec.level_index]}")
    if p["unit_to"]:
        msg["unit_from"], msg["unit_to"] = p["unit_from"] or "", p["unit_to"]
        carried.append(f"units in {U.label(p['unit_to'])}")
    if p["region_on"] and p["region_keep"] == "inside" and p.get("region_shapes"):
        # A standard region: Climate Analysis takes boxes, so the box holding it.
        from esdtools.core import ref_regions as RR
        box = RR.box_of(p["region_shapes"])
        msg["region"] = [box[0], box[1], box[2], box[3]]
        msg["region_name"] = RR.words_of(p["region_shapes"])
        carried.append("the box holding the region (Pre-process: Mask, keep inside)")
        left.append("the region's own outline (Climate Analysis takes a box)")
    elif p["region_on"] and p["region_keep"] == "inside":
        msg["region"] = [p["region_lon0"], p["region_lon1"], p["region_lat0"], p["region_lat1"]]
        msg["region_name"] = "Region from Plot Studio"
        carried.append("the region (Pre-process: Mask, keep inside)")
    elif p["region_on"]:
        left.append("the region mask (keep outside)")
    if p["time_mean"] == "range" and n:
        a = max(0, int(p["time_mean_start"] or 0))
        stop = int(p["time_mean_stop"])
        msg.update(time_mode="range", time_start=a,
                   time_stop=None if stop < 0 or stop >= n - 1 else stop)
        carried.append("the time span of the time mean")
    elif p["time_mean"] != "none":
        left.append("the time mean")
    if info.time_from_bounds:
        carried.append("the time axis from the time bounds")
    if info.time_shift_days:
        carried.append(f"the dates moved by {info.time_shift_days:+g} days")
    if p["anomaly"] != "none":
        left.append("the anomaly")
    if p["zonal_mean"]:
        left.append("the zonal mean")
    if p["scale"] != 1.0 or p["offset"] != 0.0 or p["units_label"]:
        left.append("× scale + offset")
    if p["mask_below"] is not None or p["mask_above"] is not None or p.get("mask_equal"):
        left.append("the value cutoffs")
    if p["mask_var"]:
        left.append("the mask variable")
    lines = [f"Sent from Plot Studio: layer “{spec.name}” — {var.long_name or var.name} "
             f"({var.units or 'no units'}).", f"File: {info.path}"]
    if var.time_dim and n:
        labels = info.time_labels(var.time_dim)
        i = min(max(int(spec.time_index), 0), n - 1)
        lines.append(f"{n} steps, {labels[0].text} to {labels[-1].text}; Plot Studio "
                     f"showed step {i + 1}, {labels[i].text}.")
    if carried:
        lines.append("Carried over: " + "; ".join(carried) + ".")
    if left:
        lines.append("Not carried over (Climate Analysis has analyses of its own for them): "
                     + "; ".join(left) + ".")
    msg["note"] = "\n".join(lines)
    return msg


def layer_message(layers: List[Dict[str, Any]], note: str = "") -> Dict[str, Any]:
    """Climate Analysis → Plot Studio: files to open as layers, each
    {"path", "variable", "name"}."""
    return message("layer", sender=APP_TITLES[ANALYSIS], layers=list(layers), note=note)


def layer_specs(msg: Dict[str, Any], new_spec) -> List[Any]:
    """The layers a "layer" message asks for (new_spec(**fields) makes one)."""
    out = []
    for item in msg.get("layers") or []:
        if not isinstance(item, dict) or not item.get("path"):
            continue
        name = str(item.get("name") or os.path.basename(str(item["path"])))
        spec = new_spec(name=name, path=str(item["path"]),
                        variable=str(item.get("variable") or ""))
        spec.auto_named = False
        out.append(spec)
    return out
