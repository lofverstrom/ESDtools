"""
lru.py

A small cache that keeps the newest entries within a memory budget, for the
fields worked out once and asked for again (time means, masks, fields to
subtract, monthly means). No Qt.

    ByteLRU(name, budget_mb, max_items)   get / put / clear / forget_path
    forget_path(path)                     every ByteLRU drops what came from
                                          a file (DatasetStore closes it)
    nbytes(value)                         how much memory a cached value holds

How: an OrderedDict in the order entries were last used; putting one in
drops the oldest until the total size (numpy and xarray objects' nbytes)
fits the budget. A value larger than the whole budget is handed back but not
kept. Thread-safe (the Plot page reads ahead on a thread).

Borrowed: the least-recently-used policy as functools.lru_cache keeps it,
with OrderedDict.move_to_end (https://docs.python.org/3/library/collections.html#ordereddict-examples-and-recipes).
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Any, Dict, Hashable, List

_ALL: List["ByteLRU"] = []


def nbytes(value: Any) -> int:
    """The memory a value holds: an array's nbytes, a DataArray's, the sum
    over a tuple or list, a `.data` attribute's (a slicing.Slice)."""
    if value is None:
        return 0
    n = getattr(value, "nbytes", None)
    if isinstance(n, (int, float)):
        return int(n)
    if isinstance(value, (tuple, list)):
        return sum(nbytes(v) for v in value)
    data = getattr(value, "data", None)
    if data is not None and data is not value:
        return nbytes(data)
    return 0


class ByteLRU:
    """The newest entries within `budget_mb` megabytes (and `max_items`)."""

    def __init__(self, name: str, budget_mb: float, max_items: int = 64):
        self.name = name
        self.budget = int(budget_mb * 1024 * 1024)
        self.max_items = int(max_items)
        self._items: "OrderedDict[Hashable, Any]" = OrderedDict()
        self._sizes: Dict[Hashable, int] = {}
        self._lock = threading.Lock()
        _ALL.append(self)

    def __contains__(self, key) -> bool:
        with self._lock:
            return key in self._items

    def __len__(self) -> int:
        return len(self._items)

    def total(self) -> int:
        return sum(self._sizes.values())

    def get(self, key, default=None):
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
        return default

    def put(self, key, value) -> Any:
        size = nbytes(value)
        with self._lock:
            if key in self._items:
                del self._items[key]
                self._sizes.pop(key, None)
            if size > self.budget:
                return value                  # too big to keep: used once
            self._items[key] = value
            self._sizes[key] = size
            while self._items and (sum(self._sizes.values()) > self.budget
                                   or len(self._items) > self.max_items):
                old, _v = self._items.popitem(last=False)
                self._sizes.pop(old, None)
        return value

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._sizes.clear()

    def forget_path(self, path: str) -> None:
        """Drop the entries whose key names the file `path` (its first item,
        or anywhere in a text key)."""
        if not path:
            return
        target = _normal(path)
        with self._lock:
            for key in list(self._items):
                first = key[0] if isinstance(key, tuple) and key else key
                if (isinstance(first, str) and _normal(first) == target) or \
                        (isinstance(key, str) and (path in key or target in key)):
                    del self._items[key]
                    self._sizes.pop(key, None)


def _normal(path: str) -> str:
    try:
        from esdtools.core.data_model import normalize_path
        return normalize_path(path)
    except Exception:                          # noqa: BLE001 - not a path
        return path


def forget_path(path: str) -> None:
    """Every cache drops what came from `path` (the file was closed)."""
    for cache in list(_ALL):
        cache.forget_path(path)
