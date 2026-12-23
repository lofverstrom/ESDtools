"""
tunnel.py

Data on a remote server, through an SSH tunnel: the computer's own `ssh`
forwards a port on this computer to a data server (OPeNDAP: THREDDS, Hyrax,
xpublish ...) that listens only on the remote machine itself, so Load Data ›
From the web… opens it as http://127.0.0.1:<port>/… and only the parts
plotted cross the network. No Qt.

    t = Tunnel("me@server", remote_port=8080)   # or a Host alias from ~/.ssh/config
    t.start()            # -> "" when it's up, else why not (in words)
    t.url("thredds/dodsC/data/file.nc")
    t.stop()
    stop_all()           # every tunnel this program started (at exit)

Safe by design:

* Plot Studio never sees a password or a key: it runs the system's `ssh`
  with BatchMode (no prompts), so the key must be in ssh-agent (ssh-add)
  and the server already known (it never accepts a new host key for you:
  StrictHostKeyChecking=yes; connect once in a terminal to check its
  fingerprint). Your ~/.ssh/config (user, key, jump host) is used as usual.
* Only a local forward, bound to 127.0.0.1 on this computer (nothing else
  on the network can use it), to 127.0.0.1 on the server by default; no
  command is run there (-N), and agent and X11 forwarding are off.
* The server name is checked before it is passed on (no options can be
  slipped in: a name may not start with "-"); the command is a list, never
  a shell line.
* Each tunnel ends with Plot Studio (stop_all at exit), or when it is
  stopped; ServerAliveInterval notices a dead connection.

The options are OpenSSH's (ssh(1), ssh_config(5):
https://man.openbsd.org/ssh, https://man.openbsd.org/ssh_config).
"""
from __future__ import annotations

import atexit
import collections
import re
import shutil
import socket
import subprocess
import threading
import time
from typing import Dict, List, Optional

#: A server: [user@]host, or a Host alias from ~/.ssh/config (letters, digits,
#: . _ - and an optional user@ and :port is not allowed: use -p via the config).
_HOST_RE = re.compile(r"^(?:[A-Za-z0-9._][A-Za-z0-9._-]*@)?[A-Za-z0-9._][A-Za-z0-9._-]*$")
#: Seconds to wait for the tunnel to come up.
START_TIMEOUT = 20.0
DEFAULT_REMOTE_PORT = 8080

_RUNNING: Dict[int, "Tunnel"] = {}


def check_host(host: str) -> str:
    """"" when `host` is a usable server name, else why not."""
    host = (host or "").strip()
    if not host:
        return "Type the server: me@server.example.org, or a Host name from ~/.ssh/config"
    if host.startswith("-") or not _HOST_RE.fullmatch(host):
        return ("A server is a name such as me@server.example.org or a Host from "
                "~/.ssh/config (letters, digits, dots, dashes; no spaces or options)")
    return ""


def check_port(port) -> str:
    try:
        p = int(port)
    except (TypeError, ValueError):
        return "A port is a whole number"
    return "" if 1 <= p <= 65535 else "A port is between 1 and 65535"


def port_free(port: int) -> bool:
    """Whether nothing on this computer listens on 127.0.0.1:port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", int(port)))
        except OSError:
            return False
    return True


def free_port(preferred: Optional[int] = None) -> int:
    """`preferred` if it is free on this computer, else one the system picks."""
    if preferred and port_free(int(preferred)):
        return int(preferred)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _listening(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        try:
            s.connect(("127.0.0.1", int(port)))
            return True
        except OSError:
            return False


def why(stderr: str) -> str:
    """What ssh said, as what to do about it."""
    text = (stderr or "").strip()
    low = text.lower()
    if "verification code" in low or "keyboard-interactive" in low:
        return ("The server asks for a code or password, which Plot Studio can't "
                "type for you. Open a shared connection in a terminal first "
                "(ControlMaster in ~/.ssh/config), then try again.")
    if "permission denied" in low:
        return ("The server didn't accept a key. Load yours into the SSH agent (in a "
                "terminal: ssh-add), then try again; Plot Studio never asks for "
                "passwords or passphrases.")
    if "host key verification failed" in low or "no matching host key" in low:
        return ("This server isn't known to this computer yet (or its key changed). "
                "Connect once in a terminal (ssh the-server) and check its fingerprint "
                "with your administrator, then try again.")
    if "could not resolve hostname" in low or "name or service not known" in low:
        return "The server's name wasn't found: check it, or your network/VPN."
    if "connection refused" in low or "timed out" in low or "no route" in low:
        return "The server didn't answer on SSH: check the name, your network or VPN."
    if "address already in use" in low or "cannot listen" in low:
        return "That port on this computer is already used: choose another local port."
    return text.splitlines()[-1] if text else "ssh stopped without saying why."


class Tunnel:
    def __init__(self, host: str, remote_port: int = DEFAULT_REMOTE_PORT,
                 local_port: Optional[int] = None, remote_host: str = "127.0.0.1",
                 ssh: Optional[str] = None):
        self.host = (host or "").strip()
        self.remote_port = int(remote_port)
        self.local_port = int(local_port) if local_port else 0
        self.remote_host = remote_host or "127.0.0.1"
        self.ssh = ssh or shutil.which("ssh") or "ssh"
        self.proc: Optional[subprocess.Popen] = None
        self.error = ""
        #: ssh's latest messages (read as they come: a full pipe would stop ssh).
        self.log: "collections.deque[str]" = collections.deque(maxlen=80)

    # -- what is run ----------------------------------------------------------------
    def command(self) -> List[str]:
        """The ssh command (a list: no shell)."""
        return [self.ssh, "-N",
                "-o", "BatchMode=yes",              # no prompts: keys from the agent
                "-o", "StrictHostKeyChecking=yes",  # only servers already known
                "-o", "ExitOnForwardFailure=yes",
                "-o", "ForwardAgent=no", "-o", "ForwardX11=no",
                "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3",
                "-L", f"127.0.0.1:{self.local_port}:{self.remote_host}:{self.remote_port}",
                "--", self.host]

    def url(self, path: str = "") -> str:
        return f"http://127.0.0.1:{self.local_port}/{(path or '').lstrip('/')}"

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    # -- starting and stopping ----------------------------------------------------------
    def start(self, timeout: float = START_TIMEOUT) -> str:
        """Start it; "" once it is up, else why not."""
        problem = check_host(self.host) or check_port(self.remote_port) or \
            (check_port(self.local_port) if self.local_port else "")
        if problem:
            return problem
        if shutil.which(self.ssh) is None:
            return "No ssh program was found on this computer."
        if self.running():
            return ""
        self.local_port = free_port(self.local_port or self.remote_port)
        try:
            self.proc = subprocess.Popen(self.command(), stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except OSError as exc:
            self.error = f"ssh couldn't be started ({exc})."
            return self.error
        self.log.clear()
        reader = threading.Thread(target=self._read_messages, args=(self.proc,),
                                  name="ssh-messages", daemon=True)
        reader.start()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                reader.join(timeout=2)
                self.proc = None
                self.error = why("\n".join(self.log))
                return self.error
            if _listening(self.local_port):
                _RUNNING[self.local_port] = self
                self.error = ""
                return ""
            time.sleep(0.2)
        self.stop()
        self.error = ("The tunnel didn't come up in time (the server may ask for a code, "
                      "or be slow to answer).")
        return self.error

    def _read_messages(self, proc) -> None:
        stream = proc.stderr
        if stream is None:
            return
        for raw in iter(stream.readline, b""):
            line = raw.decode("utf-8", "replace").strip()
            if line:
                self.log.append(line)

    def messages(self) -> str:
        return "\n".join(self.log)

    def check_server(self, timeout: float = 5.0) -> str:
        """"" when something on the server answers through the tunnel as a web
        server (any answer: even "not found"), else what is wrong, in words."""
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.local_port, timeout=timeout)
        try:
            conn.request("GET", "/")
            conn.getresponse().read(256)
            return ""
        except (OSError, http.client.HTTPException):
            time.sleep(0.3)                       # (ssh's message about it, if any)
            refused = "connect failed" in self.messages().lower() or \
                "open failed" in self.messages().lower()
            where = f"{self.remote_host}:{self.remote_port} on {self.host}"
            if refused:
                return (f"The tunnel is up, but nothing answers at {where}: is the data "
                        "server (THREDDS, Hyrax, xpublish …) running there, on that port?")
            return (f"The tunnel is up, but what answers at {where} isn't a web server "
                    "(OPeNDAP data servers answer over HTTP).")
        finally:
            conn.close()

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        _RUNNING.pop(self.local_port, None)
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()

    def describe(self) -> str:
        """'me@server: this computer's port 8080 → its 127.0.0.1:8080'."""
        return (f"{self.host}: 127.0.0.1:{self.local_port} here → "
                f"{self.remote_host}:{self.remote_port} on the server")


def running() -> List[Tunnel]:
    """The tunnels up now."""
    for port, t in list(_RUNNING.items()):
        if not t.running():
            _RUNNING.pop(port, None)
    return list(_RUNNING.values())


def for_address(address: str) -> Optional[Tunnel]:
    """The running tunnel an address (http://127.0.0.1:PORT/…) goes through."""
    m = re.match(r"^https?://(?:127\.0\.0\.1|localhost):(\d+)/", address or "")
    if not m:
        return None
    t = _RUNNING.get(int(m.group(1)))
    return t if t is not None and t.running() else None


def stop_all() -> None:
    for t in list(_RUNNING.values()):
        t.stop()


atexit.register(stop_all)
