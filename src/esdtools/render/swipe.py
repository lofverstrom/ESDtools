"""
swipe.py

Swipe compare (the Plot page's map toolbar): two versions of the plot on
top of each other, a line dragged across shows one on its left and the
other on its right. No Qt here: what each side shows, its layers ready to
draw, the same colors on both sides, and how to line the two pictures up.

A side is the plot as it is (every layer shown) or one layer alone, at a
time step of its own (None: as now):

    left, right = Side(), Side(what=0, step=6)
    a = side_specs(specs, times, left)        # LayerSpec copies to read
    datas_a, datas_b = same_colors(prepare(a), prepare(b))

Both sides are drawn with the same map, overlays, titles and figure size,
so their maps line up; when a side's colorbar or titles take another room
(a longer label), `align` scales its picture so the maps still meet.
"""
from __future__ import annotations

import copy
import dataclasses
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: The kinds with a color range (the ones "same colors" matches).
COLORED = ("filled", "gridded", "contour")


@dataclasses.dataclass
class Side:
    what: int = -1                  # -1: the plot as it is; else a layer's place
    step: Optional[int] = None      # a place on that layer's (the lead's) time bar


def choices(specs: Sequence[Any], drawable: Sequence[int]) -> List[Tuple[int, str]]:
    """What a side can show: (-1, "The plot as it is"), then each layer that
    draws as the plot does now (`drawable`: their places; a map's layers, or
    a Section's, shown or not)."""
    out = [(-1, "The plot as it is")]
    for i, s in enumerate(specs):
        if i in set(drawable):
            out.append((i, f"{s.name} alone"))
    return out


def _time_of(times: Sequence[Any], side: Side, specs: Sequence[Any]):
    """The time bar a side steps along: its layer's, or the plot's lead."""
    if side.what >= 0:
        return next((t for t in times if t.pos == side.what and t.count > 1), None)
    from esdtools.core import timeline
    t = timeline.lead(times)
    return t if t is not None and t.count > 1 else None


def steps(times: Sequence[Any], side: Side, specs: Sequence[Any]) -> List[str]:
    """The dates a side can be shown at (its time bar's), or [] (no time)."""
    t = _time_of(times, side, specs)
    return list(t.labels) if t is not None else []


def now_step(times: Sequence[Any], side: Side, specs: Sequence[Any]) -> Optional[int]:
    t = _time_of(times, side, specs)
    return int(t.index) if t is not None else None


def side_specs(specs: Sequence[Any], times: Sequence[Any], side: Side) -> List[Any]:
    """Copies of the layers, as the side shows them: only its layer switched
    on (a layer alone), each at the side's time step."""
    out = [copy.deepcopy(s) for s in specs]
    if side.what >= 0:
        for i, s in enumerate(out):
            s.visible = i == side.what
        alone = out[side.what]
        if (alone.settings or {}).get("cbar_auto"):
            # Its colorbar was off only because another layer's came first
            # (layer_spec.default_colorbars): alone, it shows its own.
            alone.settings = {k: v for k, v in alone.settings.items()
                              if k not in ("colorbar", "cbar_auto")}
    t = _time_of(times, side, specs)
    if t is not None and side.step is not None:
        step = min(max(int(side.step), 0), t.count - 1)
        if side.what >= 0:
            out[side.what].time_index = t.source(step)
            out[side.what].time_blend = None
        elif step != t.index:
            # The plot at another time: every layer moved as the time bar
            # would move it (core/timeline.shifted), so layers at different
            # steps of one field keep their distance (January and July stay
            # half a year apart), and layers lined up by date stay lined up.
            from esdtools.core import timeline
            out = [copy.deepcopy(s) for s in timeline.shifted(out, times, step - t.index)]
    return out


def default_sides(specs: Sequence[Any], times: Sequence[Any],
                  drawable: Sequence[int]) -> Tuple[Side, Side]:
    """What the window starts with. Two layers or more that draw with colors
    (one field at two times, two models, a field and its anomaly): the first
    alone against the second alone, each at its own time. Otherwise the plot
    as it is now against later on (half a year on in a monthly climatology,
    the next step in a longer record)."""
    colored = [i for i in drawable if i < len(specs)
               and getattr(specs[i], "plot_type", "") in COLORED
               and getattr(specs[i], "visible", True)]
    if len(colored) >= 2:
        return Side(colored[0]), Side(colored[1])
    right = Side()
    labels = steps(times, right, specs)
    now = now_step(times, right, specs)
    if labels and now is not None:
        n = len(labels)
        right.step = (now + (n // 2 if n <= 12 else 1)) % n
    return Side(), right


#: A ghost: the other side's layer, drawn in no color at all, so a Section's
#: or a line plot's axes take both sides' data (the same ranges on each).
GHOST = {"alpha": 0.0, "err_alpha": 0.0, "colorbar": False, "legend_label": "",
         "hl_legend_label": "", "labels": False, "hl_labels": False, "dot_labels": "off",
         "values_on": "off", "_ghost": True}


def with_ghosts(own: Sequence[Any], other: Sequence[Any]) -> List[Any]:
    """A side's layers, then the other side's shown layers as ghosts (for a
    Section or a line plot: a map's extent is already the same)."""
    out = list(own)
    for s in other:
        if getattr(s, "visible", True) and (getattr(s, "path", "") or
                                            getattr(s, "combine", None)):
            g = copy.deepcopy(s)
            g.settings = dict(g.settings or {}, **GHOST)
            g.name = f"{s.name} (the other side)"
            out.append(g)
    return out


def mark_ghosts(datas: Sequence[Any], own: int) -> List[Any]:
    """The layers read: those past the side's own `own` layers marked as
    ghosts (reading keeps only known settings, so the mark is put back)."""
    out = []
    for d in datas:
        if getattr(d, "index", 0) >= own:
            d = copy.copy(d)
            d.settings = dict(d.settings, **GHOST)
        out.append(d)
    return out


def words(specs: Sequence[Any], times: Sequence[Any], side: Side) -> str:
    """What a side shows, for its corner: "The plot · 0401-07"."""
    what = "The plot" if side.what < 0 else str(specs[side.what].name)
    labels = steps(times, side, specs)
    step = side.step if side.step is not None else now_step(times, side, specs)
    if labels and step is not None and 0 <= step < len(labels):
        return f"{what} · {labels[step]}"
    return what


def _colored(datas: Sequence[Any]) -> List[Any]:
    return [d for d in datas if getattr(d, "kind", "") in COLORED
            and not (getattr(d, "settings", None) or {}).get("_ghost")]


def same_colors(left: Sequence[Any], right: Sequence[Any]) -> Tuple[list, list]:
    """The two sides' colored layers, paired in order, given one color range
    (both sides' together), so a color means the same value on each side.
    Only for automatic (and symmetric) ranges: typed levels already agree.
    Returns new lists (the layers' settings copied, not changed in place)."""
    from esdtools.render.levels import value_range
    left = [copy.copy(d) for d in left]
    right = [copy.copy(d) for d in right]
    for a, b in zip(_colored(left), _colored(right), strict=False):   # (pairs only)
        sa, sb = dict(a.settings), dict(b.settings)
        if sa.get("range", "auto") not in ("auto", "symmetric") or \
                sb.get("range", "auto") not in ("auto", "symmetric"):
            continue
        sa.pop("_held_range", None)
        sb.pop("_held_range", None)
        try:
            lo_a, hi_a = value_range(a.whole.z if a.whole is not None else a.z, sa)
            lo_b, hi_b = value_range(b.whole.z if b.whole is not None else b.z, sb)
        except Exception:                       # noqa: BLE001 - each its own then
            continue
        both = (min(lo_a, lo_b), max(hi_a, hi_b))
        a.settings = dict(sa, _held_range=both)
        b.settings = dict(sb, _held_range=both)
    return left, right


def align(a_axes: Sequence[float], b_axes: Sequence[float]) -> Tuple[float, float, float, float]:
    """(sx, sy, dx, dy): picture B drawn scaled by (sx, sy) and moved by
    (dx, dy) (pixels, B's top left) puts its map exactly over A's. The axes
    are (left, top, width, height) in each picture's pixels."""
    ax, ay, aw, ah = (float(v) for v in a_axes)
    bx, by, bw, bh = (float(v) for v in b_axes)
    sx = aw / bw if bw > 0 else 1.0
    sy = ah / bh if bh > 0 else 1.0
    return sx, sy, ax - bx * sx, ay - by * sy


def aligned(a_axes, b_axes, tol: float = 1.0) -> bool:
    """Whether the two maps already meet (within `tol` pixels)."""
    return all(abs(float(p) - float(q)) <= tol for p, q in zip(a_axes, b_axes, strict=True))


def laid_out_differently(a_axes, b_axes, share: float = 0.02) -> bool:
    """Whether one side's map is drawn noticeably bigger or smaller than the
    other's (more than `share`: a colorbar on one side only, say), not just a
    pixel or two apart (worth saying; the picture is scaled either way)."""
    sx, sy, _dx, _dy = align(a_axes, b_axes)
    return abs(sx - 1.0) > share or abs(sy - 1.0) > share


def options_for(opts: Dict[str, Any], specs: Sequence[Any], store) -> Dict[str, Any]:
    """The page's figure options with the side's own {date} words in titles."""
    from esdtools.core import timeline
    out = dict(opts or {})
    try:
        shown = [s for s in specs if getattr(s, "visible", True)]
        out["frame"] = timeline.frame_tokens(shown, timeline.layer_times(shown, store))
    except Exception:                           # noqa: BLE001 - titles only
        pass
    return out
