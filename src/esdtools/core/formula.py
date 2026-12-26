"""
formula.py

Formulas: a variable made from a typed expression over a file's variables
(speed = sqrt(u**2 + v**2), tasC = tas - 273.15, prd = pr * 86400), or a
layer made from other layers as the map shows them (A - B). No Qt.

    check(expr, names)          -> Parsed (or FormulaError): the expression
                                   read and checked: only numbers, the
                                   names given, + - * / **, comparisons and
                                   the functions in FUNCTIONS
    evaluate(parsed, values)    -> the result (numpy), values: name -> array
    code(parsed, wrap)          -> the expression as Python for a script,
                                   each name written by wrap(name)
    units_for(parsed, units)    -> (units, how): the result's units, worked
                                   out (see below), and how, in words
    attach(info, name, expr, units)   the formula as a variable of an open
                                   file (a DatasetInfo): read lazily, a
                                   piece at a time, like the file's own

The expression is Python's (ast.parse), written plainly (where, sqrt) or
the numpy way (np.where, np.sqrt, numpy.pi): both mean the same. Conditions
combine with & | ~ (and, or, not), and a chained comparison (0 < x < 4)
means both; each comparison beside & or | goes in brackets, as in numpy:
where((x > 0) & (x < 4), 1, 0). Nothing is run but what is checked
here, a tree of arithmetic on arrays (no attribute access, no calls but the
functions listed, no names but the variables), so a typed formula can't do
anything else. Evaluated with numpy, NaN where an input is missing.

On the Load Data page a variable can be cut by position first, numpy's
way, counting from 0: u[0] (the first step), thk[:, 1:] (all but the first
row), u[1, 1:, :-1], v[::2] (every other). A whole number takes one value
(that dimension is gone), a:b:c a run (b not included; a negative number
counts from the end). A dimension cut shorter is the result's own, named
<result>_<dim> (its coordinate cut alike), so thk[:, 1:] - thk[:, :-1] is a
difference along the rows, on a grid of its own (check(..., pieces=True),
layout()).

Units are worked out two ways:

* one variable changed by a scale and an offset (tas - 273.15, pr * 86400):
  matched against the Pre-process page's conversions (core/units.py), so
  K - 273.15 is °C and kg m-2 s-1 * 86400 is mm/day;
* otherwise by powers of the units' symbols ("m s-1" * "m s-1" is "m2 s-2",
  its sqrt "m s-1"), the way UDUNITS writes them; adding or subtracting
  different units, or a power that isn't whole, leaves them unknown.

The variable is read lazily: a BackendArray whose pieces are worked out from
the same pieces of its inputs, as xarray's own backends read files
("How to add a new backend", BackendArray subclassing:
https://docs.xarray.dev/en/stable/internals/how-to-add-new-backend.html#backendarray-subclassing),
so a long record isn't read whole to show one step.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np


class FormulaError(ValueError):
    """An expression that can't be used, said for the user."""


#: The functions a formula may call: name -> (numpy function, what the units do).
#: Units: "same" (as the first argument), "none" (a pure number), "sqrt",
#: "square", "cbrt", "power" (by a number), "pair" (both arguments alike, the
#: result as them: minimum, maximum, hypot), "where". Every one works on each
#: point by itself (nothing that averages or sums, which would change the shape).
FUNCTIONS: Dict[str, Tuple[str, str]] = {
    "sqrt": ("sqrt", "sqrt"), "abs": ("abs", "same"), "exp": ("exp", "none"),
    "log": ("log", "none"), "log10": ("log10", "none"), "log2": ("log2", "none"),
    "sin": ("sin", "none"), "cos": ("cos", "none"), "tan": ("tan", "none"),
    "arcsin": ("arcsin", "none"), "arccos": ("arccos", "none"),
    "arctan": ("arctan", "none"), "arctan2": ("arctan2", "none"),
    "deg2rad": ("deg2rad", "none"), "rad2deg": ("rad2deg", "none"),
    "sign": ("sign", "none"), "floor": ("floor", "same"), "ceil": ("ceil", "same"),
    "minimum": ("minimum", "pair"), "maximum": ("maximum", "pair"),
    "hypot": ("hypot", "pair"), "where": ("where", "where"),
    # numpy's other point-by-point functions, by their numpy names
    "absolute": ("absolute", "same"), "fabs": ("fabs", "same"),
    "square": ("square", "square"), "cbrt": ("cbrt", "cbrt"), "power": ("power", "power"),
    "exp2": ("exp2", "none"), "expm1": ("expm1", "none"), "log1p": ("log1p", "none"),
    "sinh": ("sinh", "none"), "cosh": ("cosh", "none"), "tanh": ("tanh", "none"),
    "arcsinh": ("arcsinh", "none"), "arccosh": ("arccosh", "none"),
    "arctanh": ("arctanh", "none"), "radians": ("radians", "none"),
    "degrees": ("degrees", "none"),
    "round": ("round", "same"), "rint": ("rint", "same"), "trunc": ("trunc", "same"),
    "clip": ("clip", "same"), "fmin": ("fmin", "pair"), "fmax": ("fmax", "pair"),
    "mod": ("mod", "same"), "fmod": ("fmod", "same"), "remainder": ("remainder", "same"),
    "copysign": ("copysign", "same"), "heaviside": ("heaviside", "none"),
    "nan_to_num": ("nan_to_num", "same"),
    "isnan": ("isnan", "none"), "isfinite": ("isfinite", "none"),
    "isinf": ("isinf", "none"),
    "logical_and": ("logical_and", "none"), "logical_or": ("logical_or", "none"),
    "logical_xor": ("logical_xor", "none"), "logical_not": ("logical_not", "none"),
    "greater": ("greater", "none"), "greater_equal": ("greater_equal", "none"),
    "less": ("less", "none"), "less_equal": ("less_equal", "none"),
    "equal": ("equal", "none"), "not_equal": ("not_equal", "none"),
}
#: How many values each function takes (1 when not listed).
ARITY: Dict[str, int] = {
    "where": 3, "clip": 3, "minimum": 2, "maximum": 2, "hypot": 2, "arctan2": 2,
    "power": 2, "fmin": 2, "fmax": 2, "mod": 2, "fmod": 2, "remainder": 2,
    "copysign": 2, "heaviside": 2, "logical_and": 2, "logical_or": 2, "logical_xor": 2,
    "greater": 2, "greater_equal": 2, "less": 2, "less_equal": 2, "equal": 2,
    "not_equal": 2,
}
#: The functions by kind, for the Formula window's two lists (the kind, then
#: the function): (kind, [(function, what it does)]). Every function is in one.
FUNCTION_GROUPS: List[Tuple[str, List[Tuple[str, str]]]] = [
    ("Powers and roots", [
        ("sqrt", "square root"), ("cbrt", "cube root"), ("square", "x²"),
        ("power", "x to the power y"), ("abs", "size, without its sign"),
        ("absolute", "the same as abs"), ("fabs", "abs, as a decimal number"),
        ("hypot", "√(x² + y²): a vector's length"), ("sign", "−1, 0 or 1"),
        ("copysign", "x with the sign of y")]),
    ("Exponentials and logarithms", [
        ("exp", "eˣ"), ("exp2", "2ˣ"), ("expm1", "eˣ − 1, precise for small x"),
        ("log", "natural logarithm"), ("log10", "base-10 logarithm"),
        ("log2", "base-2 logarithm"), ("log1p", "log(1 + x), precise for small x")]),
    ("Trigonometry", [
        ("sin", "sine (of radians)"), ("cos", "cosine"), ("tan", "tangent"),
        ("arcsin", "inverse sine"), ("arccos", "inverse cosine"),
        ("arctan", "inverse tangent"), ("arctan2", "angle of the point (x, y), written arctan2(y, x)"),
        ("deg2rad", "degrees to radians"), ("rad2deg", "radians to degrees"),
        ("radians", "the same as deg2rad"), ("degrees", "the same as rad2deg")]),
    ("Hyperbolic", [
        ("sinh", "hyperbolic sine"), ("cosh", "hyperbolic cosine"),
        ("tanh", "hyperbolic tangent"), ("arcsinh", "inverse of sinh"),
        ("arccosh", "inverse of cosh"), ("arctanh", "inverse of tanh")]),
    ("Rounding and remainders", [
        ("round", "to the nearest whole number"), ("rint", "the same as round"),
        ("floor", "down to a whole number"), ("ceil", "up to a whole number"),
        ("trunc", "the decimals dropped"), ("mod", "remainder of x / y"),
        ("fmod", "remainder, with x's sign"), ("remainder", "the same as mod")]),
    ("Larger, smaller, limits", [
        ("minimum", "the smaller of two"), ("maximum", "the larger of two"),
        ("fmin", "the smaller, ignoring missing"), ("fmax", "the larger, ignoring missing"),
        ("clip", "kept between a low and a high"), ("heaviside", "step: 0 below 0, 1 above")]),
    ("Missing values and choices", [
        ("where", "where(test, a, b): a where the test holds, else b"),
        ("isnan", "1 where missing"), ("isfinite", "1 where a number"),
        ("isinf", "1 where infinite"), ("nan_to_num", "missing values to 0")]),
    ("Comparisons and logic", [
        ("greater", "x > y"), ("greater_equal", "x ≥ y"), ("less", "x < y"),
        ("less_equal", "x ≤ y"), ("equal", "x = y"), ("not_equal", "x ≠ y"),
        ("logical_and", "both true"), ("logical_or", "either true"),
        ("logical_xor", "just one true"), ("logical_not", "not true")]),
]

#: Names that are numbers.
CONSTANTS = {"pi": np.pi, "nan": np.nan, "e": np.e, "inf": np.inf}
#: What numpy is called in a formula: np.where(…), numpy.sqrt(…), np.pi.
NUMPY_NAMES = ("np", "numpy")

_BINOPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "**",
           ast.Mod: "%", ast.BitAnd: "&", ast.BitOr: "|"}
_CMPOPS = (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq)
#: A name a variable can have to be used in a formula (Python's own rule).
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass
class Piece:
    """An input cut by position: u[1, 1:, :-1]."""
    var: str                       # the variable cut (u)
    key: tuple                     # whole numbers and slices, from the first dimension
    text: str                      # as written: "[1, 1:, :-1]"


@dataclass
class Parsed:
    expr: str                      # as typed (tidied: one line)
    tree: ast.Expression
    names: List[str] = field(default_factory=list)   # the inputs, in order of use
    #: The inputs cut by position: "u[1, 1:, :-1]" (a name in `names`) -> its Piece.
    subs: Dict[str, Piece] = field(default_factory=dict)


def _whole(node, what: str) -> int:
    """A whole number written in brackets (-1 too)."""
    sign = 1
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        sign = -1 if isinstance(node.op, ast.USub) else 1
        node = node.operand
    if isinstance(node, ast.Constant) and isinstance(node.value, int) \
            and not isinstance(node.value, bool):
        return sign * int(node.value)
    raise FormulaError(f"In {what}, the brackets take whole numbers and a:b:c runs "
                       "(counting from 0), e.g. u[0, 1:, :-1]")


def _index_key(node, what: str) -> tuple:
    parts = node.elts if isinstance(node, ast.Tuple) else [node]
    key = []
    for part in parts:
        if isinstance(part, ast.Slice):
            ends = [None if x is None else _whole(x, what)
                    for x in (part.lower, part.upper, part.step)]
            if ends[2] == 0:
                raise FormulaError(f"In {what}, a run's step can't be 0")
            key.append(slice(*ends))
        else:
            key.append(_whole(part, what))
    return tuple(key)


def _slice_text(k) -> str:
    """A key's part as written: 1, 1:, :-1, ::2."""
    if not isinstance(k, slice):
        return str(int(k))
    a = "" if k.start is None else str(k.start)
    b = "" if k.stop is None else str(k.stop)
    return f"{a}:{b}" + ("" if k.step is None else f":{k.step}")


def check(expr: str, names: Sequence[str], pieces: bool = False) -> Parsed:
    """`expr` read and checked against the names it may use (see the module).
    `pieces`: a variable may be cut by position, u[1, 1:, :-1] (the Load
    Data page's formulas); each such is an input of its own (Parsed.subs)."""
    text = " ".join(str(expr or "").split())
    if not text:
        raise FormulaError("Type a formula, e.g. sqrt(u**2 + v**2)")
    text = text.replace("×", "*").replace("−", "-").replace("÷", "/").replace("^", "**")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        where = f" (at character {exc.offset})" if exc.offset else ""
        raise FormulaError(f"Can't read the formula{where}: check the brackets and "
                           "the signs between the names") from None
    tree = _plain(tree)
    allowed = set(names)
    used: List[str] = []
    subs: Dict[str, Piece] = {}

    class Cut(ast.NodeTransformer):
        def visit_Subscript(self, node):
            what = ast.unparse(node)
            if not pieces:
                raise FormulaError("Cutting a variable by position (u[0, 1:]) is for "
                                   "formulas on the Load Data page")
            if not isinstance(node.value, ast.Name) or node.value.id not in allowed:
                raise FormulaError(f"Only a variable can be cut by position: {what} "
                                   "(e.g. u[0, 1:, :-1])")
            var = node.value.id
            key = _index_key(node.slice, what)
            text = "[" + ", ".join(_slice_text(k) for k in key) + "]"
            subs[var + text] = Piece(var, key, text)
            return ast.copy_location(ast.Name(id=var + text, ctx=ast.Load()), node)

    tree = ast.fix_missing_locations(Cut().visit(tree))
    allowed |= set(subs)

    def visit(node):
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise FormulaError(f"Only numbers can be written in a formula, not "
                                   f"{node.value!r}")
            return
        if isinstance(node, ast.Name):
            if node.id in allowed:
                if node.id not in used:
                    used.append(node.id)
                return
            if node.id in CONSTANTS:
                return
            if node.id in FUNCTIONS:
                raise FormulaError(f"{node.id} is a function: write {node.id}(…)")
            close = _closest(node.id, allowed)
            raise FormulaError(f"There is no variable called {node.id}"
                               + (f" (did you mean {close}?)" if close else ""))
        if isinstance(node, ast.BinOp):
            if type(node.op) not in _BINOPS:
                raise FormulaError("Use + - * / ** & | and brackets")
            visit(node.left)
            visit(node.right)
            return
        if isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, (ast.USub, ast.UAdd, ast.Invert)):
                raise FormulaError("Only + - and ~ (not) go before a value")
            visit(node.operand)
            return
        if isinstance(node, ast.Compare):
            if len(node.ops) != 1 or not isinstance(node.ops[0], _CMPOPS):
                raise FormulaError("Compare with < <= > >= == !=")
            for side in (node.left, node.comparators[0]):
                if isinstance(side, ast.BinOp) and isinstance(side.op, (ast.BitAnd,
                                                                        ast.BitOr)):
                    raise FormulaError("Put each comparison in brackets beside & and |: "
                                       "(x > 0) & (x < 4)")
            visit(node.left)
            visit(node.comparators[0])
            return
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
                what = f"{node.func.id}(…) isn't one of them" \
                    if isinstance(node.func, ast.Name) else "only these"
                raise FormulaError(f"A formula can use these functions ({what}): "
                                   + ", ".join(sorted(FUNCTIONS)))
            if node.keywords:
                raise FormulaError(f"{node.func.id}(…) takes values only, no name=value")
            want = ARITY.get(node.func.id, 1)
            if len(node.args) != want:
                raise FormulaError(f"{node.func.id}(…) takes {want} value"
                                   + ("s" if want > 1 else ""))
            for a in node.args:
                visit(a)
            return
        raise FormulaError("A formula is numbers, variable names, + - * / ** and "
                           "functions such as sqrt(…)")

    visit(tree)
    if not used:
        raise FormulaError("The formula uses no variable")
    return Parsed(text, tree, used, {n: subs[n] for n in used if n in subs})


class _Plainer(ast.NodeTransformer):
    """A formula as typed, in the few forms the rest of this module reads:
    np.where / numpy.sqrt / np.pi as where, sqrt, pi; a chained comparison
    (0 < x < 4) as (0 < x) & (x < 4); and, or, not as &, |, ~; True and
    False as 1 and 0."""

    def visit_Attribute(self, node):
        if isinstance(node.value, ast.Name) and node.value.id in NUMPY_NAMES:
            if node.attr in FUNCTIONS or node.attr in CONSTANTS:
                return ast.copy_location(ast.Name(id=node.attr, ctx=ast.Load()), node)
            raise FormulaError(f"{node.value.id}.{node.attr} isn't one a formula can use "
                               "(each point on its own: sqrt, where, clip, isnan …)")
        raise FormulaError("Write numpy's functions as np.name(…) or name(…); "
                           "a formula has no other x.y")

    def visit_Constant(self, node):
        if isinstance(node.value, bool):
            return ast.copy_location(ast.Constant(1.0 if node.value else 0.0), node)
        return node

    def visit_Compare(self, node):
        self.generic_visit(node)
        if len(node.ops) == 1:
            return node
        parts, left = [], node.left
        for op, right in zip(node.ops, node.comparators, strict=True):
            parts.append(ast.Compare(left=left, ops=[op], comparators=[right]))
            left = right
        out = parts[0]
        for part in parts[1:]:
            out = ast.BinOp(left=out, op=ast.BitAnd(), right=part)
        return ast.copy_location(out, node)

    def visit_BoolOp(self, node):
        self.generic_visit(node)
        op = ast.BitAnd if isinstance(node.op, ast.And) else ast.BitOr
        out = node.values[0]
        for value in node.values[1:]:
            out = ast.BinOp(left=out, op=op(), right=value)
        return ast.copy_location(out, node)

    def visit_UnaryOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, ast.Not):
            node.op = ast.Invert()
        return node


def _plain(tree: ast.Expression) -> ast.Expression:
    return ast.fix_missing_locations(_Plainer().visit(tree))


def _truth(x) -> np.ndarray:
    """A condition's values as True/False: non-zero is true, missing (NaN) false."""
    a = np.asarray(x)
    if a.dtype == bool:
        return a
    a = np.asarray(a, dtype=float)
    return np.where(np.isnan(a), False, a != 0)


def _closest(name: str, names) -> str:
    import difflib
    hit = difflib.get_close_matches(name, list(names), n=1, cutoff=0.6)
    if hit:
        return hit[0]
    low = {n.lower(): n for n in names}
    return low.get(name.lower(), "")


def evaluate(parsed: Parsed, values: Dict[str, np.ndarray]) -> np.ndarray:
    """The formula worked out on arrays (NaN where an input is missing)."""
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in values:
                return values[node.id]
            return CONSTANTS[node.id]
        if isinstance(node, ast.BinOp):
            a, b = ev(node.left), ev(node.right)
            op = type(node.op)
            if op is ast.Add:
                return a + b
            if op is ast.Sub:
                return a - b
            if op is ast.Mult:
                return a * b
            if op is ast.Div:
                return a / b
            if op is ast.Mod:
                return np.mod(a, b)
            if op is ast.BitAnd:
                return np.logical_and(_truth(a), _truth(b))
            if op is ast.BitOr:
                return np.logical_or(_truth(a), _truth(b))
            return np.power(a, b)
        if isinstance(node, ast.UnaryOp):
            v = ev(node.operand)
            if isinstance(node.op, ast.Invert):
                return np.logical_not(_truth(v))
            return -v if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.Compare):
            a, b = ev(node.left), ev(node.comparators[0])
            op = type(node.ops[0])
            return {ast.Lt: np.less, ast.LtE: np.less_equal, ast.Gt: np.greater,
                    ast.GtE: np.greater_equal, ast.Eq: np.equal,
                    ast.NotEq: np.not_equal}[op](a, b)
        fn = node.func.id
        args = [ev(a) for a in node.args]
        if fn == "where":
            return np.where(_truth(args[0]), args[1], args[2])
        if fn == "abs":
            return np.abs(args[0])
        if fn in ("logical_and", "logical_or", "logical_xor", "logical_not"):
            args = [_truth(a) for a in args]
        return getattr(np, FUNCTIONS[fn][0])(*args)

    with np.errstate(all="ignore"):
        out = ev(parsed.tree)
    if np.ndim(out) == 0 or np.asarray(out).dtype == bool:
        return np.asarray(out, dtype=float)    # (a condition: 1 where true, 0 where not)
    return out


def code(parsed: Parsed, wrap: Callable[[str], str], where: str = "np.where") -> str:
    """The formula as Python: names by wrap(name) (ds['u'], layer letters ...),
    functions as numpy's (np.sqrt ...), where(…) as `where`."""
    class Writer(ast.NodeTransformer):
        def visit_Name(self, node):
            if node.id in parsed.names:
                return ast.copy_location(ast.Name(id=wrap(node.id), ctx=ast.Load()), node)
            if node.id in CONSTANTS:
                return ast.copy_location(ast.Name(id=f"np.{node.id}", ctx=ast.Load()), node)
            return node

        def visit_Call(self, node):
            self.generic_visit(node)
            fn = node.func.id if isinstance(node.func, ast.Name) else ""
            if fn == "where":
                node.func = ast.Name(id=where, ctx=ast.Load())
            elif fn == "abs":
                node.func = ast.Name(id="abs", ctx=ast.Load())
            elif fn in FUNCTIONS:
                node.func = ast.Name(id="np." + FUNCTIONS[fn][0], ctx=ast.Load())
            return node

    import copy
    tree = Writer().visit(copy.deepcopy(parsed.tree))
    return ast.unparse(tree)


# ---------------------------------------------------------------------------
# Units
# ---------------------------------------------------------------------------
_TOKEN = re.compile(r"^([A-Za-z%°_]+?)(?:\^|\*\*)?([+-]?\d+(?:\.\d+)?)?$")


def parse_units(text: str) -> Optional[Dict[str, float]]:
    """"kg m-2 s-1", "m/s", "W/m2", "m**2 s**-2" as {symbol: power}; {} for
    no units ("", "1"); None when it can't be read as a product of powers."""
    t = (text or "").strip()
    if t in ("", "1", "-", "none", "dimensionless"):
        return {}
    parts = t.split("/")
    out: Dict[str, float] = {}
    for i, part in enumerate(parts):
        sign = 1.0 if i == 0 else -1.0
        part = part.replace("(", " ").replace(")", " ")
        for tok in [x for x in re.split(r"(?:\s|\.|·|(?<!\*)\*(?!\*))+", part) if x]:
            m = _TOKEN.match(tok)
            if not m:
                return None
            sym, power = m.group(1), m.group(2)
            if sym.isdigit():
                return None
            out[sym] = out.get(sym, 0.0) + sign * (float(power) if power else 1.0)
    return {k: v for k, v in out.items() if v != 0}


def format_units(powers: Dict[str, float]) -> str:
    """{symbol: power} written the UDUNITS way: "kg m-2 s-1" (positive first)."""
    def one(sym, p):
        p = int(p) if float(p).is_integer() else p
        return sym if p == 1 else f"{sym}{p:g}" if isinstance(p, float) else f"{sym}{p}"
    up = [one(s, p) for s, p in powers.items() if p > 0]
    down = [one(s, p) for s, p in powers.items() if p < 0]
    return " ".join(up + down)


def _affine(parsed: Parsed) -> Optional[Tuple[float, float]]:
    """(scale, offset) when the formula is one variable times a number plus a
    number, else None."""
    if len(parsed.names) != 1:
        return None
    name = parsed.names[0]
    x = np.array([0.0, 1.0, 2.0, -3.5])
    try:
        y = np.asarray(evaluate(parsed, {name: x}), float)
    except Exception:                          # noqa: BLE001 - not a plain formula
        return None
    if y.shape != x.shape or not np.all(np.isfinite(y)):
        return None
    scale, offset = y[1] - y[0], y[0]
    if np.isclose(scale, 0.0):
        return None                            # (a constant: isnan(x), x > x …)
    if not np.allclose(y, scale * x + offset, rtol=1e-9, atol=1e-9):
        return None
    return float(scale), float(offset)


def units_for(parsed: Parsed, units: Dict[str, str], hints: Optional[Dict[str, str]] = None
              ) -> Tuple[str, str]:
    """The result's units and how they were found (see the module): ("", why)
    when they can't be worked out."""
    from esdtools.core import units as U
    hints = hints or {}
    lin = _affine(parsed)
    if lin is not None:
        name = parsed.names[0]
        scale, offset = lin
        src_text = units.get(name, "")
        if np.isclose(scale, 1.0) and np.isclose(offset, 0.0):
            return src_text, f"as {name}"
        src = U.recognise(src_text, hints.get(name, ""))
        if src:
            for dst in U.targets(src):
                conv = U.conversion(src, dst)
                if conv and np.isclose(conv[0], scale, rtol=1e-6) and \
                        np.isclose(conv[1], offset, rtol=1e-6, atol=1e-9):
                    return dst.replace(" precip", ""), f"{name} from {U.label(src)} to " \
                                                      f"{U.label(dst)}"
        if np.isclose(offset, 0.0):
            return src_text, f"as {name}, times {scale:g}"
        if np.isclose(scale, 1.0):
            return src_text, f"as {name}"
        return "", f"{name} changed by a scale and an offset: say the units"

    known = {n: parse_units(units.get(n, "")) for n in parsed.names}
    problem: List[str] = []

    def un(node):
        if isinstance(node, ast.Expression):
            return un(node.body)
        if isinstance(node, ast.Constant):
            return {}
        if isinstance(node, ast.Name):
            if node.id in CONSTANTS:
                return {}
            got = known.get(node.id)
            if got is None:
                problem.append(f"{node.id}'s units ({units.get(node.id, '')!r}) aren't "
                               "a product of powers")
            return got
        if isinstance(node, ast.UnaryOp):
            return {} if isinstance(node.op, ast.Invert) else un(node.operand)
        if isinstance(node, ast.Compare):
            return {}
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitAnd, ast.BitOr)):
            return {}
        if isinstance(node, ast.BinOp):
            a, b = un(node.left), un(node.right)
            op = type(node.op)
            if op in (ast.Add, ast.Sub, ast.Mod):
                if a is None or b is None:
                    return None
                if a == b or not b:
                    return a
                if not a:
                    return b
                problem.append(f"adds {format_units(a)} and {format_units(b)}")
                return None
            if op in (ast.Mult, ast.Div):
                if a is None or b is None:
                    return None
                s = -1.0 if op is ast.Div else 1.0
                out = dict(a)
                for k, v in b.items():
                    out[k] = out.get(k, 0.0) + s * v
                return {k: v for k, v in out.items() if v != 0}
            # A power: by a plain number only.
            if a is None:
                return None
            if not a:
                return {}
            try:
                p = float(ast.literal_eval(node.right))
            except (ValueError, TypeError, SyntaxError):
                problem.append("a power that isn't a number")
                return None
            return {k: v * p for k, v in a.items()}
        fn = node.func.id
        args = [un(x) for x in node.args]
        how = FUNCTIONS[fn][1]
        if how == "none":
            return {}
        if how == "sqrt":
            return None if args[0] is None else {k: v / 2.0 for k, v in args[0].items()}
        if how == "square":
            return None if args[0] is None else {k: v * 2.0 for k, v in args[0].items()}
        if how == "cbrt":
            return None if args[0] is None else {k: v / 3.0 for k, v in args[0].items()}
        if how == "power":
            if args[0] is None:
                return None
            if not args[0]:
                return {}
            try:
                p = float(ast.literal_eval(node.args[1]))
            except (ValueError, TypeError, SyntaxError):
                problem.append("a power that isn't a number")
                return None
            return {k: v * p for k, v in args[0].items()}
        if how == "same":
            return args[0]
        if how == "pair":
            if args[0] is not None and args[1] is not None and args[0] != args[1] \
                    and args[0] and args[1]:
                problem.append(f"{fn} of {format_units(args[0])} and {format_units(args[1])}")
                return None
            return args[0] if args[0] else args[1]
        # where(cond, a, b): as a and b.
        a, b = args[1], args[2]
        if a is not None and b is not None and a != b and a and b:
            problem.append(f"where(…) of {format_units(a)} and {format_units(b)}")
            return None
        return a if a else b

    got = un(parsed.tree)
    if got is None:
        return "", ("units not worked out: " + problem[0]) if problem else \
            "units not worked out"
    if any(not float(v).is_integer() for v in got.values()):
        return "", "units not worked out: a power that isn't whole"
    return format_units(got), "worked out from the inputs' units"


# ---------------------------------------------------------------------------
# A formula as a variable of an open file
# ---------------------------------------------------------------------------
def _is_xarray(ds) -> bool:
    return type(ds).__module__.split(".")[0] == "xarray"


def _spread(arr: np.ndarray, dims: Sequence[str], full: Sequence[str]) -> np.ndarray:
    """`arr` (dimensions `dims`, each one of `full`) laid out on `full`'s
    dimensions: its own put in `full`'s order, a length-1 axis for each it
    lacks, so numpy broadcasts it over them (a land mask (lat, lon) over
    every time step of ice (time, lat, lon))."""
    dims = list(dims)
    order = [d for d in full if d in dims]
    arr = np.transpose(np.asarray(arr), [dims.index(d) for d in order])
    shape = [arr.shape[order.index(d)] if d in order else 1 for d in full]
    return arr.reshape(shape)


def _piece_dims(base, piece: Piece, label: str) -> Tuple[Tuple[str, ...], Tuple[int, ...]]:
    """The dimensions and lengths of `base` (a VarInfo) cut by `piece`."""
    dims, shape = tuple(base.dims), tuple(base.shape or ())
    if len(piece.key) > len(dims):
        raise FormulaError(f"{label}: {piece.var} has {len(dims)} dimension"
                           f"{'s' if len(dims) != 1 else ''} ({', '.join(dims)}), the "
                           f"brackets pick {len(piece.key)}")
    if len(shape) != len(dims):
        raise FormulaError(f"{label}: {piece.var}'s lengths aren't known")
    out_d, out_n = [], []
    for k, (d, n) in enumerate(zip(dims, shape, strict=True)):
        part = piece.key[k] if k < len(piece.key) else slice(None)
        if isinstance(part, slice):
            m = len(range(*part.indices(n)))
            if m == 0:
                raise FormulaError(f"{label} picks nothing along {d} ({n} values: 0 to "
                                   f"{n - 1})")
            out_d.append(d)
            out_n.append(m)
        elif not -n <= part < n:
            raise FormulaError(f"{label}: {part} is beyond {d}'s {n} values (0 to {n - 1}, "
                               f"or -1 to -{n} from the end)")
    return tuple(out_d), tuple(out_n)


def resolve(parsed: Parsed, variables) -> Dict[str, Any]:
    """{input: its VarInfo}: a variable's own, or (cut by position,
    u[1, 1:]) a copy with its dimensions and lengths as cut."""
    import dataclasses
    out: Dict[str, Any] = {}
    for n in parsed.names:
        piece = parsed.subs.get(n)
        if piece is None:
            out[n] = variables[n]
            continue
        base = variables[piece.var]
        dims, shape = _piece_dims(base, piece, n)
        changes: Dict[str, Any] = {"name": n, "dims": dims, "shape": shape}
        for f in ("time_dim", "level_dim", "y_dim", "x_dim"):
            if getattr(base, f, None) is not None and getattr(base, f) not in dims:
                changes[f] = None
        if any(getattr(base, f, None) is not None and changes.get(f, 1) is None
               for f in ("y_dim", "x_dim")):
            changes.update(lat_name=None, lon_name=None)
        changes["extra_dims"] = tuple(d for d in getattr(base, "extra_dims", ()) if d in dims)
        try:
            out[n] = dataclasses.replace(base, **changes)
        except TypeError:                      # (not a VarInfo: a stand-in)
            import types
            out[n] = types.SimpleNamespace(**dict(vars(base), **changes))
    return out


def _full_dims(variables, names: Sequence[str], coords=None
               ) -> Tuple[Tuple[str, ...], Dict[str, Dict[str, str]]]:
    """(the dimensions a formula's result has, {input: {its dim: the
    result's dim}}): those of the input with the most (one with latitudes
    and longitudes first, so the result can be drawn on a map), every other
    input's being among them, or on a grid a little apart (staggered: x0,
    y0 beside x1, y1), put on the result's (core/stagger.py) when `coords`
    (dim -> coordinate values) shows they are. FormulaError if neither."""
    from esdtools.core import stagger

    def pieces_of(ns):
        return {x for x in ns if "[" in x}
    most = max(len(variables[n].dims) for n in names)
    widest = [variables[n] for n in names if len(variables[n].dims) == most]

    def drawable(v) -> int:
        # 2: latitudes and longitudes of their own (2-D, on x1 and y1);
        # 1: its dimensions taken as them; 0: none
        lat = getattr(v, "lat_name", None)
        return 2 if lat and lat not in v.dims else (1 if lat else 0)
    full = max(widest, key=drawable)          # (the first of the best: max keeps it)
    plans: Dict[str, Dict[str, str]] = {}
    for n in names:
        missing = [d for d in variables[n].dims if d not in full.dims]
        if not missing:
            continue
        plan = stagger.pairs(variables[n].dims, coords or {}, full.dims, coords or {}) \
            if coords else None
        if plan and n in pieces_of(names):
            raise FormulaError(f"{n}: a variable cut by position can't also be put on "
                               "another grid (one a little apart)")
        if not plan:
            raise FormulaError(
                f"{n} has dimensions ({', '.join(variables[n].dims)}) and {full.name} "
                f"({', '.join(full.dims)}): a formula's variables need the same ones, or "
                "some of them (a variable without time is used for every time step), or "
                "a grid a little apart (x0, y0 beside x1, y1), put on the other's")
        plans[n] = plan
    # Each dimension as long in every input (one cut by position: u[1:] - u[:-1]).
    lengths: Dict[str, Tuple[str, int]] = {}
    for n in names:
        v = variables[n]
        shape = tuple(getattr(v, "shape", ()) or ())
        if n in plans or len(shape) != len(v.dims):
            continue
        for d, m in zip(v.dims, shape, strict=True):
            first = lengths.setdefault(d, (n, int(m)))
            if first[1] != int(m):
                raise FormulaError(
                    f"{first[0]} and {n} are different lengths along {d} ({first[1]} and "
                    f"{m}): cut them alike, e.g. thk[:, 1:] - thk[:, :-1]")
    return tuple(full.dims), plans


def _dim_length(ds, d: str) -> Optional[int]:
    try:
        sizes = getattr(ds, "sizes", None) or getattr(ds, "dims", None)
        if isinstance(sizes, dict) or hasattr(sizes, "get"):
            n = sizes.get(d)
            if n is not None:
                return int(n)
    except Exception:                          # noqa: BLE001 - from a variable then
        pass
    for v in getattr(ds, "variables", {}).values():
        dims = tuple(getattr(v, "dims", ()))
        if d in dims:
            try:
                return int(np.shape(v)[dims.index(d)]) if hasattr(v, "shape") else None
            except Exception:                  # noqa: BLE001
                return None
    return None


@dataclass
class Layout:
    """How a formula's result is laid out (attach, the exported script)."""
    inputs: Dict[str, Any]         # input -> VarInfo (a cut one's as cut: resolve)
    dims: Tuple[str, ...]          # the result's dimensions, as its inputs name them
    shape: Tuple[int, ...]
    plans: Dict[str, Dict[str, str]]
    biggest: str                   # the input whose dimensions the result has
    #: A dimension cut shorter than the file's -> the result's own name for it.
    renamed: Dict[str, str] = field(default_factory=dict)
    #: ... and the cut that makes its coordinate (the first input cut so).
    cuts: Dict[str, Any] = field(default_factory=dict)

    @property
    def out_dims(self) -> Tuple[str, ...]:
        return tuple(self.renamed.get(d, d) for d in self.dims)


def layout(parsed: Parsed, variables, ds, name: str, coords=None) -> Layout:
    """The result's dimensions (see the module): an input's own, a cut one's
    renamed <name>_<dim> where it is shorter than the file's."""
    inputs = resolve(parsed, variables)
    full, plans = _full_dims(inputs, parsed.names, coords)
    biggest = next(n for n in parsed.names if tuple(inputs[n].dims) == tuple(full))
    shape = tuple(getattr(inputs[biggest], "shape", ()) or ())
    renamed: Dict[str, str] = {}
    cuts: Dict[str, Any] = {}
    if parsed.subs and len(shape) == len(full):
        for d, m in zip(full, shape, strict=True):
            whole = _dim_length(ds, d)
            if whole is None or int(m) == whole:
                continue
            renamed[d] = f"{name}_{d}"
            for n in parsed.names:
                piece = parsed.subs.get(n)
                if piece is None or d not in variables[piece.var].dims:
                    continue
                k = list(variables[piece.var].dims).index(d)
                part = piece.key[k] if k < len(piece.key) else slice(None)
                if isinstance(part, slice) and len(range(*part.indices(whole))) == int(m):
                    cuts[d] = part
                    break
    return Layout(inputs, tuple(full), shape, plans, biggest, renamed, cuts)


def _coords(ds, dims) -> Dict[str, np.ndarray]:
    """dim -> its 1-D coordinate values, for the dims that have them."""
    out = {}
    for d in dims:
        try:
            c = ds[d] if d in getattr(ds, "variables", {}) else None
            v = np.asarray(c.values if c is not None else [], dtype=float)
            if v.ndim == 1 and v.size:
                out[d] = v
        except Exception:                      # noqa: BLE001 - no coordinate: not paired
            continue
    return out


def _on_grid(ds, n: str, piece_of, plan: Dict[str, str], coords) -> Tuple[np.ndarray, list]:
    """Input `n` read whole along its staggered dims and put on the result's
    grid there (core/stagger.py), the other dims as piece_of(dim) says.
    (values, its dims as the result's names)."""
    from esdtools.core import stagger
    v = ds.variables[n] if hasattr(ds, "variables") else ds[n]
    attrs = dict(getattr(v, "attrs", {}) or {})
    nearest = stagger.categorical(getattr(v, "dtype", None), attrs)
    dims = list(v.dims)
    own = tuple(slice(None) if d in plan else piece_of(d) for d in dims)
    piece = np.ma.filled(np.ma.asarray(v[own].values if hasattr(v[own], "values")
                                       else v[own], dtype=float), np.nan)
    kept = [d for d, k in zip(dims, own, strict=False) if not isinstance(k, (int, np.integer))]
    axes = {}
    for d, t in plan.items():
        target = coords[t][piece_of(t)]
        axes[kept.index(d)] = (coords[d], np.atleast_1d(target))
    out = stagger.regrid(piece, axes, nearest=nearest)
    names = [plan.get(d, d) for d in kept]
    for d, t in plan.items():                  # (an index on the result's dim: no axis)
        if isinstance(piece_of(t), (int, np.integer)):
            out = np.take(out, 0, axis=names.index(t))
            names.remove(t)
    return out, names


def _input_variable(ds, parsed: Parsed, n: str):
    """Input `n` as the file's variable, or (cut by position) that variable
    cut: xarray's own positional indexing, still read lazily."""
    piece = parsed.subs.get(n)
    if piece is None:
        return ds.variables[n]
    return ds.variables[piece.var][piece.key]


def _backend_array(ds, parsed: Parsed, dims, shape, dtype, plans=None, coords=None):
    """A lazily read array (xarray's BackendArray, see the module): a piece
    of the formula is worked out from the same piece of each input (an
    input on a staggered grid put on the result's: plans, _on_grid)."""
    from xarray.backends import BackendArray
    from xarray.core import indexing

    plans = plans or {}
    inputs = {n: _input_variable(ds, parsed, n) for n in parsed.names}

    class FormulaArray(BackendArray):
        def __init__(self):
            self.shape = tuple(shape)
            self.dtype = np.dtype(dtype)

        def __getitem__(self, key):
            return indexing.explicit_indexing_adapter(
                key, self.shape, indexing.IndexingSupport.OUTER, self._raw)

        def _raw(self, key: tuple):
            # Outer indexing on each input: the same piece of every one
            # (xarray's Variable indexes each dimension on its own). An input
            # with fewer dimensions (no time, say) takes its part of the key
            # and is spread over the others (_spread).
            key = tuple(key) + (slice(None),) * (len(dims) - len(tuple(key)))
            kept = [d for d, k in zip(dims, key, strict=False) if not isinstance(k, (int, np.integer))]
            vals = {}
            for n, v in inputs.items():
                if n in plans:
                    got, names = _on_grid(ds, n, lambda d: key[list(dims).index(d)],
                                          plans[n], coords)
                    vals[n] = _spread(got, names, kept)
                    continue
                own = tuple(key[list(dims).index(d)] for d in v.dims)
                piece = np.ma.filled(np.ma.asarray(v[own].values, dtype=float), np.nan)
                left = [d for d in v.dims
                        if not isinstance(key[list(dims).index(d)], (int, np.integer))]
                vals[n] = _spread(piece, left, kept)
            out = evaluate(parsed, vals)
            want = tuple(np.broadcast_shapes(*(np.shape(a) for a in vals.values())))
            return np.asarray(np.broadcast_to(out, want), dtype=self.dtype)

    return indexing.LazilyIndexedArray(FormulaArray())


def attach(info, name: str, expr: str, units: Optional[str] = None,
           long_name: str = "") -> Tuple[Parsed, str, str]:
    """The formula `name = expr` as a variable of the open file `info` (a
    DatasetInfo): in its dataset (and the dataset as opened, which a change
    of time axis starts again from), and described in info.variables.
    `units` None: worked out. Returns (parsed, units, how)."""
    from esdtools.core import data_model as dm
    if not NAME_RE.match(name or ""):
        raise FormulaError("A name is letters, digits and _ (not starting with a digit), "
                           "e.g. speed or tas_C")
    if name in CONSTANTS or name in FUNCTIONS:
        raise FormulaError(f"{name} is a function or a number in formulas: pick another name")
    variables = {k: v for k, v in info.variables.items() if k != name}
    usable = [k for k in variables if NAME_RE.match(k)]
    parsed = check(expr, usable, pieces=True)
    # The result has the dimensions of the input with the most; the others
    # are spread over those they lack (a mask without time, over every step),
    # or put on its grid when theirs is a little apart (staggered). A
    # dimension cut shorter (thk[:, 1:]) is the result's own (layout).
    bases = {parsed.subs[n].var if n in parsed.subs else n for n in parsed.names}
    all_dims = {d for n in bases for d in variables[n].dims}
    coords = _coords(info.dataset, all_dims)
    lay = layout(parsed, variables, info.dataset, name, coords)
    full_dims, plans, inputs = lay.dims, lay.plans, lay.inputs
    if units is None:
        hints = {}
        from esdtools.core import units as U
        for n in parsed.names:
            v = inputs[n]
            if U.looks_like_precipitation(v.name, v.long_name, v.standard_name):
                hints[n] = "precipitation"
        units, how = units_for(parsed, {n: inputs[n].units for n in parsed.names}, hints)
    else:
        how = "as typed"
    attrs = {"units": units, "long_name": long_name or f"{name} = {parsed.expr}",
             "formula": parsed.expr}
    if lay.renamed:
        attrs["cut_dims"] = " ".join(lay.renamed.values())
    seen = []
    for ds in (info.raw_dataset, info.dataset):
        if ds is None or any(ds is s for s in seen):
            continue
        seen.append(ds)
        biggest = lay.biggest
        src_name = parsed.subs[biggest].var if biggest in parsed.subs else biggest
        src = ds[src_name]
        coords_attr = (getattr(src, "attrs", {}) or {}).get("coordinates")
        if lay.renamed:
            coords_attr = None                 # (those are the whole grid's)
        a = dict(attrs, **({"coordinates": coords_attr} if coords_attr else {}))
        dtype = np.float32 if all(np.dtype(getattr(ds[n], "dtype", np.float64)) == np.float32
                                  for n in bases) else np.float64
        if plans:
            from esdtools.core import stagger
            a["regridded"] = "; ".join(
                f"{n}: " + stagger.describe(plans[n], stagger.categorical(
                    getattr(ds[n], "dtype", None), dict(getattr(ds[n], "attrs", {}) or {})))
                for n in plans)
        # A cut dimension's coordinate, cut alike, under the result's name for it.
        new_coords = {}
        for d, new in lay.renamed.items():
            if d in getattr(ds, "variables", {}) and d in lay.cuts:
                c = ds.variables[d]
                if tuple(getattr(c, "dims", ())) == (d,):
                    new_coords[new] = (np.asarray(c.values)[lay.cuts[d]],
                                       dict(getattr(c, "attrs", {}) or {}))
        if _is_xarray(ds):
            import xarray as xr
            data = _backend_array(ds, parsed, full_dims, lay.shape, dtype, plans, coords)
            ds[name] = xr.Variable(lay.out_dims, data, a)
            for new, (vals, c_attrs) in new_coords.items():
                ds.coords[new] = xr.Variable((new,), vals, c_attrs)
        else:
            # The stand-in xarray (tests): worked out whole.
            vals = {}
            for n in parsed.names:
                if n in plans:
                    got, names = _on_grid(ds, n, lambda d: slice(None), plans[n], coords)
                    vals[n] = _spread(got, names, full_dims)
                elif n in parsed.subs:
                    piece = parsed.subs[n]
                    raw = np.asarray(ds[piece.var].values, dtype=float)[piece.key]
                    vals[n] = _spread(raw, inputs[n].dims, full_dims)
                else:
                    vals[n] = _spread(np.asarray(ds[n].values, dtype=float), ds[n].dims,
                                      full_dims)
            out = np.broadcast_to(evaluate(parsed, vals), lay.shape)
            new = type(src)(np.asarray(out).astype(dtype), lay.out_dims, a)
            new.coords = {k: v for k, v in (getattr(src, "coords", {}) or {}).items()
                          if k not in lay.renamed}
            new.name = name
            ds.variables[name] = new
            for c_name, (c_vals, c_attrs) in new_coords.items():
                ds.variables[c_name] = type(src)(c_vals, (c_name,), c_attrs)
    info.variables[name] = dm.describe_variable(info.dataset, name)
    return parsed, units, how


def detach(info, name: str) -> None:
    """The formula `name` taken out of the open file `info` again."""
    for ds in (info.raw_dataset, info.dataset):
        if ds is None:
            continue
        try:
            # (and a cut dimension's coordinate it made: layout)
            v = ds.variables.get(name) if hasattr(ds.variables, "get") else None
            cut = str((getattr(v, "attrs", {}) or {}).get("cut_dims", "")).split()
            if _is_xarray(ds):
                if name in ds.variables:
                    del ds[name]
                for c in cut:
                    if c in ds.variables and not any(
                            c in getattr(w, "dims", ()) for w in ds.variables.values()
                            if getattr(w, "dims", ()) != (c,)):
                        del ds[c]
            else:
                ds.variables.pop(name, None)
                for c in cut:
                    ds.variables.pop(c, None)
        except Exception:                      # noqa: BLE001 - already gone
            pass
    info.variables.pop(name, None)


def _inputs(f: dict) -> List[str]:
    try:
        return [x.id for x in ast.walk(ast.parse(_tidy(f.get("expr", "")), mode="eval"))
                if isinstance(x, ast.Name) and x.id not in NUMPY_NAMES]
    except SyntaxError:
        return []


def depends_on(formulas: Dict[str, dict], name: str) -> List[str]:
    """The formulas `name` is made from, directly or through another, and
    `name` itself, in the order they were made (so a script makes them first)."""
    seen: set = set()

    def walk(n):
        if n in seen or n not in formulas:
            return
        seen.add(n)
        for m in _inputs(formulas[n]):
            walk(m)

    walk(name)
    return [n for n in formulas if n in seen]


def has_cycle(formulas: Dict[str, dict], name: str) -> bool:
    """Whether `name` is made, through other formulas, from itself."""
    seen: set = set()
    stack = [m for m in _inputs(formulas.get(name, {})) if m in formulas]
    while stack:
        n = stack.pop()
        if n == name:
            return True
        if n in seen:
            continue
        seen.add(n)
        stack += [m for m in _inputs(formulas[n]) if m in formulas]
    return False


def _tidy(expr: str) -> str:
    text = " ".join(str(expr or "").split())
    return text.replace("×", "*").replace("−", "-").replace("÷", "/").replace("^", "**")
