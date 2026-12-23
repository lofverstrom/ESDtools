"""
doc.py

The theme being built (no widgets): its name, its light and dark versions,
which one is being edited, and whether the other follows it. Every change
goes through here, so undo and "keep the other in step" work the same for
the preview, the inspector and the base-color list.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

from esdtools.core import color_math as cm
from esdtools.core import theme_spec as ts
from esdtools.tools.theme_builder.roles import TOKEN_BASE

#: Built-in themes to start from: key -> (name, light spec or None, dark spec or None)
def starting_points() -> Dict[str, Any]:
    from esdtools.ui import theme as T
    out = {"default": ("Plot Studio (light and dark)", ts.LIGHT_DEFAULT, ts.DARK_DEFAULT)}
    for key, (name, _note, spec) in T.THEMES.items():
        if key == "light" or spec is None or key.startswith("user:"):
            continue
        if spec.get("light"):
            out[key] = (name, spec, None)
        else:
            out[key] = (name, None, spec)
    return out


class ThemeDoc:
    MAX_UNDO = 100

    def __init__(self, theme: Optional[Dict[str, Any]] = None):
        self.theme = ts.new_theme() if theme is None else self._clean(theme)
        self.mode = "light"
        #: Changes to one version remake the other (complement), until the
        #: other is edited by hand.
        self.linked = True
        self.path = ""
        self.dirty = False
        self._undo: List[Dict[str, Any]] = []
        self._redo: List[Dict[str, Any]] = []

    @staticmethod
    def _clean(theme: Dict[str, Any]) -> Dict[str, Any]:
        return ts.new_theme(theme.get("name") or "My theme",
                            dict(theme.get("light") or ts.LIGHT_DEFAULT, light=True),
                            dict(theme["dark"], light=False) if theme.get("dark") else None)

    # -- reading ----------------------------------------------------------------
    @property
    def name(self) -> str:
        return self.theme.get("name") or "My theme"

    def spec(self, mode: Optional[str] = None) -> Dict[str, Any]:
        return self.theme[mode or self.mode]

    def other_mode(self) -> str:
        return "dark" if self.mode == "light" else "light"

    def tokens(self, mode: Optional[str] = None) -> Dict[str, str]:
        from esdtools.ui import theme as T
        return T.tokens_for(self.spec(mode))

    def color(self, token: str) -> str:
        return self.tokens().get(token, "#000000")

    def is_override(self, token: str) -> bool:
        return token in (self.spec().get("overrides") or {})

    # -- changing -----------------------------------------------------------------
    def _snapshot(self):
        self._undo.append(copy.deepcopy((self.theme, self.mode, self.linked)))
        del self._undo[:-self.MAX_UNDO]
        self._redo.clear()

    def _changed(self, follow: bool = True):
        self.dirty = True
        if follow and self.linked:
            self.theme[self.other_mode()] = ts.complement(self.spec())

    def set_base(self, key: str, color: str):
        color = cm.norm_hex(color)
        if self.spec().get(key) == color:
            return
        self._snapshot()
        self.spec()[key] = color
        self._changed()

    def set_token(self, token: str, color: str):
        """A color of the palette: a base color, or an override."""
        color = cm.norm_hex(color)
        base = TOKEN_BASE.get(token)
        if base:
            self.set_base(base, color)
            return
        if self.color(token) == color and not self.is_override(token):
            return
        self._snapshot()
        self.spec().setdefault("overrides", {})[token] = color
        self._changed()


    def reset_token(self, token: str):
        if not self.is_override(token):
            return
        self._snapshot()
        del self.spec()["overrides"][token]
        self._changed()

    def reset_all_overrides(self):
        if not self.spec().get("overrides"):
            return
        self._snapshot()
        self.spec()["overrides"] = {}
        self._changed()

    def set_mode(self, mode: str):
        if mode in ("light", "dark"):
            self.mode = mode

    def set_linked(self, on: bool):
        self.linked = bool(on)

    def make_other(self):
        """The other version, guessed afresh from this one."""
        self._snapshot()
        self.theme[self.other_mode()] = ts.complement(self.spec())
        self.dirty = True

    def set_name(self, name: str):
        name = (name or "").strip() or "My theme"
        if name != self.name:
            self._snapshot()
            self.theme["name"] = name
            self.dirty = True

    def start_from(self, key: str):
        """A built-in theme (starting_points) as the starting point."""
        name, light, dark = starting_points()[key]
        self._snapshot()
        light = ts.complete(dict(light, light=True)) if light else None
        dark = ts.complete(dict(dark, light=False)) if dark else None
        self.theme["light"] = light or ts.complement(dark)
        self.theme["dark"] = dark or ts.complement(light)
        self.mode = "light" if light is not None else "dark"
        self.dirty = True

    # -- undo -------------------------------------------------------------------------
    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self, push_redo: bool = True):
        if not self._undo:
            return
        if push_redo:
            self._redo.append(copy.deepcopy((self.theme, self.mode, self.linked)))
        self.theme, self.mode, self.linked = self._undo.pop()
        self.dirty = True

    def redo(self):
        if not self._redo:
            return
        self._undo.append(copy.deepcopy((self.theme, self.mode, self.linked)))
        self.theme, self.mode, self.linked = self._redo.pop()
        self.dirty = True

    # -- files ------------------------------------------------------------------------
    def save(self, path: str) -> str:
        ts.write_theme(path, self.theme)
        self.path, self.dirty = path, False
        return path

    @classmethod
    def load(cls, path: str) -> "ThemeDoc":
        doc = cls(ts.read_theme(path))
        doc.path = path
        doc.linked = False          # a finished theme: its versions were made on purpose
        return doc

    def install(self) -> str:
        """Save among the installed themes (every app's Settings lists it)."""
        path = ts.install(self.theme)
        self.dirty = False
        return path

    def key(self, mode: Optional[str] = None) -> str:
        return ts.theme_key(self.name, mode or self.mode)
