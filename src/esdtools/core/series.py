"""
series.py

Figures in bulk: a *series* is one plot set up on the Plot page (the
template) and a list of members, each the template with one thing changed:

    months    each month of a monthly climatology (Averages: Monthly climatology)
    seasons   the mean over DJF, MAM, JJA, SON and the whole year (Annual)
    steps     chosen time steps
    files     the same variable from other files (runs, experiments, obs)
    levels    vertical levels

A member keeps only what differs from the template (its "change": per
layer, the fields and pre-processing settings it sets), so every member
takes everything else from the template, now and after the template is
changed (rebuild the members from it). No Qt.

Colors across members ("colors"):
    span   one range for all: each field's range over every member (the
           default: panels that can be compared, and one colorbar for all)
    held   the template's own range, as the Plot page held it
    each   each member its own range
Arrows ("arrows"): "span" (one arrow scale that fits every member) or
"held" (the template's).

Each member's panel (member_panel) is an ordinary multi-panel panel
(render/composer.py) with its series and member noted; its titles can use
{member}, {month}, {mon} and {season} (core/timeline.WORDS), and its name
can go in a title or beside the panel letter ("label").

    available(template, store)           which kinds this plot allows, and why not
    month_members / season_members / step_members / file_members / level_members
    make_series(template, kind, members, ...)
    member_panel(series, member), build_panels(series)
    shared_ranges(series, store, ...)    the "span" colors and arrows, read once
    rebuild(series, template)            the members again from a new template
    normalize_series(raw)                a series read back from a file
    with_members(series, members, ...)   other members (Members… on the Multi-panel page)
    save_members(series, store, folder)  a figure file per member
    estimate(...)                        how much work, in words, before it is made

The "span" range is worked out as the Movie page's "Span all frames" does
it (export/movie.span_ranges: each field's own range, by render/levels'
value_range, joined over every member).

Two ways at once (phase 3): a series can also vary down its rows
("rows", of another kind: seasons x runs, months x levels; two kinds that
both change time can't be combined). Its panels are then the cells of a
grid, rows x columns, each the template with both changes (cells()); a
cell's name is "DJF · run2", and its titles can use {row} and {column}.

Differences (phase 3): "minus" names a reference, a column (or a row) of
the series: every other cell shows itself minus the cell of that column
in its row (a run minus the observations, a season minus the annual
mean). The reference is shown as it is, or left out. Differences get
their own colors ("diff_colors": a diverging colormap, centred on zero)
and, with "span", their own range, symmetric about zero; the subtraction
itself is render/difference.py's, done where a panel's layers are read
(render/composer.panel_layers).
"""
from __future__ import annotations

import copy
import os
import re
import uuid
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

KINDS = {
    "months": "Each month of the climatology",
    "seasons": "Seasons and the annual mean",
    "steps": "Chosen time steps",
    "files": "The same variable from other files",
    "levels": "Vertical levels",
}
COLOR_MODES = {"span": "One range for all", "held": "The template's range",
               "each": "Each its own"}
ARROW_MODES = {"span": "One arrow scale for all", "held": "The template's"}
#: Where a member's name goes: a title, beside the panel letter, or nowhere;
#: "edges" (a series with rows): column names over the top row, row names in
#: the first column's left title.
LABEL_PLACES = {"right": "Right title", "left": "Left title", "center": "Centre title",
                "letter": "Beside the letter", "edges": "Rows and columns at the edges",
                "none": "Not shown"}
#: Kinds that change which time is shown: only one of them in a series.
TIME_KINDS = ("months", "seasons", "steps")
#: Colors of difference panels.
DIFF_COLORS = {"diverging": "Diverging, centred on zero", "template": "The template's"}
#: The diverging colormap of difference panels (red for more, blue for less).
DIFF_CMAP = "RdBu_r"
SEASON_KEYS = ("DJF", "MAM", "JJA", "SON", "ANN")
SEASON_LABELS = {"ANN": "Annual"}
MONTH_ABBR = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
              "Dec")


class SeriesError(ValueError):
    """A series that can't be made from this plot (the message says why)."""


# ---------------------------------------------------------------------------
# The template's layers and their data
# ---------------------------------------------------------------------------
def _specs(template: Dict[str, Any]):
    from esdtools.core import data_model as dm
    return [dm.LayerSpec.from_dict(d) for d in template.get("layers") or []]


def _var(store, spec):
    """(dataset info, variable info) of a layer, or (None, None)."""
    if not spec.path or not spec.variable or store is None:
        return None, None
    try:
        info = store.open(spec.path)
        return info, info.variables.get(spec.variable)
    except Exception:                              # noqa: BLE001 - not readable here
        return None, None


def _settings(spec) -> Dict[str, Any]:
    from esdtools.core import preprocess
    return preprocess.settings(spec.processing)


def _lead(specs) -> int:
    """The layer that names the members: the first visible one with data."""
    for i, s in enumerate(specs):
        if s.visible and not s.is_empty():
            return i
    return 0


# ---------------------------------------------------------------------------
# What this plot allows
# ---------------------------------------------------------------------------
def available(template: Dict[str, Any], store) -> Dict[str, str]:
    """{kind: why not ("" when it can be made)} for every KINDS entry."""
    from esdtools.core import slicing
    specs = _specs(template)
    out = {k: "" for k in KINDS}
    has_time = has_dates = has_monthly = has_level = False
    for spec in specs:
        if spec.is_empty():
            continue
        info, var = _var(store, spec)
        if var is None:
            continue
        if var.time_dim and var.size_of(var.time_dim) > 1:
            has_time = True
            if slicing.step_months(info, var) is not None:
                has_dates = True
        if _settings(spec).get("time_mean") == "monthly":
            has_monthly = True
        if var.level_dim and var.size_of(var.level_dim) > 1:
            has_level = True
    if not has_monthly:
        out["months"] = ("needs a layer with a monthly climatology (Pre-process, Averages: "
                         "Monthly climatology)")
    if not has_dates:
        out["seasons"] = "needs a time axis of dates"
    if not has_time:
        out["steps"] = "needs a time axis"
    if not has_level:
        out["levels"] = "needs a vertical dimension"
    if not any(s.path for s in specs):
        out["files"] = "needs a layer read from a file"
    return out


# ---------------------------------------------------------------------------
# Members
# ---------------------------------------------------------------------------
def _member(key: str, label: str, layers: Dict[int, Dict[str, Any]],
            words: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    out_words = {"member": label}
    out_words.update(words or {})
    return {"key": key, "label": label,
            "change": {str(i): copy.deepcopy(c) for i, c in layers.items() if c},
            "words": out_words}


def month_members(template: Dict[str, Any], store,
                  months: Optional[Sequence[int]] = None) -> List[Dict[str, Any]]:
    """One member per month of the monthly climatology (each layer with
    Averages: Monthly climatology shows that month: its time step set to the month's)."""
    from esdtools.core import slicing
    specs = _specs(template)
    clim = []
    for i, spec in enumerate(specs):
        if _settings(spec).get("time_mean") != "monthly":
            continue
        info, var = _var(store, spec)
        shown = slicing.shown_steps(spec, var, info) if var is not None else None
        if shown is None:
            continue
        steps, _labels, _dates = shown
        chosen = slicing.climatology_months(_settings(spec))
        clim.append((i, dict(zip(chosen, steps, strict=False))))
    if not clim:
        raise SeriesError("Each month needs a layer with a monthly climatology "
                          "(Pre-process page, Averages: Monthly climatology)")
    if months:
        wanted = list(months)
    else:
        wanted = list(clim[0][1])
        if len(wanted) == 12:
            wanted.sort()                      # the whole year: January first
    out = []
    for m in wanted:
        change = {i: {"time_index": int(by_month[m])} for i, by_month in clim
                  if m in by_month}
        if change:
            out.append(_member(f"m{int(m):02d}", MONTH_ABBR[int(m) - 1], change,
                               {"month": slicing.MONTH_NAMES[int(m) - 1],
                                "mon": MONTH_ABBR[int(m) - 1]}))
    return out


def season_members(template: Dict[str, Any], store,
                   seasons: Sequence[str] = SEASON_KEYS) -> List[Dict[str, Any]]:
    """One member per season (and ANN, the whole year): each layer with a
    time axis of dates averaged over the season's months, within the
    template's base period when it has one (a range, or a monthly
    climatology's years)."""
    from esdtools.core import preprocess, slicing
    specs = _specs(template)
    timed = []
    for i, spec in enumerate(specs):
        info, var = _var(store, spec)
        if var is None or not var.time_dim or slicing.step_months(info, var) is None:
            continue
        p = _settings(spec)
        if p.get("time_mean") in ("monthly", "range"):
            base = {"time_mean_start": p.get("time_mean_start", 0),
                    "time_mean_stop": p.get("time_mean_stop", -1)}
        else:
            base = {"time_mean_start": 0, "time_mean_stop": -1}
        timed.append((i, base))
    if not timed:
        raise SeriesError("Seasons need a layer with a time axis of dates")
    out = []
    for key in seasons:
        months = preprocess.SEASONS.get(key)
        if not months:
            continue
        label = SEASON_LABELS.get(key, key)
        change = {i: {"processing": dict(base, time_mean="months",
                                         time_mean_months=list(months),
                                         time_mean_in_range=True)}
                  for i, base in timed}
        out.append(_member(key.lower(), label, change, {"season": label}))
    return out


def step_members(template: Dict[str, Any], store, steps: Sequence[int]) -> List[Dict[str, Any]]:
    """One member per time step (0-based, of the lead layer): every layer
    with a time axis long enough shows that step."""
    specs = _specs(template)
    lead = _lead(specs)
    info, var = _var(store, specs[lead]) if specs else (None, None)
    if var is None or not var.time_dim:
        raise SeriesError("Time steps need a layer with a time axis")
    labels = [t.text for t in info.time_labels(var.time_dim)]
    sizes = {}
    for i, spec in enumerate(specs):
        inf, v = _var(store, spec)
        if v is not None and v.time_dim:
            sizes[i] = v.size_of(v.time_dim)
    out = []
    for step in steps:
        step = int(step)
        change = {i: {"time_index": step} for i, n in sizes.items() if 0 <= step < n}
        if not change:
            continue
        label = labels[step] if 0 <= step < len(labels) else f"step {step + 1}"
        out.append(_member(f"t{step}", label, change))
    return out


def file_members(template: Dict[str, Any], paths: Sequence[str],
                 labels: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
    """One member per file: the layers read from the template's lead file
    read from that file instead (the same variable). The first member may
    be the template's own file."""
    specs = _specs(template)
    if not specs:
        raise SeriesError("Other files need a layer read from a file")
    lead_path = specs[_lead(specs)].path
    if not lead_path:
        raise SeriesError("Other files need a layer read from a file")
    out = []
    names = list(labels or [])
    for n, path in enumerate(paths):
        label = names[n] if n < len(names) and names[n] else \
            os.path.splitext(os.path.basename(path))[0]
        change = {i: {"path": str(path)} for i, s in enumerate(specs) if s.path == lead_path}
        out.append(_member(f"f{n}", label, change))
    return out


def level_members(template: Dict[str, Any], store,
                  levels: Sequence[int]) -> List[Dict[str, Any]]:
    """One member per level (0-based, of the lead layer's level axis): every
    layer with a level axis long enough shows that level."""
    specs = _specs(template)
    lead = _lead(specs)
    info, var = _var(store, specs[lead]) if specs else (None, None)
    if var is None or not var.level_dim:
        raise SeriesError("Levels need a layer with a vertical dimension")
    labels = info.level_labels(var.level_dim)
    sizes = {}
    for i, spec in enumerate(specs):
        inf, v = _var(store, spec)
        if v is not None and v.level_dim:
            sizes[i] = v.size_of(v.level_dim)
    out = []
    for lv in levels:
        lv = int(lv)
        change = {i: {"level_index": lv} for i, n in sizes.items() if 0 <= lv < n}
        if not change:
            continue
        label = str(labels[lv]) if 0 <= lv < len(labels) else f"level {lv + 1}"
        out.append(_member(f"l{lv}", label, change))
    return out


def grid_for(n: int, max_side: int = 6) -> Tuple[int, int]:
    """(rows, columns) for `n` members: wider than tall, as a page is (12
    months: 3 x 4; the 4 seasons and the annual mean: 2 x 3)."""
    n = max(1, int(n))
    if n <= 3:
        return 1, n
    for rows, cols in ((2, 2), (2, 3), (2, 4), (3, 3), (3, 4), (4, 4), (4, 5), (5, 5),
                       (5, 6), (6, 6)):
        if rows * cols >= n and cols <= max_side and rows <= max_side:
            return rows, cols
    return max_side, max_side


# ---------------------------------------------------------------------------
# The series
# ---------------------------------------------------------------------------
def check_kinds(kind: str, row_kind: str = "") -> None:
    """Raises SeriesError when `kind` (across) and `row_kind` (down) can't
    be combined: the same kind twice, or two that both change time."""
    if kind not in KINDS:
        raise SeriesError(f"Unknown kind of series: {kind}")
    if not row_kind:
        return
    if row_kind not in KINDS:
        raise SeriesError(f"Unknown kind of series: {row_kind}")
    if row_kind == kind:
        raise SeriesError("Rows and columns can't vary the same thing")
    if kind in TIME_KINDS and row_kind in TIME_KINDS:
        raise SeriesError(f"{KINDS[kind]} and {KINDS[row_kind].lower()} both change the time "
                          "shown: only one of them can vary")


def _check_members(members: Sequence[Dict[str, Any]], what: str = "A series") -> None:
    if not members:
        raise SeriesError(f"{what} needs at least one member")
    keys = [m["key"] for m in members]
    if len(set(keys)) != len(keys):
        raise SeriesError("Two members have the same key")


def _check_minus(minus: Optional[Dict[str, Any]], members, rows) -> Dict[str, Any]:
    """The reference ({"axis": "columns" or "rows", "key"}), checked ({}: none)."""
    if not minus or not minus.get("key"):
        return {}
    axis = "rows" if minus.get("axis") == "rows" else "columns"
    pool = rows if axis == "rows" else members
    if not any(m["key"] == minus["key"] for m in pool or []):
        raise SeriesError("The reference to subtract isn't one of the series' "
                          + ("rows" if axis == "rows" else "members"))
    if len(pool) < 2:
        raise SeriesError("Differences need the reference and at least one other member")
    return {"axis": axis, "key": str(minus["key"])}


def make_series(template: Dict[str, Any], kind: str, members: Sequence[Dict[str, Any]],
                colors: str = "span", arrows: str = "span", label: str = "right",
                name: str = "", rows: Sequence[Dict[str, Any]] = (), row_kind: str = "",
                minus: Optional[Dict[str, Any]] = None, diff_colors: str = "diverging",
                show_reference: bool = True) -> Dict[str, Any]:
    """A series: the template (a panel, as composer.make_panel makes it),
    its members (from the *_members functions) and how they share colors,
    arrows and show their names; with `rows` (of `row_kind`), a two-way
    series; with `minus`, differences from a reference (see the module)."""
    check_kinds(kind, row_kind if rows else "")
    _check_members(members)
    if rows:
        _check_members(rows, "Its rows")
    template = copy.deepcopy(template)
    template.pop("series", None)
    template.pop("member", None)
    rows = [copy.deepcopy(m) for m in rows or []]
    return {
        "id": "s" + uuid.uuid4().hex[:10],
        "name": str(name or template.get("name") or "Series"),
        "kind": kind,
        "template": template,
        "members": [copy.deepcopy(m) for m in members],
        "rows": rows,
        "row_kind": row_kind if rows else "",
        "colors": colors if colors in COLOR_MODES else "span",
        "arrows": arrows if arrows in ARROW_MODES else "span",
        "label": label if label in LABEL_PLACES else "right",
        "minus": _check_minus(minus, members, rows),
        "diff_colors": diff_colors if diff_colors in DIFF_COLORS else "diverging",
        "show_reference": bool(show_reference),
        #: The "span" colors and arrows, by layer position (shared_ranges);
        #: a difference's range under "diff:<position>".
        "held": {},
        "held_vectors": {},
    }


#: A series' kind in a name ("tas (seasons)").
KIND_WORDS = {"months": "months", "seasons": "seasons", "steps": "time steps",
              "files": "files", "levels": "levels"}


def default_name(template: Dict[str, Any], kind: str, row_kind: str = "") -> str:
    """A name for a new series: the lead layer's name (or variable) and
    what varies, as "Near-surface temperature (seasons)" or "... (seasons ×
    files)"."""
    specs = _specs(template)
    base = ""
    if specs:
        lead = specs[_lead(specs)]
        own = "" if lead.auto_named else lead.name
        base = (own or lead.variable or "").strip()
    base = base or str(template.get("name") or "Series").split(" · ")[0]
    what = KIND_WORDS.get(kind, kind)
    if row_kind:
        what += f" × {KIND_WORDS.get(row_kind, row_kind)}"
    return f"{base} ({what})"


def needs_shared(series: Dict[str, Any]) -> bool:
    """Whether the series' members must be read first, to work out one color
    range (colors "span") or one arrow scale (arrows "span", with arrows)
    for them all (shared_ranges)."""
    if series.get("colors", "span") == "span":
        return True
    return (series.get("arrows", "span") == "span"
            and any(d.get("plot_type") == "vector"
                    for d in series["template"].get("layers") or []))


def with_members(series: Dict[str, Any], members: Sequence[Dict[str, Any]],
                 colors: str = "", arrows: str = "", label: str = "",
                 rows: Optional[Sequence[Dict[str, Any]]] = None,
                 minus: Optional[Dict[str, Any]] = None, diff_colors: str = "",
                 show_reference: Optional[bool] = None, row_kind: str = "") -> Dict[str, Any]:
    """The series with other members (and, given, other rows and choices):
    same id, name and template; cells kept have the same panel ids, so their
    panels keep their places. `minus` {} takes the differences away; None
    keeps them (when the reference is still a member). The shared colors and
    arrows to be worked out again (other members, another range)."""
    _check_members(members)
    out = copy.deepcopy(series)
    out["members"] = [copy.deepcopy(m) for m in members]
    if rows is not None:
        if rows:
            _check_members(rows, "Its rows")
            out["row_kind"] = row_kind or out.get("row_kind") or ""
            check_kinds(out["kind"], out["row_kind"])
        out["rows"] = [copy.deepcopy(m) for m in rows]
        if not rows:
            out["row_kind"] = ""
    if colors in COLOR_MODES:
        out["colors"] = colors
    if arrows in ARROW_MODES:
        out["arrows"] = arrows
    if label in LABEL_PLACES:
        out["label"] = label
    if diff_colors in DIFF_COLORS:
        out["diff_colors"] = diff_colors
    if show_reference is not None:
        out["show_reference"] = bool(show_reference)
    want = out.get("minus") if minus is None else minus
    try:
        out["minus"] = _check_minus(want, out["members"], out.get("rows") or [])
    except SeriesError:
        if minus is not None:
            raise
        out["minus"] = {}                      # the reference was taken out
    out["held"], out["held_vectors"] = {}, {}
    return out


# ---------------------------------------------------------------------------
# Cells: the panels of a series
# ---------------------------------------------------------------------------
def _merge_change(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Two members' changes as one (per layer; pre-processing merged)."""
    out = copy.deepcopy(a or {})
    for pos, fields in (b or {}).items():
        mine = out.setdefault(str(pos), {})
        for key, value in fields.items():
            if key == "processing":
                mine["processing"] = dict(mine.get("processing") or {}, **copy.deepcopy(value))
            else:
                mine[key] = copy.deepcopy(value)
    return out


def _combine(col: Dict[str, Any], row: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """One cell from a column's member and (in a two-way series) a row's."""
    if row is None:
        out = copy.deepcopy(col)
        out.update(col_key=col["key"], row_key="", column=col.get("label", ""), row="")
        return out
    label = f"{col.get('label', '')} · {row.get('label', '')}"
    words = dict(row.get("words") or {})
    words.update(col.get("words") or {})
    words.update(member=label, column=col.get("label", ""), row=row.get("label", ""))
    return {"key": f"{row['key']}~{col['key']}", "label": label,
            "change": _merge_change(row.get("change"), col.get("change")), "words": words,
            "col_key": col["key"], "row_key": row["key"], "column": col.get("label", ""),
            "row": row.get("label", "")}


def cells(series: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The series' cells, row by row: each a member (a column's member and,
    in a two-way series, a row's, combined), with "reference" for a cell of
    the reference to subtract and "minus_of" (the reference's cell) for one
    that shows a difference, and "first_row" / "first_col" for its place at
    the edges. A series' members are its cells when it has neither rows nor
    differences."""
    members = list(series.get("members") or [])
    rows = list(series.get("rows") or []) or [None]
    minus = series.get("minus") or {}
    axis, ref_key = minus.get("axis", "columns"), minus.get("key", "")
    by_col = {m["key"]: m for m in members}
    by_row = {m["key"]: m for m in series.get("rows") or []}
    show_ref = series.get("show_reference", True)
    out = []
    for r_i, row in enumerate(rows):
        line = []
        for col in members:
            cell = _combine(col, row)
            is_ref = bool(ref_key) and (
                (axis == "columns" and col["key"] == ref_key)
                or (axis == "rows" and row is not None and row["key"] == ref_key))
            if is_ref:
                if not show_ref:
                    continue
                cell["reference"] = True
            elif ref_key:
                if axis == "columns":
                    ref = _combine(by_col[ref_key], row) if ref_key in by_col else None
                    ref_name = by_col[ref_key].get("label", "") if ref is not None else ""
                else:
                    ref = _combine(col, by_row[ref_key]) if ref_key in by_row else None
                    ref_name = by_row[ref_key].get("label", "") if ref is not None else ""
                if ref is not None:
                    cell["minus_of"] = ref
                    cell["label"] = f"{cell['label']} − {ref_name}"
                    words = dict(cell.get("words") or {})
                    words.update(member=cell["label"], minus=ref_name)
                    cell["words"] = words
            line.append(cell)
        out.append(line)
    # Rows (or columns) left empty by a reference left out don't count.
    if not series.get("rows") and out and not out[0]:
        return []
    flat = []
    for r_i, line in enumerate(l for l in out if l):
        for c_i, cell in enumerate(line):
            cell["first_row"], cell["first_col"] = r_i == 0, c_i == 0
            flat.append(cell)
    return flat


def grid_of(series: Dict[str, Any]) -> Tuple[int, int]:
    """(rows, columns) for the series' panels: its rows by its columns (a
    reference left out takes its column, or row, away), or grid_for."""
    got = cells(series)
    if not series.get("rows"):
        return grid_for(len(got))
    n_rows = len({c["row_key"] for c in got})
    return max(1, n_rows), max(1, -(-len(got) // max(1, n_rows)))


def panel_id(series: Dict[str, Any], member: Dict[str, Any]) -> str:
    """A cell's panel id: the same every time the series is rebuilt, so
    the panel keeps its place, letter and name."""
    key = re.sub(r"[^\w-]", "_", str(member["key"]))
    return f"{series['id']}-{key}"


def _apply_change(layers: List[Dict[str, Any]], change: Dict[str, Any]) -> None:
    for pos, fields in (change or {}).items():
        try:
            i = int(pos)
        except (TypeError, ValueError):
            continue
        if not 0 <= i < len(layers):
            continue
        for key, value in fields.items():
            if key == "processing":
                layers[i]["processing"] = dict(layers[i].get("processing") or {},
                                               **copy.deepcopy(value))
            else:
                layers[i][key] = copy.deepcopy(value)
        layers[i].pop("time_blend", None)


def _put_label(options: Dict[str, Any], where: str, word: str = "member") -> None:
    """{word} in the chosen title: an empty title takes it; one with words
    of its own keeps them, with the name after."""
    if where not in ("left", "center", "right"):
        return
    titles = options.setdefault("titles", {})
    text = str(titles.get(where) or "").strip()
    if "{" + word + "}" in text or "$" + word in text:
        return
    titles[where] = "{" + word + "}" if not text else f"{text}  {{{word}}}"


def _place_label(options: Dict[str, Any], where: str, cell: Optional[Dict[str, Any]] = None,
                 two_way: bool = False) -> None:
    """The member's name where the series puts it ("edges": the column's
    name over the top row, the row's in the first column's left title)."""
    if where != "edges":
        _put_label(options, where)
        return
    cell = cell or {}
    if not two_way:
        if cell.get("first_row", True):
            _put_label(options, "center")
        return
    if cell.get("first_row"):
        _put_label(options, "center", "column")
    if cell.get("first_col"):
        _put_label(options, "left", "row")


def member_panel(series: Dict[str, Any], member: Dict[str, Any]) -> Dict[str, Any]:
    """A cell's panel: the template with the cell's change, its own id and
    name, the series' colors and arrows, and its words for titles; a
    difference also carries its reference's layers ("minus")."""
    t = series["template"]
    panel = copy.deepcopy(t)
    _apply_change(panel["layers"], member.get("change") or {})
    panel["id"] = panel_id(series, member)
    panel["name"] = f"{series.get('name') or 'Series'} · {member.get('label', '')}"
    panel["series"] = series["id"]
    panel["member"] = member["key"]
    opts = panel.setdefault("options", {})
    # The template's step words ({date} when it was taken) don't belong to
    # another member: they come from each member's own data instead.
    opts.pop("frame", None)
    opts["series_words"] = {str(k): str(v) for k, v in (member.get("words") or {}).items()}
    where = series.get("label", "right")
    _place_label(opts, where, member, bool(series.get("rows")))
    panel["letter_label"] = str(member.get("label", "")) if where == "letter" else ""
    ref = member.get("minus_of")
    colors = series.get("colors", "span")
    if ref is not None:
        ref_layers = copy.deepcopy(t["layers"])
        _apply_change(ref_layers, ref.get("change") or {})
        panel["minus"] = {"layers": ref_layers,
                          "label": str((member.get("words") or {}).get("minus", ""))}
        if series.get("diff_colors", "diverging") == "diverging":
            for d in panel["layers"]:
                if d.get("plot_type") in ("filled", "gridded", "contour"):
                    st = d.setdefault("settings", {})
                    st["range"] = "symmetric"
                    st.setdefault("sym_mode", "absmax")
                    if d.get("plot_type") != "contour":
                        st["cmap"], st["reverse"] = DIFF_CMAP, False
        diffs = {k[5:]: v for k, v in (series.get("held") or {}).items()
                 if k.startswith("diff:")}
        panel["held"] = copy.deepcopy(diffs) if colors == "span" else {}
    elif colors == "each":
        panel["held"] = {}
    elif colors == "span" and series.get("held"):
        panel["held"] = {k: list(v) for k, v in series["held"].items()
                         if not k.startswith("diff:")}
    else:                                      # held, or span not worked out yet
        panel["held"] = copy.deepcopy(t.get("held") or {})
    if ref is not None:
        panel["held_vectors"] = {}             # differences: arrows of their own size
    elif series.get("arrows", "span") == "span" and series.get("held_vectors"):
        panel["held_vectors"] = copy.deepcopy(series["held_vectors"])
    else:
        panel["held_vectors"] = copy.deepcopy(t.get("held_vectors") or {})
    panel.pop("trim", None)
    return panel


def build_panels(series: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every cell's panel, row by row."""
    return [member_panel(series, m) for m in cells(series)]


def rebuild(series: Dict[str, Any], template: Dict[str, Any]) -> Dict[str, Any]:
    """The series with a new template (changed on the Plot page): same id,
    members and choices; the "span" colors and arrows to be worked out again."""
    out = copy.deepcopy(series)
    template = copy.deepcopy(template)
    template.pop("series", None)
    template.pop("member", None)
    out["template"] = template
    out["held"], out["held_vectors"] = {}, {}
    return out


def follow_template(series: Dict[str, Any], key: str) -> Optional[Dict[str, Any]]:
    """The panel of the cell `key` made again from the series' template (a
    member changed on its own made to follow the template again), or None
    when the series has no such cell."""
    for cell in cells(series):
        if cell["key"] == key:
            return member_panel(series, cell)
    return None


# ---------------------------------------------------------------------------
# One range for all
# ---------------------------------------------------------------------------
def shared_ranges(series: Dict[str, Any], store, progress: Optional[Callable] = None,
                  cancelled: Optional[Callable[[], bool]] = None
                  ) -> Tuple[Dict[str, List[float]], Dict[str, Dict[str, float]]]:
    """({layer position: [lo, hi]}, {layer position: {"arrow_scale",
    "key_value"}}) over every cell: each field's and contour's own range
    joined (as the Movie page's Span all frames), and for arrows the scale
    that fits the strongest member (matplotlib's quiver scale: data units per
    arrow length, so the largest keeps every member's arrows in bounds).
    Differences have a range of their own, "diff:<position>", symmetric
    about zero. Each cell's data is read once."""
    from esdtools.render import composer
    from esdtools.render import map_render as mr

    spans: Dict[str, List[float]] = {}
    arrows: Dict[str, Dict[str, float]] = {}
    todo = cells(series)
    plain = dict(series, colors="each", held={}, held_vectors={})
    t = series["template"]
    sw, sh = composer.screen_size(t)
    for n, m in enumerate(todo):
        if cancelled is not None and cancelled():
            break
        panel = member_panel(plain, m)
        panel["held_vectors"] = {}
        datas, _problems = composer.panel_layers(panel, store)
        diff = m.get("minus_of") is not None
        for d in datas:
            if d.kind not in ("filled", "gridded", "contour"):
                continue
            s = dict(d.settings)
            s.pop("_held_range", None)
            z = d.whole.z if getattr(d, "whole", None) is not None else d.z
            lo, hi = mr.value_range(z, s)
            key = ("diff:" if diff else "") + str(d.index)
            if diff:
                big = max(abs(lo), abs(hi)) or 1.0
                lo, hi = -big, big
            a, b = spans.get(key, [lo, hi])
            spans[key] = [min(a, lo), max(b, hi)]
        if (not diff and series.get("arrows", "span") == "span"
                and any(d.kind == "vector" for d in datas)):
            try:
                found = mr.capture_vector_scale(panel.get("map") or {}, datas,
                                                int(sw * 100), int(sh * 100), 100.0,
                                                panel.get("options") or {})
            except Exception:                  # noqa: BLE001 - that member's arrows: as they come
                found = {}
            for index, entry in found.items():
                key = str(index)
                if entry.get("arrow_scale") and (
                        key not in arrows or entry["arrow_scale"] > arrows[key].get("arrow_scale", 0)):
                    arrows[key] = dict(entry)
        if progress is not None:
            progress(n + 1, len(todo), f"Reading {m.get('label', '')}")
    return spans, arrows


def with_shared(series: Dict[str, Any], held: Dict[str, Any],
                held_vectors: Dict[str, Any]) -> Dict[str, Any]:
    """The series with its "span" colors and arrows (shared_ranges) kept."""
    out = copy.deepcopy(series)
    out["held"] = {str(k): [float(v[0]), float(v[1])] for k, v in (held or {}).items()}
    out["held_vectors"] = {str(k): dict(v) for k, v in (held_vectors or {}).items()}
    return out


# ---------------------------------------------------------------------------
# Read back
# ---------------------------------------------------------------------------
def _read_members(raw_list) -> List[Dict[str, Any]]:
    members = []
    seen = set()
    for m in raw_list or []:
        if not isinstance(m, dict) or not m.get("key") or str(m["key"]) in seen:
            continue
        seen.add(str(m["key"]))
        change = {str(k): dict(v) for k, v in (m.get("change") or {}).items()
                  if isinstance(v, dict)}
        words = {str(k): str(v) for k, v in (m.get("words") or {}).items()}
        members.append({"key": str(m["key"]), "label": str(m.get("label", m["key"])),
                        "change": change, "words": words})
    return members


def normalize_series(raw: Any) -> Optional[Dict[str, Any]]:
    """A series read back from a file (or None when it isn't one)."""
    from esdtools.render import composer
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        return None
    template = composer.normalize_panel(raw.get("template"))
    if template is None:
        return None
    members = _read_members(raw.get("members"))
    if not members:
        return None
    rows = _read_members(raw.get("rows"))
    row_kind = raw.get("row_kind") if raw.get("row_kind") in KINDS else ""
    try:
        check_kinds(raw["kind"], row_kind if rows else "")
    except SeriesError:
        rows, row_kind = [], ""
    if not rows:
        row_kind = ""
    try:
        minus = _check_minus(raw.get("minus") if isinstance(raw.get("minus"), dict) else None,
                             members, rows)
    except SeriesError:
        minus = {}
    return {
        "id": str(raw.get("id") or "s" + uuid.uuid4().hex[:10]),
        "name": str(raw.get("name") or template.get("name") or "Series"),
        "kind": raw["kind"],
        "template": template,
        "members": members,
        "rows": rows,
        "row_kind": row_kind,
        "colors": raw.get("colors") if raw.get("colors") in COLOR_MODES else "span",
        "arrows": raw.get("arrows") if raw.get("arrows") in ARROW_MODES else "span",
        "label": raw.get("label") if raw.get("label") in LABEL_PLACES else "right",
        "minus": minus,
        "diff_colors": (raw.get("diff_colors") if raw.get("diff_colors") in DIFF_COLORS
                        else "diverging"),
        "show_reference": bool(raw.get("show_reference", True)),
        "held": {str(k): [float(v[0]), float(v[1])] for k, v in (raw.get("held") or {}).items()
                 if isinstance(v, (list, tuple)) and len(v) == 2},
        "held_vectors": {str(k): dict(v) for k, v in (raw.get("held_vectors") or {}).items()
                         if isinstance(v, dict)},
    }


# ---------------------------------------------------------------------------
# One file per member
# ---------------------------------------------------------------------------
#: A member's file name, unless one is typed: the variable and the member.
FILE_PATTERN = "{var}_{member}"
FILE_FORMATS = {"png": "PNG", "pdf": "PDF", "svg": "SVG", "jpg": "JPEG"}


def member_file_name(series: Dict[str, Any], member: Dict[str, Any], pattern: str,
                     fmt: str) -> str:
    """A member's file name from `pattern`: {member}, {month}, {season},
    {var} (the lead layer's variable), {series} (the series' name)."""
    from esdtools.core import timeline
    specs = _specs(series["template"])
    words = {"var": specs[_lead(specs)].variable if specs else "", "series": series.get("name", "")}
    words.update(member.get("words") or {})
    words.setdefault("member", member.get("label", ""))
    text = pattern or FILE_PATTERN
    for key in ("series",):                     # not a title word: filled here
        text = text.replace("{" + key + "}", timeline.safe_name(words.get(key, "")))
    return timeline.frame_file_name(text, words, fmt)


def save_members(series: Dict[str, Any], store, folder: str, pattern: str = FILE_PATTERN,
                 fmt: str = "png", dpi: int = 200, width_in: float = 10.0,
                 progress: Optional[Callable] = None,
                 cancelled: Optional[Callable[[], bool]] = None) -> List[str]:
    """Every member as a figure file of its own in `folder`, each saved as
    the Plot page's Save figure saves it (drawn at the Plot page's size; a
    picture `width_in` inches wide at `dpi`, a PDF or SVG the figure itself:
    render/draw.save_geometry). Every cell of a two-way series, and every
    difference, is a file of its own. Returns the paths written (fewer when
    cancelled); a member that can't be drawn raises, naming it."""
    from esdtools.render import composer
    from esdtools.render.draw import save, save_geometry
    os.makedirs(folder, exist_ok=True)
    members = cells(series)
    written: List[str] = []
    for n, m in enumerate(members):
        if cancelled is not None and cancelled():
            break
        if progress is not None:
            progress(n, len(members), f"Saving {m.get('label', '')}")
        panel = member_panel(series, m)
        datas, problems = composer.panel_layers(panel, store)
        if not datas:
            raise SeriesError(f"{m.get('label', 'A member')}: nothing to draw"
                              + (f" ({'; '.join(problems)})" if problems else ""))
        fig_w, fig_h, fig_dpi = save_geometry(composer.screen_size(panel), float(width_in),
                                              float(dpi), fmt)
        path = os.path.join(folder, member_file_name(series, m, pattern, fmt))
        save(path, panel.get("map") or {}, datas, fig_w, fig_h, int(round(fig_dpi)),
             panel.get("options") or {}, fmt=fmt)
        written.append(path)
    if progress is not None:
        progress(len(written), len(members), "Done")
    return written


def estimate(series_or_members, kind: str = "", colors: str = "",
             files: bool = False) -> str:
    """How much work a series is, in words, before it is made (a series, or
    its members with what varies and how colors are shared)."""
    whole = series_or_members if isinstance(series_or_members, dict) else {}
    members = (cells(whole) if whole else series_or_members) or []
    kind = kind or whole.get("kind", "")
    colors = colors or whole.get("colors", "span")
    n = len(members)
    if not n:
        return "No members chosen."
    parts = [f"{n} panel{'s' if n != 1 else ''}"]
    diffs = sum(1 for m in members if m.get("minus_of") is not None)
    reads = (n + diffs) * (2 if colors == "span" else 1) + ((n + diffs) if files else 0)
    what = {"months": "each month is read from the climatology already worked out",
            "seasons": "each season is a time mean of its own",
            "files": "each file is read once",
            "steps": "each step is read once",
            "levels": "each level is read once"}.get(kind, "")
    parts.append(f"the data is read about {reads} time{'s' if reads != 1 else ''}"
                 + (f" ({what})" if what else ""))
    if colors == "span":
        parts.append("that includes one pass to find one color range for all")
    if diffs:
        parts.append(f"{diffs} of them show a difference, which reads its reference too")
    return "; ".join(parts) + "."
