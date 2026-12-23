"""
figure_code.py

The Multi-panel page's "Export as Python script…": one standalone, runnable
script that reads the data and draws the whole multi-panel figure with
xarray, matplotlib and Cartopy. No Qt.

How it is made:

  * each panel is exported as the Plot page exports a plot
    (export_code.script), with its drawing in a function panel_a(fig),
    panel_b(fig), ... that draws into the matplotlib SubFigure it is given;
  * the panels' scripts are merged: what they share (imports, helpers such
    as style_colorbar_ticks) is written once, and a name that two panels
    define differently (each panel's map, draw_<projection> and its
    <NAME>_PROJ, its data readers load_layer_1, ...) gets the panel's letter;
  * main() puts each SubFigure where the panel is on the Multi-panel page
    (in the grid, or where it was moved), exactly as render/composer.py
    does: drawn as on the Plot page and made smaller with it
    (render/scaled.py's ScaledSubFigure, copied into the script), adds the
    panel letters and, with one shared colorbar, draws it in its place.

  * a series' members (core/series.py) are one function drawn in a loop:
    their scripts are made one by parametrize(), which keeps the first
    member's code and replaces each value that differs between members
    (a time step, a file, a title, levels) by a look-up in a table of
    values per member; differences and their references are two loops
    (a difference also reads its reference and subtracts it, with
    render/difference.subtract_fields copied into the script).

Borrowed:
  * the layout, one SubFigure per panel on a GridSpec, is matplotlib's own
    pattern: https://matplotlib.org/stable/gallery/subplots_axes_and_figures/subfigures.html
    (as render/composer.py, which this script mirrors);
  * splitting a script into its top-level statements with their exact
    source uses Python's ast module (ast.parse, node.end_lineno and
    ast.get_source_segment), and so does comparing the members' scripts
    (ast.iter_fields, ast.literal_eval, the nodes' line and column
    offsets): https://docs.python.org/3/library/ast.html
  * the members' values are written with pprint.pformat:
    https://docs.python.org/3/library/pprint.html

The project (panels and layout, as a .esdfig holds them) is kept at the end
of the script, in ESDTOOLS_FIGURE: the Multi-panel page's "Open
project…" reads it back. Changes to the code above it are yours, and are
not read back. The script is kept short as the Plot page's is
(export/script_tidy.py: unused helpers and imports out, main() first).
"""
from __future__ import annotations

import ast
import datetime
import inspect
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from esdtools.render import composer as C

#: Names in a panel's own script that are never merged (its plot state).
_DROPPED = {"ESDTOOLS_STATE", "ESDTOOLS_STATE_B64"}


# ---------------------------------------------------------------------------
# Merging the panels' scripts
# ---------------------------------------------------------------------------
def _defined(node: ast.stmt) -> Set[str]:
    """The module-level names a statement defines (imports aside: those are
    kept once by their text)."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {node.name}
    targets: List[ast.expr] = []
    if isinstance(node, ast.Assign):
        targets = list(node.targets)
    elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        targets = [node.target]
    names = set()
    for t in targets:
        for sub in ast.walk(t):
            if isinstance(sub, ast.Name):
                names.add(sub.id)
    return names


def _chunks(text: str) -> List[Tuple[ast.stmt, Set[str], str, str]]:
    """The module's top-level statements: (node, names it defines, its own
    source, its source with the comments and blank lines before it)."""
    tree = ast.parse(text)
    lines = text.splitlines()
    out = []
    prev = 0
    for node in tree.body:
        end = node.end_lineno or node.lineno
        chunk = "\n".join(l for l in lines[prev:end] if not l.startswith("#!"))
        own = ast.get_source_segment(text, node) or chunk
        out.append((node, _defined(node), own, chunk))
        prev = end
    return out


def _kept(node: ast.stmt, names: Set[str]) -> bool:
    """Whether a panel script's statement belongs in the merged script: not
    its docstring, its `from __future__`, nor its own plot state."""
    if isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant) \
            and isinstance(node.value.value, str):
        return False
    if isinstance(node, ast.ImportFrom) and node.module == "__future__":
        return False
    return not (names and names <= _DROPPED)


def _renamed(text: str, renames: Dict[str, str]) -> str:
    if not renames:
        return text
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, sorted(renames, key=len,
                                                                     reverse=True))) + r")\b")
    return pattern.sub(lambda m: renames[m.group(1)], text)


def merge(scripts: Sequence[str], suffixes: Sequence[str]) -> str:
    """The panels' scripts as one module. A statement written the same in two
    scripts is kept once; a name two scripts define differently is renamed
    in the later one, <name>_<suffix>, everywhere in that script (and so is
    any definition that changes because it uses such a name)."""
    defined: Dict[str, str] = {}               # name -> its source, as kept
    seen: Set[str] = set()                     # sources kept with no name (imports...)
    out: List[Tuple[str, str]] = []            # (kind, text)
    for text, suffix in zip(scripts, suffixes, strict=False):
        renames: Dict[str, str] = {}
        while True:
            chunks = _chunks(_renamed(text, renames))
            new = {}
            for node, names, own, _chunk in chunks:
                if not _kept(node, names):
                    continue
                for n in names:
                    if n in defined and defined[n] != own and n not in renames.values():
                        new[n] = f"{n}_{suffix}"
            new = {k: v for k, v in new.items() if k not in renames}
            if not new:
                break
            renames.update(new)
        for node, names, own, chunk in chunks:
            if not _kept(node, names):
                continue
            if names:
                if all(defined.get(n) == own for n in names):
                    continue
                for n in names:
                    defined[n] = own
            else:
                if own in seen:
                    continue
                seen.add(own)
            kind = ("import" if isinstance(node, (ast.Import, ast.ImportFrom)) else
                    "def" if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                               ast.ClassDef)) else "other")
            out.append((kind, chunk.strip("\n")))
    # Imports together; two blank lines round a function or class (PEP 8).
    text = ""
    prev = ""
    for kind, chunk in out:
        if text:
            if kind == "def" or prev == "def":
                text += "\n\n\n"
            elif kind == "import" and prev == "import":
                text += "\n"
            else:
                text += "\n\n"
        text += chunk
        prev = kind
    return text


# ---------------------------------------------------------------------------
# A series as one loop: the members' scripts made into one, with what differs
# ---------------------------------------------------------------------------
#: Calls whose name says little about a value given to them: the name of
#: what they are given to is used instead (levels=np.array([...]) -> "levels").
_PLAIN_CALLS = {"array", "asarray", "dict", "list", "tuple", "float", "int", "str"}


def _is_literal(node: ast.AST) -> bool:
    if not isinstance(node, (ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.Set,
                             ast.UnaryOp)):
        return False
    try:
        ast.literal_eval(node)
        return True
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return False


def _call_name(node: ast.Call) -> str:
    f = node.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _child_hint(node: ast.AST, field: str, inherited: str) -> str:
    """A name for a value, from where it is: a keyword's name, the call it
    is given to, the name it is assigned to."""
    if isinstance(node, ast.keyword) and field == "value" and node.arg:
        return node.arg
    if isinstance(node, ast.Call) and field == "args":
        name = _call_name(node)
        return inherited if (name in _PLAIN_CALLS and inherited) else (name or inherited)
    if isinstance(node, ast.Assign) and field == "value":
        t = node.targets[0]
        if isinstance(t, ast.Name):
            return t.id.lower()
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return node.name
    return inherited


def _shape(node: ast.AST, leaves: list, hint: str = "") -> str:
    """The statement's structure with its literal values left out (each
    leaf literal, with a name for it, put in `leaves`, in order).
    Docstrings don't count (the first member's is kept); an f-string must
    be the same in every member."""
    if isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant) \
            and isinstance(node.value.value, str):
        return "Doc"
    if isinstance(node, ast.JoinedStr):
        return ast.dump(node)
    if _is_literal(node):
        leaves.append((node, hint or "value"))
        return "L"
    parts = [type(node).__name__]
    for field, value in ast.iter_fields(node):
        if isinstance(value, list):
            parts.append(field + "[" + ",".join(
                _shape(v, leaves, _child_hint(node, field, hint)) if isinstance(v, ast.AST)
                else repr(v) for v in value) + "]")
        elif isinstance(value, ast.AST):
            parts.append(field + "=" + _shape(value, leaves, _child_hint(node, field, hint)))
        else:
            parts.append(f"{field}={value!r}")
    return "(" + " ".join(parts) + ")"


def _byte_offsets(text: str) -> List[int]:
    """Where each line starts, in UTF-8 bytes (ast's column offsets are bytes)."""
    out, n = [0], 0
    for line in text.encode("utf-8").splitlines(keepends=True):
        n += len(line)
        out.append(n)
    return out


def _key(hint: str) -> str:
    key = re.sub(r"\W+", "_", hint).strip("_").lower() or "value"
    return key if not key[0].isdigit() else "v_" + key


def parametrize(texts: Sequence[str], holder: str
                ) -> Optional[Tuple[str, List[str], List[Dict[str, Any]]]]:
    """Several members' scripts (the same code but for some values) as one:
    (the first script with each value that differs between them replaced by
    holder['<name>'], the names in order, each member's values by name).
    None when the scripts differ in more than values (then each member is
    written as a panel of its own).

    How: each script is parsed (Python's ast module) and its structure
    compared with its literal values left out; where a literal differs,
    the source of the first script is replaced at that place (ast gives
    each node's position). Values that are the same in every member stay as
    they are. Borrowed: ast.literal_eval, ast.iter_fields, node positions:
    https://docs.python.org/3/library/ast.html"""
    if len(texts) < 2:
        return None
    try:
        trees = [ast.parse(t) for t in texts]
    except SyntaxError:
        return None
    all_leaves, shapes = [], []
    for tree in trees:
        leaves: list = []
        shapes.append(_shape(tree, leaves))
        all_leaves.append(leaves)
    if any(s != shapes[0] for s in shapes[1:]):
        return None
    names: List[str] = []
    values: List[Dict[str, Any]] = [{} for _ in texts]
    taken: Dict[Tuple[str, Tuple[str, ...]], str] = {}
    edits = []                                     # (start, end, name) in bytes of texts[0]
    starts = _byte_offsets(texts[0])
    for pos, (node0, hint) in enumerate(all_leaves[0]):
        got = [ast.literal_eval(leaves[pos][0]) for leaves in all_leaves]
        dumps = tuple(repr(v) for v in got)
        if all(d == dumps[0] for d in dumps[1:]):
            continue
        name = taken.get((hint, dumps))
        if name is None:
            base = _key(hint)
            name, k = base, 2
            while name in names:
                name, k = f"{base}_{k}", k + 1
            taken[(hint, dumps)] = name
            names.append(name)
            for m, v in enumerate(got):
                values[m][name] = v
        a = starts[node0.lineno - 1] + node0.col_offset
        b = starts[node0.end_lineno - 1] + node0.end_col_offset
        edits.append((a, b, name))
    if not edits:
        return None
    data = texts[0].encode("utf-8")
    for a, b, name in sorted(edits, reverse=True):
        data = data[:a] + f"{holder}[{name!r}]".encode("utf-8") + data[b:]
    out = data.decode("utf-8")
    try:
        ast.parse(out)
    except SyntaxError:
        return None
    return out, names, values


def _value_lines(table: str, entries: Sequence[Tuple[str, Dict[str, Any]]]) -> List[str]:
    """TABLE = {member: {name: value, ...}, ...} as source lines."""
    import pprint
    out = [f"{table} = {{"]
    for member, vals in entries:
        out.append(f"    {member!r}: {{")
        for name, v in vals.items():
            text = pprint.pformat(v, width=72, compact=True).replace("\n", "\n" + " " * 12)
            out.append(f"        {name!r}: {text},")
        out.append("    },")
    out.append("}")
    return out


def _slug(name: str, taken: Set[str]) -> str:
    base = re.sub(r"\W+", "_", str(name).lower()).strip("_") or "series"
    if base[0].isdigit():
        base = "s_" + base
    slug, k = base, 2
    while slug in taken:
        slug, k = f"{base}_{k}", k + 1
    taken.add(slug)
    return slug


# ---------------------------------------------------------------------------
# A difference in a script: the reference read too, and subtracted
# ---------------------------------------------------------------------------
def _with_minus(text: str, ref_text: str) -> str:
    """A panel's script that draws its data minus the reference's: the
    reference's readers (load_layer_<k>) added as load_layer_<k>_minus, and
    each reading in the panel's drawing subtracted (subtract_fields, from
    render/difference.py)."""
    found = {}
    for node, names, own, _chunk in _chunks(ref_text):
        if isinstance(node, ast.FunctionDef) and re.fullmatch(r"load_layer_\d+", node.name):
            found[node.name] = re.sub(rf"\bdef {node.name}\(", f"def {node.name}_minus(", own, count=1)
    if not found:
        return text

    def swap(m):
        name = m.group(1)
        return f"= subtract_fields({name}(), {name}_minus())" if name in found else m.group(0)

    text = re.sub(r"= (load_layer_\d+)\(\)\s*$", swap, text, flags=re.M)
    from esdtools.render import difference as D
    helper = inspect.getsource(D.subtract_fields).rstrip("\n")
    return (text.rstrip("\n") + "\n\n\n# --- The reference this panel is a difference from "
            "(Plot Studio's render/difference.py) ---\n" + helper + "\n\n\n"
            + "\n\n\n".join(found.values()) + "\n")


# ---------------------------------------------------------------------------
# The script
# ---------------------------------------------------------------------------
def _fmt(v: float) -> str:
    return repr(round(float(v), 5))


def figure_script(layout: C.Layout, panels: Dict[str, Dict[str, Any]], store,
                  project: Optional[Dict[str, Any]] = None, app_version: str = "",
                  panel_script: Optional[Callable[..., str]] = None,
                  series: Optional[Sequence[Dict[str, Any]]] = None) -> str:
    """The whole script, as text. `project` is what goes in the
    ESDTOOLS_FIGURE block (composer.project_doc). `panel_script`
    replaces export_code.script (for tests). A shared colorbar whose panels'
    colors differ raises composer.ColorsDiffer, as saving the figure does.

    A series' members (core/series.py; `series` gives their names) are drawn
    by one function, called in a loop with what differs between them, when
    their code differs only in values (parametrize); a difference panel
    reads its reference too and subtracts it (_with_minus)."""
    if series is None and project is not None:
        series = project.get("series") or []
    from esdtools.core import data_model as dm
    if panel_script is None:
        from esdtools.export.export_code import script as panel_script

    W, H, items = C.placement(layout, panels)
    shared = layout.colorbars == "shared"
    src = C.source_id(layout, panels) if shared else ""
    filled = [it for it in items if it["kind"] == "panel"]
    if not filled:
        raise ValueError("Put at least one panel in the grid first.")
    texts: List[str] = []
    suffixes: List[str] = []
    bars_by_panel: Dict[str, list] = {}
    # A series' members (two or more in the figure, none changed on its own)
    # are drawn by one function, in a loop (parametrize).
    # Differences and the panels they are differences from are two groups
    # (a difference reads its reference too: its code differs in more than values).
    def group_key(panel: Dict[str, Any]) -> str:
        sid = panel.get("series") or ""
        return f"{sid}|{'minus' if panel.get('minus') else ''}" if sid else ""

    by_series: Dict[str, List[Dict[str, Any]]] = {}
    for it in filled:
        key = group_key(panels[it["pid"]])
        if key:
            by_series.setdefault(key, []).append(it)
    names = {s_.get("id"): s_.get("name", "Series") for s_ in (series or [])}
    slugs: Set[str] = set()
    groups: Dict[str, Dict[str, Any]] = {}
    for key, its in by_series.items():
        sid, minus = key.split("|")
        if len(its) >= 2 and not any(panels[i["pid"]].get("own") for i in its):
            name = names.get(sid) or panels[its[0]["pid"]].get("name", "series").split(" · ")[0]
            slug = _slug(name + (" minus" if minus else ""), slugs)
            groups[key] = {"slug": slug, "fn": f"panel_{slug}", "items": its, "texts": [],
                           "holder": f"{slug.upper()}_MEMBER", "loop": False,
                           "name": name + (" (differences)" if minus else "")}
    for it in filled:
        pid, n, s = it["pid"], it["n"], it["scale"]
        panel = panels[pid]
        if layout.outer_labels:
            panel = C._with_outer_labels(panel, C.outer_sides_at(items, it))
        shown, _problems = C.panel_layers(panel, store)
        if shown and getattr(shown[0], "view", "map") != "map":
            raise ValueError(f"{panel.get('name', 'A panel')} isn't a map: Python scripts are "
                             "written for maps for now (the figure can still be saved as "
                             "PNG, PDF, SVG or JPEG)")
        specs = [dm.LayerSpec.from_dict(d) for d in panel.get("layers") or []]
        tag = C.letter(n, "plain")
        group = groups.get(group_key(panel))
        fn = group["fn"] if group else f"panel_{tag}"
        bars: Optional[list] = [] if shared else None
        # Laid out at the size it stands for (the Plot page's), as in compose.
        text = panel_script(panel.get("map") or {}, specs, shown, panel.get("options") or {},
                            store, {}, it["vw"], it["vh"], app_version, panel_fn=fn,
                            bars_out=bars)
        if panel.get("minus"):
            # A difference: the reference's readers too, and each reading subtracted.
            ref = dict(panel, layers=panel["minus"]["layers"])
            ref.pop("minus", None)
            ref_shown, _p = C.panel_layers(ref, store)
            ref_specs = [dm.LayerSpec.from_dict(d) for d in ref["layers"]]
            text = _with_minus(text, panel_script(ref.get("map") or {}, ref_specs, ref_shown,
                                                  ref.get("options") or {}, store, {}, it["vw"],
                                                  it["vh"], app_version,
                                                  panel_fn=f"reference_{tag}"))
        if bars:
            bars_by_panel.setdefault(pid, bars)
        if group:
            group["texts"].append((it, text))
            continue
        texts.append(text)
        suffixes.append(tag)
    for group in groups.values():
        got = parametrize([t for _it, t in group["texts"]], group["holder"])
        if got is None:
            # More differs than values: each member a function of its own.
            for it, text in group["texts"]:
                tag = C.letter(it["n"], "plain")
                texts.append(re.sub(rf"\b{group['fn']}\b", f"panel_{tag}", text))
                suffixes.append(tag)
            continue
        body, value_names, values = got
        used: Set[str] = set()
        entries = []
        for (it, _t), vals in zip(group["texts"], values, strict=False):
            label = str(panels[it["pid"]].get("name", "")).split(" · ", 1)[-1] or "member"
            if label in used:
                label = f"{label} ({C.letter(it['n'], 'plain')})"
            used.add(label)
            entries.append((label, vals))
            it["_member_name"] = label
        table = f"{group['slug'].upper()}_MEMBERS"
        series_name = group["name"]
        body = (body.rstrip("\n") + "\n\n\n"
                + f"# --- What differs between the members of “{series_name}”: "
                  f"{group['fn']} reads it ---\n"
                + f"# from {group['holder']}, which main() fills from {table} "
                  "before drawing each one.\n"
                + f"{group['holder']}: dict = {{}}\n"
                + "\n".join(_value_lines(table, entries)) + "\n")
        texts.append(body)
        suffixes.append(group["slug"])
        group.update(loop=True, table=table)

    bar = next((it for it in items if it["kind"] == "bar"), None)
    bar_rec: Optional[Dict[str, Any]] = None
    if shared and bar is not None:
        problems = C.check_shared(layout, panels, src, bars_by_panel)
        if problems:
            raise C.ColorsDiffer(problems[0])
        bar_rec = _shared_bar_record(layout, W, H, bar, bars_by_panel[src][0])

    module = merge(texts, suffixes)
    scaled = any(abs(float(it["scale"]) - 1.0) > 1e-9 for it in items)

    out: List[str] = []
    w_ = out.append
    now = datetime.datetime.now()
    w_("#!/usr/bin/env python3")
    w_('"""')
    w_(f"A multi-panel figure: {len(filled)} panel{'s' if len(filled) != 1 else ''}, "
       f"{layout.width_mm:g} mm wide.")
    w_("")
    w_(f"Exported from Plot Studio {app_version} on {now:%Y-%m-%d %H:%M}.")
    w_("Reads the data and draws the figure with xarray, matplotlib and Cartopy. Each")
    w_("panel is drawn by its own function (panel_a, panel_b, ...) into a matplotlib")
    w_("SubFigure placed where it is on the Multi-panel page; main() places them.")
    if any(g["loop"] for g in groups.values()):
        w_("A series' members are drawn by one function, in a loop: what differs between")
        w_("them (a time step, a file, a title...) is in a table of values per member.")
    if scaled:
        w_("A panel is drawn as on Plot Studio's Plot page, then made as small as its")
        w_("place, text and lines with it (add_panel_figure's scale; see ScaledSubFigure).")
    w_("")
    w_("main() places the panels; the functions it uses follow it.")
    if project is not None:
        w_("ESDTOOLS_FIGURE, at the end, is the figure's panels and layout for the")
        w_("Multi-panel page's Open project...; changes to the code are yours, and are")
        w_("not read back into Plot Studio.")
    w_('"""')
    w_("from __future__ import annotations")
    w_("")
    w_(module)
    if bar_rec is not None and bar_rec.get("marks") and "def style_colorbar_ticks(" not in module:
        from esdtools.render import map_render as mr
        w_("")
        w_("")
        w_("# --- Colorbar ticks: direction, size, words, angle, minor ticks ---")
        out.extend(inspect.getsource(mr.style_colorbar_ticks).rstrip("\n").splitlines())
    w_("")
    w_("")
    out.extend(_placing_source(scaled))
    w_("")
    w_("")
    w_("def main():")
    w_(f"    W, H = {_fmt(W)}, {_fmt(H)}   # inches")
    w_("    fig = plt.figure(figsize=(W, H), facecolor='white')")
    mappables: Dict[str, str] = {}
    looped_done: Set[str] = set()
    for it in filled:
        tag = C.letter(it["n"], "plain")
        pid, s = it["pid"], float(it["scale"])
        group = groups.get(group_key(panels[pid]))
        if group is not None and group["loop"]:
            if id(group) in looped_done:
                continue
            looped_done.add(id(group))
            out.extend(_loop_lines(group, panels, layout, shared, src, mappables,
                                   group["name"]))
            continue
        w_("")
        w_(f"    # ({tag}) {' '.join(str(panels[pid].get('name', 'Panel')).split())}")
        w_(f"    sub_{tag} = add_panel_figure(fig, W, H, {_fmt(it['sx'])}, {_fmt(it['sy'])}, "
           f"{_fmt(it['sw'])}, {_fmt(it['sh'])}, scale={_fmt(s)})")
        if shared and pid == src and pid not in mappables:
            mappables[pid] = f"m_{tag}"
            w_(f"    m_{tag} = panel_{tag}(sub_{tag})")
        else:
            w_(f"    panel_{tag}(sub_{tag})")
        w_(f"    sub_{tag}.set_facecolor('none')   # its empty margins may overlap others")
        if layout.letters:
            x, y, ha, va = it["letter"]
            w_(f"    fig.text({_fmt(x)} / W, 1 - {_fmt(y)} / H, "
               f"{C.letter_text(it, panels, layout)!r}, ha={ha!r}, va={va!r}, "
               f"fontsize={_fmt(layout.letter_size)}, fontweight='bold', color='#111111', "
               "zorder=100)")
    if bar_rec is not None:
        from esdtools.export.export_code import colorbar_lines
        w_("")
        w_("    # One colorbar for all the panels (their colors and levels are the same)")
        w_(f"    strip = add_panel_figure(fig, W, H, {_fmt(bar['sx'])}, {_fmt(bar['sy'])}, "
           f"{_fmt(bar['sw'])}, {_fmt(bar['sh'])}, scale={_fmt(bar['scale'])})")
        w_("    strip.set_facecolor('none')")
        out.extend(colorbar_lines(mappables[src], bar_rec, fig="strip"))
    w_("")
    w_("    # fig.savefig('figure.pdf', dpi=300, facecolor=fig.get_facecolor())")
    w_("    plt.show()")
    w_("")
    w_("")
    w_('if __name__ == "__main__":')
    w_("    main()")
    w_("")
    from esdtools.export.script_tidy import tidy
    text = tidy("\n".join(out)).rstrip("\n") + "\n"
    if project is not None:
        # The panels and layout, for Open project…, out of the way at the end.
        text += ("\n\n# --- The figure's panels and layout, for Plot Studio's Open "
                 "project... (not used by the code above) ---\n"
                 + "\n".join(C.figure_block(project)) + "\n")
    return text


def _loop_lines(group: Dict[str, Any], panels, layout: C.Layout, shared: bool, src: str,
                mappables: Dict[str, str], series_name: str) -> List[str]:
    """main()'s loop over a series' members: each placed, its values put in
    the holder, drawn by the series' function, and lettered."""
    out = ["", f"    # Series “{series_name or group['slug']}”: {group['fn']} draws each member, "
               f"with its own values",
           f"    # ({group['table']}) put in {group['holder']} first",
           "    for name, box, scale, letter in ["]
    src_name = ""
    for it in group["items"]:
        letter = None
        if layout.letters:
            x, y, ha, va = it["letter"]
            letter = (round(float(x), 5), round(float(y), 5), ha, va,
                      C.letter_text(it, panels, layout))
        box = tuple(round(float(it[k]), 5) for k in ("sx", "sy", "sw", "sh"))
        out.append(f"            ({it['_member_name']!r}, {box!r}, {_fmt(it['scale'])}, "
                   f"{letter!r}),")
        if shared and it["pid"] == src:
            src_name = it["_member_name"]
            mappables[src] = f"m_{C.letter(it['n'], 'plain')}"
    out += ["    ]:",
            "        sub = add_panel_figure(fig, W, H, *box, scale=scale)",
            f"        {group['holder']}.clear()",
            f"        {group['holder']}.update({group['table']}[name])",
            f"        m = {group['fn']}(sub)",
            "        sub.set_facecolor('none')   # its empty margins may overlap others"]
    if layout.letters:
        out += ["        x, y, ha, va, text = letter",
                "        fig.text(x / W, 1 - y / H, text, ha=ha, va=va, "
                f"fontsize={_fmt(layout.letter_size)}, fontweight='bold', color='#111111', "
                "zorder=100)"]
    if src_name:
        out += [f"        if name == {src_name!r}:   # the shared colorbar's colors",
                f"            {mappables[src]} = m"]
    return out


def _placing_source(scaled: bool) -> List[str]:
    """add_panel_figure(fig, W, H, x, y, w, h, scale) for the script, and,
    when a panel is scaled, render/scaled.py's ScaledSubFigure."""
    from esdtools.render import scaled as SC
    out = ["# --- Placing the panels: a SubFigure in a box (inches from the top left) ---",
           "def place_box(sub, W, H, x, y, w, h):",
           '    """The SubFigure in the box, even partly outside the figure (a panel\'s',
           '    empty margins may stick out): its box relative to the figure."""',
           "    from matplotlib.transforms import Bbox",
           "    sub._redo_transform_rel_fig(bbox=Bbox.from_bounds(x / W, 1 - (y + h) / H, "
           "w / W, h / H))",
           "",
           ""]
    if scaled:
        out += ["# --- A panel drawn as on the Plot page, made smaller like a picture ---",
                "# (Plot Studio's render/scaled.py)"]
        for obj in (SC._ScaledRenderer, SC._root, SC._scaled_class):
            out += inspect.getsource(obj).rstrip("\n").splitlines() + ["", ""]
        out += ["_CLASS = None", "", ""]
        out += inspect.getsource(SC.add_scaled_subfigure).rstrip("\n").splitlines()
        out += ["", ""]
    out += ["def add_panel_figure(fig, W, H, x, y, w, h, scale=1.0):",
            '    """A SubFigure in the box; with scale < 1 its contents are drawn that much',
            '    smaller, text, lines and gaps included."""',
            "    spec = fig.add_gridspec(1, 1)[0, 0]"]
    if scaled:
        out += ["    if abs(scale - 1.0) > 1e-9:",
                "        sub = add_scaled_subfigure(fig, spec, scale)",
                "    else:",
                "        sub = fig.add_subfigure(spec)"]
    else:
        out += ["    sub = fig.add_subfigure(spec)"]
    out += ["    place_box(sub, W, H, x, y, w, h)",
            "    return sub"]
    return out


def _shared_bar_record(layout: C.Layout, W: float, H: float, bar: Dict[str, Any],
                       source_bar) -> Dict[str, Any]:
    """Where and how the shared colorbar is drawn: placed once in a figure of
    the real size, in its own (scaled) SubFigure, as compose does
    (composer.place_shared_bar), and its record read."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(W, H), dpi=100.0)
    FigureCanvasAgg(fig)
    strip = C.add_panel_figure(fig, W, H, bar)
    record: Dict[str, Any] = {}
    import warnings
    with warnings.catch_warnings():
        # The mappable is the panel's, drawn in a figure of its own: only its
        # colors are wanted here.
        warnings.filterwarnings("ignore", message="Adding colorbar to a different Figure")
        C.place_shared_bar(strip, layout, source_bar, record,
                           orientation=C.bar_orientation(layout, bar))
    return record["bar"]
