"""A colormap loaded on a layer without a Colormap Studio project (a script,
a list, a .cpt) gets one (core/colormap_files.project_for), so Open colormap
studio shows it on the tab that edits it: Discretize for boxes, Rebalance
(as an imported colormap) for a smooth one."""
from esdtools.core import colormap_files as cf


def test_boxes_go_to_discretize():
    p = cf.project_for("five", ["#ff0000", "#00FF00", "#0000ff", "#FFFFFF", "#000000"])
    assert p["tab"] == "discretize" and p["name"] == "five"
    assert p["tabs"]["discretize"]["colors"] == ["#FF0000", "#00FF00", "#0000FF",
                                                 "#FFFFFF", "#000000"]


def test_a_ramp_goes_to_rebalance_as_imported():
    ramp = [f"#{v:02X}{v:02X}{v:02X}" for v in range(0, 256, 4)]          # 64 colors
    p = cf.project_for("grey", ramp)
    assert p["tab"] == "rebalance"
    assert p["imported"] == {"Imported: grey": ramp}
    reb = p["tabs"]["rebalance"]
    assert reb["cmap_name"] == "Imported: grey" and reb["source_key"] == "studio"


def test_a_tables_bands_are_the_boxes():
    ramp = ["#000000"] * 100 + ["#FFFFFF"] * 156
    p = cf.project_for("two", ramp, discrete=["#000000", "#FFFFFF"])
    assert p["tab"] == "discretize" and p["tabs"]["discretize"]["colors"] == ["#000000",
                                                                            "#FFFFFF"]
