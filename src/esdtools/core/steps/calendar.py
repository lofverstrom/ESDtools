"""
calendar.py

Step: move the dates. Many models write a monthly mean when the month is
over, so January's mean is stamped at midnight on 1 February; moving the
dates back by about 15 days puts each one in the middle of its month, so the
months (and the seasons, climatologies and labels built from them) come out
right. It matters most for files without time bounds: with time_bnds the time
axis is already the middle of each step (Load Data's switch).

The dates belong to the file, so every layer of the file moves with it
(DatasetInfo.set_time_shift); the setting is kept with each layer so a saved
plot puts it back (match_file).
"""
from __future__ import annotations

from typing import Any, Dict

from esdtools.core.steps import Step, register

#: A handy shift: monthly means stamped at the start of the next month.
MID_MONTH_DAYS = -15.0
#: The range the page offers.
SHIFT_MIN, SHIFT_MAX = -400.0, 400.0


def active(p: Dict[str, Any]) -> bool:
    try:
        return float(p.get("time_shift_days") or 0.0) != 0.0
    except (TypeError, ValueError):
        return False


def match_file(spec, info) -> bool:
    """A layer and its file agree on how far the dates are moved: a layer
    that says (from a saved plot, or another layer of the file) moves the
    file's dates; a layer that doesn't takes the file's. Returns whether the
    file's time axis changed."""
    want = (spec.processing or {}).get("time_shift_days")
    if want is None:
        if getattr(info, "time_shift_days", 0.0):
            spec.processing = dict(spec.processing or {}, time_shift_days=info.time_shift_days)
        return False
    try:
        want = float(want)
    except (TypeError, ValueError):
        return False
    if want != info.time_shift_days:
        info.set_time_shift(want)
        return True
    return False


register(Step(
    key="calendar", title="Calendar", card="calendar", stage="read", order=5,
    defaults={"time_shift_days": 0.0},
    description="Move every date of the file by a number of days, e.g. −15 for monthly "
                "means stamped at midnight on the 1st of the next month (January's mean "
                "on 1 February), so each date falls in the middle of its own month.",
    active=active))
