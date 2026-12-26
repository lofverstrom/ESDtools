"""
resources.py

How much of the computer Plot Studio is using: its CPU share and its
memory, for the optional readout under the map (Settings > CPU and memory).
Plot Studio's own processes only (the window and the map's drawing
processes); nothing about other programs or users is read.

With psutil (https://psutil.readthedocs.io), the share of the whole
computer's CPU since the last reading, and the memory in use now. Without it,
Python's own os.times() and resource.getrusage(), which can only give the
CPU time of this process and its peak memory.

Borrowed: psutil's Process.cpu_percent / memory_info / children, and the
standard library's os.times and resource.getrusage.
"""
from __future__ import annotations

import os
import sys
import time
from typing import Dict, Optional, Tuple

try:                                           # optional
    import psutil
except Exception:                              # noqa: BLE001 - the fallback then
    psutil = None

#: The processes seen at the last reading (a Process remembers its CPU time,
#: so cpu_percent needs the same object each time).
_procs: Dict[int, object] = {}
_last: Optional[Tuple[float, float]] = None    # (wall clock, CPU seconds), fallback


def _cores() -> int:
    return max(1, os.cpu_count() or 1)


def _with_psutil() -> Tuple[float, float, bool]:
    me = psutil.Process()
    try:
        family = [me] + me.children(recursive=True)
    except Exception:                          # noqa: BLE001 - (gone or not allowed)
        family = [me]
    cpu, mem, seen = 0.0, 0.0, {}
    for p in family:
        proc = _procs.get(p.pid, p)
        try:
            with proc.oneshot():
                cpu += proc.cpu_percent(None)
                mem += proc.memory_info().rss
            seen[p.pid] = proc
        except Exception:                      # noqa: BLE001 - it ended meanwhile
            pass
    _procs.clear()
    _procs.update(seen)
    return min(100.0, cpu / _cores()), mem, False


def _fallback() -> Tuple[float, float, bool]:
    global _last
    t = os.times()
    now, used = time.monotonic(), t.user + t.system + t.children_user + t.children_system
    cpu = 0.0
    if _last is not None and now > _last[0]:
        cpu = 100.0 * (used - _last[1]) / (now - _last[0]) / _cores()
    _last = (now, used)
    mem = 0.0
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        mem = float(peak) if sys.platform == "darwin" else float(peak) * 1024.0
    except Exception:                          # noqa: BLE001 - (Windows: not known)
        pass
    return max(0.0, min(100.0, cpu)), mem, True


def usage() -> Tuple[float, float, bool]:
    """(CPU in percent of the whole computer, memory in bytes, is_peak):
    is_peak is True when the memory is the most used so far, not what is
    used now (no psutil)."""
    if psutil is not None:
        try:
            return _with_psutil()
        except Exception:                      # noqa: BLE001 - the fallback then
            pass
    return _fallback()


def _size(n: float) -> str:
    for unit, step in (("GB", 1024 ** 3), ("MB", 1024 ** 2)):
        if n >= step:
            return f"{n / step:.1f} {unit}" if unit == "GB" else f"{n / step:.0f} {unit}"
    return f"{n / 1024:.0f} KB"


def text() -> str:
    """The readout, e.g. "CPU 12%  ·  memory 1.4 GB"."""
    cpu, mem, peak = usage()
    bits = [f"CPU {cpu:.0f}%"]
    if mem > 0:
        bits.append(("peak memory " if peak else "memory ") + _size(mem))
    return "  ·  ".join(bits)
