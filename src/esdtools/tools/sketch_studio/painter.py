"""
painter.py

Drawing a sketch with Qt: on the canvas, into the palette's thumbnails, and
into PNG and PDF files (the same code for all, so what you export is what
you see). The shapes come from geometry.py.
"""
from __future__ import annotations

from typing import Iterable, Optional, Sequence, Tuple

from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
)

from esdtools.tools.sketch_studio import geometry as G
from esdtools.tools.sketch_studio import model as M

#: Dash patterns, in line widths (Qt's own unit for them).
DASH_PATTERNS = {"dash": [4.0, 3.0], "dot": [0.6, 2.2], "dashdot": [4.0, 2.0, 0.6, 2.0]}
SHADOW = QColor(11, 18, 32)


def qpath(path: G.Path) -> QPainterPath:
    out = QPainterPath()
    for c in path.cmds:
        if c[0] == "M":
            out.moveTo(c[1], c[2])
        elif c[0] == "L":
            out.lineTo(c[1], c[2])
        elif c[0] == "C":
            out.cubicTo(c[1], c[2], c[3], c[4], c[5], c[6])
        elif c[0] == "Z":
            out.closeSubpath()
    return out


def color(value: str, alpha: float = 1.0) -> QColor:
    c = QColor(value) if value and value != "none" else QColor(0, 0, 0, 0)
    if alpha < 1.0:
        c.setAlphaF(max(0.0, min(1.0, c.alphaF() * alpha)))
    return c


def pen(stroke: str, width: float, dash: str = "solid", cosmetic: bool = False) -> QPen:
    if not stroke or stroke == "none" or width <= 0:
        return QPen(Qt.NoPen)
    p = QPen(color(stroke), width)
    p.setCapStyle(Qt.RoundCap)
    p.setJoinStyle(Qt.RoundJoin)
    if dash in DASH_PATTERNS:
        p.setDashPattern(DASH_PATTERNS[dash])
    p.setCosmetic(cosmetic)
    return p


def _shadow(p: QPainter, path: QPainterPath, strength: float = 1.0):
    """A soft shadow under `path`: a few offset copies, fainter as they spread."""
    p.save()
    p.setPen(Qt.NoPen)
    for dx, dy, alpha in ((1.0, 1.5, 22), (2.0, 3.0, 18), (3.0, 4.5, 12), (4.0, 6.0, 7)):
        c = QColor(SHADOW)
        c.setAlpha(int(alpha * strength))
        p.setBrush(c)
        p.drawPath(path.translated(dx, dy))
    p.restore()


def font_for(ts: M.TextStyle, family: str = "") -> QFont:
    f = QFont(ts.family or family) if (ts.family or family) else QFont()
    f.setPixelSize(max(1, int(round(ts.size))))
    f.setBold(bool(ts.bold))
    f.setItalic(bool(ts.italic))
    return f


def flag(v) -> int:
    """A Qt flag as an int (the newer PySide6 enums aren't ints themselves)."""
    try:
        return int(v.value) if hasattr(v, "value") else int(v)
    except (TypeError, ValueError):
        return 0


def text_flags(ts: M.TextStyle) -> int:
    h = {"left": Qt.AlignLeft, "right": Qt.AlignRight}.get(ts.align, Qt.AlignHCenter)
    v = {"top": Qt.AlignTop, "bottom": Qt.AlignBottom}.get(ts.valign, Qt.AlignVCenter)
    return flag(h) | flag(v) | flag(Qt.TextWordWrap)


def draw_text(p: QPainter, text: str, ts: M.TextStyle, rect: QRectF, family: str = ""):
    if not text:
        return
    p.setFont(font_for(ts, family))
    p.setPen(color(ts.color))
    p.drawText(rect, text_flags(ts), text)


def paint_shape(p: QPainter, s: M.Shape, family: str = "", draw_label: bool = True):
    fill, extra = G.shape_paths(s)
    st = s.style
    qp = qpath(fill)
    if st.shadow:
        _shadow(p, qp)
    # An open freeform line isn't filled (closing it in the inspector fills it).
    open_line = s.kind == "freeform" and not s.closed
    if st.fill not in ("none", "") and st.fill_opacity > 0 and not open_line:
        if st.gradient:
            x0, y0, x1, y1 = fill.bounds()
            grad = QLinearGradient(QPointF(x0, y0), QPointF(x0, y1))
            grad.setColorAt(0.0, color("#FFFFFF", st.fill_opacity))
            grad.setColorAt(1.0, color(st.fill, st.fill_opacity))
            p.fillPath(qp, QBrush(grad))
        else:
            p.fillPath(qp, QBrush(color(st.fill, st.fill_opacity)))
    stroke = pen(st.stroke, st.stroke_width, st.dash)
    if stroke.style() != Qt.NoPen:
        p.strokePath(qp, stroke)
        if extra:
            p.strokePath(qpath(extra), stroke)
    if draw_label and s.text:
        u, v, w, h = G.text_box(s)
        p.save()
        cx, cy = s.center
        p.translate(cx, cy)
        p.rotate(s.rotation)
        p.translate(-s.w / 2, -s.h / 2)
        draw_text(p, s.text, s.text_style, QRectF(u, v, w, h), family)
        p.restore()


def paint_connector(p: QPainter, doc: M.Sketch, c: M.Connector, family: str = "",
                    draw_label: bool = True):
    g = G.connector_geometry(doc, c)
    st = c.style
    col = color(st.stroke)
    if st.shadow:
        if g.body:
            _shadow(p, qpath(g.body))
        if g.line:
            _shadow(p, QPainterPath(qpath(g.line)), 0.6)
    if g.body:
        p.fillPath(qpath(g.body), QBrush(col))
    if g.line:
        p.strokePath(qpath(g.line), pen(st.stroke, st.stroke_width, st.dash))
    for h in g.heads:
        hp = qpath(h.path)
        if h.filled:
            p.fillPath(hp, QBrush(col))
            p.strokePath(hp, pen(st.stroke, max(0.5, st.stroke_width * 0.5)))
        else:
            p.strokePath(hp, pen(st.stroke, st.stroke_width))
    if draw_label and c.text:
        ts = c.text_style
        f = font_for(ts, family)
        p.setFont(f)
        from PySide6.QtGui import QFontMetricsF
        fm = QFontMetricsF(f)
        lines = c.text.split("\n")
        w = max(fm.horizontalAdvance(line) for line in lines) + 12
        h = fm.height() * len(lines) + 6
        x, y = g.label_at
        rect = QRectF(x - w / 2, y - h / 2, w, h)
        bg = color(doc.page.background)
        bg.setAlphaF(0.92)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(rect, min(6.0, h / 2), min(6.0, h / 2))
        p.setPen(color(ts.color))
        p.drawText(rect, flag(Qt.AlignCenter), c.text)


def paint_items(p: QPainter, doc: M.Sketch, items: Optional[Iterable[M.Item]] = None,
                family: str = "", hidden_text: str = ""):
    """The items in their order (`hidden_text`: an item whose text is being
    edited, drawn without it)."""
    for it in (doc.items if items is None else items):
        if it.is_connector:
            paint_connector(p, doc, it, family, draw_label=it.id != hidden_text)
        else:
            paint_shape(p, it, family, draw_label=it.id != hidden_text)


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
def region_of(doc: M.Sketch, which: str = "page", margin: float = 20.0):
    """(x0, y0, x1, y1): the page, or the drawing's own box with a margin."""
    if which == "drawing":
        from esdtools.tools.sketch_studio.svg import drawing_region
        r = drawing_region(doc, margin)
        if r is not None:
            return r
    return (0.0, 0.0, float(doc.page.w), float(doc.page.h))


def render_image(doc: M.Sketch, region: Tuple[float, float, float, float], scale: float = 2.0,
                 transparent: bool = False, family: str = "") -> QImage:
    x0, y0, x1, y1 = region
    w, h = max(1, int(round((x1 - x0) * scale))), max(1, int(round((y1 - y0) * scale)))
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent if transparent else color(doc.page.background))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.scale(scale, scale)
    p.translate(-x0, -y0)
    paint_items(p, doc, family=family)
    p.end()
    # Print size: the sketch's units are points at 72 per inch.
    dots_per_m = int(round(scale * 72 / 0.0254))
    img.setDotsPerMeterX(dots_per_m)
    img.setDotsPerMeterY(dots_per_m)
    return img


def write_pdf(doc: M.Sketch, path: str, region: Tuple[float, float, float, float],
              transparent: bool = False, family: str = ""):
    """A one-page PDF the size of `region` (one unit a point), in vectors."""
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter
    x0, y0, x1, y1 = region
    writer = QPdfWriter(path)
    writer.setResolution(72)
    size = QPageSize(QSizeF(x1 - x0, y1 - y0), QPageSize.Point, "Sketch",
                     QPageSize.ExactMatch)
    writer.setPageLayout(QPageLayout(size, QPageLayout.Portrait,
                                     QMarginsF(0, 0, 0, 0)))
    writer.setTitle(doc.name)
    writer.setCreator("Sketch Studio (Plot Studio)")
    p = QPainter(writer)
    if not p.isActive():
        raise OSError("the PDF couldn't be written there")
    p.setRenderHint(QPainter.Antialiasing)
    if not transparent:
        p.fillRect(QRectF(0, 0, x1 - x0, y1 - y0), color(doc.page.background))
    p.translate(-x0, -y0)
    paint_items(p, doc, family=family)
    p.end()


# ---------------------------------------------------------------------------
# The palette's pictures
# ---------------------------------------------------------------------------
def thumbnail(kind: str, size: int = 40, fill: str = "#E6EEFD", stroke: str = "#2563EB",
              ratio: float = 2.0) -> QPixmap:
    """A small picture of a kind of shape (drawn at `ratio` for sharp screens)."""
    px = int(size * ratio)
    img = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(ratio, ratio)
    pad = 4.0
    w = size - 2 * pad
    h = w * (0.62 if kind in M.ARROWS and kind not in ("circular_arrow", "u_arrow",
                                                       "curved_arrow") else 0.72)
    if kind in ("ellipse", "star", "octagon", "circular_arrow", "u_arrow", "cylinder"):
        h = w * (0.86 if kind != "ellipse" else 0.7)
    s = M.Shape("t", kind, pad, (size - h) / 2, w, h)
    s.params = dict(M.PARAMS.get(kind, {}))
    if kind == "rounded":
        s.params["corner"] = 6.0
    s.style = M.Style(fill=fill, stroke=stroke, stroke_width=1.6)
    if kind == "freeform":
        s.closed, s.smooth = False, True
    if kind == "text":
        p.setPen(color(stroke))
        f = QFont()
        f.setPixelSize(int(size * 0.55))
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(0, 0, size, size), flag(Qt.AlignCenter), "T")
    else:
        paint_shape(p, s)
    p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(ratio)
    return pm


def head_thumbnail(kind: str, width: int = 56, height: int = 18, stroke: str = "#1B2638",
                   ratio: float = 2.0) -> QPixmap:
    """A short line ending in arrowhead `kind` (for the arrowhead menus)."""
    img = QImage(int(width * ratio), int(height * ratio), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(ratio, ratio)
    doc = M.Sketch()
    c = M.Connector("c", M.End("", x=4, y=height / 2), M.End("", x=width - 4, y=height / 2))
    c.style = M.Style(fill=stroke, stroke=stroke, stroke_width=1.6)
    c.end_head = kind
    c.head_size = 0.8
    paint_connector(p, doc, c)
    p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(ratio)
    return pm


def _cosmetic(c: QColor, width: float, alpha: int = 255) -> QPen:
    c = QColor(c)
    c.setAlpha(alpha)
    pen_ = QPen(c, width)
    pen_.setCosmetic(True)
    pen_.setCapStyle(Qt.RoundCap)
    pen_.setJoinStyle(Qt.RoundJoin)
    return pen_


def _outline_of(doc: M.Sketch, it: M.Item) -> Tuple[QPainterPath, bool]:
    """An item's own outline (page units) and whether it encloses an area."""
    if it.is_connector:
        g = G.connector_geometry(doc, it)
        if g.body:
            return qpath(g.body), True
        path = QPainterPath()
        for k, (x, y) in enumerate(G.route(doc, it)):
            (path.moveTo if k == 0 else path.lineTo)(x, y)
        return path, False
    fill, extra = G.shape_paths(it)
    path = qpath(fill)
    if extra:
        path.addPath(qpath(extra))
    return path, any(c for _p, c in G.shape_rings(it)) or it.kind == "text"


def paint_selection(p: QPainter, doc: M.Sketch, items: Sequence[M.Item], accent: str,
                    zoom: float):
    """The selected items marked (cosmetic pens: the same width at any zoom).

    One item: a dashed box around it (its handles are drawn by the canvas).
    Several: each one gets a soft accent glow and a solid accent line along
    its own outline, closed ones a light accent tint too, and a dashed box goes
    round them all, so which ones are selected is plain at a glance."""
    if not items:
        return
    acc = QColor(accent)
    p.save()
    p.setBrush(Qt.NoBrush)
    many = len(items) > 1
    for it in items:
        path, closed = _outline_of(doc, it)
        if many or it.is_connector:
            p.setPen(_cosmetic(acc, 8 if many else 6, 70 if many else 60))
            p.drawPath(path)
        if many:
            if closed:
                tint = QColor(acc)
                tint.setAlpha(34)
                p.fillPath(path, QBrush(tint))
            p.setPen(_cosmetic(acc, 1.8))
            p.drawPath(path)
        if not it.is_connector and not many:
            tf = G.Transform(it.x, it.y, it.w, it.h, it.rotation)
            pts = [tf(u, v) for u, v in ((0, 0), (it.w, 0), (it.w, it.h), (0, it.h))]
            box = QPainterPath()
            for k, (x, y) in enumerate(pts):
                (box.moveTo if k == 0 else box.lineTo)(x, y)
            box.closeSubpath()
            dashed = _cosmetic(acc, 1.4)
            dashed.setCapStyle(Qt.FlatCap)
            dashed.setDashPattern([3, 3])
            p.setPen(dashed)
            p.drawPath(box)
    if many:
        b = G.union_bounds(G.item_bounds(doc, it) for it in items)
        if b is not None:
            pad = 8.0 / max(zoom, 1e-6)
            dashed = _cosmetic(acc, 1.2)
            dashed.setCapStyle(Qt.FlatCap)
            dashed.setDashPattern([5, 4])
            p.setPen(dashed)
            p.drawRect(QRectF(b[0] - pad, b[1] - pad, b[2] - b[0] + 2 * pad,
                              b[3] - b[1] + 2 * pad))
    p.restore()


def paint_badge(p: QPainter, text: str, x: float, y: float, accent: str):
    """A small pill with `text` whose bottom-left corner is at (x, y) (screen)."""
    f = QFont()
    f.setPixelSize(11)
    f.setBold(True)
    p.save()
    p.setFont(f)
    from PySide6.QtGui import QFontMetricsF
    fm = QFontMetricsF(f)
    w, h = fm.horizontalAdvance(text) + 14, fm.height() + 6
    rect = QRectF(x, y - h, w, h)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(accent))
    p.drawRoundedRect(rect, h / 2, h / 2)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(rect, flag(Qt.AlignCenter), text)
    p.restore()
