"""
literals.py

Settings written into a script as plain Python values, readable and
editable: what Climate Analysis's code export (tools/analysis/code_export.py)
and the script using ESD tools (export/esd_code.py) both write.

Borrowed: pprint.pformat (https://docs.python.org/3/library/pprint.html).
"""
from __future__ import annotations

import pprint
from typing import Any


def plain(value: Any) -> Any:
    """Settings as plain Python literals (tuples as lists, numpy numbers as
    numbers, keys as text), so the script can be read and edited."""
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if hasattr(value, "item") and callable(value.item) and not isinstance(value, str):
        try:
            return value.item()
        except Exception:                     # noqa: BLE001 - not a numpy scalar
            return str(value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def literal(value: Any, indent: int = 0, width: int = 88) -> str:
    """`value` as Python source, wrapped to `width`; its lines after the
    first indented by `indent` (the column it starts at)."""
    text = pprint.pformat(plain(value), indent=1, width=max(40, width - indent),
                          sort_dicts=False)
    return text.replace("\n", "\n" + " " * indent)


def doc_words(text: Any) -> str:
    """Words from a file or the user (a layer's name, a variable, its units)
    for inside a docstring of written code: on one line, a double quote made
    a single one and each backslash doubled, so nothing in them can end the
    docstring and become code of its own (a layer named with three double
    quotes and then code, say)."""
    return one_line(text).replace("\\", "\\\\").replace('"', "'")


def one_line(text: Any) -> str:
    """Words for a comment in written code: on one line (a name from a file
    with a line break in it must never start a line of code of its own)."""
    return " ".join(str(text).split())
