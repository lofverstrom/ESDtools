"""Theme Builder: the color math, the light <-> dark guess, theme files and
installing, and the window: pick a part of the preview, change a color, undo,
switch versions, Use this theme."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)
THEMES = tempfile.mkdtemp()
os.environ["ESDTOOLS_THEME_DIR"] = THEMES

from esdtools.core import color_math as cm  # noqa: E402
from esdtools.core import theme_spec as ts  # noqa: E402

# -- color math --------------------------------------------------------------------------
for h in ("#2563EB", "#EEF2F8", "#1A2846", "#FFFFFF", "#000000", "#E5B567"):
    assert cm.from_oklch(*cm.to_oklch(h)) == h, h
assert round(cm.contrast("#FFFFFF", "#000000")) == 21
assert cm.contrast(cm.ensure_contrast("#777777", "#FFFFFF", 7), "#FFFFFF") >= 7

# -- light <-> dark: every important pair still reads -------------------------------------
for src in (ts.LIGHT_DEFAULT, ts.DARK_DEFAULT,
            {"page": "#FDF6E3", "card": "#FFFBEF", "field": "#FFFDF6", "border": "#E4DCC6",
             "text": "#3F535B", "muted": "#7B8B8F", "accent": "#268BD2", "light": True},
            {"page": "#2E3440", "card": "#3B4252", "field": "#434C5E", "border": "#4C566A",
             "text": "#ECEFF4", "muted": "#AEB6C4", "accent": "#88C0D0", "light": False}):
    other = ts.complement(src)
    assert other["light"] != bool(src["light"])
    assert cm.is_light(other["page"]) == other["light"], other
    for what, ratio, need in ts.contrast_report(other):
        assert ratio >= need - 0.05, (what, ratio, other)
    # the hue of the accent survives
    h0, h1 = cm.to_oklch(ts.complete(src)["accent"])[2], cm.to_oklch(other["accent"])[2]
    assert min(abs(h0 - h1), 360 - abs(h0 - h1)) < 12, (h0, h1)

# -- files -----------------------------------------------------------------------------------
theme = ts.new_theme("Sea glass")
path = ts.install(theme)
assert os.path.basename(path) == "sea-glass.cptheme"
back = ts.read_theme(path)
assert back["name"] == "Sea glass" and back["light"]["light"] and not back["dark"]["light"]
from esdtools.ui import theme as T  # noqa: E402
keys = T.load_user_themes()
assert keys == ["user:sea-glass:light", "user:sea-glass:dark"], keys
tokens = T.tokens_for(T.THEMES["user:sea-glass:dark"][2])
assert tokens["PAGE_BG"] == back["dark"]["page"] and "SWITCH_OFF" in tokens

# -- the window --------------------------------------------------------------------------------
from esdtools.tools.theme_builder import app as A  # noqa: E402
from esdtools.tools.theme_builder.roles import ROLES  # noqa: E402
sent = []
w = A.build_window(A.ThemeDoc(), send=sent.append)
doc = w.doc
assert w.inspector.role == "" and w.preview._selected is None, "starts with nothing picked"
# Try it: no outline; a part picked from Readability goes back to Pick colors
w.preview.set_pick_mode(False)
w.show_part("primary")
assert w.preview.pick_mode and w.inspector.role == "primary"
# every role in the preview can be picked, and every token it lists exists
tokens = doc.tokens()
for role, (_name, _what, colors) in ROLES.items():
    assert w.preview._find(role) is not None, role
    for _label, token in colors:
        assert token in tokens, (role, token)
w.preview.pick("sidebar")
assert [r.key for r in w.inspector._role_rows][:2] == ["SIDEBAR_TOP", "SIDEBAR_BOTTOM"]
# a base color: the dark version follows (linked)
row = w.inspector._role_rows[0]
row.hex.setText("#0F3D3E")
row._typed()
assert doc.spec("light")["sidebar_top"] == "#0F3D3E"
assert doc.spec("dark")["sidebar_top"] != ts.DARK_DEFAULT["sidebar_top"], "the dark one followed"
# a color set on its own, and put back
w.preview.pick("nav")
hover = [r for r in w.inspector._role_rows if r.key == "NAV_HOVER"][0]
hover.hex.setText("#224466")
hover._typed()
assert doc.is_override("NAV_HOVER") and hover.reset.isVisible()
w.inspector._reset("NAV_HOVER")
assert not doc.is_override("NAV_HOVER")
# undo / redo
w.undo()
assert doc.is_override("NAV_HOVER")
w.redo()
assert not doc.is_override("NAV_HOVER")
# the other version, by hand
w.link_switch.setChecked(False)
assert not doc.linked and "Keep the dark version in step" in w.link_label.text()
before = doc.spec("dark")["page"]
w.inspector._edited("page", "#F4F1EA", "base")
assert doc.spec("dark")["page"] == before, "not linked: the dark one stays"
w.make_other()
assert doc.spec("dark")["page"] != before
w.set_mode("dark")
assert doc.mode == "dark" and "light version" in w.make_act.text()
# start from a built-in theme
w.start_from("nord")
assert doc.mode == "dark" and doc.spec()["page"] == "#2E3440"
# Use this theme: installed, chosen, and the app told
doc.set_name("Fjord")
w.use_theme()
assert os.path.exists(os.path.join(THEMES, "fjord.cptheme"))
assert sent and sent[-1]["theme"] == "user:fjord:dark"
# the plug-in link on the app's side lists and chooses it
from esdtools.tools.theme_builder.link import ThemeBuilderLink, fill_theme_combo  # noqa: E402
from PySide6.QtWidgets import QComboBox  # noqa: E402
link = ThemeBuilderLink()
got = []
link.chosen.connect(got.append)
link.host.received.emit({"theme": "user:fjord:dark"})
assert got == ["user:fjord:dark"]
box = QComboBox()
fill_theme_combo(box, "user:fjord:dark", grouped=True)
assert box.currentData() == "user:fjord:dark"
# A color by name in the box: it becomes its hex code.
w.preview.pick("card")
row = w.inspector._role_rows[0]
assert row.key == "CARD_BG"
row.hex.setText("teal")
row._typed()
assert row.hex.text() == "#008080" and doc.spec()["card"] == "#008080", row.hex.text()
row.hex.setText("no such color")
row._typed()
assert row.hex.text() == "#008080", "back to the color in use"
# The swatch opens the color picker the other tools use.
from esdtools.ui import color_picker  # noqa: E402
asked = []
color_picker.ColorPickerDialog.get_color = staticmethod(
    lambda current, title, parent=None, **k: asked.append((current, title)) or "#112233")
w.inspector.choose("CARD_BG", "token")
assert asked and asked[0][0] == "#008080" and "Background" in asked[0][1]
assert doc.spec()["card"] == "#112233"
# Readability: under the preview; a click shows the part and its colors
pairs = w.readability.pairs
assert [p.what for p in pairs][0] == "Text on cards" and "aim for 7" in pairs[0].value.text()
pairs[2].clicked.emit(pairs[2].what)            # Text on the accent
assert w.inspector.role == "primary"
assert [r.key for r in w.inspector._role_rows][:2] == ["ACCENT", "ON_ACCENT"]
# Settings: built-in themes and yours in two lists; delete one of yours.
from esdtools.tools.theme_builder.link import ThemePicker  # noqa: E402
from esdtools.ui import widgets as W  # noqa: E402
picker = ThemePicker("user:fjord:dark")
assert picker.user.currentData() == "user:fjord:dark" and picker.builtin.currentData() is None
assert picker.delete_btn.isEnabled() and ts.theme_dir() in picker.where.text()
chosen = []
picker.changed.connect(chosen.append)
picker.builtin.setCurrentIndex(picker.builtin.findData("nord"))
assert chosen == ["nord"] and picker.user.currentData() is None and not picker.delete_btn.isEnabled()
picker.set_value("user:fjord:light")
W.confirm = lambda *a, **k: True
import esdtools.tools.theme_builder.link as L  # noqa: E402
picker._delete()
assert not os.path.exists(os.path.join(THEMES, "fjord.cptheme"))
assert chosen[-1] == L.DEFAULT_THEME and picker.user.findData("user:fjord:dark") < 0
print("THEME BUILDER OK")
os._exit(0)
