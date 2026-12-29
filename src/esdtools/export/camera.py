"""
camera.py

The movie's camera (Movie › Camera): each frame's view of the map, for a
globe that turns or a flight between views (keyframes). A view is the part
of the map state that says where the map looks: its projection, the
projection's centre and other numbers (params), the zoom and the pan (ox,
oy). The rest of the map (coastlines, gridlines, colors) is the same in
every frame. No Qt.

    spin(state, n, turns=1.0, westward=False, globe=False) -> [state] * n
    flight(state, keys, n, ease=True) -> [state] * n
    view_of(state) -> {"projection", "params", "zoom", "ox", "oy"}
    as_globe(state) -> the state on an Orthographic globe, centred where it was

Between two keyframes every number moves smoothly: a longitude the short
way round (from 170°E to 170°W is 20°, not 340°), the zoom by equal ratios
(2× to 8× passes 4× half way: zooming in feels even), the rest in equal
steps; with `ease` each move starts and stops gently (smoothstep). Keyframes
must share a projection (a map can't turn from one into another); one with
another projection is left out, and why_not() says so.
"""
from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: The view's keys in a map state (Projection Studio's).
VIEW_KEYS = ("projection", "params", "zoom", "ox", "oy")
#: The globe a spin turns, when the map isn't one already (as_globe).
GLOBE = "Orthographic"
#: Projections that show a turning globe as it is (no need for as_globe).
GLOBES = ("Orthographic", "NearsidePerspective", "Geostationary")


def _spec(projection: str):
    try:
        from esdtools.core import map_bridge as mb
        pj, _cg = mb.load()
        return pj.SPEC_BY_KEY.get(projection)
    except Exception:                          # noqa: BLE001 - (no Projection Studio)
        return None


def _lon_key(projection: str) -> str:
    """The projection's centre longitude's name ("central_longitude")."""
    spec = _spec(projection)
    return (getattr(spec, "lon", None) or "central_longitude") if spec is not None \
        else "central_longitude"


def _lat_key(projection: str) -> Optional[str]:
    spec = _spec(projection)
    return getattr(spec, "lat", None) if spec is not None else "central_latitude"


def wrap(lon: float) -> float:
    """A longitude in -180..180."""
    return ((float(lon) + 180.0) % 360.0) - 180.0


def view_of(state: Dict[str, Any]) -> Dict[str, Any]:
    return {k: copy.deepcopy(state.get(k)) for k in VIEW_KEYS}


def with_view(state: Dict[str, Any], view: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(state)
    for k in VIEW_KEYS:
        if k in view:
            out[k] = copy.deepcopy(view[k])
    out["region"] = None                       # (a region's name no longer says the view)
    return out


def center_of(state: Dict[str, Any]) -> Tuple[float, float]:
    """(longitude, latitude) the map looks at: its projection's centre, or
    the middle of its view when it is panned (as near as can be told)."""
    try:
        from esdtools.core import map_bridge as mb
        pj, _cg = mb.load()
        crs = pj.build_cached(state["projection"], state.get("params") or {})
        x0, x1, y0, y1 = pj.view_limits(crs, float(state.get("zoom") or 1.0),
                                        float(state.get("ox") or 0.0),
                                        float(state.get("oy") or 0.0))
        at = pj.lonlat_at(crs, (x0 + x1) / 2.0, (y0 + y1) / 2.0)
        if at is not None:
            return float(at[0]), float(at[1])
    except Exception:                          # noqa: BLE001 - from its params then
        pass
    p = state.get("params") or {}
    lat = _lat_key(state.get("projection") or "")
    return (float(p.get(_lon_key(state.get("projection") or ""), 0.0) or 0.0),
            float(p.get(lat, 0.0) or 0.0) if lat else 0.0)


def as_globe(state: Dict[str, Any], tilt: Optional[float] = None) -> Dict[str, Any]:
    """The map on an Orthographic globe, centred where it looked (its latitude
    `tilt`, if given: 20° shows the northern mid-latitudes and the tropics),
    the whole globe in view."""
    lon, lat = center_of(state)
    lat = float(tilt) if tilt is not None else max(-60.0, min(60.0, lat))
    out = copy.deepcopy(state)
    out.update(projection=GLOBE, params={"central_longitude": wrap(lon),
                                         "central_latitude": lat},
               zoom=1.0, ox=0.0, oy=0.0, region=None)
    return out


def spin(state: Dict[str, Any], n: int, turns: float = 1.0, westward: bool = False,
         globe: bool = False) -> List[Dict[str, Any]]:
    """`n` frames of the map turning `turns` times round. As the Earth turns
    (west to east, the default) the land moves to the right, so the centre
    longitude steps west each frame; `westward` the other way. `globe`: on an
    Orthographic globe first (as_globe), when it isn't one already."""
    base = as_globe(state) if globe and state.get("projection") not in GLOBES else \
        copy.deepcopy(state)
    key = _lon_key(base.get("projection") or "")
    params = dict(base.get("params") or {})
    lon0 = float(params.get(key, 0.0) or 0.0)
    n = max(1, int(n))
    # The Earth turns eastward: what is seen moves to the right, so the
    # centre longitude steps west (down). A loop: the last frame is one step
    # short of the first, so the movie repeats without a jump.
    sign = 1.0 if westward else -1.0
    out = []
    for i in range(n):
        s = copy.deepcopy(base)
        s["params"] = dict(params, **{key: wrap(lon0 + sign * 360.0 * turns * i / n)})
        s["region"] = None
        out.append(s)
    return out


def why_not(state: Dict[str, Any], keys: Sequence[Tuple[int, Dict[str, Any]]]) -> str:
    """Why some keyframes are left out ("" when all of them are used)."""
    proj = (keys[0][1].get("projection") if keys else None) or state.get("projection")
    other = sorted({k[1].get("projection") for k in keys if k[1].get("projection") != proj})
    if other:
        return (f"Keyframes in another projection than the first ({proj}) are left out: "
                + ", ".join(str(o) for o in other) + ". A map can't turn into another "
                "projection.")
    return ""


def _smooth(t: float) -> float:
    return t * t * (3.0 - 2.0 * t)


def _between(a: Dict[str, Any], b: Dict[str, Any], t: float) -> Dict[str, Any]:
    """The view a share `t` of the way from `a` to `b`."""
    proj = a.get("projection")
    lon = _lon_key(proj or "")
    pa, pb = dict(a.get("params") or {}), dict(b.get("params") or {})
    params = dict(pa)
    for k in set(pa) | set(pb):
        va, vb = pa.get(k, pb.get(k)), pb.get(k, pa.get(k))
        if isinstance(va, bool) or isinstance(vb, bool):
            params[k] = va if t < 0.5 else vb
        elif isinstance(va, (int, float)) and isinstance(vb, (int, float)):
            if k == lon or "longitude" in k:
                d = wrap(float(vb) - float(va))           # (the short way round)
                params[k] = wrap(float(va) + d * t)
            else:
                params[k] = float(va) + (float(vb) - float(va)) * t
        else:
            params[k] = va if t < 0.5 else vb
    za, zb = float(a.get("zoom") or 1.0), float(b.get("zoom") or 1.0)
    zoom = za * (zb / za) ** t if za > 0 and zb > 0 else za + (zb - za) * t
    return {"projection": proj, "params": params, "zoom": zoom,
            "ox": float(a.get("ox") or 0.0) + (float(b.get("ox") or 0.0)
                                               - float(a.get("ox") or 0.0)) * t,
            "oy": float(a.get("oy") or 0.0) + (float(b.get("oy") or 0.0)
                                               - float(a.get("oy") or 0.0)) * t}


def flight(state: Dict[str, Any], keys: Sequence[Tuple[int, Dict[str, Any]]], n: int,
           ease: bool = True) -> List[Dict[str, Any]]:
    """`n` frames flying between the keyframes `keys` ((frame, view), the
    frame counted from 0): before the first and after the last the view
    holds; keyframes in another projection than the first are left out."""
    n = max(1, int(n))
    if not keys:
        return [copy.deepcopy(state) for _ in range(n)]
    proj = keys[0][1].get("projection")
    use = sorted(((max(0, min(n - 1, int(f))), v) for f, v in keys
                  if v.get("projection") == proj), key=lambda kv: kv[0])
    out = []
    for i in range(n):
        if i <= use[0][0]:
            view = use[0][1]
        elif i >= use[-1][0]:
            view = use[-1][1]
        else:
            j = max(k for k in range(len(use)) if use[k][0] <= i)
            (fa, va), (fb, vb) = use[j], use[j + 1]
            t = (i - fa) / max(1, fb - fa)
            view = _between(va, vb, _smooth(t) if ease else t)
        out.append(with_view(state, view))
    return out


def describe(view: Dict[str, Any]) -> str:
    """A keyframe in a few words: "Orthographic · 30°E, 20°N · 2.0×"."""
    proj = str(view.get("projection") or "")
    p = view.get("params") or {}
    lon = p.get(_lon_key(proj))
    lat_key = _lat_key(proj)
    lat = p.get(lat_key) if lat_key else None
    where = []
    if isinstance(lon, (int, float)):
        where.append(f"{abs(lon):.0f}°{'E' if lon >= 0 else 'W'}")
    if isinstance(lat, (int, float)):
        where.append(f"{abs(lat):.0f}°{'N' if lat >= 0 else 'S'}")
    zoom = float(view.get("zoom") or 1.0)
    return "  ·  ".join(x for x in (proj, ", ".join(where), f"{zoom:.1f}×") if x)


def is_close(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Two views the same, to the eye."""
    if a.get("projection") != b.get("projection"):
        return False
    pa, pb = a.get("params") or {}, b.get("params") or {}
    for k in set(pa) | set(pb):
        va, vb = pa.get(k), pb.get(k)
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
            if abs(wrap(va - vb) if "longitude" in k else va - vb) > 1e-6:
                return False
        elif va != vb:
            return False
    return all(math.isclose(float(a.get(k) or 0.0), float(b.get(k) or 0.0),
                            rel_tol=1e-6, abs_tol=1e-9) for k in ("zoom", "ox", "oy"))
