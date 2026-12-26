"""
difference.py

A panel minus a reference (core/series.py's difference panels: a run minus
the observations, a season minus the annual mean). No Qt.

    subtract_fields(mine, ref)        (lon, lat, field, ...) minus the
                                      reference's, on the panel's grid
    minus_reference(datas, refs)      a panel's layers (render/layer_data's
                                      LayerData) minus the reference's

The reference is read and worked out exactly as the panel's own layers are
(the same template, its own change), so both are on their own grids. When
the grids are the same the fields are subtracted point by point; when both
are regular latitude-longitude grids of different spacing, the reference is
taken at its nearest point to each of the panel's (as Pre-process > Anomaly
> A field matches a reference on another grid, render/layer_data's
reference_field, whose matching this repeats); otherwise there is no
difference to draw, and the panel says why.

subtract_fields uses numpy only, so the Multi-panel page's Python script
(export/figure_code.py) carries a copy of it.
"""
from __future__ import annotations

import dataclasses
from typing import List, Sequence, Tuple

import numpy as np

#: Kinds of layers a difference is drawn for (the others are shown as they are).
KINDS = ("filled", "gridded", "contour", "vector")


def subtract_fields(mine, ref):
    """(lon, lat, field, ...) minus the reference's (lon, lat, field, ...),
    on mine's grid: the same grid point by point; two regular latitude-
    longitude grids by the reference's nearest point (longitudes compared
    across the date line). Raises ValueError when it can't be done."""
    lon, lat, *fields = mine
    rlon, rlat, *rfields = ref
    if len(fields) != len(rfields):
        raise ValueError("the reference has other fields")
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    rlon, rlat = np.asarray(rlon, float), np.asarray(rlat, float)
    out = []
    for z, rz in zip(fields, rfields, strict=False):
        z, rz = np.asarray(z, float), np.asarray(rz, float)
        if rz.shape == z.shape and rlon.shape == lon.shape and np.allclose(rlon, lon) \
                and rlat.shape == lat.shape and np.allclose(rlat, lat):
            out.append(z - rz)
            continue
        if not (lon.ndim == lat.ndim == rlon.ndim == rlat.ndim == 1 and z.ndim == 2
                and rz.shape == (rlat.size, rlon.size) and z.shape == (lat.size, lon.size)):
            raise ValueError(f"the reference is on another grid ({rz.shape}, the panel's "
                             f"{z.shape}) that can't be matched point by point")
        j = np.array([int(np.argmin(np.abs(rlat - v))) for v in lat])
        i = np.array([int(np.argmin(np.abs((rlon - v + 180.0) % 360.0 - 180.0)))
                      for v in lon])
        out.append(z - rz[np.ix_(j, i)])
    return (lon, lat, *out)


def _fields(d) -> List[str]:
    return ["u", "v"] if d.kind == "vector" else ["z"]


def minus_reference(datas: Sequence, refs: Sequence, label: str = "") -> Tuple[list, List[str]]:
    """The panel's layers with each filled, gridded, contour or arrow layer
    minus the reference's layer at the same place in the list (new
    LayerData: what was read stays as it is). Returns (layers, problems)."""
    by_index = {r.index: r for r in refs}
    out, problems = [], []
    for d in datas:
        r = by_index.get(d.index)
        if d.kind not in KINDS:
            out.append(d)
            continue
        if r is None or r.kind != d.kind:
            problems.append(f"{d.name}: no reference layer to subtract")
            out.append(d)
            continue
        names = _fields(d)
        mine = (d.lon, d.lat, *[getattr(d, n) for n in names])
        theirs = (r.lon, r.lat, *[getattr(r, n) for n in names])
        try:
            got = subtract_fields(mine, theirs)
        except ValueError as exc:
            problems.append(f"{d.name}: no difference drawn: {exc}")
            out.append(d)
            continue
        tag = f"minus {label}" if label else "difference"
        changes = {n: got[2 + k] for k, n in enumerate(names)}
        changes.update(full=None, mesh_cache={}, probe_cache={},
                       steps=", ".join(x for x in (d.steps, tag) if x))
        if d.label and label:
            changes["label"] = f"{d.label} − {label}" if "[" not in d.label else \
                d.label.replace(" [", f" − {label} [", 1)
        out.append(dataclasses.replace(d, **changes))
    return out, problems
