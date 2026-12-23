"""
plot_held.py

The Plot page's colors and arrows held across time steps (Lock across
time steps): the range and the arrows' scale kept as the steps change.
"""
from __future__ import annotations

import copy
from typing import Dict, Tuple

from esdtools.render import map_render


class HeldPart:
    """PlotPage's held colors and arrows."""

    # -- arrows locked across time steps ("Lock across time steps") -----------
    def _arrows_locked(self, d) -> bool:
        return (d.kind == "vector" and d.vector_style == "quiver"
                and bool(d.settings.get("arrow_hold")) and d.index < len(self._layers))

    def _on_vectors_drawn(self, scales: Dict[int, Dict[str, float]]):
        """(The canvas.) Each arrow layer's scale and reference length as drawn."""
        self._vec_seen.update({int(k): dict(v) for k, v in (scales or {}).items()})
        # Each arrow layer's Scale box shows the scale worked out ("Auto" before).
        for panel in self._panels:
            d = getattr(panel, "data", None)
            if d is not None and hasattr(panel, "show_drawn_scale") and d.index in scales:
                panel.show_drawn_scale(scales[d.index].get("arrow_scale"))

    def _capture_held_vectors(self):
        """Hold the scale and reference length now shown, for each locked
        arrow layer that has none held yet (as _capture_held does colors)."""
        for d in self._data:
            if not self._arrows_locked(d):
                continue
            key = self._held_key(d.index)
            if key in self._held_vec:
                continue
            seen = self._vec_seen.get(d.index) or {}
            if "arrow_scale" not in seen:
                continue                          # not drawn yet: from the next drawing
            held = dict(seen)
            if "key_value" not in held and d.whole is not None and d.whole.u is not None:
                held["key_value"] = float(map_render.nice_key(d.whole.u, d.whole.v))
            for old in [k for k in self._held_vec if k[0] == key[0]]:
                del self._held_vec[old]           # held for other units, variable, ...
            self._held_vec[key] = held

    def _with_held_arrows(self, d):
        """`d` with its held arrow scale and reference length, when locked (a
        Scale or Length typed in stays as typed)."""
        if not self._arrows_locked(d):
            if d.index < len(self._layers):       # unlocked: locked afresh next time
                lid = id(self._layers[d.index])
                for old in [k for k in self._held_vec if k[0] == lid]:
                    del self._held_vec[old]
            return d
        key = self._held_key(d.index)
        if key not in self._held_vec:
            self._capture_held_vectors()          # just switched on: from the step shown
        held = self._held_vec.get(key)
        if not held:
            return d
        updates = {}
        if d.settings.get("arrow_scale") is None and held.get("arrow_scale"):
            updates["arrow_scale"] = held["arrow_scale"]
        if d.settings.get("key_value") is None and held.get("key_value"):
            updates["key_value"] = held["key_value"]
        if not updates:
            return d
        d = copy.copy(d)
        d.settings = dict(d.settings, **updates)
        return d

    def held_vectors(self) -> Dict[int, Dict[str, float]]:
        """The arrow scales and reference lengths held for locked layers, by
        layer position (the Movie page uses them, so a movie matches)."""
        out: Dict[int, Dict[str, float]] = {}
        for d in self._data:
            if self._arrows_locked(d):
                held = self._held_vec.get(self._held_key(d.index))
                if held:
                    out[d.index] = dict(held)
        return out

    def held_ranges(self) -> Dict[int, Tuple[float, float]]:
        """The color ranges to hold, by layer position: those held while
        stepping, else the current step's (for the Movie page)."""
        out: Dict[int, Tuple[float, float]] = {}
        for d in self._data:
            if d.kind not in ("filled", "gridded", "contour") or d.index >= len(self._layers):
                continue
            held = self._held.get(self._held_key(d.index)) if self._hold else None
            if held is None:
                held = self._range_now(d)
            out[d.index] = tuple(held)
        return out

    @staticmethod
    def _range_now(d: map_render.LayerData) -> Tuple[float, float]:
        s = dict(d.settings)
        s.pop("_held_range", None)
        return map_render.value_range(d.whole.z, s)

    def _capture_held(self):
        """With Hold colors on, keep each layer's current color range (once)."""
        if not self._hold:
            return
        for d in self._data:
            if d.kind in ("filled", "gridded", "contour") and d.index < len(self._layers):
                key = self._held_key(d.index)
                if key not in self._held:
                    # A range held for this layer before its pre-processing (units,
                    # anomaly, ...) or variable changed doesn't apply any more.
                    for old in [k for k in self._held if k[0] == key[0]]:
                        del self._held[old]
                    self._held[key] = self._range_now(d)

    def _held_key(self, index: int) -> Tuple[int, str]:
        """Where a layer's held color range is kept: the layer, and what it
        shows apart from the time step (see layer_data.hold_key), so changing
        the units on the Pre-process page lets the colors follow the data."""
        layer = self._layers[index]
        # The range mode too: a range held while the levels were Manual (their
        # first and last level) mustn't keep Auto's levels inside it after.
        mode = str((layer.settings or {}).get("range", "auto"))
        return id(layer), map_render.hold_key(layer) + "|" + mode

    def _on_hold(self, on: bool):
        self._hold = bool(on)
        self._held.clear()                        # on again: from the step shown now
        if on:
            self._capture_held()
        self._push_content()
