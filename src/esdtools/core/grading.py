"""
grading.py

Checking a student's plot against an exercise's solution, task by task.

A plot (a .pstudio document, core/plot_state.py) is boiled down to *facts*:
small, named things a student chose, which an instructor can ask to be the
same as in the solution:

    layers                 how many layers there are
    layer1.file            the data file (its name, not where it is)
    layer1.variable        the variable (a vector: both)
    layer1.drawn           how it is drawn: Filled, Gridded, Contour, Arrows...
    layer1.view            Map, Section or Hovmöller (and a section's axes)
    layer1.time            the timestep
    layer1.level           the level
    layer1.colors          the colormap (and whether it is reversed)
    layer1.levels          the levels: automatic, symmetric or typed
    layer1.step.<key>      a Pre-process step (core/steps/), e.g. step.anomaly
    map.projection         the map's projection
    map.center             its centre (and the projection's other numbers)
    map.zoom               how far it is zoomed in
    titles                 the titles over the figure

An exercise's task lists the facts it checks (core/exercise.Task.checks): the
instructor ticks them in the exercise editor, from the solution's facts.
`grade` compares them and `report_html` writes what it found, for the
"Check submissions" window (ui/exercise_editor.py).

Numbers are the same within a small tolerance (each fact says how much: a
map's centre within a degree, its zoom within 10 %). Texts are the same
whatever their case and spaces. This module knows nothing about Qt.
"""
from __future__ import annotations

import html
import math
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from esdtools.core import exercise as EX

DRAWN_WORDS = {"filled": "Filled", "gridded": "Gridded", "contour": "Contour",
               "line": "Line", "quiver": "Arrows", "streamlines": "Streamlines",
               "barbs": "Barbs"}
VIEW_WORDS = {"map": "Map", "section": "Section", "hovmoller": "Hovmöller"}


@dataclass
class Fact:
    key: str
    label: str
    value: Any
    #: Numbers: how far apart they may be (absolute), and as a share of the
    #: solution's (relative); the larger wins.
    tol: float = 0.0
    rtol: float = 0.0


@dataclass
class Check:
    key: str
    label: str
    ok: bool
    mine: str
    solution: str


@dataclass
class TaskResult:
    title: str
    checks: List[Check] = field(default_factory=list)

    def passed(self) -> int:
        return sum(1 for c in self.checks if c.ok)


# ---------------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------------
def _layer_facts(i: int, raw: Dict[str, Any]) -> List[Fact]:
    n = f"layer{i}"
    who = f"Layer {i}"
    out: List[Fact] = []
    vector = bool(raw.get("v_variable"))
    out.append(Fact(f"{n}.file", f"{who}: data file",
                    os.path.basename(str(raw.get("path") or raw.get("rel_path") or ""))))
    var = str(raw.get("variable") or "")
    if vector:
        var = f"{var} / {raw.get('v_variable')}"
    out.append(Fact(f"{n}.variable", f"{who}: variable", var))
    drawn = raw.get("vector_style") if vector else raw.get("plot_type")
    out.append(Fact(f"{n}.drawn", f"{who}: drawn as",
                    DRAWN_WORDS.get(str(drawn), str(drawn or ""))))
    view = str(raw.get("view") or "map")
    shown = VIEW_WORDS.get(view, view)
    axes = raw.get("axes") or {}
    if view != "map" and isinstance(axes, dict) and axes:
        shown += " (" + ", ".join(f"{k}: {v}" for k, v in sorted(axes.items()) if v) + ")"
    out.append(Fact(f"{n}.view", f"{who}: map or section", shown))
    out.append(Fact(f"{n}.time", f"{who}: timestep", int(raw.get("time_index") or 0) + 1))
    level = raw.get("level_index")
    out.append(Fact(f"{n}.level", f"{who}: level",
                    None if level is None else int(level) + 1))
    settings = raw.get("settings") if isinstance(raw.get("settings"), dict) else {}
    if not vector and raw.get("plot_type") in ("filled", "gridded", "contour"):
        from esdtools.render.defaults import settings_for
        settings = settings_for(str(raw.get("plot_type")), dict(settings))   # (as drawn)
    if not vector and raw.get("plot_type") in ("filled", "gridded"):
        cmap = str(settings.get("cmap") or "viridis")
        rev = bool(settings.get("reverse"))
        if cmap.endswith("_r"):
            cmap, rev = cmap[:-2], not rev
        out.append(Fact(f"{n}.colors", f"{who}: colormap",
                        cmap + (" (reversed)" if rev else "")))
    if not vector and raw.get("plot_type") in ("filled", "gridded", "contour"):
        out.append(Fact(f"{n}.levels", f"{who}: levels", _levels(settings)))
    out.extend(_step_facts(n, who, raw.get("processing")))
    return out


def _levels(s: Dict[str, Any]) -> str:
    """The levels, in words, as the Levels & range card chooses them."""
    if s.get("no_contours"):
        return "no contours"
    mode = str(s.get("range") or "auto")
    if mode == "manual":
        return "typed: " + " ".join(str(s.get("levels_text") or "").replace(",", " ").split())
    words = {"auto": "automatic", "symmetric": "symmetric"}.get(mode, mode)
    if mode == "symmetric" and s.get("sym_mode") == "value" and s.get("sym_value") is not None:
        words += f" ±{_num(s.get('sym_value'))}"
    elif s.get("tails"):
        t = float(s.get("tails") or 0)
        words += f", {_num(t)}th to {_num(100 - t)}th percentile"
    if s.get("level_mode") == "interval" and s.get("interval") not in (None, ""):
        return f"{words}, every {_num(s.get('interval'))}"
    if s.get("n_levels") is not None:
        return f"{words}, {s.get('n_levels')} levels"
    return words


def _step_facts(n: str, who: str, processing: Any) -> List[Fact]:
    """A fact for each Pre-process step: what it does ("off" when it does
    nothing)."""
    try:
        from esdtools.core import steps as _steps
        steps = _steps.all_steps()
    except Exception:                          # noqa: BLE001 - without numpy, say
        return []
    p = processing if isinstance(processing, dict) else {}
    out = []
    for step in steps:
        values = {k: p.get(k, d) for k, d in (step.defaults or {}).items()}
        try:
            on = bool(step.active(values))
        except Exception:                      # noqa: BLE001 - a step that can't tell
            on = False
        out.append(Fact(f"{n}.step.{step.key}", f"{who}: {step.title}",
                        {k: v for k, v in sorted(values.items())} if on else "off",
                        tol=1e-6, rtol=0.01))
    return out


def facts(doc: Dict[str, Any]) -> Dict[str, Fact]:
    """The facts of a plot document, by key (see the module)."""
    doc = doc if isinstance(doc, dict) else {}
    layers = [raw for raw in (doc.get("layers") or []) if isinstance(raw, dict)]
    out: Dict[str, Fact] = {"layers": Fact("layers", "Number of layers", len(layers))}
    for i, raw in enumerate(layers, 1):
        for f in _layer_facts(i, raw):
            out[f.key] = f
    m = doc.get("map") if isinstance(doc.get("map"), dict) else {}
    if m:
        out["map.projection"] = Fact("map.projection", "Map: projection",
                                     str(m.get("projection") or ""))
        params = m.get("params") if isinstance(m.get("params"), dict) else {}
        out["map.center"] = Fact("map.center", "Map: centre and the projection's numbers",
                                 dict(sorted(params.items())), tol=1.0, rtol=0.02)
        out["map.zoom"] = Fact("map.zoom", "Map: zoom", m.get("zoom", 1.0), tol=0.05, rtol=0.1)
        if m.get("region"):
            out["map.region"] = Fact("map.region", "Map: region", str(m.get("region")))
    fig = doc.get("figure") if isinstance(doc.get("figure"), dict) else {}
    titles = fig.get("titles") if isinstance(fig.get("titles"), dict) else {}
    words = {k: str(titles.get(k) or "") for k in ("left", "center", "right")}
    if any(words.values()):
        out["titles"] = Fact("titles", "Titles", words)
    return out


# ---------------------------------------------------------------------------
# Comparing
# ---------------------------------------------------------------------------
def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def same(a: Any, b: Any, tol: float = 0.0, rtol: float = 0.0) -> bool:
    """`a` (the student's) the same as `b` (the solution's)?"""
    if _is_num(a) and _is_num(b):
        if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
            return True
        return abs(a - b) <= max(tol, rtol * abs(b), 1e-9)
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(same(a[k], b[k], tol, rtol) for k in b)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y, tol, rtol) for x, y in zip(a, b, strict=True))
    if isinstance(a, str) and isinstance(b, str):
        return " ".join(a.lower().split()) == " ".join(b.lower().split())
    return a == b


def _num(v) -> str:
    if _is_num(v):
        return f"{v:g}" if isinstance(v, float) else str(v)
    return str(v)


def show(value: Any) -> str:
    """A fact's value in a few words."""
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, dict):
        parts = [f"{k}: {show(v)}" for k, v in value.items() if v not in ("", None)]
        return ", ".join(parts) or "none"
    if isinstance(value, (list, tuple)):
        return ", ".join(show(v) for v in value) or "none"
    return _num(value) if value != "" else "none"


def grade(ex: EX.Exercise, student: Dict[str, Any],
          solution: Dict[str, Any]) -> List[TaskResult]:
    """Each task's checks: the student's plot against the solution's."""
    mine, theirs = facts(student), facts(solution)
    out = []
    for i, task in enumerate(ex.tasks, 1):
        res = TaskResult(task.title or f"Task {i}")
        for key in task.checks:
            sol = theirs.get(key)
            got = mine.get(key)
            label = (sol or got).label if (sol or got) else key
            if sol is None:
                res.checks.append(Check(key, label, False, show(got.value) if got else "—",
                                        "not in the solution"))
                continue
            ok = got is not None and same(got.value, sol.value, sol.tol, sol.rtol)
            res.checks.append(Check(key, label, ok, show(got.value) if got else "—",
                                    show(sol.value)))
        out.append(res)
    return out


def submission_progress(student: Dict[str, Any]) -> Optional[EX.Progress]:
    """The exercise's progress kept with the student's plot (None: none)."""
    tools = student.get("tools") if isinstance(student, dict) else None
    state = tools.get("exercise") if isinstance(tools, dict) else None
    return EX.progress_from(state) if isinstance(state, dict) else None


def score(results: List[TaskResult]) -> tuple:
    """(checks passed, checks)."""
    return (sum(r.passed() for r in results), sum(len(r.checks) for r in results))


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------
def report_html(name: str, ex: EX.Exercise, results: List[TaskResult],
                progress: Optional[EX.Progress] = None, ok_color: str = "#2E9D5B",
                bad_color: str = "#D64545") -> str:
    """One submission, as HTML for a text browser."""
    esc = html.escape
    got, total = score(results)
    head = f"<h3>{esc(name)}</h3><p><b>{got} of {total}</b> checks match the solution"
    if progress is not None:
        head += (f" · hints used: {progress.used()}"
                 + (f" of {ex.max_hints}" if ex.max_hints is not None else "")
                 + f" · steps ticked: {len(progress.done)} of {len(ex.tasks)}"
                 + ("" if progress.submitted else " · <i>not submitted</i>"))
    else:
        head += " · <i>this plot wasn't made with the exercise open</i>"
    parts = [head + "</p>"]
    for i, r in enumerate(results, 1):
        parts.append(f"<p><b>{i}. {esc(r.title)}</b>"
                     + (f" — {r.passed()} of {len(r.checks)}" if r.checks else
                        " — <i>nothing checked</i>") + "</p>")
        if r.checks:
            rows = []
            for c in r.checks:
                mark = (f"<span style='color:{ok_color}'>✓</span>" if c.ok else
                        f"<span style='color:{bad_color}'>✗</span>")
                rows.append(f"<tr><td>{mark}</td><td>{esc(c.label)}</td>"
                            f"<td>{esc(c.mine)}</td><td>{esc(c.solution)}</td></tr>")
            parts.append("<table cellspacing='0' cellpadding='3'><tr><td></td><td><b>Check</b>"
                         "</td><td><b>Theirs</b></td><td><b>Solution</b></td></tr>"
                         + "".join(rows) + "</table>")
        if progress is not None and progress.notes.get(i - 1):
            parts.append(f"<p><i>Their notes:</i> {esc(progress.notes[i - 1])}</p>")
    if progress is not None and progress.notes.get(-1):
        parts.append(f"<p><i>Their notes on the exercise:</i> {esc(progress.notes[-1])}</p>")
    return "".join(parts)


def summary_html(rows: List[tuple]) -> str:
    """Several submissions: a table of (name, passed, checks, hints used)."""
    esc = html.escape
    body = "".join(f"<tr><td>{esc(n)}</td><td>{p} of {t}</td><td>{h}</td></tr>"
                   for n, p, t, h in rows)
    return ("<h3>Submissions</h3><table cellspacing='0' cellpadding='3'><tr><td><b>Plot</b>"
            "</td><td><b>Checks</b></td><td><b>Hints used</b></td></tr>" + body + "</table>")
