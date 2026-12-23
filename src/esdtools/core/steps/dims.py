"""
dims.py

Step: dimensions in other units, e.g. depth in cm shown in m, or pressure in
Pa in hPa (any numeric coordinate: a factor and a units label of your own
when the units aren't a length or pressure); and dimensions flipped, their
values and the data along them in the opposite order, so a Section,
Hovmöller or line plot runs the other way along that axis (a depth stored
bottom first, say); and dimensions cropped to a range of their values (a
Section from 30°S to 60°N and the top 1000 m only). The data's values don't change (data_model.py and
slicing.py read them through preprocess.dim_scale and dim_flipped).
"""
from __future__ import annotations

from typing import Any, Dict

from esdtools.core.steps import Step, register


def active(p: Dict[str, Any]) -> bool:
    return bool(p.get("dim_scale")) or bool(p.get("dim_flip")) or bool(p.get("dim_crop"))


register(Step(
    key="dims", title="Dimension units", card="dims", stage="display", order=10,
    # dim_scale: {dim: {"factor": f, "units": "m"}}; dim_flip: [dim, ...];
    # dim_crop: {dim: [from, to]} in the file's own units (None: no limit)
    defaults={"dim_scale": {}, "dim_flip": [], "dim_crop": {}},
    description="Show a dimension in other units (cm as m, Pa as hPa, or any factor), "
                "flip it (its values and the data along it in the opposite order), or crop "
                "it to a range of its values. "
                "The data's values don't change.",
    active=active))
