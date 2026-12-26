"""
timesteps.py

Finding a time step from what someone typed (no Qt): a step number
("19": the 19th step, counting from 1) or a date ("1996-01-15", "1996-01",
"1996-1-15"). A date that isn't one of the steps goes to the nearest step
inside the range: at or after it for a range's start, at or before it for
its end. A date that matches several steps ("1996") takes the first of them
for a start and the last for an end, so From 1990, To 1999 covers the decade.

A plain number is a step number when there are that many steps; a larger one
of four digits is read as a year.
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

_DATE = re.compile(r"^\s*(-?\d{1,4})(?:[-/](\d{1,2}))?(?:[-/](\d{1,2}))?(?:[ T](\d{1,2})(?::(\d{2}))?)?\s*$")


def normalize_date(text: str) -> Optional[str]:
    """'1996-1-5' -> '1996-01-05'; '1996' -> '1996'; None when it isn't a date."""
    m = _DATE.match(text or "")
    if not m:
        return None
    year, month, day, hour, minute = m.groups()
    y = int(year)
    out = f"{y:04d}" if y >= 0 else f"-{abs(y):04d}"
    for part, lo, hi in ((month, 1, 12), (day, 1, 31)):
        if part is None:
            return out
        v = int(part)
        if not lo <= v <= hi:
            return None
        out += f"-{v:02d}"
    if hour is not None:
        out += f" {int(hour):02d}"
        if minute is not None:
            out += f":{int(minute):02d}"
    return out


def _key(label: str) -> str:
    return label.strip()


def find_step(labels: List[str], text: str, side: str = "start") -> Tuple[Optional[int], str]:
    """(0-based index, "") or (None, why not). `labels` are the steps' dates
    as the lists show them ("1996-01-15" or "1996-01-15 06:00"); `side` is
    "start" or "stop" (which way to go for a date between steps)."""
    raw = (text or "").strip()
    n = len(labels)
    if not raw:
        return None, "Type a step number or a date"
    if n == 0:
        return None, "No time steps"
    # "#19" or "step 19": always a step number.
    m = re.match(r"^(?:#|step\s*)?(\d+)$", raw, re.I)
    if m:
        value = int(m.group(1))
        forced = not raw.isdigit()
        if forced or value <= n or len(m.group(1)) != 4:
            if 1 <= value <= n:
                return value - 1, ""
            return None, f"There are {n} steps (1 to {n})"
    date = normalize_date(raw)
    if date is None:
        return None, f"“{raw}” is neither a step number (1 to {n}) nor a date (1996-01-15)"
    keys = [_key(lab) for lab in labels]
    hits = [i for i, k in enumerate(keys) if k.startswith(date)]
    if hits:
        return (hits[0] if side == "start" else hits[-1]), ""
    # Between steps: ISO dates compare as text, whatever the calendar.
    if side == "start":
        after = [i for i, k in enumerate(keys) if k >= date]
        if after:
            return after[0], f"No step on {date}: the next one"
    else:
        before = [i for i, k in enumerate(keys) if k <= date]
        if before:
            return before[-1], f"No step on {date}: the one before"
    return None, f"{date} is outside {keys[0]} – {keys[-1]}"


def item_text(index: int, label: str, width: int = 4) -> str:
    """How a step shows in the lists: '  19   1996-01-15'."""
    return f"{index + 1:>{width}}   {label.strip()}"
