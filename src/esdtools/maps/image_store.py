"""
image_store.py

The large downloaded images (shaded relief and night lights): how much of
their detail maps use, what is on disk, and a background tidy-up. No Qt in
this module.

The images themselves are kept whole, exactly as downloaded, so nothing has
to be downloaded twice. The detail setting is one of relief.DETAILS ("full",
"half", "quarter") and only says how much of each image a map reads. It is a
preference of the app rather than part of a view, and the exported code names
it whenever it isn't the default, so a script draws what you see.
"""
from __future__ import annotations

import os
import threading
import traceback
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from esdtools.maps import nightlights
from esdtools.maps import relief

_detail = relief.DEFAULT_DETAIL
_lock = threading.Lock()

#: What each setting means for a map, in words.
DETAIL_NOTES = {
    "full": "Every pixel of the stored image, up to what the map can show.",
    "half": "Half the width and height: a quarter of the pixels. Hard to tell "
            "from full except when zoomed in a long way.",
    "quarter": "A quarter of the width and height: a sixteenth of the pixels. "
               "Fastest; noticeably softer when zoomed in.",
}


def detail() -> str:
    return _detail


def set_detail(value: str) -> None:
    global _detail
    _detail = value if value in relief.DETAILS else relief.DEFAULT_DETAIL


@dataclass
class Image:
    """One downloadable whole-world image."""
    key: str           # "relief:50m", "lights:high", ...
    name: str
    stem: str
    width: int         # as published
    download_mb: Optional[int]   # None when not known

    @property
    def folder(self) -> str:
        if self.key.startswith("relief:"):
            return relief.relief_folder()
        return nightlights.night_lights_folder()

    def path(self) -> str:
        return relief.world_image_path(self.folder, self.stem)

    def on_disk(self) -> bool:
        try:
            return os.path.exists(self.path())
        except Exception:  # noqa: BLE001 - no Cartopy
            return False

    def stored_size(self) -> Optional[Tuple[int, int]]:
        try:
            return relief.image_size(self.path())
        except Exception:  # noqa: BLE001
            return None

    def bytes_on_disk(self) -> int:
        try:
            files = relief.size_files(self.path())
        except Exception:  # noqa: BLE001
            return 0
        total = 0
        for name in files:
            try:
                total += os.path.getsize(name)
            except OSError:
                pass
        return total

    def status(self) -> str:
        """A short description of what is on disk and what maps read from it."""
        size = self.stored_size()
        if size is None:
            return "Not downloaded"
        mb = max(1, round(self.bytes_on_disk() / 1e6))
        text = f"{size[0]:,} × {size[1]:,}  ·  {mb} MB"
        if relief.DETAILS.get(detail(), 1) > 1:
            w, h = relief.drawn_pixels(size[0], size[1], detail())
            text += f"  ·  drawn from {w:,} × {h:,}"
        return text

    def remove(self) -> int:
        """Delete this image and its overviews; how many bytes went."""
        try:
            return relief.remove_files(self.path())
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            return 0


def images() -> List[Image]:
    out = []
    for scale, name in (("50m", "Medium relief"), ("10m", "High relief")):
        stem, mb, width = relief.SOURCES[scale]
        out.append(Image(f"relief:{scale}", name, stem, width, mb))
    for key, name in (("low", "Night lights"), ("high", "Night lights, high detail")):
        stem, width = nightlights.SOURCES[key]
        out.append(Image(f"lights:{key}", name, stem, width, None))
    return out


def total_bytes() -> int:
    try:
        return sum(img.bytes_on_disk() for img in images())
    except Exception:  # noqa: BLE001
        return 0


def tidy(log: Callable[[str], None] = print) -> List[str]:
    """Give every stored image the overviews it should have.

    Copies from earlier versions were stored without them (and sometimes
    shrunk); they are kept and used as they are. Nothing is downloaded and
    nothing is deleted here.
    """
    changed = []
    with _lock:
        for img in images():
            try:
                path = img.path()
                if not os.path.exists(path):
                    continue
                before = img.bytes_on_disk()
                if len(relief.size_files(path)) < 2:
                    log(f"Preparing {img.name.lower()} for quick drawing…")
                relief.add_world_overviews(path)
                if img.bytes_on_disk() != before:
                    changed.append(img.name)
            except Exception:  # noqa: BLE001 - never take the app down over a cache
                traceback.print_exc()
    return changed
