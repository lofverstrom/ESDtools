import sys
import os
import re
sys.path.insert(0, os.path.dirname(__file__))
import fake_pyside6; fake_pyside6.install()
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src")); os.chdir(ROOT)
from esdtools.ui import theme
theme.apply_theme(sys.argv[1])
from esdtools.ui import studio as studio_ui
S = studio_ui.studio(); cm = studio_ui.colormaps()
old = set(v.upper() for v in theme.STUDIO_BASE.values()) | {k.upper() for k in ["#B8B8C0","#4A4778","#23222E","#2A2839","#25243A","#2E2F37","#34353D","#202127","#7E7E8A","#1B1B22","#2A2B31","#63636E","#6E6E7A","#C7C7D1","#24232E","#35333F"]}
LEFT = []
def scan(name, mod):
    bad = []
    for k, v in vars(mod).items():
        if isinstance(v, str):
            for h in re.findall(r"#[0-9A-Fa-f]{6}\b", v):
                if h.upper() in old: bad.append((k, h))
            if "rgba(127" in v or "rgba(32, 33" in v or "rgba(23, 24" in v: bad.append((k, "rgba"))
    print(name, "leftover:", bad[:20])
    LEFT.extend(bad)
scan("PS theme", S.T)
scan("cmap widgets", cm.W)
print("theme text", S.T.TEXT, "card", S.T.CARD)
print("THEME OK" if not LEFT else f"THEME LEFTOVERS {len(LEFT)}")
