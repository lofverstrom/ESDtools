"""
private_paths.py

Paths in the files ESD tools writes (scripts, notebooks, saved plots) that
don't show where things are on your computer: Settings › Session › Paths in
saved files: Private (the default) or Full.

Private:
  * a data file in the saved file's folder (or below it), or in a folder
    beside it (a "data" folder beside a "scripts" folder), is written relative to
    it: os.path.join(HERE, "data", "tas.nc") in a script (HERE: the
    script's own folder), "data/tas.nc" in a notebook (Jupyter runs it from
    its folder), and a .pstudio finds it relative to itself;
  * anywhere else in your home folder: "~/..." (os.path.expanduser): your
    user name isn't written;
  * outside your home folder (a shared server's /data/...): as it is, since
    everyone who can read it sees the same path;
  * web addresses: as they are.
Full: every path as it is (the way it was before).

    with private_paths.writing("/Users/me/plots/fig.py", on=True):
        text = export_code.script(...)            # _open_line uses code()
    text = private_paths.finish(text)             # HERE defined when used

No Qt in here.
"""
from __future__ import annotations

import os
import re
import threading
from contextlib import contextmanager
from typing import Optional, Tuple

#: How many folders up a data file may be and still be written relative.
MAX_UP = 1
#: The name the scripts give their own folder.
HERE = "HERE"
HERE_LINE = "HERE = os.path.dirname(os.path.abspath(__file__))   # this script's folder"

_local = threading.local()


@contextmanager
def writing(target: str, on: bool = True, notebook: bool = False):
    """While a file is written to `target`: paths in it private (`on`)."""
    old = getattr(_local, "state", None)
    _local.state = (os.path.dirname(os.path.abspath(target)) if target else "", bool(on),
                    bool(notebook))
    try:
        yield
    finally:
        _local.state = old


def _state() -> Tuple[str, bool, bool]:
    return getattr(_local, "state", None) or ("", False, False)


def active() -> bool:
    return _state()[1]


def _home() -> str:
    return os.path.abspath(os.path.expanduser("~"))


def shown(path: str, base: Optional[str] = None) -> Tuple[str, str]:
    """(how, words): "rel" and the path relative to `base` (the saved file's
    folder), "home" and "~/...", or "abs" and the path as it is."""
    p = str(path or "")
    if base is None:
        base = _state()[0]
    if not p or re.match(r"^[a-z0-9]+://", p, re.I):
        return "abs", p
    full = os.path.abspath(os.path.expanduser(p))
    home = _home()
    if base:
        try:
            rel = os.path.relpath(full, base)
        except ValueError:                     # another drive (Windows)
            rel = ""
        ups = rel.replace("\\", "/").split("/").count("..") if rel else 99
        under_home = (full + os.sep).startswith(home + os.sep) and \
            (os.path.abspath(base) + os.sep).startswith(home + os.sep)
        if rel and ups <= MAX_UP and (ups == 0 or under_home):
            return "rel", rel.replace("\\", "/")
    if (full + os.sep).startswith(home + os.sep):
        return "home", "~/" + os.path.relpath(full, home).replace("\\", "/")
    return "abs", p


def stored(path: str, base: Optional[str] = None) -> str:
    """A path as a saved plot keeps it: relative to the plot's folder `base`
    when the data is in it or in a folder beside it ("data/tas.nc"), else
    "~/..." in the home folder, else as it is."""
    how, words = shown(path, base=base or "")
    return words if how in ("rel", "home") else str(path or "")


def code(path: str) -> str:
    """Python source for `path` in a script or notebook being written."""
    base, on, notebook = _state()
    if not on:
        return repr(str(path))
    how, words = shown(path, base)
    if how == "rel":
        if notebook:
            return repr(words)
        parts = ", ".join(repr(s) for s in words.split("/"))
        return f"os.path.join({HERE}, {parts})"
    if how == "home":
        return f"os.path.expanduser({words!r})"
    return repr(str(path))


def code_list(paths) -> str:
    return "[" + ", ".join(code(p) for p in paths) + "]"


def finish(text: str) -> str:
    """A script that uses HERE: its definition right after `import os`
    (added after the first import if the script hasn't it)."""
    if f"os.path.join({HERE}," not in text or re.search(rf"^{HERE} = ", text, re.M):
        return text
    lines = text.split("\n")
    at = next((i for i, ln in enumerate(lines) if ln.strip() == "import os"
               and not ln.startswith(" ")), None)
    add = [HERE_LINE]
    if at is None:
        at = next((i for i, ln in enumerate(lines)
                   if ln.startswith(("import ", "from "))
                   and not ln.startswith("from __future__")), 0)
        add = ["import os", HERE_LINE]
    lines[at + 1:at + 1] = add
    return "\n".join(lines)
