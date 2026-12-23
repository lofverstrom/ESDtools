"""Export › Python script, using ESD tools (export/esd_code.py): the plot as
calls to ESD tools itself (esdtools/api.py), each with only what differs
from the defaults; it runs, and Load… opens it again."""
import ast
import json

import esdtools as ESD
from esdtools.core import data_model as dm
from esdtools.core import plot_state
from esdtools.export import esd_code as E


def _panel():
    a = dm.LayerSpec(name="Temperature", auto_named=False, path="/data/atm.nc",
                     variable="tas", time_index=3, settings={"cmap": "RdBu_r"},
                     processing={"units_to": "degC"})
    b = dm.LayerSpec(name="B", path="/data/atm.nc", variable="u", v_variable="v",
                     plot_type="vector", vector_style="barbs")
    c = dm.LayerSpec(name="A - B", plot_type="filled",
                     combine={"expr": "A - B", "refs": {"A": a.uid, "B": a.uid}})
    return {"layers": [a.to_dict(), b.to_dict(), c.to_dict()],
            "map": {"projection": "PlateCarree", "params": {}, "zoom": 1.0, "ox": 0.0,
                    "oy": 0.0, "content": {"style": "light"}},
            "options": {"titles": {"left": "Hello"}, "thin": True, "stride": 3},
            "held": {"0": [250.0, 300.0]}, "screen_in": [9.0, 5.0], "aspect": 0.55}


def test_only_what_differs():
    assert E.changed({"a": 1, "b": {"c": 2, "d": 3}}, {"a": 1, "b": {"c": 2, "d": 4}}) \
        == {"b": {"d": 3}}
    assert E.changed({"a": None}, {"a": "x"}) == {"a": None}, "None is a value too"
    assert E.changed({"a": 1}, {"a": 1}) is E.SAME


def test_the_script(tmp_path=None):
    panel = _panel()
    doc = {"format": plot_state.FORMAT, "version": 1, "layers": panel["layers"]}
    text = E.script(panel, doc, "1.0.0", "Hello")
    ast.parse(text)
    assert "import esdtools as ESD" in text and "ESD.map('PlateCarree'" in text
    assert "tas = ESD.layer('/data/atm.nc', 'tas'," in text and "name='Temperature'," in text
    assert "settings={'cmap': 'RdBu_r'}" in text and "processing={'units_to': 'degC'}" in text
    assert "style='barbs'" in text and "v='v'" in text and "plot='vector'" in text
    assert f"uid='{panel['layers'][0]['uid']}'" in text, "a formula of layers points at it"
    assert "options={'titles': {'left': 'Hello'}}" in text, "the screen's thinning left out"
    assert "held={'0': [250.0, 300.0]}" in text and "width=9.0" in text
    assert plot_state.state_from_script(text)["layers"] == panel["layers"]
    nb = json.loads(E.notebook(panel, "1.0.0", "Hello"))
    assert any("ESD.plot(" in "".join(c["source"]) for c in nb["cells"])


def test_the_calls_build_what_the_app_has():
    spec = ESD.layer("/data/atm.nc", "tas", time=3, style="barbs", plot="vector", v="v")
    assert (spec.time_index, spec.vector_style, spec.v_variable) == (3, "barbs", "v")
    try:
        ESD.layer("/x.nc", "t", colour="red")
        raise AssertionError("an unknown setting is said")
    except TypeError:
        pass


def test_plot_draws_the_panel_as_the_multi_panel_figure_does():
    import matplotlib
    matplotlib.use("Agg")
    from esdtools import api
    from esdtools.render import composer, figure
    seen = {}

    def panel_layers(panel, store):
        seen["panel"] = panel
        return ["data"], ["layer 2: no file"]

    def build_figure(state, datas, w, h, dpi, opts, into=None):
        seen.update(state=state, datas=datas, size=(w, h), into=into)
        into.set_facecolor("#123456")
        return into

    old = composer.panel_layers, figure.build_figure
    composer.panel_layers, figure.build_figure = panel_layers, build_figure
    try:
        import warnings
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            fig = api.plot({"projection": "PlateCarree"}, [api.layer("/x.nc", "t")],
                           {"titles": {"left": "T"}}, width=8, height=4, held={0: [1, 2]})
        assert any("no file" in str(w.message) for w in caught)
    finally:
        composer.panel_layers, figure.build_figure = old
    assert seen["datas"] == ["data"] and seen["size"] == (800, 400)
    assert seen["panel"]["held"] == {"0": [1, 2]} and seen["panel"]["options"]["titles"]
    assert seen["into"] is not None and tuple(fig.get_size_inches()) == (8.0, 4.0)


def test_a_script_reads_its_files_itself():
    """A script using ESD tools runs on its own: nothing has opened its
    files (as Load Data does in the app), so the panel opens them; a file
    that isn't there is said, never a silent "nothing to draw"."""
    import os
    import tempfile
    import pytest
    xr = pytest.importorskip("xarray")
    pytest.importorskip("scipy")
    import numpy as np
    from esdtools.render import composer
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "t.nc")
    lat, lon = np.linspace(-80, 80, 9), np.linspace(0, 350, 12)
    xr.Dataset({"tas": (("lat", "lon"), np.ones((9, 12)), {"units": "K"})},
               coords={"lat": ("lat", lat, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(
        path, engine="scipy")
    good = dm.LayerSpec(name="T", path=path, variable="tas")
    gone = dm.LayerSpec(name="Gone", path=os.path.join(folder, "missing.nc"), variable="x")
    panel = {"layers": [good.to_dict(), gone.to_dict()], "map": {}, "options": {}}
    datas, problems = composer.panel_layers(panel, dm.DatasetStore())
    assert [d.name for d in datas] == ["T"], "opened by the panel itself"
    assert any("Gone" in p for p in problems), problems


def test_files_a_step_reads_are_private_too():
    import os
    from esdtools.core import private_paths as PP
    home = os.path.expanduser("~")
    spec = dm.LayerSpec(name="U", path=os.path.join(home, "w", "data", "u.nc"), variable="u",
                        processing={"mask_below": 15.0,
                                    "mask_file": os.path.join(home, "w", "data", "ws.nc")})
    with PP.writing(os.path.join(home, "w", "plot.py"), on=True):
        text = "\n".join(E.layer_call(spec, False))
    assert "'mask_file': os.path.join(HERE, 'data', 'ws.nc')" in text, text
    assert home not in text
