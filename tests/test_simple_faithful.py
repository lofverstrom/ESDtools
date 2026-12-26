"""The simple script stays closer to the plot: the gridlines' own pattern,
places and see-through-ness, the lakes' fill, the frame's color and width,
the Overlays tab's markers, text, arrows and lines, barbs' and streamlines'
own settings (export/simple_code.py). Plain calls only."""
import ast

from esdtools.export import simple_code as SC
from esdtools.maps import codegen as cg


def _code(lines):
    ast.parse("def f():\n" + "\n".join(lines) + "\n    pass\n")
    return "\n".join(lines)


def _style(c):
    return lambda feature: cg.line_style(c, feature)


def test_gridlines_as_on_the_map():
    c = cg.normalize({"projection": "PlateCarree", "content": {
        "style": "light", "lines": {"gridlines": {"color": "#FF0000", "width": 1.5,
                                                  "style": ":"}},
        "grid": {"mode": "manual", "lons": [-60, 0, 60], "lats": [-30, 0, 30], "top": True},
        "label_style": {"size": 11, "weight": "bold", "sides": {"top": False}}}})["content"]
    text = _code(SC._gridline_lines(c, cg.palette(c), _style(c), cg))
    assert "linestyle=':'" in text and "color='#FF0000'" in text and "alpha=1" in text
    assert "mticker.FixedLocator([-60.0, 0.0, 60.0])" in text and "zorder=5" in text
    assert "gl.top_labels = False" in text and "'weight': 'bold'" in text


def test_frame_and_overlays():
    c = cg.normalize({"projection": "PlateCarree", "content": {
        "edge": {"outline_color": "#112233", "outline_width": 2.0}}})["content"]
    text = _code(SC._frame_lines(c, cg.palette(c), cg))
    assert "set_edgecolor('#112233')" in text and "set_linewidth(2.0)" in text
    items = [{"kind": "marker", "points": [[10, 20]], "marker": "s", "msize": 6,
              "color": "#FF0000", "edge": "#FFFFFF", "label": "Here"},
             {"kind": "text", "points": [[0, 0]], "text": "Hi", "bold": True},
             {"kind": "arrow", "points": [[0, 0], [10, 10]], "color": "#000000"},
             {"kind": "line", "points": [[0, 0], [5, 5], [9, 1]], "edge": "#00FF00",
              "great_circle": True},
             {"kind": "circle", "points": [[0, 0]]}]
    text = _code(SC._annotation_lines(items))
    assert "marker='s'" in text and "'   Here'" in text and "fontweight='bold'" in text
    assert "ax.plot([0, 5, 9], [0, 5, 1]" in text.replace(".0", "")
    assert "ccrs.Geodetic()" in text and "1 shape left out" in text
