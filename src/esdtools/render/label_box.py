"""
label_box.py

A box behind a label: the reference arrow (ax.quiverkey's arrow and its
text) and the extreme points' labels (the Overlays). Fill, edge color, edge
width and the padding between what is inside and the box's edge, all set
on the Plot page. No Qt.

    box_behind_key(ax, key, facecolor, edgecolor, linewidth, pad)
        a box behind a matplotlib QuiverKey (its arrow and its label)
    text_box(facecolor, edgecolor, linewidth, pad, fontsize)
        the bbox dict for a Text (Text.set_bbox / ax.text(bbox=...))
    box_style(settings, prefix) -> dict or None
        the box's style from a layer's (or overlay's) settings

box_behind_key is written into the exported Python scripts as it is
(inspect.getsource), so it imports what it needs itself.

Borrowed: the key's arrow and label are placed as matplotlib's own
QuiverKey.draw places them (its _init, X, Y, vector and text; matplotlib,
PSF-style license, https://github.com/matplotlib/matplotlib/blob/main/lib/
matplotlib/quiver.py), so the box fits what is drawn.
"""
from __future__ import annotations

from typing import Any, Dict, Optional


def box_behind_key(ax, key, facecolor="#FFFFFF", edgecolor="#444444", linewidth=0.8,
                   pad=3.0):
    """A box behind a reference arrow (an ax.quiverkey) and its label, `pad`
    points between them and its edge, drawn just under the key. facecolor or
    edgecolor None: no fill, no edge. Returns the box's artist."""
    from matplotlib.artist import Artist
    from matplotlib.patches import Rectangle
    from matplotlib.transforms import Bbox, IdentityTransform

    class KeyBox(Artist):
        def draw(self, renderer):
            if not key.get_visible():
                return
            # Where QuiverKey.draw puts the arrow and its text (borrowed).
            key._init()
            pos = key.get_transform().transform((key.X, key.Y))
            key.text.set_position(pos + key._text_shift())
            boxes = [key.text.get_window_extent(renderer)]
            try:
                path = key.vector.get_paths()[0]
                pts = key.vector.get_transform().transform(path.vertices) + pos
                boxes.append(Bbox.from_extents(*pts.min(axis=0), *pts.max(axis=0)))
            except Exception:                  # noqa: BLE001 - the text's box then
                pass
            b = Bbox.union(boxes)
            p = float(pad) * renderer.points_to_pixels(1.0)
            rect = Rectangle((b.x0 - p, b.y0 - p), b.width + 2 * p, b.height + 2 * p,
                             facecolor=facecolor or "none", edgecolor=edgecolor or "none",
                             linewidth=float(linewidth) if edgecolor else 0.0,
                             transform=IdentityTransform(), clip_on=False)
            rect.set_figure(self.figure)
            rect.draw(renderer)

    box = KeyBox()
    box.set_zorder(key.get_zorder() - 0.01)
    box.set_clip_on(False)
    ax.add_artist(box)
    return box


def text_box(facecolor="#FFFFFF", edgecolor="#444444", linewidth=0.8, pad=3.0,
             fontsize=8.0) -> Dict[str, Any]:
    """The bbox of a Text with this box: `pad` in points (matplotlib's own
    pad is in fractions of the font size)."""
    return {"boxstyle": f"square,pad={float(pad) / max(float(fontsize), 1.0):.3f}",
            "facecolor": facecolor or "none", "edgecolor": edgecolor or "none",
            "linewidth": float(linewidth) if edgecolor else 0.0}


def box_style(s: Dict[str, Any], prefix: str) -> Optional[Dict[str, Any]]:
    """The box's facecolor, edgecolor, linewidth and pad from settings named
    `prefix` + "_box", "_box_color", "_box_edge", "_box_edge_width" and
    "_box_pad"; None when the box is off."""
    if not s.get(f"{prefix}_box"):
        return None
    return {"facecolor": s.get(f"{prefix}_box_color"),
            "edgecolor": s.get(f"{prefix}_box_edge"),
            "linewidth": float(s.get(f"{prefix}_box_edge_width") or 0.0),
            "pad": float(s.get(f"{prefix}_box_pad") if s.get(f"{prefix}_box_pad") is not None
                         else 3.0)}


#: The settings a box adds (the reference arrow's: "key_box..."), and their defaults.