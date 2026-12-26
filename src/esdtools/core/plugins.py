"""
plugins.py

Whether any installed package offers Plot Studio plug-ins (outside tools,
outside Pre-process steps), before paying for the full look.

    declared(group)   True when some installed package names entry points in
                      `group` (or when it can't tell); False when none does

Why: the standard way to find plug-ins, importlib.metadata.entry_points,
imports importlib.metadata (with email, zipfile, csv ...) and reads every
installed package's metadata: about 50 ms at startup on a Mac. Almost
always no package offers any, so this first reads only the
entry_points.txt files in the folders Python imports from, looking for the
group's heading; only when one has it does the caller use entry_points.

Borrowed: the layout it reads is the installed-package format's
(https://packaging.python.org/en/latest/specifications/recording-installed-packages/
and .../entry-points/#file-format: entry_points.txt in each .dist-info or
.egg-info folder, a "[group]" heading per group).
"""
from __future__ import annotations

import os
import sys

_seen: dict = {}


def declared(group: str) -> bool:
    """True when an installed package declares entry points in `group`, or
    when the folders can't be read (then the caller looks the usual way)."""
    if group in _seen:
        return _seen[group]
    tag = f"[{group}]"
    found = False
    try:
        for folder in sys.path:
            try:
                entries = os.scandir(folder or ".")
            except OSError:
                continue
            with entries:
                for e in entries:
                    if not e.name.endswith((".dist-info", ".egg-info")):
                        continue
                    try:
                        with open(os.path.join(e.path, "entry_points.txt"),
                                  encoding="utf-8", errors="replace") as f:
                            if tag in f.read():
                                found = True
                                break
                    except OSError:
                        pass
            if found:
                break
    except Exception:                          # noqa: BLE001 - can't tell: look the usual way
        found = True
    _seen[group] = found
    return found
