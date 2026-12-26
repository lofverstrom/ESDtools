"""
read_ahead.py

The next time steps, read while the one shown is looked at (or drawn), so
stepping through time or playing doesn't wait for the file. Settings ›
Speed › "Read ahead" switches it off.

    plans(layers, times, delta, steps)
        -> [(keys, layers)]: the layers as they will be `delta`, 2 delta, ...
           steps on (the way the time bar is going), with what each reads.

    ReadAhead: the steps read ahead, kept until they are shown or no longer
    wanted:
        want(plans)            these steps wanted now (others let go); returns
                               the plans still to be read, each one job
        run(keys, layers, ...) (on the worker) read one plan
        has(key) / take(layers, prepared)
                               a step asked for: its data moves into the
                               page's cache
        clear()                all let go (the switch turned off)

Each step is read on its own low-priority job (BackgroundJobs, background=
True): a read the page asks for goes first, and waits at most for the one
step being read ahead at that moment. What is kept is limited to BUDGET_MB.

Data read ahead is the same as data read when asked for (render/layer_data.
prepare_layers, the same keys), so a step taken from here draws exactly as
it would have.
"""
from __future__ import annotations

import copy
import threading
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple

import numpy as np

#: How many steps ahead at most (fewer when they'd take more than BUDGET_MB).
STEPS = 3
#: The most memory the steps read ahead may take (their values; the
#: coordinates are shared with the step shown).
BUDGET_MB = 768

Plan = Tuple[FrozenSet[str], list]


def _key(layer) -> str:
    from esdtools.render import map_render
    return map_render._prepare_key(layer)


def _reads(layer) -> bool:
    """Whether the layer is read from a file (not empty, not made from others)."""
    return not layer.is_empty() and not getattr(layer, "combine", None)


def plans(layers: Sequence[Any], times: Sequence[Any], delta: int, steps: int = STEPS
          ) -> List[Plan]:
    """The layers `delta`, 2 delta, ... `steps` delta steps on, and the keys of
    what each step reads; fewer near the first or last step."""
    from esdtools.core import timeline
    out: List[Plan] = []
    if not delta or not times:
        return out
    for k in range(1, max(0, int(steps)) + 1):
        ahead = copy.deepcopy(list(layers))
        if timeline.apply_delta(ahead, times, k * delta) != k * delta:
            break                                     # past the first or last step
        out.append((frozenset(_key(layer) for layer in ahead if _reads(layer)), ahead))
    return out


def nbytes(data) -> int:
    """The memory a layer's values take (not its coordinates: shared)."""
    total = 0
    for name in ("z", "u", "v", "pvalue"):
        a = getattr(data, name, None)
        if isinstance(a, np.ndarray):
            total += int(a.nbytes)
    return total


class ReadAhead:
    """The steps read ahead (see the module). Thread-safe: `lock` also
    guards the page's cache while it takes from here or is read for a job."""

    def __init__(self, steps: int = STEPS, budget_mb: float = BUDGET_MB):
        self.lock = threading.RLock()
        self.steps = int(steps)
        self.budget = int(budget_mb * 2 ** 20)
        self._have: Dict[str, Any] = {}
        self._wanted: set = set()
        self._queued: set = set()
        #: A step's size, as last read (for the budget).
        self._step_bytes = 0

    # -- what is wanted ---------------------------------------------------------
    def want(self, wanted: Sequence[Plan], prepared: Optional[Dict[str, Any]] = None
             ) -> List[Plan]:
        """These steps are wanted now: anything else read ahead is let go.
        Returns the plans still to be read (not read yet, not queued)."""
        prepared = prepared if prepared is not None else {}
        todo: List[Plan] = []
        with self.lock:
            self._wanted = set().union(*(keys for keys, _layers in wanted)) if wanted else set()
            for key in [k for k in self._have if k not in self._wanted]:
                del self._have[key]
            for keys, layers in wanted:
                if keys in self._queued:
                    continue
                if all(k in self._have or k in prepared for k in keys):
                    continue
                self._queued.add(keys)
                todo.append((keys, layers))
        return todo

    def clear(self):
        """Let everything go (and any job not started yet won't read)."""
        with self.lock:
            self._have.clear()
            self._wanted.clear()
            self._queued.clear()

    # -- reading (the worker) ----------------------------------------------------
    def run(self, keys: FrozenSet[str], layers: list, store, prepared: Dict[str, Any],
            hidden: Optional[Dict[int, Any]] = None, label: str = "read ahead") -> bool:
        """Read one plan (on the worker): its layers that aren't read yet.
        Returns whether anything was read."""
        from esdtools.render import map_render
        try:
            with self.lock:
                if not keys or not keys <= self._wanted:
                    return False                      # not wanted any more
                if all(k in self._have or k in prepared for k in keys):
                    return False
                held = sum(nbytes(d) for d in self._have.values())
                if self._step_bytes and held + self._step_bytes > self.budget:
                    return False                      # no room: read when asked for
                # What's read already (a layer that doesn't move in time, say)
                # isn't read again.
                got = {k: prepared.get(k, self._have.get(k)) for k in keys
                       if k in prepared or k in self._have}
            map_render.prepare_layers(layers, store, got, hidden, title=label)
            with self.lock:
                new = {k: d for k, d in got.items() if k in keys and k in self._wanted}
                size = sum(nbytes(d) for k, d in new.items() if k not in prepared)
                if size:
                    self._step_bytes = size
                for k, d in new.items():
                    if k not in prepared:
                        self._have[k] = d
            return True
        finally:
            with self.lock:
                self._queued.discard(keys)

    # -- a step asked for --------------------------------------------------------
    def has(self, key: str) -> bool:
        with self.lock:
            return key in self._have

    def take(self, layers: Sequence[Any], prepared: Dict[str, Any]) -> int:
        """The data of these layers read ahead moves into `prepared` (the
        page's cache). Returns how many layers."""
        n = 0
        with self.lock:
            for layer in layers:
                key = _key(layer)
                d = self._have.pop(key, None)
                if d is not None and key not in prepared:
                    prepared[key] = d
                    n += 1
        return n

    def held_bytes(self) -> int:
        with self.lock:
            return sum(nbytes(d) for d in self._have.values())

    def __len__(self) -> int:
        with self.lock:
            return len(self._have)
