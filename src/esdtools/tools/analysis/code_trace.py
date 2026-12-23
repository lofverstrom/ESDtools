"""
code_trace.py

"Everything that runs" (Code…, expert): an analysis run once more with
Python's tracing hooks on, and every function of Plot Studio it went
through written out in full, in the order they were first called:

    the source of each function, as it is in its file (and where: the file
    and its lines), how often it was called and from where;
    the library functions it called (numpy, xarray, scipy, ...), by name and
    how often;
    the statements that did not run with these settings marked
    "# ✗ not run" (the branches not taken), so what did run stands out.

Nothing is changed or summarised: it is the code itself, read from the files
the run used. Uses sys.settrace (lines, in Plot Studio's files only) and
sys.setprofile (calls, so the library calls are seen too, C functions such
as numpy's included where Python reports them). The tracing slows the run
down a few times; it is only done when asked. No Qt here.
"""
from __future__ import annotations

import ast
import inspect
import os
import sys
import textwrap
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, List, Set, Tuple

#: The folder of the `esdtools` package: the code that is traced.
PKG_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
#: Files left out: the progress bar's bookkeeping, and this one.
SKIP = ("tools/analysis/compute/progress.py", "tools/analysis/code_trace.py")
NOT_RUN = "# ✗ not run"


def _rel(path: str) -> str:
    """esdtools/…/file.py for a file of the package."""
    return os.path.relpath(path, os.path.dirname(PKG_ROOT)).replace(os.sep, "/")


class Trace:
    """What one run went through."""

    def __init__(self):
        self.order: List[Any] = []                  # code objects, first call first
        self.calls: Counter = Counter()             # code -> times called
        self.callers: Dict[Any, Set[Any]] = defaultdict(set)
        self.lines: Dict[str, Counter] = defaultdict(Counter)   # file -> line -> hits
        self.external: Dict[Any, Counter] = defaultdict(Counter)  # code -> callee -> n
        self._ours: Dict[str, bool] = {}

    # -- the hooks -------------------------------------------------------------------
    def ours(self, filename: str) -> bool:
        hit = self._ours.get(filename)
        if hit is None:
            path = os.path.abspath(filename)
            hit = path.startswith(PKG_ROOT + os.sep) and \
                not any(path.replace(os.sep, "/").endswith(s) for s in SKIP)
            self._ours[filename] = hit
        return hit

    def _trace(self, frame, event, arg):
        co = frame.f_code
        if not self.ours(co.co_filename):
            return None
        if event == "call":
            if co not in self.calls:
                self.order.append(co)
            self.calls[co] += 1
            back = frame.f_back
            if back is not None and self.ours(back.f_code.co_filename):
                self.callers[co].add(back.f_code)
        return self._line

    def _line(self, frame, event, arg):
        if event == "line":
            self.lines[frame.f_code.co_filename][frame.f_lineno] += 1
        return self._line

    def _profile(self, frame, event, arg):
        if event == "call":
            if self.ours(frame.f_code.co_filename):
                return
            back = frame.f_back
            if back is not None and self.ours(back.f_code.co_filename):
                self.external[back.f_code][_py_name(frame)] += 1
        elif event == "c_call" and self.ours(frame.f_code.co_filename):
            self.external[frame.f_code][_c_name(arg)] += 1


def _py_name(frame) -> str:
    mod = frame.f_globals.get("__name__", "") or ""
    name = getattr(frame.f_code, "co_qualname", frame.f_code.co_name)
    return f"{mod}.{name}" if mod else name


def _c_name(fn) -> str:
    mod = getattr(fn, "__module__", None)
    owner = getattr(fn, "__self__", None)
    qual = getattr(fn, "__qualname__", None) or getattr(fn, "__name__", repr(fn))
    if mod:
        return f"{mod}.{qual}"
    if owner is not None and not isinstance(owner, type(sys)):
        return f"{type(owner).__module__}.{qual}" if "." in qual else \
            f"{type(owner).__qualname__}.{qual}"
    if isinstance(owner, type(sys)):
        return f"{owner.__name__}.{qual}"
    return qual


def run_traced(fn: Callable, *args, **kwargs) -> Tuple[Any, Trace]:
    """fn(*args, **kwargs) with the hooks on (in this thread): (its result, the
    trace). The hooks that were there before (a debugger's) come back after."""
    trace = Trace()
    old_trace, old_profile = sys.gettrace(), sys.getprofile()
    sys.settrace(trace._trace)
    sys.setprofile(trace._profile)
    try:
        result = fn(*args, **kwargs)
    finally:
        sys.settrace(old_trace)
        sys.setprofile(old_profile)
    return result, trace


# ---------------------------------------------------------------------------
# Writing it out
# ---------------------------------------------------------------------------
class Entry:
    def __init__(self, code, lines: List[str], start: int):
        self.code = code
        self.file = code.co_filename
        self.source = lines
        self.start = start
        self.end = start + len(lines) - 1
        self.codes: List[Any] = []                  # it and the code nested in it

    @property
    def name(self) -> str:
        return getattr(self.code, "co_qualname", self.code.co_name)

    def holds(self, code) -> bool:
        return code.co_filename == self.file and self.start <= code.co_firstlineno <= self.end


def entries(trace: Trace) -> List[Entry]:
    """The functions to show: each called function's whole source, once (a
    function defined inside another, a lambda or a comprehension is shown as
    part of the one it is in)."""
    out: List[Entry] = []
    for co in trace.order:
        if any(e.holds(co) for e in out):
            next(e for e in out if e.holds(co)).codes.append(co)
            continue
        if co.co_name.startswith("<") or not co.co_flags & inspect.CO_OPTIMIZED:
            continue                               # a lambda, comprehension, class body

        try:
            lines, start = inspect.getsourcelines(co)
        except (OSError, TypeError):
            continue
        e = Entry(co, lines, start)
        e.codes.append(co)
        out.append(e)
    return out


def _unrun(source: str, start: int, hits: Counter, first_line: int) -> Dict[int, str]:
    """{line in the file: indentation} of the statements that didn't run: the
    first of each block that didn't (what is inside it isn't marked again)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    marks: Dict[int, str] = {}
    lines = source.splitlines()

    def ran(a: int, b: int) -> bool:
        return any(hits.get(n + start - 1, 0) for n in range(a, b + 1))

    def quiet(node) -> bool:
        # Statements Python doesn't report a line for, or that aren't run code.
        if isinstance(node, (ast.Pass, ast.Break, ast.Continue, ast.Global, ast.Nonlocal)):
            return True
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            return True                            # a docstring, or `...`
        return isinstance(node, ast.AnnAssign) and node.value is None

    def walk(body):
        for node in body:
            if quiet(node):
                continue
            inner = [getattr(node, k) for k in ("body", "orelse", "finalbody", "handlers")
                     if isinstance(getattr(node, k, None), list) and getattr(node, k)]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                head_end = node.lineno
                first = node.lineno if not node.decorator_list else \
                    node.decorator_list[0].lineno
                if not ran(first, head_end):
                    marks[first + start - 1] = _indent(lines[first - 1])
                continue                           # its body runs when it is called
            if inner and not isinstance(node, ast.ExceptHandler):
                firsts = [b[0].lineno for b in inner if b]
                head_end = max(node.lineno, min(firsts) - 1)
            else:
                head_end = getattr(node, "end_lineno", node.lineno) or node.lineno
            if not ran(node.lineno, head_end):
                if isinstance(node, ast.Try) and node.body:
                    walk(node.body)                # `try:` has no line of its own
                    continue
                marks[node.lineno + start - 1] = _indent(lines[node.lineno - 1])
                continue
            for b in inner:
                if b and isinstance(b[0], ast.ExceptHandler):
                    for h in b:
                        if not ran(h.lineno, h.lineno):
                            marks[h.lineno + start - 1] = _indent(lines[h.lineno - 1])
                        else:
                            walk(h.body)
                else:
                    walk(b)

    fn = tree.body[0] if tree.body else None
    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        walk(fn.body)
    return {k: v for k, v in marks.items() if k > first_line}


def _indent(line: str) -> str:
    return line[:len(line) - len(line.lstrip())]


def render(trace: Trace, title: str = "", intro: str = "") -> str:
    """The whole listing (Python source, with comments)."""
    es = entries(trace)
    by_code = {}
    for e in es:
        for c in e.codes:
            by_code[c] = e
    out: List[str] = []
    bar = "# " + "=" * 86
    out += ['"""', title or "Everything that ran", ""]
    if intro:
        out += [intro, ""]
    out += [
        "Every function of Plot Studio this run went through, in the order each",
        "was first called, copied in full from the file it is in (the file and its",
        "lines are above each). Above each: how often it was called, from where, and",
        "the library functions it called (numpy, xarray, scipy, …: Python reports",
        "most of them; numpy's element-wise functions such as np.sin or np.isfinite,",
        "and operators such as a + b on arrays, don't show there but are in the",
        f"code). Statements that did not run with these settings are marked {NOT_RUN!r}",
        "on the line above them (for a block: once, at its start). Left out: the",
        "progress bar's bookkeeping (compute/progress.py).",
        "",
        "This is for reading (and finding things to change): each function runs in",
        "its own module, with that module's imports. The script from Code… >",
        "Script runs on its own.",
        "",
        "Contents:",
    ]
    for i, e in enumerate(es, 1):
        out.append(f"  {i:3d}. {e.name}  ({_rel(e.file)}, line {e.start})")
    out += ['"""', ""]
    for i, e in enumerate(es, 1):
        n = sum(trace.calls[c] for c in e.codes if c is e.code) or trace.calls[e.code]
        callers = sorted({by_code[c].name for c in trace.callers.get(e.code, ())
                          if c in by_code and by_code[c] is not e})
        ext: Counter = Counter()
        for code, cnt in trace.external.items():
            if e.holds(code):
                ext.update(cnt)
        out += ["", "", bar,
                f"# {i}. {e.name}: {_rel(e.file)}, lines {e.start}-{e.end}",
                f"#    called {n}×" + (f", from {', '.join(callers)}" if callers else
                                       " (where the run starts)")]
        calls = library_calls(ext)
        if calls:
            out += _wrap("#    library calls: ", ", ".join(calls))
        out += [bar]
        src = "".join(e.source)
        hits = trace.lines.get(e.file, Counter())
        marks = _unrun(textwrap.dedent(src), e.start, hits, e.code.co_firstlineno)
        pad = len(_indent(e.source[0])) if e.source else 0
        for k, line in enumerate(e.source):
            n_file = e.start + k
            if n_file in marks:
                out.append(f"{marks[n_file][pad:]}{NOT_RUN}")
            out.append(line.rstrip("\n")[pad:] if line[:pad].strip() == "" else
                       line.rstrip("\n"))
    out.append("")
    return "\n".join(out)


#: Library calls not worth listing: numpy's dispatch helpers, imports.
_NOISE = ("_dispatcher", "importlib.", "numpy.__getattr__", "__instancecheck__",
          "__subclasscheck__", "abc.", "typing.", "threading.", "dataclasses.field",
          "numpy._core._methods.")


def public_name(name: str) -> str:
    """numpy._core.fromnumeric.argsort → numpy.argsort (and xarray's
    xarray.core.dataarray.DataArray.isel → xarray.DataArray.isel): the name
    as it is used, when the package offers it at its top."""
    parts = name.split(".")
    if parts[0] not in sys.modules or len(parts) < 3:
        return name
    k = next((k for k in range(len(parts) - 1, 0, -1) if ".".join(parts[:k]) in sys.modules),
             0)
    if not k:
        return name
    qual = parts[k:]
    for j in range(1, k + 1):                       # the shortest way in first
        obj = sys.modules.get(".".join(parts[:j]))
        try:
            for q in qual:
                obj = getattr(obj, q)
        except AttributeError:
            continue
        if obj is not None:
            return ".".join(parts[:j] + qual)
    return name


def library_calls(counter: Counter) -> List[str]:
    merged: Counter = Counter()
    for k, v in counter.items():
        if not any(n in k for n in _NOISE):
            merged[public_name(k)] += v
    return [f"{k} ×{v}" for k, v in sorted(merged.items(), key=lambda kv: (-kv[1], kv[0]))]


def _wrap(head: str, text: str, width: int = 88) -> List[str]:
    lines = textwrap.wrap(text, width - len(head)) or [""]
    return [head + lines[0]] + ["#" + " " * (len(head) - 1) + t for t in lines[1:]]
