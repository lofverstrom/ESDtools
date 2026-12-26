"""
svg.py

A sketch as SVG (no Qt): the same paths as on the screen (geometry.py),
with the fills, lines, dashes, shadows, gradients, arrowheads and text.

Text is wrapped to its box by an estimate of the letters' widths (an SVG
file can't wrap by itself); the screen and the PNG and PDF exports wrap with
the font's real widths, so lines may break a word apart from them now and
then.
"""
from __future__ import annotations

import html
from typing import List, Optional, Tuple

from esdtools.tools.sketch_studio import geometry as G
from esdtools.tools.sketch_studio import model as M

FONT_STACK = "Inter, 'Segoe UI', 'SF Pro Text', Helvetica, Arial, sans-serif"


def dash_array(dash: str, width: float) -> str:
    w = max(1.0, width)
    return {"dash": f"{4 * w:g} {3 * w:g}", "dot": f"{w:g} {2 * w:g}",
            "dashdot": f"{4 * w:g} {2 * w:g} {w:g} {2 * w:g}"}.get(dash, "")


def char_width(size: float, bold: bool = False) -> float:
    """About how wide a letter is (the text's own font isn't known here)."""
    return size * (0.56 if bold else 0.52)


def wrap(text: str, width: float, size: float, bold: bool = False) -> List[str]:
    """`text` in lines that fit `width` (by the estimate above); its own line
    breaks kept."""
    per = max(1, int(width / max(char_width(size, bold), 1e-6)))
    lines: List[str] = []
    for para in text.split("\n"):
        words = para.split(" ")
        line = ""
        for word in words:
            cand = word if not line else line + " " + word
            if len(cand) <= per or not line:
                line = cand
                while len(line) > per:             # a word longer than the line
                    lines.append(line[:per])
                    line = line[per:]
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def _attr_style(fill: str, opacity: float, stroke: str, width: float, dash: str,
                fill_ref: str = "") -> str:
    parts = [f'fill="{fill_ref or (fill if fill and fill != "none" else "none")}"']
    if fill and fill != "none" and opacity < 1:
        parts.append(f'fill-opacity="{opacity:g}"')
    if stroke and stroke != "none" and width > 0:
        parts.append(f'stroke="{stroke}" stroke-width="{width:g}" stroke-linejoin="round" '
                     'stroke-linecap="round"')
        da = dash_array(dash, width)
        if da:
            parts.append(f'stroke-dasharray="{da}"')
    else:
        parts.append('stroke="none"')
    return " ".join(parts)


def _text_svg(text: str, ts: M.TextStyle, box: Tuple[float, float, float, float],
              transform: str = "") -> str:
    if not text:
        return ""
    u, v, w, h = box
    lines = wrap(text, w, ts.size, ts.bold)
    lh = ts.size * 1.25
    total = lh * len(lines)
    if ts.valign == "top":
        y0 = v + ts.size
    elif ts.valign == "bottom":
        y0 = v + h - total + ts.size
    else:
        y0 = v + (h - total) / 2 + ts.size * 0.95
    anchor = {"left": "start", "right": "end"}.get(ts.align, "middle")
    x = {"left": u, "right": u + w}.get(ts.align, u + w / 2)
    family = html.escape(ts.family + ", " + FONT_STACK if ts.family else FONT_STACK,
                         quote=True)
    out = [f'<text{transform} font-family="{family}" font-size="{ts.size:g}" '
           f'fill="{ts.color}" text-anchor="{anchor}"'
           + (' font-weight="bold"' if ts.bold else "")
           + (' font-style="italic"' if ts.italic else "") + ">"]
    for k, line in enumerate(lines):
        out.append(f'<tspan x="{x:.2f}" y="{y0 + k * lh:.2f}">{html.escape(line)}</tspan>')
    out.append("</text>")
    return "".join(out)


def shape_svg(s: M.Shape, defs: List[str]) -> str:
    fill_path, extra = G.shape_paths(s)
    st = s.style
    if s.kind == "freeform" and not s.closed:          # an open line: not filled
        st = M.Style(**{**vars(st), "fill": "none", "gradient": False})
    out = []
    fill_ref = ""
    if st.gradient and st.fill not in ("none", ""):
        gid = f"grad_{s.id}"
        defs.append(f'<linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1">'
                    f'<stop offset="0" stop-color="#FFFFFF"/>'
                    f'<stop offset="1" stop-color="{st.fill}"/></linearGradient>')
        fill_ref = f"url(#{gid})"
    shadow = ' filter="url(#shadow)"' if st.shadow else ""
    if fill_path:
        # Even–odd, as on the canvas: a combined shape's inner rings are holes.
        out.append(f'<path d="{fill_path.svg_d()}" fill-rule="evenodd" '
                   f'{_attr_style(st.fill, st.fill_opacity, st.stroke, st.stroke_width, st.dash, fill_ref)}'
                   f'{shadow}/>')
    if extra:
        out.append(f'<path d="{extra.svg_d()}" '
                   f'{_attr_style("none", 1, st.stroke, st.stroke_width, st.dash)}/>')
    if s.text:
        u, v, w, h = G.text_box(s)
        cx, cy = s.center
        tr = f' transform="rotate({s.rotation:g} {cx:.2f} {cy:.2f})"' if s.rotation else ""
        out.append(_text_svg(s.text, s.text_style, (s.x + u, s.y + v, w, h), tr))
    return "\n".join(out)


def connector_svg(doc: M.Sketch, c: M.Connector) -> str:
    g = G.connector_geometry(doc, c)
    st = c.style
    out = []
    shadow = ' filter="url(#shadow)"' if st.shadow else ""
    if g.body:
        out.append(f'<path d="{g.body.svg_d()}" fill="{st.stroke}" stroke="none"{shadow}/>')
    if g.line:
        out.append(f'<path d="{g.line.svg_d()}" '
                   f'{_attr_style("none", 1, st.stroke, st.stroke_width, st.dash)}{shadow}/>')
    for h in g.heads:
        if h.filled:
            out.append(f'<path d="{h.path.svg_d()}" fill="{st.stroke}" stroke="{st.stroke}" '
                       f'stroke-width="{max(st.stroke_width * 0.5, 0.5):g}" '
                       'stroke-linejoin="round"/>')
        else:
            out.append(f'<path d="{h.path.svg_d()}" '
                       f'{_attr_style("none", 1, st.stroke, st.stroke_width, "solid")}/>')
    if c.text:
        ts = c.text_style
        lines = c.text.split("\n")
        w = max(len(line) for line in lines) * char_width(ts.size, ts.bold) + 12
        h = len(lines) * ts.size * 1.25 + 6
        x, y = g.label_at
        out.append(f'<rect x="{x - w / 2:.2f}" y="{y - h / 2:.2f}" width="{w:.2f}" '
                   f'height="{h:.2f}" rx="{min(6, h / 2):g}" fill="{doc.page.background}" '
                   'fill-opacity="0.92"/>')
        out.append(_text_svg(c.text, M.TextStyle(**{**ts.__dict__, "align": "center",
                                                     "valign": "middle"}),
                             (x - w / 2, y - h / 2, w, h)))
    return "\n".join(out)


def to_svg(doc: M.Sketch, region: Optional[Tuple[float, float, float, float]] = None,
           transparent: Optional[bool] = None, items: Optional[List[M.Item]] = None) -> str:
    """The sketch (or `items`) as an SVG document; `region` (x0, y0, x1, y1)
    is what it shows (the page by default)."""
    if region is None:
        region = (0.0, 0.0, doc.page.w, doc.page.h)
    x0, y0, x1, y1 = region
    w, h = x1 - x0, y1 - y0
    transparent = doc.page.transparent if transparent is None else transparent
    defs: List[str] = []
    body = []
    for it in (items if items is not None else doc.items):
        body.append(connector_svg(doc, it) if it.is_connector else shape_svg(it, defs))
    if any((not i.is_connector and i.style.shadow) or (i.is_connector and i.style.shadow)
           for i in doc.items):
        defs.append('<filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">'
                    '<feDropShadow dx="2" dy="3" stdDeviation="3" flood-color="#0B1220" '
                    'flood-opacity="0.22"/></filter>')
    bg = "" if transparent else (f'<rect x="{x0:g}" y="{y0:g}" width="{w:g}" height="{h:g}" '
                                 f'fill="{doc.page.background}"/>')
    return ("<?xml version='1.0' encoding='UTF-8'?>\n"
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}" height="{h:g}" '
            f'viewBox="{x0:g} {y0:g} {w:g} {h:g}">\n'
            f"<title>{html.escape(doc.name)}</title>\n"
            + (f"<defs>{''.join(defs)}</defs>\n" if defs else "")
            + bg + "\n" + "\n".join(b for b in body if b) + "\n</svg>\n")


def drawing_region(doc: M.Sketch, margin: float = 20.0):
    """The drawing's own box, with a margin (None when there is nothing)."""
    b = G.union_bounds(G.item_bounds(doc, i) for i in doc.items)
    if b is None:
        return None
    return (b[0] - margin, b[1] - margin, b[2] + margin, b[3] + margin)
