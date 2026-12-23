"""A plot file from someone else must never run code.

Plot Studio draws the map by generating Python from the map's settings
(maps/codegen.py) and running it, and the advanced script it exports
carries the same code; a .pstudio or script shared by someone else gives
those settings. So every value from a file has to arrive in the code as a
checked number, a checked choice, or a quoted string (repr), never as raw
text. Here every text and every value of a map with everything switched on
is replaced by text built to break out of a string, and the code made from
it is read (never run) for any statement but the expected ones: the marker
name INJECTED must never appear as code.
"""
import ast
import copy

from esdtools.maps import codegen as cg

#: Ways out of a string literal, a comment, an f-string or a line.
PAYLOADS = [
    'x"); INJECTED = 1  #',
    "x'); INJECTED = 1  #",
    'x"""\nINJECTED = 1\n"""',
    "x'''\nINJECTED = 1\n'''",
    "x\nINJECTED = 1\n",
    "x\rINJECTED = 1\r",
    "{INJECTED}",
    "x\\",
    "#\nINJECTED = 1",
    "__import__('os').system('INJECTED')",
]


def _rich_state():
    """A map with as much as possible switched on, every kind of text in it."""
    st = cg.normalize({})
    c = st["content"]
    c.update(coastlines=True, borders=True, lakes=True, rivers=True, gridlines=True,
             labels=True, capitals=True, cities=True, named_cities=True, daynight=True)
    c["city_style"] = dict(c.get("city_style") or {}, names=["Paris", "Oslo"], labels=True)
    c["label_style"] = dict(cg.label_spec(c), place="along", along_lons=[10.0],
                            along_lats=[50.0])
    grid = dict(cg.grid_spec(c))
    grid["marked"] = [{"axis": "lat", "value": 66.56, "on": True, "color": "#C0392B",
                       "width": 1.2, "style": "-", "label": "Arctic Circle"}]
    c["grid"] = grid
    c["shapes"] = [{"kind": "polygon", "points": [[0, 0], [10, 0], [10, 10]],
                    "name": "Box", "label": "A box", "visible": True}]
    c["countries"] = {"mode": "land", "colors": {"FRA": "#FF0000"},
                      "names": {"FRA": "France"}}
    st["name"] = "My map"
    return st


def _poison(value, payload, everything: bool):
    """Every string (or, with `everything`, every value) replaced by `payload`."""
    if isinstance(value, dict):
        return {k: _poison(v, payload, everything) for k, v in value.items()}
    if isinstance(value, list):
        return [_poison(v, payload, everything) for v in value]
    if isinstance(value, str) or (everything and not isinstance(value, (dict, list))):
        return payload
    return value


def _injected(code: str) -> str:
    """'' when the code is safe; else what is wrong."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return f"the code doesn't parse ({exc.msg}, line {exc.lineno}): a string not quoted"
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and "INJECTED" in node.id:
            return f"INJECTED became code (line {node.lineno})"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id == "__import__":
            return f"__import__ became code (line {node.lineno})"
    return ""


def _code_for(state) -> str:
    st = cg.normalize(state)
    return "\n".join(cg.body_lines(st, None, "ax", 0))


def test_the_drawing_code_from_a_hostile_file_is_safe():
    base = _rich_state()
    assert not _injected(_code_for(base)), "the rich map itself is sound"
    problems = []
    for payload in PAYLOADS:
        for everything in (False, True):
            poisoned = _poison(copy.deepcopy(base), payload, everything)
            try:
                code = _code_for(poisoned)
            except (TypeError, ValueError, KeyError):
                # Refusing a broken file is fine; running it is not.
                continue
            wrong = _injected(code)
            if wrong:
                problems.append(f"{payload!r} (every value: {everything}): {wrong}")
    assert not problems, "\n".join(problems)


def test_one_value_at_a_time():
    """Each text of the rich map poisoned on its own (a payload hidden in one
    field, the rest sound): no field lets code through."""
    base = _rich_state()
    paths = []

    def walk(v, path):
        if isinstance(v, dict):
            for k, x in v.items():
                walk(x, path + [k])
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, path + [i])
        else:
            paths.append(path)
    walk(base, [])
    problems = []
    for path in paths:
        for payload in PAYLOADS[:5]:
            st = copy.deepcopy(base)
            node = st
            for k in path[:-1]:
                node = node[k]
            node[path[-1]] = payload
            try:
                code = _code_for(st)
            except (TypeError, ValueError, KeyError):
                continue
            wrong = _injected(code)
            if wrong:
                problems.append(f"{'/'.join(map(str, path))} = {payload!r}: {wrong}")
    assert not problems, "\n".join(problems[:20])


def test_overlays_in_exported_scripts_are_safe():
    """The Overlays tab's items (text, markers with labels, arrows, shapes,
    gridline labels) as the exported scripts write them."""
    from esdtools.render import overlays as ov
    items = [ov.new_item(k, pts, size, [])
             for k, pts, size in (("text", [(0, 0)], ()), ("marker", [(1, 1)], ()),
                                  ("arrow", [(0, 0), (5, 5)], ()),
                                  ("line", [(0, 0), (5, 5)], ()),
                                  ("polygon", [(0, 0), (5, 0), (5, 5)], ()),
                                  ("circle", [(0, 0)], (100.0,)))]
    items.append(ov.grid_label(10.0, 50.0, items))
    items = [ov.normalize(it, i + 1) for i, it in enumerate(items) if it]
    assert not _injected("\n".join(ov.code_lines(items)))
    problems = []
    for payload in PAYLOADS:
        for everything in (False, True):
            poisoned = [_poison(copy.deepcopy(it), payload, everything) for it in items]
            # (the kind and points kept: the item is still one)
            for it, good in zip(poisoned, items, strict=True):
                it["kind"], it["points"] = good["kind"], good["points"]
            clean = [x for x in (ov.normalize(it, i + 1) for i, it in enumerate(poisoned)) if x]
            wrong = _injected("\n".join(ov.code_lines(clean)))
            if wrong:
                problems.append(f"{payload!r} (every value: {everything}): {wrong}")
    assert not problems, "\n".join(problems)


def test_names_in_comments_stay_on_one_line():
    """A layer's name, a variable's, a formula, a file's (all from files) in a
    comment of a written script: on one line, so a line break in one never
    starts a line of code."""
    import os
    import re
    from esdtools.export.literals import one_line
    assert one_line("T2m\nINJECTED = 1\r\n#") == "T2m INJECTED = 1 #"
    root = os.path.join(os.path.dirname(__file__), "..", "src", "esdtools")
    raw = re.compile(r"#[^\"']*\{(spec\.name|d\.name|var\.name|specs\[i\]\.name|parsed\.expr|"
                     r"p\['mask_var'\]|p\.get\('ref_file'\))")
    found = []
    for sub in ("export", os.path.join("core", "steps")):
        folder = os.path.join(root, sub)
        for name in os.listdir(folder):
            if name.endswith(".py"):
                with open(os.path.join(folder, name), encoding="utf-8") as fh:
                    for i, line in enumerate(fh, 1):
                        if raw.search(line) and "one_line" not in line and "split()" not in line:
                            found.append(f"{sub}/{name}:{i}: {line.strip()}")
    assert not found, "\n".join(found)


def test_projection_parameters_are_numbers_or_choices():
    """A projection's parameters from a file: a number (in its kind) or one of
    its choices, else the default; never the text as it was."""
    st = cg.normalize({"projection": "Robinson",
                       "params": {"central_longitude": PAYLOADS[0], "not_a_param": 1}})
    assert st["params"]["central_longitude"] == 0.0
    assert "not_a_param" not in st["params"]
    st = cg.normalize({"projection": "Robinson", "params": {"central_longitude": "30"}})
    assert st["params"]["central_longitude"] == 30.0
    st = cg.normalize({"projection": "Robinson",
                       "params": {"central_longitude": float("nan")}})
    assert st["params"]["central_longitude"] == 0.0
