"""Settings > Tidy units and Units in reach the map's render processes
(started fresh, so they would otherwise draw with the defaults)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from esdtools.core import unit_text  # noqa: E402
from esdtools.maps import render_core  # noqa: E402


def test_unit_settings_travel_to_a_render_process():
    was = unit_text.ENABLED, unit_text.BRACKETS
    try:
        unit_text.ENABLED, unit_text.BRACKETS = False, "brackets"
        given = render_core.prefs()
        assert given["tidy_units"] is False and given["unit_brackets"] == "brackets"
        # a render process starts with the defaults ...
        unit_text.ENABLED, unit_text.BRACKETS = True, "parens"
        render_core.apply_prefs(given)
        # ... and draws with the window's settings
        assert unit_text.ENABLED is False and unit_text.BRACKETS == "brackets"
        assert unit_text.labelled("u", "m s-1") == "u [m s-1]"
    finally:
        unit_text.ENABLED, unit_text.BRACKETS = was


def test_a_style_name_alone_leaves_units_alone():
    was = unit_text.ENABLED, unit_text.BRACKETS
    try:
        unit_text.ENABLED, unit_text.BRACKETS = False, "brackets"
        render_core.apply_prefs("light")
        assert (unit_text.ENABLED, unit_text.BRACKETS) == (False, "brackets")
    finally:
        unit_text.ENABLED, unit_text.BRACKETS = was


def test_data_read_before_gets_the_label_as_set_now():
    """The colorbar's "Name (units)" is made when a layer is read; data kept
    from before (not read again) is labelled again as the settings are now."""
    import inspect

    import numpy as np
    from esdtools.render import layer_data as LD
    was = unit_text.ENABLED, unit_text.BRACKETS
    try:
        unit_text.ENABLED, unit_text.BRACKETS = True, "parens"
        d = LD.LayerData(0, "filled", "Layer 1", np.arange(3.0), np.arange(2.0),
                         z=np.zeros((2, 3)))
        d.label = LD._labelled("wind", "m s-1")
        d.label_name, d.label_units = "wind", "m s-1"
        assert d.label == "wind (m/s)"
        unit_text.BRACKETS = "brackets"
        LD.fresh_label(d)
        assert d.label == "wind [m/s]"
        unit_text.ENABLED = False
        LD.fresh_label(d)
        assert d.label == "wind [m s-1]"
        # every prepared layer (read now, or kept from before) is labelled again
        assert "fresh_label(d)" in inspect.getsource(LD._prepare_layers)
    finally:
        unit_text.ENABLED, unit_text.BRACKETS = was
