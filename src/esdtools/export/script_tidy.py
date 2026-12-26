"""
script_tidy.py

Exported Python scripts made shorter and easier to read, after they are
written (export_code.py, figure_code.py). Nothing here changes what a script
draws. No Qt.

    prune_unused(text)      top-level functions, classes, constants and
                            imports that nothing in the script uses, removed
                            (the helpers copied in whole, e.g. Plot Studio's
                            mesh.py, keep only the parts the plot needs)
    simplify_locators(text) FixedLocator([-180, -170, ..., 180]) written as
                            FixedLocator(range(-180, 181, 10))
    main_first(text)        main() right after the imports, the helpers it
                            uses after it: the story of the plot first
    colormap_code(...)      a long list of colors (a colormap from Colormap
                            Studio, 256 colors) written as the few it goes
                            through in straight lines, at their places; the
                            colormap made from them is the same to the eye
                            (each channel within 1.5/255)
    pep8_spacing(text)      two blank lines before each top-level function
    tidy(text)              all of the above that apply to a whole script

How: the script is parsed with Python's own ast module, so each top-level
statement is found with its exact lines (node.lineno / end_lineno), and what
a statement defines is compared with the names the rest of the script uses.
Borrowed: ast (https://docs.python.org/3/library/ast.html); the color list
is reduced with the Ramer-Douglas-Peucker line simplification
(https://en.wikipedia.org/wiki/Ramer%E2%80%93Douglas%E2%80%93Peucker_algorithm),
here on the colors' red, green and blue against their position in the list.
"""
from __future__ import annotations

from itertools import pairwise
import ast
import re
from typing import List, Sequence, Set, Tuple

#: Names a script keeps even when nothing in it reads them: the root of the
#: drawing and the settings that Plot Studio's Load… reads back.
KEEP = ("main",)
KEEP_PREFIX = ("ESDTOOLS_",)


# ---------------------------------------------------------------------------
# Parts of a script
# ---------------------------------------------------------------------------
def _statements(text: str) -> List[Tuple[ast.stmt, int, int]]:
    """(statement, first line, last line) of each top-level statement, 0-based,
    with the comment lines right above it (no blank line between) counted as
    its own."""
    tree = ast.parse(text)
    lines = text.splitlines()
    out = []
    prev_end = 0
    for node in tree.body:
        start = node.lineno - 1
        if getattr(node, "decorator_list", None):
            start = min(d.lineno for d in node.decorator_list) - 1
        first = start
        while first - 1 >= prev_end and lines[first - 1].lstrip().startswith("#"):
            first -= 1
        end = (node.end_lineno or node.lineno) - 1
        out.append((node, first, end))
        prev_end = end + 1
    return out


def _defined(node: ast.stmt) -> Set[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {node.name}
    targets: List[ast.expr] = []
    if isinstance(node, ast.Assign):
        targets = list(node.targets)
    elif isinstance(node, ast.AnnAssign):
        targets = [node.target]
    names = set()
    for t in targets:
        for sub in ast.walk(t):
            if isinstance(sub, ast.Name):
                names.add(sub.id)
    return names


def _kept(name: str) -> bool:
    return name in KEEP or name.startswith(KEEP_PREFIX) or name.startswith("__")


def _uses(text: str, name: str) -> int:
    return len(re.findall(rf"(?<![\w.]){re.escape(name)}\b", text))


# ---------------------------------------------------------------------------
# Unused code out
# ---------------------------------------------------------------------------
def prune_unused(text: str) -> str:
    """Top-level definitions and imported names that nothing else in the
    script uses, removed, again and again until none is left (a helper only
    used by a removed helper goes too). Statements that do something
    (a call, `if __name__ == ...`) always stay."""
    for _round in range(50):
        try:
            parts = _statements(text)
        except SyntaxError:
            return text
        lines = text.splitlines()
        changed = False
        for node, first, end in reversed(parts):
            own = "\n".join(lines[first:end + 1])
            rest = "\n".join(lines[:first] + lines[end + 1:])
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                new = _pruned_import(node, own, rest)
                if new != own:
                    lines[first:end + 1] = new.splitlines() if new else []
                    changed = True
                continue
            names = _defined(node)
            if not names or any(_kept(n) for n in names):
                continue
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and not _is_plain_value(node):
                continue                       # it may do something (a call)
            if all(_uses(rest, n) == 0 for n in names):
                del lines[first:end + 1]
                changed = True
        text = "\n".join(lines) + ("\n" if text.endswith("\n") else "")
        if not changed:
            break
    return _squeeze_blank_lines(text)


def _is_plain_value(node) -> bool:
    """An assignment whose value only builds a value (no call that could
    do something on its own: a warnings filter, a style set)."""
    value = getattr(node, "value", None)
    if value is None:
        return True
    for sub in ast.walk(value):
        if isinstance(sub, ast.Call):
            f = sub.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
            # Building things is fine; these are the usual ones in scripts.
            if not (name[:1].isupper() or name in {"dict", "list", "tuple", "set", "array",
                                                   "arange", "linspace", "float", "int",
                                                   "str", "range", "get_cmap", "from_list",
                                                   "reversed", "with_scale", "dataclass",
                                                   "field"}):
                return False
    return True


def _pruned_import(node, own: str, rest: str) -> str:
    """The import with the names nothing uses taken out ("" if none is left)."""
    if "noqa" in own or (isinstance(node, ast.ImportFrom) and node.module == "__future__"):
        return own
    keep = []
    for alias in node.names:
        bound = alias.asname or alias.name.split(".")[0]
        if alias.name == "*" or _uses(rest, bound) > 0:
            keep.append(alias)
    if len(keep) == len(node.names):
        return own
    if not keep:
        return ""
    names = ", ".join(a.name + (f" as {a.asname}" if a.asname else "") for a in keep)
    indent = own[:len(own) - len(own.lstrip())]
    if isinstance(node, ast.ImportFrom):
        return f"{indent}from {'.' * node.level}{node.module or ''} import {names}"
    return f"{indent}import {names}"


def _squeeze_blank_lines(text: str) -> str:
    """No more than two blank lines in a row (PEP 8)."""
    return re.sub(r"\n{4,}", "\n\n\n", text)


# ---------------------------------------------------------------------------
# Shorter values
# ---------------------------------------------------------------------------
def simplify_locators(text: str) -> str:
    """FixedLocator([a, a + d, ..., b]) of whole numbers, more than six of
    them, written as FixedLocator(range(a, b + 1, d))."""
    def repl(m):
        try:
            vals = ast.literal_eval("[" + m.group(1) + "]")
        except (ValueError, SyntaxError):
            return m.group(0)
        if len(vals) < 7 or not all(isinstance(v, int) for v in vals):
            return m.group(0)
        step = vals[1] - vals[0]
        if step == 0 or any(b - a != step for a, b in pairwise(vals)):
            return m.group(0)
        stop = vals[-1] + (1 if step > 0 else -1)
        return f"FixedLocator(range({vals[0]}, {stop}, {step}))"
    return re.sub(r"FixedLocator\(\[([-0-9,\s]+)\]\)", repl, text)


def anchor_stops(colors: Sequence[str], tol: float = 1.5 / 255.0) -> List[int]:
    """The positions (indices into `colors`) of the colors a long list goes
    through in straight lines: between two of them, every color of the list
    is within `tol` (0..1) of the straight line in each channel. A list of
    twelve or fewer is kept whole."""
    from matplotlib.colors import to_rgba
    n = len(colors)
    if n <= 12:
        return list(range(n))
    rgb = [to_rgba(c) for c in colors]
    keep = {0, n - 1}

    def split(i, j):
        if j - i < 2:
            return
        worst, at = 0.0, -1
        for k in range(i + 1, j):
            t = (k - i) / (j - i)
            err = max(abs(rgb[k][c] - (rgb[i][c] + t * (rgb[j][c] - rgb[i][c])))
                      for c in range(4))
            if err > worst:
                worst, at = err, k
        if worst > tol:
            keep.add(at)
            split(i, at)
            split(at, j)

    split(0, n - 1)
    return sorted(keep)


def colormap_code(name: str, colors: Sequence[str], module: str = "mcolors",
                  tol: float = 1.5 / 255.0, n_colors: int = 0) -> str:
    """Code for a colormap through `colors` (evenly spread, as from_list
    takes them): the list itself when short, else its anchors at their
    places, (position, color) pairs, which from_list also takes; the result
    is the same to the eye."""
    colors = list(colors)
    n = len(colors)
    # N: as many as given, or n_colors when larger (a Colormap Studio
    # colormap is always 256, render/levels.make_cmap).
    big = max(2, n, int(n_colors or 0))
    stops = anchor_stops(colors, tol)
    if len(stops) == n:
        return f"{module}.LinearSegmentedColormap.from_list({name!r}, {colors!r}, N={big})"
    items = [f"({round(i / (n - 1), 4)!r}, {colors[i]!r})" for i in stops]
    rows = [", ".join(items[k:k + 4]) for k in range(0, len(items), 4)]
    pairs = rows[0] if len(rows) == 1 else "\n        " + ",\n        ".join(rows) + "\n    "
    return (f"{module}.LinearSegmentedColormap.from_list({name!r}, [{pairs}], "
            f"N={big})")


# ---------------------------------------------------------------------------
# The story first
# ---------------------------------------------------------------------------
HELPERS_NOTE = ("# --- The helpers main() uses, below: reading the data and drawing the "
                "map ---")


def main_first(text: str) -> str:
    """def main() moved up to just after the imports (and the statements
    among them, such as a warnings filter), with a note before the helpers
    that follow it. Python defines every function before main() runs (at the
    end of the file), so the order doesn't change what the script does."""
    try:
        parts = _statements(text)
    except SyntaxError:
        return text
    lines = text.splitlines()
    mains = [(f, e) for node, f, e in parts if isinstance(node, ast.FunctionDef)
             and node.name == "main"]
    if not mains:
        return text
    m_first, m_end = mains[0]
    # Where the imports and set-up end: the first definition or constant.
    insert = None
    for node, first, _end in parts:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, ast.Expr):         # the docstring, or a call such as a filter
            continue
        insert = first
        break
    if insert is None or insert >= m_first:
        return text
    block = lines[m_first:m_end + 1]
    rest = lines[:m_first] + lines[m_end + 1:]
    head, tail = rest[:insert], rest[insert:]
    while head and not head[-1].strip():
        head.pop()
    while tail and not tail[0].strip():
        tail.pop(0)
    new = head + ["", ""] + block + ["", "", HELPERS_NOTE] + tail
    out = "\n".join(new) + ("\n" if text.endswith("\n") else "")
    return _squeeze_blank_lines(out)


def pep8_spacing(text: str) -> str:
    """Two blank lines before each top-level function or class (with the
    comment lines right above it), as PEP 8 asks: the parts of a script
    come from several places, each with its own spacing."""
    try:
        parts = _statements(text)
    except SyntaxError:
        return text
    lines = text.splitlines()
    for node, first, _end in reversed(parts):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        k = first
        while k > 0 and not lines[k - 1].strip():
            k -= 1
        if k == 0:
            continue
        lines[k:first] = ["", ""]
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def tidy(text: str) -> str:
    """A whole script made shorter and easier to read (see the module)."""
    text = prune_unused(text)
    text = simplify_locators(text)
    text = main_first(text)
    return pep8_spacing(text)
