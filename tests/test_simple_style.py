"""The simple script (export/simple_code.py) keeps the plot's plain
matplotlib styling: the map's and the colorbar's places, the colorbar's
label, numbers, tick marks, words and outline, the titles' size, weight,
color and gap, see-through layers, the arrows' heads and outlines and the
reference arrow's label, the contour labels' options."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)


def test_styles_written():
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.colors import Normalize
    import test_figure_code as TF
    import test_speed as TS
    from esdtools.core import data_model as dm
    from esdtools.core import map_bridge as mb
    from esdtools.export import simple_code
    from esdtools.render import map_render as mr

    @TS.with_fakes
    def go():
        pj, cg = mb._modules
        cg.script = TF._fake_map_script
        lon, lat = np.arange(0.0, 360.0, 10.0), np.arange(-80.0, 81.0, 10.0)
        z = np.cos(np.deg2rad(lat))[:, None] + 0 * lon
        a = mr.LayerData(0, "filled", "T", lon, lat, z=z)
        b = mr.LayerData(1, "contour", "P", lon, lat, z=z)
        v = mr.LayerData(2, "vector", "W", lon, lat, u=z, v=z)
        bar = {"rect": [0.1, 0.12, 0.7, 0.03], "orientation": "horizontal", "extend": "max",
               "ticks": None, "label": "T [K]", "label_kw": {"fontsize": 11.0,
                                                           "fontweight": "bold"},
               "color": "#222222", "tick_color": "#333333", "tick_size": 9.0,
               "tick_kw": {"fontstyle": "italic"},
               "marks": {"dir": "in", "length": 5.0, "width": 1.2, "labels":
                         [(0.0, "cold"), (1.0, "warm")], "rotation": 30.0, "minor": "off"},
               "mark_color": "#444444", "outline": "#555555"}
        log = [{"call": "filled", "layer": a, "levels": np.linspace(0, 1, 11),
                "cmap": matplotlib.colormaps["viridis"], "norm": Normalize(0, 1),
                "extend": "max", "alpha": 0.7, "cyclic": False, "bar": bar},
               {"call": "contour", "layer": b, "levels": np.linspace(0, 1, 6),
                "style": {"colors": "#000000", "linewidths": 1.0, "linestyles": ["-"],
                          "alpha": 0.5},
                "labels": True, "label_size": 7.0,
                "label_opts": {"size": 9.0, "color": "#AA0000", "decimals": 1,
                               "inline": True, "every": 2}},
               {"call": "quiver", "layer": v,
                "kw": {"regrid_shape": 20, "color": "#111111", "scale": 300.0,
                       "width": 0.003, "headwidth": 4.0, "headlength": 5.0,
                       "headaxislength": 4.5, "edgecolor": "#FFFFFF", "linewidth": 0.8,
                       "pivot": "middle", "angles": "uv", "alpha": 1.0},
                "key": {"x": 0.9, "y": 1.02, "value": 10.0, "label": "10 m/s",
                        "kw": {"labelpos": "W", "labelcolor": "#000000",
                               "fontproperties": {"size": 9.0}, "zorder": 50}}},
               {"call": "title", "text": "Hello", "kw": {"loc": "left", "fontsize": 15.0,
                                                         "fontweight": "bold",
                                                         "color": "#123456", "pad": 12.0}},
               {"call": "figure", "size": (8.0, 5.0), "facecolor": "#fafafa",
                "ax_rect": [0.1, 0.2, 0.8, 0.7], "xlim": None, "ylim": None,
                "font_family": "DejaVu Serif",
                "state": {"projection": "PlateCarree", "params": {}, "zoom": 1.0,
                          "ox": 0.0, "oy": 0.0, "content": {"gridlines": True,
                                                            "labels": True}}}]
        real = mr.record_figure
        mr.record_figure = lambda *a_, **k_: log
        try:
            specs = [dm.LayerSpec(name=n, plot_type=k, path="/d.nc", variable="tas",
                                  v_variable="tas" if k == "vector" else "")
                     for n, k in (("T", "filled"), ("P", "contour"), ("W", "vector"))]
            text = simple_code.script({}, specs, [a, b, v], {}, TF._store(), 8, 5, "t")
        finally:
            mr.record_figure = real
        compile(text, "<simple>", "exec")
        for want in (
                "plt.rcParams['font.family'] = 'DejaVu Serif'",
                "fig = plt.figure(figsize=(8.0, 5.0), facecolor='#fafafa')",
                "ax = fig.add_axes([0.1, 0.2, 0.8, 0.7], projection=",
                "gl.xlabel_style = gl.ylabel_style = {'size': 8",
                "extend='max', alpha=0.7",
                "cax = fig.add_axes([0.1, 0.12, 0.7, 0.03])",
                "cb = fig.colorbar(shading, cax=cax, orientation='horizontal', extend='max')",
                "cb.set_ticks([0.0, 1.0], labels=['cold', 'warm'])",
                "cb.set_label('T [K]', fontsize=11.0, fontweight='bold', color='#222222')",
                "direction='in', length=5.0, width=1.2, color='#444444', labelrotation=30.0",
                "number.set_fontstyle('italic')",
                "cb.outline.set_edgecolor('#555555')",
                "linestyles='-', alpha=0.5",
                "labelled = lines.levels[::2]",
                "ax.clabel(lines, labelled, fontsize=9.0, colors='#AA0000', fmt='%.1f')",
                "headwidth=4.0", "pivot='middle'", "edgecolor='#FFFFFF', linewidth=0.8",
                "labelpos='W'", "fontproperties={'size': 9.0}",
                "ax.set_title('Hello', loc='left', fontsize=15.0, fontweight='bold', "
                "color='#123456', pad=12.0)"):
            assert want in text, (want, text)
        assert "zorder=50" not in text and "headlength=" not in text, "defaults left out"
    go()
