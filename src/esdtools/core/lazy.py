"""
lazy.py

A module imported only when it is first used, for the modules Plot Studio
needs before its window shows (the command line, the layer list) but whose
heavy imports it doesn't need until later:

    np = lazy.module("numpy")       # nothing imported yet
    np.asarray(x)                   # numpy imported here, on first use

The stand-in is a module object whose attribute lookups import the real
module the first time and then copy its names over, so later lookups cost
what they would on numpy itself. Type hints are text (from __future__ import
annotations), so `np.ndarray` in a signature doesn't import anything.

Borrowed: the idea of importlib.util.LazyLoader
(https://docs.python.org/3/library/importlib.html#importlib.util.LazyLoader),
done here as a plain stand-in so the real module is the one in sys.modules
and nothing about how numpy itself loads changes.
"""
from __future__ import annotations

import importlib
import types


class _Lazy(types.ModuleType):
    def __init__(self, name: str):
        super().__init__(name)
        self.__dict__["_lazy_target"] = name
        self.__dict__["_lazy_loaded"] = False

    def _load(self):
        mod = importlib.import_module(self.__dict__["_lazy_target"])
        if not self.__dict__["_lazy_loaded"]:
            for key, value in vars(mod).items():
                if key not in ("__name__", "__dict__"):
                    self.__dict__.setdefault(key, value)
            self.__dict__["_lazy_loaded"] = True
        return mod

    def __getattr__(self, attr):
        # Only names not copied over yet come here (and dunder lookups).
        return getattr(self._load(), attr)

    def __dir__(self):
        return dir(self._load())

    def __repr__(self):
        state = "loaded" if self.__dict__["_lazy_loaded"] else "not loaded yet"
        return f"<lazy module {self.__dict__['_lazy_target']!r} ({state})>"


def module(name: str) -> types.ModuleType:
    """A stand-in for the module `name`, imported when first used."""
    return _Lazy(name)
