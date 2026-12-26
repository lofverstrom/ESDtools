"""
problem_log.py

A log of what went wrong, kept on this computer (never sent anywhere), so a
problem can be reported with what happened: Settings › Session › Problem
log (on by default), and About › Report a problem… which shows the report
to copy into an e-mail or an issue.

What is written:
  * errors nobody caught (the program, or a worker thread, stopping), with
    their traceback;
  * errors ESD tools caught and carried on from (it does so in many places,
    to keep the window running): each place once a session, with its
    traceback, so a quiet failure (a setting that didn't apply, a part of a
    figure left out) can still be traced. Python 3.12 and later report them
    (sys.monitoring); earlier versions log only the uncaught ones;
  * Qt's warnings and errors (the window adds them: qt_message).

The log is a few small files (at most about 3 MB in all) in the usual place
for logs: ~/Library/Logs/ESD tools on a Mac, %LOCALAPPDATA%\\ESD tools\\Logs
on Windows, ~/.local/state/esdtools on Linux. The report replaces your home
folder with ~ (Private paths).

No Qt in here.

Borrowed: Python's logging.handlers.RotatingFileHandler, sys.excepthook,
threading.excepthook and sys.monitoring's EXCEPTION_HANDLED event (PEP 669,
https://docs.python.org/3/library/sys.monitoring.html).
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import platform
import sys
import threading
import traceback
from typing import Optional, Sequence

LOG_NAME = "esdtools.log"
#: Each file at most this big; this many kept besides the current one.
MAX_BYTES, BACKUPS = 1_000_000, 2
#: Caught errors written per session at most (each place once).
MAX_CAUGHT = 300
#: Caught errors that are how Python and the code work, not problems.
QUIET = (StopIteration, StopAsyncIteration, GeneratorExit, KeyboardInterrupt, ImportError)

_logger: Optional[logging.Logger] = None
_seen: set = set()
_lock = threading.Lock()
_tool_id: Optional[int] = None
_package_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def log_dir() -> str:
    """Where the log is kept on this computer."""
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "Logs", "ESD tools")
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        return os.path.join(base, "ESD tools", "Logs")
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(home, ".local", "state")
    return os.path.join(base, "esdtools")


def log_path() -> str:
    return os.path.join(log_dir(), LOG_NAME)


def _get(folder: Optional[str] = None) -> Optional[logging.Logger]:
    global _logger
    if _logger is not None:
        return _logger
    try:
        folder = folder or log_dir()
        os.makedirs(folder, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            os.path.join(folder, LOG_NAME), maxBytes=MAX_BYTES, backupCount=BACKUPS,
            encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s",
                                               "%Y-%m-%d %H:%M:%S"))
        log = logging.getLogger("esdtools.problems")
        log.setLevel(logging.INFO)
        log.propagate = False                 # (not on the terminal: in the file)
        log.addHandler(handler)
        _logger = log
    except OSError:
        _logger = None                        # (no log: the program runs on)
    return _logger


def note(message: str, level: int = logging.WARNING) -> None:
    """A line in the log (a problem the code saw and wants on record)."""
    log = _logger
    if log is not None:
        try:
            log.log(level, message)
        except Exception:                      # noqa: BLE001 - never in the way
            pass


def _write_exception(exc: BaseException, what: str, level: int) -> None:
    log = _logger
    if log is None:
        return
    try:
        text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        log.log(level, f"{what}\n{text.rstrip()}")
    except Exception:                          # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# Errors nobody caught
# ---------------------------------------------------------------------------
def _excepthook(old):
    def hook(kind, exc, tb):
        if exc is not None and not isinstance(exc, KeyboardInterrupt):
            exc.__traceback__ = tb
            _write_exception(exc, "Uncaught error:", logging.ERROR)
        old(kind, exc, tb)
    return hook


def _thread_hook(old):
    def hook(args):
        if args.exc_value is not None:
            name = getattr(args.thread, "name", "a thread")
            _write_exception(args.exc_value, f"Uncaught error in {name}:", logging.ERROR)
        old(args)
    return hook


# ---------------------------------------------------------------------------
# Errors caught in ESD tools' own code (Python 3.12+)
# ---------------------------------------------------------------------------
def _caught(code, offset, exc):
    try:
        filename = code.co_filename
        if not filename.startswith(_package_dir) or isinstance(exc, QUIET):
            return None
        if filename == __file__:
            return None
        key = (filename, code.co_name, type(exc).__name__)
        with _lock:
            if key in _seen or len(_seen) >= MAX_CAUGHT:
                return None
            _seen.add(key)
        where = os.path.relpath(filename, _package_dir)
        _write_exception(exc, f"Caught and carried on, in {where} ({code.co_name}):",
                         logging.INFO)
    except Exception:                          # noqa: BLE001 - never in the way
        pass
    return None


def _watch_caught() -> bool:
    global _tool_id
    mon = getattr(sys, "monitoring", None)
    if mon is None or _tool_id is not None:
        return _tool_id is not None
    for tool in (4, 3):                        # (0, 1, 2, 5: debugger, coverage ... taken)
        try:
            if mon.get_tool(tool) is None:
                mon.use_tool_id(tool, "esdtools problem log")
                mon.register_callback(tool, mon.events.EXCEPTION_HANDLED, _caught)
                mon.set_events(tool, mon.events.EXCEPTION_HANDLED)
                _tool_id = tool
                return True
        except Exception:                      # noqa: BLE001 - only the uncaught then
            continue
    return False


def _stop_watching() -> None:
    global _tool_id
    mon = getattr(sys, "monitoring", None)
    if mon is None or _tool_id is None:
        return
    try:
        mon.set_events(_tool_id, 0)
        mon.register_callback(_tool_id, mon.events.EXCEPTION_HANDLED, None)
        mon.free_tool_id(_tool_id)
    except Exception:                          # noqa: BLE001
        pass
    _tool_id = None


def install(app_version: str = "", on: bool = True, folder: Optional[str] = None) -> bool:
    """Start the log for this session (`on`: Settings › Problem log). True
    when it is being written."""
    if not on:
        stop()
        return False
    if _get(folder) is None:
        return False
    if not getattr(sys.excepthook, "_esdtools", False):
        hook = _excepthook(sys.excepthook)
        hook._esdtools = True
        sys.excepthook = hook
    if not getattr(threading.excepthook, "_esdtools", False):
        thook = _thread_hook(threading.excepthook)
        thook._esdtools = True
        threading.excepthook = thook
    caught = _watch_caught()
    _crash_file(folder)
    note(f"Session started: ESD tools {app_version}, Python {platform.python_version()}, "
         f"{platform.platform(terse=True)}"
         + ("" if caught else " (caught errors: from Python 3.12)"), logging.INFO)
    return True


_crash_handle = None
CRASH_NAME = "crash.log"


def _crash_file(folder: Optional[str]) -> None:
    """A crash inside Qt or a library (no Python error to catch): where
    Python was, appended to crash.log beside the log (faulthandler)."""
    global _crash_handle
    if _crash_handle is not None:
        return
    try:
        if sys.stderr is not None and sys.stderr.isatty():
            return                             # (run from a terminal: shown there)
    except Exception:                          # noqa: BLE001
        pass
    try:
        import faulthandler
        _crash_handle = open(os.path.join(folder or log_dir(), CRASH_NAME), "a",
                             encoding="utf-8")
        faulthandler.enable(file=_crash_handle, all_threads=True)
    except Exception:                          # noqa: BLE001 - (stderr's then)
        _crash_handle = None


def stop() -> None:
    """No more logging this session (Problem log switched off)."""
    global _logger
    _stop_watching()
    if _logger is not None:
        for h in list(_logger.handlers):
            try:
                h.close()
            except Exception:                  # noqa: BLE001
                pass
            _logger.removeHandler(h)
    _logger = None


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------
def scrub(text: str) -> str:
    """The home folder (and so the user's name) as ~."""
    home = os.path.expanduser("~")
    return text.replace(home, "~") if home and home not in ("/", "~") else text


def recent(max_chars: int = 60_000, folder: Optional[str] = None) -> str:
    """The end of the log (the current file, and the one before if short)."""
    path = os.path.join(folder or log_dir(), LOG_NAME)
    parts = []
    crash = os.path.join(folder or log_dir(), CRASH_NAME)
    try:
        with open(crash, encoding="utf-8", errors="replace") as fh:
            text = fh.read().strip()
        if text:
            parts.append("--- crash.log (the program stopped) ---\n" + text[-8000:]
                         + "\n--- esdtools.log ---\n")
    except OSError:
        pass
    for p in (path + ".1", path):
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                parts.append(fh.read())
        except OSError:
            continue
    text = "".join(parts)
    return text[-max_chars:] if len(text) > max_chars else text


def report(app_version: str, packages: Sequence[str] = (), folder: Optional[str] = None,
           max_chars: int = 60_000) -> str:
    """What to send with a problem: versions, the system, and the log's end,
    with the home folder as ~."""
    from importlib import metadata
    lines = [f"ESD tools {app_version}",
             f"Python {platform.python_version()} on {platform.platform(terse=True)}"]
    for package in packages:
        try:
            lines.append(f"{package} {metadata.version(package)}")
        except metadata.PackageNotFoundError:
            lines.append(f"{package}: not installed")
    log = recent(max_chars, folder)
    lines += ["", "--- The log (the newest last) ---", log.rstrip() or "(empty)"]
    return scrub("\n".join(lines)) + "\n"
