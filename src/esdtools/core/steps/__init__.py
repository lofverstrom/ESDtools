"""
steps

The Pre-process page's steps, each registered in one place: its settings
with their "do nothing" values, when it is on, what it does to a layer's
slice, how the change is described, and the lines it adds to an exported
Python script. No Qt in here.

A step is a module in this package that calls `register(Step(...))`; the
package imports every module in it, and any installed package that names a
module under the entry point group "esdtools.steps". preprocess.py
builds its DEFAULTS and runs the steps from this registry, export_code.py
asks each step for its lines, and the Pre-process page resets a card's
steps together. A step without a card of its own on the page gets one
built from its `fields`.

When a step runs is its `stage`:

    read      changes which data is read (time and zonal means: slicing.py)
    values    changes the numbers (units, scale and offset)
    mask      hides points (cutoffs, a region, another variable); what the
              mask steps hide is set to missing once they have all run
    anomaly   takes a mean away (after the masks, so means are over what's left)
    display   changes how the data is labelled, not the data (dimension units)

Within a stage, steps run by `order`.
"""
from __future__ import annotations

import copy
import importlib
import pkgutil
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence

from esdtools.core import lazy

np = lazy.module("numpy")   # imported on first use (core/lazy.py)

STAGES = ("read", "values", "mask", "anomaly", "display")
#: The stages run on a slice by preprocess.apply, in order.
APPLIED = ("values", "mask", "anomaly")
ENTRY_POINT_GROUP = "esdtools.steps"


@dataclass
class Field:
    """One setting on a card built for a step (a step whose card isn't one of
    the page's own)."""
    key: str
    label: str
    kind: str = "number"                  # number | choice | switch | text
    choices: Optional[Dict[str, str]] = None    # value -> label, for "choice"
    tip: str = ""


@dataclass
class Slice:
    """What the steps work on: one 2-D slice and what is known about it.
    Steps change `z`, add to `keep` (True where a point stays), and note
    what they did (`done`) or what went wrong (`problem`, the first one wins)."""
    z: np.ndarray
    lon: Any
    lat: Any
    file_units: str = ""
    quantity_hint: str = ""
    #: The field's mean over time, in the file's units (for the time anomaly).
    time_mean: Optional[np.ndarray] = None
    #: The mask variable's field on the same grid (see map_render.mask_field).
    mask: Optional[np.ndarray] = None
    #: Another layer's filter (Mask › Filter from a layer): True where that
    #: layer's masks keep a point, on the same grid (layer_data.layer_filter).
    layer_keep: Optional[np.ndarray] = None
    #: The file's cell areas, when it has them.
    area: Optional[np.ndarray] = None
    #: A field to subtract (Anomaly: Field), on the same grid, in the
    #: file's units (core/reference.py picks its step).
    reference: Optional[np.ndarray] = None
    #: None: `reference` is as read (it takes this layer's units step too);
    #: else it went through steps of its own and is in these units.
    reference_units: Optional[str] = None
    #: False on a Section or Hovmöller (axes that aren't latitude and longitude).
    spatial: bool = True
    scale: float = 1.0                    # what the values stage did: value * scale + offset
    offset: float = 0.0
    label: str = ""                       # the units after the steps
    keep: Optional[np.ndarray] = None
    done: List[str] = field(default_factory=list)
    problem: str = ""

    def __post_init__(self):
        #: The field's type as read: float32 stays float32 (preprocess.as_field).
        self.dtype = np.asarray(self.z).dtype

    def hide_unless(self, keep: Optional[np.ndarray]) -> None:
        """Keep only where `keep` is True (with what earlier masks kept)."""
        if keep is not None:
            self.keep = keep if self.keep is None else (self.keep & keep)

    def note(self, problem: str) -> None:
        self.problem = self.problem or problem


@dataclass
class CodeContext:
    """What a step needs to write its lines of an exported script: the layer
    (spec, var), the names in the script (`targets`: "z", or "u" and "v"),
    what the values stage did (scale, offset, label), a set to add helper
    names to (`needs`), and export_code's writers (num, affine, open_line)."""
    spec: Any
    var: Any
    store: Any
    targets: List[str]
    vector: bool
    sel_nt: Dict[str, int]
    scale: float
    offset: float
    label: str
    needs: set
    num: Callable[[Any], str]
    affine: Callable[[str, float, float], str]
    open_line: Callable[[str], str]
    mask_selection: Optional[Callable] = None


@dataclass
class Step:
    key: str
    title: str
    #: The Pre-process card it is on (its Reset resets the card's steps together).
    card: str
    stage: str
    order: int
    #: Its settings with their "do nothing" values (keys unique among all steps).
    defaults: Dict[str, Any]
    #: What it does, in a sentence or two (the page and the help show it).
    description: str
    #: Whether it does anything with these settings (p: every step's settings).
    active: Callable[[Dict[str, Any]], bool]
    #: Change the slice (stages values, mask, anomaly).
    apply: Optional[Callable[[Slice, Dict[str, Any]], None]] = None
    #: Its lines in an exported script (indented for the loader function).
    code: Optional[Callable[[CodeContext, Dict[str, Any]], List[str]]] = None
    #: For a card built from its settings.
    fields: Sequence[Field] = ()


_steps: Dict[str, Step] = {}
_version = [0]
_loaded = False
_problems: List[str] = []


def register(step: Step, replace: bool = False) -> Step:
    if step.stage not in STAGES:
        raise ValueError(f"{step.key}: stage must be one of {', '.join(STAGES)}")
    if step.key in _steps and not replace:
        raise ValueError(f"a step called {step.key!r} is registered already")
    taken = {k: s.key for s in _steps.values() if s.key != step.key for k in s.defaults}
    clash = [k for k in step.defaults if k in taken]
    if clash:
        raise ValueError(f"{step.key}: the setting {clash[0]!r} belongs to {taken[clash[0]]}")
    _steps[step.key] = step
    _version[0] += 1
    return step


def unregister(key: str) -> None:
    if _steps.pop(key, None) is not None:
        _version[0] += 1


def version() -> int:
    """Changes whenever a step is added or removed (after load())."""
    load()
    return _version[0]


def load() -> List[str]:
    """Import every step module (once). Returns what couldn't be loaded."""
    global _loaded
    if _loaded:
        return list(_problems)
    _loaded = True
    for m in pkgutil.iter_modules(__path__):
        try:
            importlib.import_module(f"{__name__}.{m.name}")
        except Exception as exc:              # noqa: BLE001 - reported, not fatal
            _problems.append(f"{m.name}: {exc}")
    try:
        from esdtools.core import plugins   # importlib.metadata only when some package offers any
        found = ()
        if plugins.declared(ENTRY_POINT_GROUP):
            from importlib.metadata import entry_points
            found = entry_points(group=ENTRY_POINT_GROUP)
        for ep in found:
            try:
                ep.load()
            except Exception as exc:          # noqa: BLE001
                _problems.append(f"{ep.name}: {exc}")
    except Exception:                         # noqa: BLE001
        pass
    return list(_problems)


def all_steps() -> List[Step]:
    """Every step, in the order they run."""
    load()
    return sorted(_steps.values(), key=lambda s: (STAGES.index(s.stage), s.order, s.key))


def get(key: str) -> Optional[Step]:
    load()
    return _steps.get(key)


def defaults() -> Dict[str, Any]:
    """Every step's settings with their "do nothing" values."""
    out: Dict[str, Any] = {}
    for step in all_steps():
        out.update(copy.deepcopy(step.defaults))
    return out


def cards() -> Dict[str, tuple]:
    """{card: the settings it resets}, cards in the order their steps run."""
    out: Dict[str, list] = {}
    for step in all_steps():
        out.setdefault(step.card, []).extend(step.defaults)
    return {card: tuple(keys) for card, keys in out.items()}


def problems() -> List[str]:
    load()
    return list(_problems)
