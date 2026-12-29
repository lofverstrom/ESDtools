"""
caption.py

A caption for the figure on the Plot page (Export ▾ › A caption for the
figure…): what each layer shows, from which file and when, what was done to
it (units, time means, the anomaly with its base period and weights), what
the significance dots mean, the map's projection, and the citation. Plain
sentences, to paste under the figure and edit.

    caption(layers, specs, store, projection="") -> str
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Sequence

#: How each kind of layer is drawn, as the caption names it.
ROLES = {"filled": "Colors", "gridded": "Colors", "contour": "Contours",
         "vector": "Arrows", "line": "The line"}


def _anomaly_details(spec, store) -> str:
    """'base period 1981–2010, each step weighted by its length' for an
    anomaly in time, else ''."""
    from esdtools.core import preprocess, slicing
    p = preprocess.settings(spec.processing)
    if p.get("anomaly") not in ("time", "monthly", "seasonal"):
        return ""
    try:
        info = store.open(spec.path)
        var = info.variables[spec.variable]
        n = var.size_of(var.time_dim)
        a, b = slicing.base_period(p, n, "anom_start", "anom_stop")
        span = slicing._years(info, var, a, b)
    except Exception:                          # noqa: BLE001 - said without it
        span = ""
    weights = ("each step weighted by its length"
               if (p.get("anom_weights") or "length") == "length"
               else "every step weighted the same")
    return ", ".join(x for x in (f"base period {span}" if span else "", weights) if x)


def _sentence(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    text = text[0].upper() + text[1:]
    return text if text.endswith((".", "!", "?")) else text + "."


def _significance(d) -> str:
    sig = getattr(d, "sig", None)
    s = getattr(d, "settings", {}) or {}
    if sig is None or not s.get("sig_show", True):
        return ""
    conf = int(round((1.0 - sig.alpha) * 100))
    where = "is not" if s.get("sig_mark") == "not" else "is"
    test = sig.words.split("; ")[0]
    test = test[0].lower() + test[1:] if test.startswith("T-") else test
    return (f"Dots mark where the anomaly {where} statistically significant at "
            f"{conf}% confidence, by {test}"
            + (", with the false discovery rate held at "
               f"{int(round(sig.alpha * 100))}% (Wilks 2016)" if sig.fdr else ""))


def layer_sentence(d, spec, store) -> str:
    """One layer: 'Colors show near-surface air temperature [K] (tas in
    file.nc), 2001-01-15; in degC, anomaly from the monthly climatology
    (base period 1981–2010, each step weighted by its length).'"""
    role = ROLES.get(getattr(d, "kind", ""), "The layer")
    what = (getattr(d, "long_name", "") or getattr(d, "variable", "")
            or getattr(spec, "variable", "") or "the data")
    units = getattr(d, "units", "")
    var = getattr(d, "variable", "") or getattr(spec, "variable", "")
    if getattr(d, "kind", "") == "vector" and getattr(spec, "v_variable", ""):
        var = f"{spec.variable} and {spec.v_variable}"
    where = os.path.basename(getattr(spec, "path", "") or "")
    source = f"{var} in {where}" if where else var
    text = f"{role} {'show' if role != 'The line' else 'shows'} {what}"
    if units:
        from esdtools.core.unit_text import wrapped
        text += f" {wrapped(units)}"
    if source:
        text += f" ({source})"
    when = getattr(d, "when", "")
    if when:
        text += f", {when}"
    done = getattr(d, "done", "")
    details = _anomaly_details(spec, store)
    if done:
        text += f"; {done}" + (f" ({details})" if details else "")
    elif details:
        text += f"; {details}"
    return _sentence(text)


def caption(layers: Sequence[Any], specs: Sequence[Any], store,
            projection: str = "") -> str:
    """The caption for the shown layers (LayerData, in drawing order), each
    with its LayerSpec (specs[d.index]); `projection`: the map's, by name."""
    from esdtools.core import citation as cp
    parts: List[str] = []
    for d in layers:
        spec = specs[d.index] if 0 <= getattr(d, "index", -1) < len(specs) else None
        if spec is None:
            continue
        parts.append(layer_sentence(d, spec, store))
        sig = _significance(d)
        if sig:
            parts.append(_sentence(sig))
    if projection:
        parts.append(_sentence(f"Map: {projection} projection"))
    parts.append(f"Made with {cp.CITED} ({cp.in_text()}).")    # (ESD tools: what is cited)
    return " ".join(p for p in parts if p)


def projection_label(state: Optional[Dict[str, Any]]) -> str:
    """The map's projection by name ('Robinson'), or ''."""
    if not state:
        return ""
    key = state.get("projection", "")
    try:
        from esdtools.core import map_bridge as mb
        for _cat, k, label in mb.projection_names():
            if k == key:
                return label
    except Exception:                          # noqa: BLE001 - no Cartopy: the key
        pass
    return str(key).replace("_", " ")
