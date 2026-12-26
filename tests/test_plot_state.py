"""Saving and opening a whole plot (no Qt)."""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import plot_state  # noqa: E402


def test_round_trip_and_moved_data():
    with tempfile.TemporaryDirectory() as tmp:
        data = os.path.join(tmp, "data")
        os.makedirs(data)
        nc = os.path.join(data, "atm.nc")
        open(nc, "w").close()
        spec = dm.LayerSpec(name="Temperature", auto_named=False, path=nc, variable="tas",
                            time_index=5, settings={"cmap": "magma", "reverse": True},
                            processing={"unit_to": "degC"}, sync_time=False)
        state_path = os.path.join(tmp, "fig.pstudio")
        doc = plot_state.make([spec], {"projection": "Robinson"},
                              {"titles": {"left": "T"}, "stride": 4}, state_path, "0.1")
        plot_state.write(state_path, doc)
        layers, map_state, figure, warnings = plot_state.read(state_path)
        assert layers[0].to_dict() == spec.to_dict() and not warnings
        assert map_state["projection"] == "Robinson" and figure["stride"] == 4

        # The whole folder moves: the data is found relative to the .pstudio.
        moved = os.path.join(tmp, "moved")
        os.makedirs(moved)
        os.rename(data, os.path.join(moved, "data"))
        os.rename(state_path, os.path.join(moved, "fig.pstudio"))
        layers, _m, _f, warnings = plot_state.read(os.path.join(moved, "fig.pstudio"))
        assert layers[0].path == os.path.join(moved, "data", "atm.nc") and warnings


def test_rejects_other_files():
    with tempfile.NamedTemporaryFile("w", suffix=".pstudio", delete=False) as fh:
        fh.write('{"hello": 1}')
    try:
        plot_state.read(fh.name)
    except plot_state.StateError:
        pass
    else:
        raise AssertionError("should have refused")
    finally:
        os.unlink(fh.name)


def test_state_inside_a_script():
    with tempfile.TemporaryDirectory() as tmp:
        spec = dm.LayerSpec(path=os.path.join(tmp, "x.nc"), variable="tas",
                            settings={"cbar_label": 'odd """ label'})
        path = os.path.join(tmp, "fig.py")
        doc = plot_state.make([spec], {}, {"stride": 2}, path)
        with open(path, "w") as fh:
            fh.write('"""Exported."""\n' + "\n".join(plot_state.state_block(doc)) + "\nx = 1\n")
        layers, _m, figure, _w = plot_state.read(path)
        assert layers[0].settings["cbar_label"] == 'odd """ label' and figure["stride"] == 2
