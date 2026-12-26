"""Climate Analysis by topic: the Home tiles and sidebar entries, a tab per
analysis, the dataset carried across tabs, settings kept per analysis, Reset,
and the Settings switch back to one by one."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)

from esdtools.app import app_settings as prefs  # noqa: E402
from esdtools.tools.analysis import app as A  # noqa: E402
from esdtools.tools.analysis import catalog as cat  # noqa: E402
from esdtools.tools.analysis.topics import TopicPage  # noqa: E402

TITLES = ["Mean state & variability", "Time series & spectral analysis",
          "Modes of variability", "Correlation & regression", "Regridding & interpolation",
          "Gradients, divergence & vorticity", "Circulation & wave fluxes"]
assert [t.title for t in cat.TOPICS] == TITLES
# Every analysis is in exactly one topic.
listed = [k for t in cat.TOPICS for k in t.analyses]
assert sorted(listed) == sorted(a.key for a in cat.ANALYSES) and len(set(listed)) == len(listed)
assert not set(cat.TOPICS_BY_KEY) & set(cat.ANALYSES_BY_KEY), "keys can't clash"

assert prefs.get("analysis_topics") is True, "by topic is the default"
# The fake QSettings keeps nothing: a dict for the preferences here.
_store = {}
_get = prefs.get
prefs.get = lambda key: _store.get(key, _get(key))
prefs.put = lambda key, value: _store.__setitem__(key, value)
w = A.ClimateAnalysis()
assert w.grouped
titles = [b.full_text.strip().replace("&&", "&") for b in w.nav_buttons]
assert titles == ["All apps", "Home", "Data", *TITLES, "Results", "Settings", "How to", "About",
                  "How to cite"], titles
home = w.home_page
assert len(home.tiles) == len(TITLES)
badges = {t.key: t for t in cat.TOPICS}
assert all(t.ready for t in cat.TOPICS), "every topic has something that runs"

# A tile opens the topic, on its first tab.
home.tiles[2].clicked.emit()
assert w.current_tool() == "modes"
modes = w._tool_pages["modes"]
assert isinstance(modes, TopicPage) and modes.current == "eof"
assert w.reset_btn.isVisible() and w.home_btn.isVisible()
# An analysis by its own key: its topic, on its tab.
assert w.show_tool("regression")
rel = w._tool_pages["relations"]
assert w.current_tool() == "relations" and rel.current == "regression"
assert rel.tabs.value() == "regression"
assert w.page("regression") is rel.pages["regression"], "page(analysis) is its tab"
# The tab shows what the analysis does under the tabs.
assert rel.about.text() == cat.ANALYSES_BY_KEY["regression"].about
rel.show_tab("correlation")
assert rel.current == "correlation" and rel.stack.currentWidget() is rel.pages["correlation"]
# Coming-soon tabs say so.
assert w.page("climatology") is not None
w.show_tool("mean_state")
ms = w._tool_pages["mean_state"]
assert "Coming soon" not in ms.about.text(), "Mean state & variability runs now"
w.show_tool("filtering")
assert "Coming soon" not in w._tool_pages["time_spectral"].about.text(), "filters run now"
assert all(a.ready for a in cat.ANALYSES_BY_KEY.values()), "every analysis runs"
w.show_tool("regrid")
assert "Coming soon" not in w._tool_pages["regrid"].about.text(), "regridding runs now"
assert [ms.tabs._buttons[k].text() for k in ms.topic.analyses] == \
    ["Climatologies", "Anomalies", "Statistics", "Bootstrapping"]

# The dataset goes with you from tab to tab.
w.data_page.add_dataset()
names = [i.name for i in w.session.inputs]
reg = rel.pages["regression"]
cor = rel.pages["correlation"]
for p in (reg, cor):
    for n in names:                                  # usable in the fake session
        if p.input_combo.findData(n) < 0:
            p.input_combo.addItem(n, n)
cor.select_input(names[1])
rel.show_tab("regression")
assert reg.input_combo.currentData() == names[1], reg.input_combo.currentData()

# Settings kept per analysis (the same keys as one by one), and restored.
eof = w.page("eof")
eof.options.controls["modes"].setValue(7)
states = w.tool_states()
assert "modes" not in states and states["eof"]["options"]["modes"] == 7
w2 = A.ClimateAnalysis(grouped=True)
w2.saved_pages = dict(states)
assert w2.page("eof").options.values()["modes"] == 7
# ... and they carry over to one by one.
w3 = A.ClimateAnalysis(grouped=False)
w3.saved_pages = dict(states)
assert w3.page("eof").options.values()["modes"] == 7

# Reset: the tab showing; Reset everything: every tab.
w.show_tool("eof")
assert "lag" in reg.options.controls
reg.options.controls["lag"].setValue(3)
assert w.reset_page("modes", ask=False)
assert eof.options.values()["modes"] == 3
eof.options.controls["modes"].setValue(9)
assert w.reset_all(ask=False)
assert eof.options.values()["modes"] == 3
assert reg.options.values()["lag"] == cat.defaults(reg.analysis)["lag"]

# Data's Analyse: Home; the topic picked starts with that dataset.
w.analyse(names[0])
assert w.current_tool() == "home"
w.home_page.tiles[3].clicked.emit()
assert w.current_tool() == "relations"

# Settings: Analyses by topic / one by one (from the next start).
s = w.page("settings")
assert s.layout_choice.value() == "topics"
s.layout_choice._pick("each")
assert prefs.get("analysis_topics") is False
assert "next start" in s.theme_note.text()
w4 = A.ClimateAnalysis()
assert not w4.grouped and len(w4.home_page.tiles) == len(cat.ANALYSES)
s.layout_choice._pick("topics")
assert prefs.get("analysis_topics") is True
print("ANALYSIS TOPICS OK")
os._exit(0)
