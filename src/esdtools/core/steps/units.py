"""
units.py

Step: units, scale and offset. Convert from the file's units (or ones you
say the data is in, when the file's aren't recognised) to others, e.g.
K -> °C; then any other linear change, value * scale + offset, with a units
label of your choosing. The conversions themselves are in core/units.py.
"""
from __future__ import annotations

from typing import Any, Dict, List

from esdtools.core import units as U
from esdtools.core.steps import CodeContext, Slice, Step, register

DEFAULTS: Dict[str, Any] = {
    "unit_from": "",        # "" = as the file says; or a units key (units.UNITS)
    "unit_to": "",          # "" = no conversion; or a units key
    "density": U.WATER_DENSITY,   # for volume <-> mass transport
    "scale": 1.0,
    "offset": 0.0,
    "units_label": "",      # after scale/offset: "" keeps the units as they are
}


def active(p: Dict[str, Any]) -> bool:
    return bool(p["unit_to"] or p["scale"] != 1.0 or p["offset"] != 0.0 or p["units_label"])


def apply(s: Slice, p: Dict[str, Any]) -> None:
    from esdtools.core import preprocess as P
    scale, offset, label, problem = P.unit_map(s.file_units, p, s.quantity_hint)
    s.scale, s.offset, s.label = scale, offset, label
    s.note(problem)
    if (scale, offset) != (1.0, 0.0):
        s.z = s.z * scale + offset
        s.done.append(f"in {label}" if label != s.file_units else "rescaled")


def code(c: CodeContext, _p: Dict[str, Any]) -> List[str]:
    if (c.scale, c.offset) == (1.0, 0.0):
        return []
    return [f"    {t} = {c.affine(t, c.scale, c.offset)}   # -> {c.label}" for t in c.targets]


register(Step(
    key="units", title="Units", card="units", stage="values", order=10,
    defaults=DEFAULTS,
    description="Convert the data to other units (K ↔ °C, cm/s ↔ m/s, g/g ↔ g/kg, "
                "Sv ↔ kg/s, m/s ↔ mm/day …), then any other change of the form "
                "value × scale + offset, with a units label of your choosing.",
    active=active, apply=apply, code=code))
