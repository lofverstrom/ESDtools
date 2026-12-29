"""Figure tab › ⚙ Axis labels: a Section's or Hovmöller's latitude and
longitude numbers as 30°S / 120°W, or as numbers with the units in the label."""
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from esdtools.render import section_render as SR  # noqa: E402
from esdtools.render.defaults import DEFAULT_OPTIONS  # noqa: E402


def test_latitude_numbers():
    assert [SR.degree_text(v, "ns") for v in (-30, 0, 45.5, 90)] == ["30°S", "0°", "45.5°N", "90°N"]
    assert SR.degree_text(-30.0, "signed") == "-30"


def test_longitude_numbers():
    assert [SR.degree_text(v, "ew") for v in (-120, 0, 60, 180, 240, 360, -180)] == \
        ["120°W", "0°", "60°E", "180°", "120°W", "0°", "180°"]
    assert [SR.degree_text(v, "360") for v in (-120, 0, 240, 360)] == ["240", "0", "240", "0"]


def test_formats_follow_the_settings_and_the_axis():
    sec = dict(DEFAULT_OPTIONS["section"])
    lat = types.SimpleNamespace(geo="lat", label="latitude (°N)")
    lon = types.SimpleNamespace(geo="lon", label="longitude (°E)")
    depth = types.SimpleNamespace(geo="", label="depth (m)")
    # by default as before: numbers, the units in the label
    assert SR.degree_format(lat, sec) == "signed" and SR.degree_format(lon, sec) == "360"
    assert SR.auto_label(lat, sec) == "latitude (°N)"
    sec.update(label_lat_format="ns", label_lon_format="ew")
    assert SR.degree_format(lat, sec) == "ns" and SR.degree_format(lon, sec) == "ew"
    # the numbers say °S / °W: the label doesn't repeat it
    assert SR.auto_label(lat, sec) == "latitude" and SR.auto_label(lon, sec) == "longitude"
    assert SR.degree_format(depth, sec) == "" and SR.auto_label(depth, sec) == "depth (m)"


def test_a_drawn_section_reads_30S():
    """The numbers along a drawn latitude × longitude Hovmöller-like plot."""
    import numpy as np

    from esdtools.core import slicing
    from esdtools.render import layer_data as LD
    lat, lon = np.arange(-60.0, 61.0, 30.0), np.arange(0.0, 360.0, 60.0)
    d = LD.LayerData(0, "filled", "Layer 1", lon, lat, z=np.add.outer(lat, lon * 0.1),
                     view="section", grid="section",
                     xaxis=slicing.Axis("lon", lon, "longitude (°E)", geo="lon"),
                     yaxis=slicing.Axis("lat", lat, "latitude (°N)", geo="lat"))
    d.settings = LD.layer_settings(d, {"colorbar": False})
    opts = {"section": dict(DEFAULT_OPTIONS["section"], label_lat_format="ns",
                            label_lon_format="ew", y_at=[-60, -30, 0, 30, 60],
                            x_at=[0, 120, 240])}
    fig = SR.build_figure({}, [d], 640, 400, opts=opts)
    fig.canvas.draw()
    ax = fig.axes[0]
    assert [t.get_text() for t in ax.get_yticklabels()] == ["60°S", "30°S", "0°", "30°N", "60°N"]
    assert [t.get_text() for t in ax.get_xticklabels()] == ["0°", "120°E", "120°W"]
    assert ax.get_xlabel() == "longitude" and ax.get_ylabel() == "latitude"


def test_plot_background_on_a_section():
    """Figure tab › Plot background colors the figure round a section."""
    import matplotlib.colors as mcolors
    import numpy as np

    from esdtools.core import slicing
    from esdtools.render import layer_data as LD
    lat, lev = np.arange(-60.0, 61.0, 30.0), np.array([1000.0, 500.0, 100.0])
    d = LD.LayerData(0, "filled", "Layer 1", lat, lev, z=np.add.outer(lev * 0.01, lat),
                     view="section", grid="section",
                     xaxis=slicing.Axis("lat", lat, "latitude (°N)", geo="lat"),
                     yaxis=slicing.Axis("plev", lev, "pressure (hPa)", vertical=True))
    d.settings = LD.layer_settings(d, {"colorbar": False})
    opts = {"section": dict(DEFAULT_OPTIONS["section"], figure_color="#0B0C0F")}
    fig = SR.build_figure({}, [d], 400, 300, opts=opts)
    assert mcolors.to_hex(fig.get_facecolor()) == "#0b0c0f"


def test_a_log_axis_reads_in_plain_numbers():
    """A log pressure axis: 1000, 100, 10 (not 10³, 10², 10¹), and every tick
    the Figure tab lists numbered."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FixedLocator
    fig, ax = plt.subplots()
    ax.plot([1, 2], [1000, 1])
    ax.set_yscale("log")
    SR._plain_log_numbers(ax.yaxis)
    ax.yaxis.set_major_locator(FixedLocator([1000, 500, 100, 10, 1]))
    fig.canvas.draw()
    labels = [t.get_text() for t in ax.get_yticklabels()]
    plt.close(fig)
    assert sorted(labels, key=float) == ["1", "10", "100", "500", "1000"], labels
