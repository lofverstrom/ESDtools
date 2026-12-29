"""
snapshots.py

Snapshots to compare: the Plot page's look kept as it is now (its picture
and its settings), to look back at or bring back: "which colormap was
better?". Kept with the plot file, so a student can hand in the versions
they tried.

    snap = make(page_state, layers, picture_jpeg, name)
    state = restored(snap, page_state_now, layers)   # the page's state, with it
    doc = to_doc(snaps); snaps = from_doc(doc)       # in the plot file

A snapshot holds what Undo keeps (the map, the figure, each layer's style
and whether it is shown: workspace._snapshot), its layers by their uid: a
layer added or deleted since is left as it is. Its picture is a JPEG or a
PNG, checked before it is used: a plot file can come from anyone.

No Qt: tested on its own (tests/test_snapshots.py).
"""
from __future__ import annotations

import base64
import copy
import datetime as _dt
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

#: The most snapshots a plot keeps (the oldest go first).
MAX_SNAPSHOTS = 24
#: The largest picture kept or read (bytes).
MAX_PICTURE = 3 * 1024 * 1024
#: The longest name.
MAX_NAME = 80
#: What a picture's first bytes must be.
_MAGIC = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")


@dataclass
class Snapshot:
    #: Its own id (kept in the plot file).
    sid: str
    #: Its name, as the strip shows it ("2 · Colormap → magma").
    name: str
    #: The map's state, the figure's options, and the layers' styles by uid:
    #: {"map": {...}, "figure": {...}, "layers": {uid: {"settings", "vector_style",
    #: "visible"}}}.
    state: Dict[str, Any]
    #: Its picture: JPEG (or PNG) bytes; b"" none.
    picture: bytes = b""
    #: When it was kept (ISO, local time).
    when: str = ""
    #: The layers' names then, for a tooltip.
    layer_names: List[str] = field(default_factory=list)


def picture_ok(data: bytes) -> bool:
    """A JPEG or PNG of a sensible size (nothing else is decoded)."""
    return (isinstance(data, (bytes, bytearray)) and 0 < len(data) <= MAX_PICTURE
            and any(bytes(data).startswith(m) for m in _MAGIC))


def make(page_state: Dict[str, Any], layers: Sequence[Any], picture: bytes = b"",
         name: str = "") -> Snapshot:
    """A snapshot of `page_state` (workspace._snapshot: map, figure, layers in
    order), its layers keyed by the uids of `layers` (the same order)."""
    by_uid: Dict[str, Any] = {}
    for spec, saved in zip(layers, page_state.get("layers") or [], strict=False):
        uid = str(getattr(spec, "uid", "") or "")
        if uid:
            by_uid[uid] = copy.deepcopy(saved)
    state = {"map": copy.deepcopy(page_state.get("map") or {}),
             "figure": copy.deepcopy(page_state.get("figure") or {}),
             "layers": by_uid}
    return Snapshot(sid=uuid.uuid4().hex[:12], name=clean_name(name), state=state,
                    picture=bytes(picture) if picture_ok(picture) else b"",
                    when=_dt.datetime.now().isoformat(timespec="seconds"),
                    layer_names=[str(getattr(s, "name", "")) for s in layers])


def restored(snap: Snapshot, page_state: Dict[str, Any], layers: Sequence[Any]
             ) -> Dict[str, Any]:
    """The page's state (`page_state`, as now) with `snap` brought back: its
    map and figure, and the style of each layer it knew (by uid); layers it
    didn't know stay as they are."""
    out = copy.deepcopy(page_state)
    if isinstance(snap.state.get("map"), dict) and snap.state["map"]:
        out["map"] = copy.deepcopy(snap.state["map"])
    if isinstance(snap.state.get("figure"), dict) and snap.state["figure"]:
        out["figure"] = copy.deepcopy(snap.state["figure"])
    saved = snap.state.get("layers") or {}
    rows = list(out.get("layers") or [])
    for i, spec in enumerate(layers):
        if i >= len(rows):
            break
        kept = saved.get(str(getattr(spec, "uid", "") or ""))
        if isinstance(kept, dict) and isinstance(kept.get("settings"), dict):
            rows[i] = {"settings": copy.deepcopy(kept["settings"]),
                       "vector_style": kept.get("vector_style", rows[i].get("vector_style")),
                       "visible": bool(kept.get("visible", True))}
    out["layers"] = rows
    out.pop("_key", None)
    out.pop("_step", None)
    return out


def known_layers(snap: Snapshot, layers: Sequence[Any]) -> int:
    """How many of `layers` the snapshot knows (0: it was of other layers)."""
    saved = snap.state.get("layers") or {}
    return sum(1 for s in layers if str(getattr(s, "uid", "") or "") in saved)


def clean_name(name: str) -> str:
    text = " ".join(str(name or "").split())
    return text[:MAX_NAME]


def auto_name(number: int, before: Optional[Snapshot], page_state: Dict[str, Any],
              layers: Sequence[Any]) -> str:
    """"1 · First" for the first; then what changed since the one before
    ("2 · Colormap → magma", from Undo's words; "3 · Same as 2")."""
    if before is None:
        return f"{number} \u00b7 First"
    from esdtools.core.history_words import step_words
    then = restored(before, page_state, layers)
    words = step_words(then, page_state, [getattr(s, "name", "") for s in layers])
    if words.full == "A change":
        return f"{number} \u00b7 Same as {before.name.split(' · ')[0]}"
    full = words.full if len(words.full) <= 34 else words.short
    return clean_name(f"{number} \u00b7 {full}")


# ---------------------------------------------------------------------------
# In the plot file
# ---------------------------------------------------------------------------
def to_doc(snaps: Sequence[Snapshot]) -> List[Dict[str, Any]]:
    """The snapshots as JSON (pictures in base64)."""
    out = []
    for s in list(snaps)[-MAX_SNAPSHOTS:]:
        out.append({"id": s.sid, "name": s.name, "when": s.when, "state": s.state,
                    "layer_names": list(s.layer_names),
                    "picture": base64.b64encode(s.picture).decode("ascii")
                    if picture_ok(s.picture) else ""})
    return out


def from_doc(rows: Any) -> List[Snapshot]:
    """The snapshots of a plot file, each checked: its state made of dicts, its
    picture a JPEG or PNG of a sensible size (else none), at most MAX_SNAPSHOTS."""
    out: List[Snapshot] = []
    if not isinstance(rows, list):
        return out
    for row in rows[-MAX_SNAPSHOTS:]:
        if not isinstance(row, dict) or not isinstance(row.get("state"), dict):
            continue
        state = row["state"]
        layers = state.get("layers") if isinstance(state.get("layers"), dict) else {}
        clean = {"map": state.get("map") if isinstance(state.get("map"), dict) else {},
                 "figure": state.get("figure") if isinstance(state.get("figure"), dict)
                 else {},
                 "layers": {str(k): v for k, v in layers.items() if isinstance(v, dict)}}
        picture = b""
        raw = row.get("picture")
        if isinstance(raw, str) and raw and len(raw) <= MAX_PICTURE * 4 // 3 + 8:
            try:
                data = base64.b64decode(raw, validate=True)
            except (ValueError, TypeError):
                data = b""
            picture = data if picture_ok(data) else b""
        names = row.get("layer_names") if isinstance(row.get("layer_names"), list) else []
        sid = "".join(ch for ch in str(row.get("id") or "") if ch.isalnum())[:32]
        out.append(Snapshot(sid=sid or uuid.uuid4().hex[:12],
                            name=clean_name(row.get("name") or "Snapshot"), state=clean,
                            picture=picture, when=str(row.get("when") or "")[:32],
                            layer_names=[clean_name(n) for n in names[:64]]))
    return out
