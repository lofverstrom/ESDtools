"""The colors of the colorbar's end flags (under, over) chosen by
hand, in the drawing and in exported scripts."""
from __future__ import annotations

import copy
import os
import sys

from matplotlib.colors import to_hex

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_figure_code as TF  # noqa: E402
import test_speed as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import map_bridge as mb  # noqa: E402
from esdtools.render import defaults as D  # noqa: E402
from esdtools.render import fields as FL  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402


def test_end_colors_defaults_and_helper():
    for kind in ("filled", "gridded"):
        s = D.settings_for(kind, {})
        assert s["under_color"] is None and s["over_color"] is None
    import matplotlib.pyplot as plt
    base = plt.get_cmap("viridis")
    assert FL.end_colors(base, {}) is base, "automatic: the colormap as it is"
    got = FL.end_colors(base, {"under_color": "#112233", "over_color": "#445566"})
    assert to_hex(got.get_under()) == "#112233" and to_hex(got.get_over()) == "#445566"
    assert to_hex(base.get_under()) != "#112233", "a copy: the shared colormap untouched"
    assert FL.end_colors(base, {"over_color": "#445566"}, single="#888888") is base


def _layer(kind, **s):
    i = 0 if kind == "filled" else 2
    d = copy.copy(TS._layers()[i])
    d.index = 0
    d.settings = mr.settings_for(kind, dict(d.settings, extend="both", alpha=1.0, **s))
    return d


def test_end_colors_drawn():
    @TS.with_fakes
    def go():
        for kind in ("filled", "gridded"):
            for style in ("discrete", "continuous"):
                d = _layer(kind, under_color="#0000FF", over_color="#FF0000",
                           cbar_style=style)
                log = mr.record_figure(TS.STATE, [d], 700, 420, 100.0, {"thin": False})
                cmap = next(r for r in log if r["call"] == kind)["cmap"]
                assert to_hex(cmap.get_under()) == "#0000ff", (kind, style)
                assert to_hex(cmap.get_over()) == "#ff0000", (kind, style)
    go()


def test_end_colors_in_scripts(tmp_path):
    from esdtools.core import plot_state
    from esdtools.export import export_code, simple_code

    @TS.with_fakes
    def go():
        pj, cg = mb._modules
        cg.script = TF._fake_map_script
        for kind in ("filled", "gridded"):
            d = _layer(kind, under_color="#0000FF", over_color="#FF0000")
            spec = dm.LayerSpec(name="T", plot_type=kind, path="/data/t.nc", variable="tas")
            doc = plot_state.make([spec], dict(TS.STATE), {}, str(tmp_path / "p.py"), "t")
            adv = export_code.script(dict(TS.STATE), [spec], [d], {"thin": False},
                                     TF._store(), doc, 8, 5, "t")
            simple = simple_code.script(dict(TS.STATE), [spec], [d], {"thin": False},
                                        TF._store(), 8, 5, "t")
            for text in (adv, simple):
                compile(text, "<script>", "exec")
                assert "'#0000FF'" in text.upper().replace('"', "'") or "#0000ff" in text, kind
            ns, fig = TF._run_script(adv, [d])
            cmaps = [c.cmap for ax in fig.axes for c in ax.collections + ax.images
                     if hasattr(c, "cmap")]
            assert any(to_hex(c.get_under()) == "#0000ff" for c in cmaps), kind
    go()
