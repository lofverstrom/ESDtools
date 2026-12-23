"""The Colorbar card's layout: Width, Height, Pad and Scale on one row (four
columns of one width, the whole row); Label (⚙ Label right above its box)
before Ticks (⚙ Ticks); the ticks box on its own row, the whole width; Marks
(bold, ⚙ Marks) and Out, In, In & out alike wide under it; settings buttons
(a cog and a name) instead of "Advanced…". And Plot Studio's larger button text (theme.py's
BUTTON_FS, SEGMENT_FS) reaching the style sheet and the buttons' sizing."""
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)
import numpy as np  # noqa: E402

from esdtools.ui import theme  # noqa: E402

theme.apply_theme("light")
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.tools.plotter import layer_panel as lp  # noqa: E402


def walk(layout, out):
    """Every widget and layout under `layout`, in order."""
    for i in range(layout.count()):
        it = layout.itemAt(i)
        if it.widget() is not None:
            out.append(it.widget())
            lay = it.widget().layout()
            if lay is not None:
                walk(lay, out)
        elif it.layout() is not None:
            out.append(it.layout())
            walk(it.layout(), out)
    return out


layer = dm.LayerSpec(name="L", variable="t", plot_type="filled")
p = lp.LayerPanel(layer, "label", data=None)
# The card holding the colorbar's controls.
card = p.cbar_label.parent()
while card is not None and not hasattr(card, "body"):
    card = card.parent()
assert card is not None
items = walk(card.body, [])


def at(w):
    return next(i for i, x in enumerate(items) if x is w)


def label_index(text):
    return next(i for i, x in enumerate(items)
                if hasattr(x, "text") and callable(x.text) and x.text() == text)


# (3) Width, Height, Pad, Scale: one grid, titles above, boxes alike wide.
grid = next(x for x in items if isinstance(x, F.QGridLayout) and
            x.itemAtPosition(1, 3) is not None and x.itemAtPosition(1, 3).widget()
            is p.scale_field)
titles = [grid.itemAtPosition(0, c).widget().text() for c in range(4)]
assert titles == ["Width", "Height", "Pad", "Scale"], titles
boxes = [grid.itemAtPosition(1, c).widget() for c in range(4)]
assert boxes[:3] == [p.cbar_fields[k] for k in ("cbar_width", "cbar_height", "cbar_pad")]
# The four columns share the row equally, the boxes growing with them.
assert all(b.maximumWidth() > 1000 for b in boxes if isinstance(b.maximumWidth(), int))
# Label, then ⚙ Label just above its box; then Ticks with ⚙ Ticks.
i_label = label_index("Label")
assert p.cbar_text_btn.text() == "Label" and p.cbar_text_btn.settings_topic == "Label"
assert i_label < at(p.cbar_text_btn) < at(p.cbar_label) < label_index("Ticks")
assert at(p.cbar_label) == at(p.cbar_text_btn) + 1, "⚙ Label right above the box"
assert p.ticks_text_btn.settings_topic == "Ticks"
assert label_index("Ticks") < at(p.ticks_text_btn) < at(p.ticks_edit)
# The ticks box: its own row (straight in the card), the whole width.
assert any(card.body.itemAt(i).widget() is p.ticks_edit for i in range(card.body.count()))
# Marks: bold, with ⚙ Marks on its line (as Label and Ticks); then Out, In,
# In & out, one width each, sharing the next row.
i_marks = label_index("Marks")
assert "font-weight: 600" not in items[i_marks].styleSheet(), "plain, like Label and Ticks"
assert at(p.ticks_edit) < at(p.ticks_note) < i_marks < at(p.tick_adv_btn) < at(p.tick_dir)
assert p.tick_adv_btn.settings_topic == "Marks"
assert any(card.body.itemAt(i).widget() is p.tick_dir for i in range(card.body.count())), \
    "the buttons' row straight in the card: the whole width"
seg_lay = p.tick_dir.layout()
in_row = [seg_lay.itemAt(i).widget() for i in range(seg_lay.count())]
assert [w.text() for w in in_row] == ["Out", "In", "In && out"], [w.text() for w in in_row]
assert 3 * p.tick_dir.button_width + 2 * 6 <= 360, p.tick_dir.button_width
# No empty line between Marks and the ticks box: the note shows only to say
# what is wrong; ⚙ Label, ⚙ Ticks and ⚙ Marks one width.
assert not p.ticks_note.isVisible()
cogs = [p.cbar_text_btn, p.ticks_text_btn, p.tick_adv_btn]
assert len({b.same_width for b in cogs}) == 1 and cogs[0].same_width > 40
# A layer with no Levels card (vectors, lines): the Plot page's refresh of
# "Levels of" passes it by (it raised AttributeError: level_sources).
for kind in ("vector", "line", "scatter"):
    other = lp.LayerPanel(dm.LayerSpec(name="V", variable="u", plot_type=kind,
                                       v_variable="v" if kind == "vector" else ""),
                          "label", data=types.SimpleNamespace(
                              u=np.ones((3, 3)), v=np.ones((3, 3)), units="m/s",
                              z=np.ones((3, 3)), whole=None, kind=kind, grid="regular")
                          if kind == "vector" else None)
    other.refresh_level_sources()
# Hatching: ⚙ Hatching.
assert p.hatch_style_btn.settings_topic == "Hatching"
# No "Advanced…" left on the Plot page's cards.
import glob  # noqa: E402
for path in glob.glob(os.path.join(ROOT, "src/esdtools/tools/plotter/*.py")) + \
        glob.glob(os.path.join(ROOT, "src/esdtools/tools/map_workspace/*.py")):
    text = open(path, encoding="utf-8").read()
    assert "Advanced…" not in text and "Advanced\\u2026" not in text, path

# (1) Larger button text: the window's look, in the style sheet and the sizing.
from esdtools.app import window  # noqa: E402

old = (theme.BUTTON_FS, theme.SEGMENT_FS)
window.apply_button_look()
assert (theme.BUTTON_FS, theme.SEGMENT_FS) == (16, 14) and theme.BUTTON_FS > theme.FS
qss = theme.build_qss()
ghost = qss[qss.index("QPushButton#Ghost {"):]
# (Round 42: ordinary and Reset buttons share the choices' size, so a card's
# buttons and choices read alike; the page's own action buttons stay larger.)
assert "font-size: 14px" in ghost[:ghost.index("}")]
seg = qss[qss.index("QPushButton#Segment {"):]
assert "font-size: 14px" in seg[:seg.index("}")]
prim = qss[qss.index("QPushButton#Primary {"):]
assert "font-size: 16px" in prim[:prim.index("}")]
theme.BUTTON_FS, theme.SEGMENT_FS = old
print("COLORBAR CARD OK")
os._exit(0)
