"""
values.py

Data values along the colormap, for every tab: where 0, 10 or 25 mm/day
fall on the bar, as the plot will put them. Off, every ruler reads 0% to
100% as before; on, the rulers under the finished colormap (the preview
dock's, the Rebalance result, the Discretize and From scratch boxes) read
in data values with the levels marked, the Rebalance tab's "To" takes a
value, and a dragged handle snaps to a level near it.

    SCALE                   the one scale the whole window shares
    SCALE.fraction_of(v)    where value v sits along the bar (0..1)
    SCALE.value_at(f)       the value at fraction f
    SCALE.snap(f)           f, or the level's place when one is near (Snap on)
    NOTIFY.changed          emitted after every change (the rulers repaint)

The values come from Plot Studio (the layer's levels and how they map
onto the colormap: by value, by band, on a log scale...), from an imported
color table (core/color_tables.py), or typed in the Values bar. The mapping
is a list of knots (value, fraction), interpolated between: a straight line
from the lowest value to the highest for a linear scale, one knot per level
when each band takes an equal share of the colormap (by band), and as many
as needed for a log or two-slope scale.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
from PySide6.QtCore import QObject, Signal

#: How near (a fraction of the bar) a dragged handle has to come to a level
#: to snap onto it.
SNAP_DISTANCE = 0.012


class ValueScale:
    """The data values along the colormap (see the module)."""

    def __init__(self):
        self.on = False
        self.knots_v: List[float] = [0.0, 1.0]
        self.knots_f: List[float] = [0.0, 1.0]
        self.levels: List[float] = []
        self.units = ""
        self.snap_on = True
        #: Where the values came from: "plot" (Plot Studio's layer),
        #: "import" (a color table) or "typed".
        self.origin = "typed"
        #: How the values map onto the colormap, in words ("by value").
        self.how = "by value"
        #: The rulers in percent (with the levels still marked) rather than in
        #: data values: clicking a ruler flips it, as does the pop-up's switch.
        self.rulers_percent = False

    # -- reading ---------------------------------------------------------------
    def active(self) -> bool:
        return bool(self.on) and len(self.knots_v) >= 2 and self.vmax > self.vmin

    @property
    def vmin(self) -> float:
        return float(self.knots_v[0])

    @property
    def vmax(self) -> float:
        return float(self.knots_v[-1])

    def fraction_of(self, value: float) -> float:
        return float(np.interp(float(value), self.knots_v, self.knots_f))

    def value_at(self, fraction: float) -> float:
        return float(np.interp(float(fraction), self.knots_f, self.knots_v))

    def level_fractions(self) -> List[float]:
        return [self.fraction_of(v) for v in self.levels if self.vmin <= v <= self.vmax]

    def snap(self, fraction: float) -> float:
        """`fraction`, or a level's place when one is within SNAP_DISTANCE
        (with the scale on and Snap on)."""
        if not (self.active() and self.snap_on and self.levels):
            return fraction
        places = self.level_fractions()
        if not places:
            return fraction
        best = min(places, key=lambda p: abs(p - fraction))
        return best if abs(best - fraction) <= SNAP_DISTANCE else fraction

    def step(self) -> float:
        """A typical gap between neighbouring values (for how many decimals)."""
        if len(self.levels) >= 2:
            gaps = np.diff(sorted(self.levels))
            gaps = gaps[gaps > 0]
            if gaps.size:
                return float(np.min(gaps))
        return (self.vmax - self.vmin) / 10.0 if self.vmax > self.vmin else 1.0

    def fmt(self, value: float) -> str:
        """A value as short as its levels allow: 2, 2.5, 0.125, 1.2e+05."""
        v = float(value)
        if v == 0 or not math.isfinite(v):
            return "0" if v == 0 else str(v)
        step = abs(self.step()) or abs(v)
        # A hair from a level (a handle snapped onto 0 that, after the bar's
        # rounding, sits at 2e-05): the level itself.
        near = min(self.levels, key=lambda lv: abs(lv - v)) if self.levels else None
        if near is not None and abs(near - v) <= 1e-3 * step:
            v = float(near)
            if v == 0:
                return "0"
        if abs(v) < 1e-3 * step:
            return "0"                         # (nothing next to the levels' spacing)
        if abs(v) >= 1e6 or (abs(v) < 1e-4 and step < 1e-3):
            return f"{v:.3g}"
        # Two digits finer than the levels' spacing (10 apart: 2.5; 0.5 apart: 0.25).
        decimals = max(0, min(6, -int(math.floor(math.log10(step / 100.0)))))
        text = f"{v:.{decimals}f}"
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return "0" if text in ("-0", "") else text

    def ticks(self, most: int = 9) -> List[float]:
        """Values to label along a ruler: the levels when there are few
        enough, else round numbers across the range."""
        inside = [v for v in self.levels if self.vmin <= v <= self.vmax]
        if 2 <= len(inside) <= most:
            return inside
        if len(inside) > most:
            k = int(math.ceil(len(inside) / most))
            return inside[::k]
        from matplotlib.ticker import MaxNLocator
        ticks = MaxNLocator(nbins=max(2, most - 1)).tick_values(self.vmin, self.vmax)
        span = self.vmax - self.vmin
        return [float(t) for t in ticks if self.vmin - 1e-9 * span <= t <= self.vmax + 1e-9 * span]

    # -- setting ---------------------------------------------------------------
    def set_linear(self, vmin: float, vmax: float, levels: Sequence[float] = (),
                   origin: str = "typed", units: Optional[str] = None):
        lo, hi = float(vmin), float(vmax)
        if hi < lo:
            lo, hi = hi, lo
        self.knots_v, self.knots_f = [lo, hi], [0.0, 1.0]
        self.levels = sorted(float(v) for v in levels)
        self.origin, self.how = origin, "by value"
        if units is not None:
            self.units = units
        self.on = hi > lo

    def set_knots(self, values: Sequence[float], fractions: Sequence[float],
                  levels: Sequence[float] = (), origin: str = "plot", how: str = "",
                  units: Optional[str] = None):
        """A mapping of any shape: values (low to high) and their places."""
        pairs = sorted((float(v), float(f)) for v, f in zip(values, fractions, strict=False)
                       if math.isfinite(float(v)) and math.isfinite(float(f)))
        v = [p[0] for p in pairs]
        f = [min(1.0, max(0.0, p[1])) for p in pairs]
        # Fractions must not go down (np.interp needs them sorted for value_at).
        for i in range(1, len(f)):
            f[i] = max(f[i], f[i - 1])
        if len(v) < 2 or not v[-1] > v[0]:
            return
        self.knots_v, self.knots_f = v, f
        self.levels = sorted(float(x) for x in levels)
        self.origin, self.how = origin, how or "by value"
        if units is not None:
            self.units = units
        self.on = True

    def set_by_band(self, levels: Sequence[float], origin: str = "typed",
                    units: Optional[str] = None):
        """Each band between neighbouring levels an equal share of the bar
        (matplotlib's BoundaryNorm, and Colormap Studio's boxes)."""
        lv = sorted(float(v) for v in levels)
        if len(lv) < 2:
            return
        self.set_knots(lv, np.linspace(0.0, 1.0, len(lv)), lv, origin, "by band", units)

    def to_dict(self) -> Dict[str, Any]:
        return {"on": self.on, "knots_v": list(self.knots_v), "knots_f": list(self.knots_f),
                "levels": list(self.levels), "units": self.units, "snap": self.snap_on,
                "rulers_percent": self.rulers_percent,
                "origin": self.origin, "how": self.how}

    def load(self, data: Optional[Dict[str, Any]]):
        """From to_dict() (a project), or Plot Studio's {"knots_v",
        "knots_f", "levels", "units", "how"}; None: off."""
        if not isinstance(data, dict):
            self.on = False
            return
        try:
            kv = [float(x) for x in data.get("knots_v") or []]
            kf = [float(x) for x in data.get("knots_f") or []]
            levels = [float(x) for x in data.get("levels") or []]
        except (TypeError, ValueError):
            self.on = False
            return
        # (Snapping is always on now: Alt while dragging places a handle freely.)
        self.rulers_percent = bool(data.get("rulers_percent", False))
        self.set_knots(kv, kf, levels, str(data.get("origin") or "plot"),
                       str(data.get("how") or ""), str(data.get("units") or ""))
        if "on" in data:
            self.on = bool(data["on"]) and len(self.knots_v) >= 2 and self.vmax > self.vmin


class _Notifier(QObject):
    changed = Signal()


#: The window's one scale, and its "changed" signal.
SCALE = ValueScale()
NOTIFY = _Notifier()


def free_placing() -> bool:
    """Alt (⌥ on a Mac) held: a dragged handle goes exactly where it is put,
    not onto a level near it."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
        mods = QGuiApplication.queryKeyboardModifiers()
        return (mods & Qt.AltModifier) == Qt.AltModifier
    except Exception:                          # noqa: BLE001 - no window system: snap
        return False


def snap_drag(fraction: float) -> float:
    """A dragged handle's place: on a level near it (SCALE.snap), unless Alt
    is held."""
    return fraction if free_placing() else SCALE.snap(fraction)


def changed() -> None:
    """Tell everything that shows values to show them again."""
    NOTIFY.changed.emit()


def parse_levels(text: str) -> List[float]:
    """Typed levels: "0, 5, 10", "0 5 10" or "0:5:50" (from:step:to)."""
    text = (text or "").strip()
    m = text.split(":")
    if len(m) == 3:
        try:
            a, step, b = (float(x) for x in m)
        except ValueError as exc:
            raise ValueError("from:step:to needs three numbers") from exc
        if step == 0 or (b - a) / step < 0 or abs((b - a) / step) > 1000:
            raise ValueError("from:step:to doesn't make a list of levels")
        n = int(math.floor((b - a) / step + 1e-9)) + 1
        return [a + i * step for i in range(n)]
    out = []
    for part in text.replace(";", ",").replace(",", " ").split():
        out.append(float(part))
    return sorted(set(out))
