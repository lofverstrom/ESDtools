"""
timeline.py

Stepping through time: which layers move, how far they can go, what each
step is called, and a plain-language account of what happens to each layer
and its pre-processing when the step changes. No Qt.

How it works (the rule the Plot page's time bar, the Movie page and the
Export data page all follow):

* Layers are lined up by their dates (ALIGN, the Settings page's "Line up
  time"): the layer with the shortest time step sets the pace, and every
  other moving layer shows its step at or just before that time ("hold",
  the default: a 6-hourly field stays for two 3-hourly steps) or a blend of
  the two steps around it ("interp", linearly in time). With "step", or when
  a layer's times can't be read as dates, every layer with a time axis moves
  by the same number of steps instead: from step 15, "+1" shows step 16 of
  every such layer. Layers without a time axis (orography, a land mask) stay
  as they are.
* The steps you can reach are those where every moving layer still has
  data: a layer at its last step stops the others from going further.
* Layers from one file with Sync time on are at the same step to begin
  with, so they stay together.
* Pre-processing is re-done for each step exactly as set on the Pre-process
  page: unit changes, scale and offset, value cutoffs, zonal / meridional /
  global anomalies (from that step's field), and anomalies from the time mean
  (the mean over every step: the same for all). A mask variable with Sync on
  and a time axis as long as the layer's takes the new step; otherwise it
  stays at its own chosen step.
"""
from __future__ import annotations

from itertools import pairwise
import bisect
import dataclasses
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from esdtools.core import data_model as dm
from esdtools.core import lazy

# Imported on first use (core/lazy.py): main() sets ALIGN before the window
# shows, without numpy or the Pre-process steps.
preprocess = lazy.module("esdtools.core.preprocess")
slicing = lazy.module("esdtools.core.slicing")

#: Name pattern for frames saved one per step. {var} the first moving layer's
#: variable, {date} its time ("1995-06-15T12-00"), {step} its 1-based step
#: (zero-padded), {layer} its name, {n} the frame's number in a series.
DEFAULT_PATTERN = "{var}_{date}_step{step}"

#: How moving layers with different time axes line up: "hold" (by date, each
#: layer at its step at or before the pace-setter's time), "interp" (by date,
#: blended between its two steps around that time) or "step" (the same number
#: of steps each). Set from the Settings page (app preference "time_align").
ALIGN = "hold"
#: Times this close (seconds) count as the same time.
_EPS = 1.0


@dataclasses.dataclass
class LayerTime:
    """One layer's place in time."""

    pos: int                  # its place in the layer list
    index: int                # its current step (0-based)
    count: int                # how many steps its variable has (0: no time axis)
    labels: List[str]         # the steps' dates as text
    why: str = ""             # why it doesn't move, when it has a time axis
    values: List[Optional[float]] = dataclasses.field(default_factory=list)
    #                           the steps' times as numbers (data_model.time_numbers)
    #: The layer's own steps the bar visits, when it doesn't visit every one
    #: (slicing.shown_steps: the months of a monthly climatology, or the steps
    #: in chosen months). `index`, `count`, `labels` and `values` are then
    #: about these; None: every step, and a position is the step itself.
    steps: Optional[List[int]] = None

    def source(self, position: int) -> int:
        """The layer's own step (LayerSpec.time_index) at a place on the bar."""
        if self.steps is None:
            return int(position)
        return self.steps[min(max(int(position), 0), len(self.steps) - 1)]


def layer_times(layers: Sequence[dm.LayerSpec], store: dm.DatasetStore) -> List[LayerTime]:
    """Where every ready layer is in time (layers not ready are left out)."""
    out: List[LayerTime] = []
    for pos, spec in enumerate(layers):
        if spec.is_empty() or spec.is_formula() or dm.layer_problems(spec, store):
            continue                           # (a formula of layers follows them)
        try:
            info = store.open(spec.path)
            var = info.variables[spec.variable]
        except Exception:                      # noqa: BLE001 - such a layer isn't drawn
            continue
        why = ""
        values: List[Optional[float]] = []
        steps: Optional[List[int]] = None
        index = int(spec.time_index)
        if var.time_dim and dm.moves_in_time(spec, var):
            n = int(var.size_of(var.time_dim))
            labels = [t.text for t in info.time_labels(var.time_dim)]
            try:
                values = list(info.time_values(var.time_dim))
            except Exception:                  # noqa: BLE001 - steps then
                values = []
            try:
                shown = slicing.shown_steps(spec, var, info)
            except Exception:                  # noqa: BLE001 - every step then
                shown = None
            if shown is not None:
                steps, labels, dated = shown
                values = [values[i] for i in steps] if dated and len(values) == n else []
                n = len(steps)
                index = _position(spec, var, info, steps)
        else:
            n, labels = 0, []
            if var.time_dim and var.size_of(var.time_dim) > 1:
                p = preprocess.settings(spec.processing)
                why = ("time is averaged (Pre-process page)"
                       if p.get("time_mean", "none") not in ("none", "monthly", "yearly")
                       else "time is along an axis of its plot" if spec.view != "map"
                       else "")
        out.append(LayerTime(pos, index, n, labels, why, values, steps))
    return out


def _position(spec: dm.LayerSpec, var: dm.VarInfo, info: dm.DatasetInfo,
              steps: List[int]) -> int:
    """Where the layer's step is among the steps the bar visits: for a
    monthly climatology, its month's; otherwise its step, or the next one."""
    if not steps:
        return 0
    p = preprocess.settings(spec.processing)
    if p.get("time_mean", "none") == "monthly":
        month = slicing.clim_month(spec, var, info, p)
        months = slicing.step_months(info, var)
        for k, i in enumerate(steps):
            if months is not None and int(months[i]) == month:
                return k
        return 0
    if p.get("time_mean", "none") == "yearly":
        # Each year's season by its first step: the one the step is in.
        k = bisect.bisect_right(steps, int(spec.time_index)) - 1
        return min(max(k, 0), len(steps) - 1)
    k = bisect.bisect_left(steps, int(spec.time_index))
    return min(k, len(steps) - 1)


def _timed(t: LayerTime) -> bool:
    v = t.values
    if len(v) != t.count or any(x is None for x in v):
        return False
    return all(b >= a for a, b in pairwise(v))


def by_time(times: Sequence[LayerTime]) -> bool:
    """True when moving layers are lined up by their dates (see ALIGN)."""
    mv = moving(times)
    return ALIGN in ("hold", "interp") and len(mv) > 1 and all(_timed(t) for t in mv)


def _pace(t: LayerTime) -> float:
    steps = sorted(b - a for a, b in pairwise(t.values) if b - a > _EPS)
    return steps[len(steps) // 2] if steps else float("inf")


def _window(times: Sequence[LayerTime]) -> Optional[Tuple[int, int]]:
    """The pace-setter's first and last step at which every other moving
    layer has data around it, or None when they don't overlap."""
    t = lead(times)
    others = [o for o in moving(times) if o is not t]
    start = max(o.values[0] for o in others) - _EPS
    end = min(o.values[-1] for o in others) + _EPS
    ok = [i for i, v in enumerate(t.values) if start <= v <= end]
    return (ok[0], ok[-1]) if ok else None


def aligned(times: Sequence[LayerTime], lead_index: int) -> Dict[int, Tuple[int, Optional[list]]]:
    """For each moving layer (by its place in the list): the step it shows,
    and its blend ([step, other step, weight, time]) or None, when the
    pace-setter is at `lead_index`."""
    t = lead(times)
    out: Dict[int, Tuple[int, Optional[list]]] = {}
    if t is None:
        return out
    lead_index = min(max(int(lead_index), 0), t.count - 1)
    out[t.pos] = (t.source(lead_index), None)
    when = t.values[lead_index]
    now = t.values[min(max(int(t.index), 0), t.count - 1)]

    def held(o, at):
        """The layer's step at or before the date `at` (held until its next)."""
        return min(max(bisect.bisect_right(o.values, at + _EPS) - 1, 0), o.count - 1)

    for o in moving(times):
        if o is t:
            continue
        # A layer put some steps away from the lead on purpose (one field's
        # January and July, as two layers) keeps that many of its own steps
        # away; lined up, as usual, it is 0.
        ahead = int(o.index) - held(o, now)
        i = min(max(held(o, when) + ahead, 0), o.count - 1)
        blend = None
        if ahead == 0 and ALIGN == "interp" and i + 1 < o.count and o.values[i] < when - _EPS:
            span = o.values[i + 1] - o.values[i]
            w = (when - o.values[i]) / span if span > 0 else 0.0
            if 1e-6 < w < 1.0 - 1e-6:
                blend = [o.source(i), o.source(i + 1), round(float(w), 6),
                         t.labels[lead_index] if lead_index < len(t.labels) else ""]
            elif w >= 1.0 - 1e-6:
                i += 1
        out[o.pos] = (o.source(i), blend)
    return out


def moving(times: Sequence[LayerTime]) -> List[LayerTime]:
    """The layers that move in time (more than one step)."""
    return [t for t in times if t.count > 1]


def step_range(times: Sequence[LayerTime]) -> Tuple[int, int]:
    """(lowest, highest) number of steps all moving layers can go from where
    they are, e.g. (-14, 105) at step 15 of 120. (0, 0) when nothing moves.
    Lined up by time, these are the pace-setter's steps within the span
    every other moving layer covers."""
    if by_time(times):
        win = _window(times)
        if win is not None:
            t = lead(times)
            return win[0] - t.index, win[1] - t.index
    lo, hi = None, None
    for t in moving(times):
        a, b = -t.index, t.count - 1 - t.index
        lo = a if lo is None else max(lo, a)
        hi = b if hi is None else min(hi, b)
    if lo is None or hi is None or lo > hi:
        return 0, 0
    return lo, hi


def lead(times: Sequence[LayerTime]) -> Optional[LayerTime]:
    """The layer whose steps and dates label the time bar: lined up by time,
    the one with the shortest time step (the first of those); otherwise the
    first moving layer."""
    mv = moving(times)
    if not mv:
        return None
    if by_time(times):
        return min(mv, key=_pace)
    return mv[0]


def shifted(layers: Sequence[dm.LayerSpec], times: Sequence[LayerTime],
            delta: int) -> List[dm.LayerSpec]:
    """Copies of `layers` with every moving layer `delta` steps on. The
    copies share their settings and pre-processing with the originals (they
    are only read)."""
    if by_time(times) and _window(times) is not None:
        t = lead(times)
        at = aligned(times, t.index + int(delta))
        return [dataclasses.replace(spec, time_index=at[pos][0], time_blend=at[pos][1])
                if pos in at else spec for pos, spec in enumerate(layers)]
    by_pos = {t.pos: t for t in moving(times)}
    out = []
    for pos, spec in enumerate(layers):
        t = by_pos.get(pos)
        if t is None or delta == 0:
            out.append(spec)
        else:
            idx = min(max(t.index + int(delta), 0), t.count - 1)
            out.append(dataclasses.replace(spec, time_index=t.source(idx)))
    return out


def delta_to(times: Sequence[LayerTime], pos: int, step: int) -> Optional[int]:
    """The steps of the time bar (as step_time and apply_delta take them)
    that bring the layer at list place `pos` to its own step `step`
    (LayerSpec.time_index), or None when it doesn't move in time.

    A bar step isn't always one of the layer's steps: Year by year visits
    one place per year (each season by its first step), chosen months only
    theirs, and lined up by time the pace-setter's steps set the pace. So the
    layer's step is turned into its place on the bar first, then, lined up
    by time, into the pace-setter's place nearest its date."""
    t = next((x for x in moving(times) if x.pos == int(pos)), None)
    if t is None:
        return None
    step = int(step)
    if t.steps is None:
        place = min(max(step, 0), t.count - 1)
    else:
        # The place whose step is this one, or the last at or before it (a
        # year's later months belong to the season that starts before them).
        k = bisect.bisect_right(t.steps, step) - 1
        place = min(max(k, 0), t.count - 1)
    if by_time(times) and _window(times) is not None:
        lead_t = lead(times)
        if lead_t is not t:
            when = t.values[place]
            near = min(range(lead_t.count), key=lambda i: abs(lead_t.values[i] - when))
            return near - lead_t.index
    return place - t.index


def apply_delta(layers: Sequence[dm.LayerSpec], times: Sequence[LayerTime], delta: int) -> int:
    """Move the layers themselves `delta` steps (clamped to what all can
    reach). Returns the steps actually moved."""
    lo, hi = step_range(times)
    delta = min(max(int(delta), lo), hi)
    if delta and by_time(times) and _window(times) is not None:
        t = lead(times)
        for pos, (index, blend) in aligned(times, t.index + delta).items():
            layers[pos].time_index = index
            layers[pos].time_blend = blend
        return delta
    if delta:
        for t in moving(times):
            layers[t.pos].time_index = t.source(t.index + delta)
            layers[t.pos].time_blend = None
    return delta


def date_text(times: Sequence[LayerTime], delta: int = 0) -> str:
    """The lead layer's date at `delta` steps on ('' if nothing moves)."""
    t = lead(times)
    if t is None:
        return ""
    i = t.index + delta
    return t.labels[i] if 0 <= i < len(t.labels) else f"step {i + 1}"


def dates_differ(times: Sequence[LayerTime], delta: int = 0) -> bool:
    """True when the moving layers show different dates at this step (lined
    up by time they show the nearest they have: not counted as differing)."""
    if by_time(times):
        return False
    seen = set()
    for t in moving(times):
        i = t.index + delta
        seen.add(t.labels[i] if 0 <= i < len(t.labels) else i)
    return len(seen) > 1


def frame_tokens(layers: Sequence[dm.LayerSpec], times: Sequence[LayerTime],
                 delta: int = 0, n: int = 0) -> Dict[str, str]:
    """The words a frame's name and titles can use: {date}, {step}, {var},
    {layer}, {n}."""
    t = lead(times)
    if t is None:
        spec = next((layers[x.pos] for x in times), None)
        return {"date": "", "time": "", "datetime": "", "step": "",
                "var": spec.variable if spec else "",
                "layer": spec.name if spec else "", "n": f"{n:04d}"}
    i = t.index + delta
    spec = layers[t.pos]
    width = max(3, len(str(t.count)))
    words = when_words(t.labels[i] if 0 <= i < len(t.labels) else "")
    words.update({"step": f"{i + 1:0{width}d}", "var": spec.variable, "layer": spec.name,
                  "n": f"{n:04d}"})
    return words


#: The words titles and frame names can use, as {word} (or $word). A series
#: (core/series.py) adds {member} (its name: "DJF", "Jan", "run2"), {month}
#: ("January"), {mon} ("Jan") and {season} ("DJF"); a two-way series {row}
#: and {column}; a difference {minus} (its reference); elsewhere they are empty.
WORDS = ("datetime", "date", "time", "step", "var", "long_name", "layer", "n", "units",
         "unit",
         "member", "month", "mon", "season", "row", "column", "minus")

#: The clock's words (now_words): when the figure is drawn, not the data's
#: time. Each can carry its own format after a colon, in strftime's codes:
#: {now:%d %B %Y} -> "21 December 2026". (name: (format, in UTC))
NOW_WORDS = {
    "now": ("%Y-%m-%d %H:%M", False),           # 2026-12-21 15:42
    "date_now": ("%Y-%m-%d", False),            # 2026-12-21
    "time_now": ("%H:%M", False),               # 15:42
    "today": ("%d %B %Y", False),               # 21 December 2026
    "year_now": ("%Y", False),                  # 2026
    "now_utc": ("%Y-%m-%d %H:%M UTC", True),    # 2026-12-21 22:42 UTC
}


def now_words(text: str, when=None) -> str:
    """`text` with {now}, {date_now}, {time_now}, {today}, {year_now} and
    {now_utc} (or $now ...) filled in with the computer's clock (`when`: a
    datetime to use instead, for tests), each in its own format or in one
    given after a colon: {now:%H:%M on %d %b}. A format that isn't one is
    left as written. Borrowed: datetime.strftime
    (https://docs.python.org/3/library/datetime.html#strftime-and-strptime-behavior)."""
    import datetime as _dt
    if not text or ("{" not in text and "$" not in text):
        return text or ""
    names = "|".join(sorted(NOW_WORDS, key=len, reverse=True))
    text = re.sub(r"\$(" + names + r")\b", r"{\1}", text)
    local = when if when is not None else _dt.datetime.now()
    utc = (when.astimezone(_dt.timezone.utc) if when is not None and when.tzinfo
           else when if when is not None else _dt.datetime.now(_dt.timezone.utc))

    def repl(m):
        name, given = m.group(1), m.group(2)
        form, in_utc = NOW_WORDS[name]
        try:
            return (utc if in_utc else local).strftime(given if given else form)
        except (ValueError, TypeError):
            return m.group(0)
    return re.sub(r"\{(" + names + r")(?::([^{}]*))?\}", repl, text)


def when_words(label: str) -> Dict[str, str]:
    """{date}, {time} and {datetime} from a step's label ("1995-06-15 12:00"):
    the date alone, the time alone ("" for a date without one), and both."""
    label = (label or "").strip()
    m = re.match(r"^(.*?\d)[ T](\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?)\s*$", label)
    date, time = (m.group(1), m.group(2)) if m else (label, "")
    return {"date": date, "time": time, "datetime": f"{date} {time}".strip()}


def span_words(label: str) -> Dict[str, str]:
    """when_words for a layer's {date}, which may be a span of steps averaged
    ("1995-01-15 to 1995-12-15", each perhaps with a time): the dates' span,
    the times' span (or nothing), and both."""
    label = (label or "").strip()
    if " to " not in label:
        return when_words(label)
    a, b = (when_words(part) for part in label.split(" to ", 1))
    date = a["date"] if a["date"] == b["date"] else f"{a['date']} to {b['date']}"
    time = (a["time"] if a["time"] == b["time"] else f"{a['time']} to {b['time']}") \
        if a["time"] and b["time"] else ""
    return {"date": date, "time": time, "datetime": label}


def fill(text: str, tokens: Dict[str, str]) -> str:
    """`text` with {date}, {time}, {datetime}, {step}, {var}, {layer} and {n}
    filled in, and the clock's {now}, {date_now}, {time_now} ... (now_words).
    $date, $time ... work too ("$date ($time)"). Anything else in
    braces, or after a $, is left as it is (so "$\\alpha$" stays math)."""
    text = now_words(text or "")             # {now}, {date_now} ... : the clock
    text = re.sub(r"\$(" + "|".join(WORDS) + r")\b", r"{\1}", text)

    def repl(m):
        key = m.group(1)
        if key in tokens:
            return tokens[key]
        # A frame word with nothing to show (no time axis): left out.
        return "" if key in WORDS else m.group(0)
    out = re.sub(r"\{(\w+)\}", repl, text)
    # "{date} ({time})" for a date without a time: no empty brackets.
    return re.sub(r"\s*\(\s*\)", "", out)


def safe_name(text: str) -> str:
    """Text made safe for a file name: '1995-06-15 12:00' -> '1995-06-15T12-00'."""
    text = re.sub(r"(\d)\s+(\d)", r"\1T\2", text.strip())
    text = re.sub(r"[:/\\]", "-", text)
    text = re.sub(r"[^\w.+-]+", "_", text)
    return text.strip("_") or "frame"


def frame_file_name(pattern: str, tokens: Dict[str, str], ext: str) -> str:
    """A frame's file name from `pattern` (see DEFAULT_PATTERN)."""
    words = dict(tokens)
    # In a file name {date} keeps the time too, so frames on one day don't
    # overwrite each other.
    words["date"] = tokens.get("datetime") or tokens.get("date", "")
    name = fill(pattern or DEFAULT_PATTERN, {k: safe_name(v) if v else "" for k, v in
                                             words.items()})
    name = re.sub(r"_+", "_", name).strip("_") or "frame"
    return f"{name}.{ext.lstrip('.')}"


# ---------------------------------------------------------------------------
# What happens to each layer
# ---------------------------------------------------------------------------
def describe(layers: Sequence[dm.LayerSpec], store: dm.DatasetStore) -> List[str]:
    """One line per layer (and per pre-processing step that depends on time)
    saying what stepping does to it. For the time bar's ⓘ window."""
    times = layer_times(layers, store)
    lines: List[str] = []
    lo, hi = step_range(times)
    t0 = lead(times)
    if t0 is None:
        return ["No layer has more than one timestep, so there is nothing to step through."]
    if by_time(times) and _window(times) is not None:
        how = ("shows a blend of its two steps around that time (interpolated)"
               if ALIGN == "interp" else "shows its latest step at or before that time")
        spec0 = layers[t0.pos]
        lines.append(f"Layers line up by date: {spec0.name} ({spec0.variable}), with the "
                     f"shortest time step, sets the pace, and every other moving layer "
                     f"{how}. From here you can go {-lo} step{'s' if -lo != 1 else ''} back "
                     f"and {hi} forward (as far as every moving layer has data). "
                     "Settings, Line up time, changes this.")
    else:
        lines.append(f"Every layer with a time axis moves by the same number of steps. From "
                     f"here you can go {-lo} step{'s' if -lo != 1 else ''} back and {hi} "
                     f"forward (as far as every moving layer has data).")
    for t in times:
        spec = layers[t.pos]
        where = f"{spec.name} ({spec.variable})"
        if t.count <= 1:
            reason = t.why or ("no time axis" + (" (one step)" if t.count == 1 else ""))
            lines.append(f"{where}: {reason}; stays as it is.")
            continue
        lines.append(f"{where}: step {t.index + 1} of {t.count}"
                     f"{', ' + t.labels[t.index] if t.index < len(t.labels) else ''}; moves.")
        lines += ["    " + s for s in _processing_notes(spec, store)]
    if dates_differ(times):
        lines.append("Note: the moving layers show different dates at this step (their "
                     "files start at different times or have different time steps). "
                     "They still move together, step for step.")
    return lines


def _processing_notes(spec: dm.LayerSpec, store: dm.DatasetStore) -> List[str]:
    if not preprocess.is_active(spec.processing):
        return ["No pre-processing."]
    p = preprocess.settings(spec.processing)
    out = []
    if p["unit_to"] or p["scale"] != 1.0 or p["offset"] != 0.0:
        out.append("Units, scale and offset: applied to each step the same way.")
    if p.get("mask_below") is not None or p.get("mask_above") is not None \
            or p.get("mask_equal"):
        out.append("Value cutoffs: applied to each step's values.")
    if p.get("mask_var"):
        out.append(_mask_note(spec, store, p))
    anomaly = p.get("anomaly", "none")
    if p.get("time_mean", "none") == "yearly":
        out.append("Year by year (Averages): each step is one year's chosen months (their "
                   "mean when there are several, e.g. a winter's DJF); the bar steps through "
                   "the years.")
    if p.get("time_mean", "none") == "monthly":
        out.append("Monthly climatology (Averages, Monthly climatology): each step is a month's mean "
                   "over the years of the base period; the bar steps through the months.")
    if anomaly == "time":
        out.append("Anomaly from the time mean: the mean over its base period (worked out "
                   "once), taken from each step. The mean is the same for all steps.")
    elif anomaly == "monthly":
        if p.get("time_mean", "none") != "none":
            out.append("Anomaly from a climatology: the time mean minus the mean of the "
                       "chosen months over the base period (worked out once).")
        else:
            out.append("Anomaly from the monthly climatology: each step minus the mean of its "
                       "own month over the base period (worked out once per month).")
    elif anomaly == "seasonal":
        if p.get("time_mean", "none") != "none":
            out.append("Anomaly from a climatology: the time mean minus the mean of the "
                       "chosen months over the base period (worked out once).")
        else:
            out.append("Anomaly from the seasonal climatology: each step minus the mean of its "
                       "own season (DJF, MAM, JJA, SON) over the base period (worked out once "
                       "per season).")
    elif anomaly in ("zonal", "meridional", "global"):
        out.append(f"{anomaly.capitalize()} anomaly: worked out from each step's own field.")
    return out


def _mask_note(spec: dm.LayerSpec, store: dm.DatasetStore, p: Dict[str, Any]) -> str:
    name = p["mask_var"]
    path = p.get("mask_file") or spec.path
    try:
        info = store.open(spec.path)
        var = info.variables[spec.variable]
        minfo = store.open(path)
        mvar = minfo.variables[name]
    except Exception:                          # noqa: BLE001
        return f"Mask {name}: couldn't be read."
    if not mvar.time_dim:
        return f"Mask {name}: has no time axis; the same mask for every step."
    n = mvar.size_of(mvar.time_dim)
    if p.get("mask_sync", True) and var.time_dim and n == var.size_of(var.time_dim):
        return f"Mask {name}: Sync is on and its time axis matches, so it takes each new step."
    why = ("Sync is off" if not p.get("mask_sync", True)
           else f"its time axis ({n} steps) doesn't match the layer's")
    return (f"Mask {name}: {why}, so it stays at its own step "
            f"{int(p.get('mask_time') or 0) + 1} for every step.")
