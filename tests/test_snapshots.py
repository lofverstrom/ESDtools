"""Snapshots to compare (core/snapshots.py): kept by layer uid, brought back
onto the layers there are now, named from what changed, and read from a plot
file with every part checked."""
import base64
import copy

from esdtools.core import data_model as dm
from esdtools.core import snapshots as S

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _page(alpha=None, cmap=None, projection="PlateCarree", visible=True):
    settings = {}
    if alpha is not None:
        settings["alpha"] = alpha
    if cmap is not None:
        settings["cmap"] = cmap
    return {"map": {"projection": projection, "zoom": 1.0},
            "figure": {"titles": {"center": ""}, "caption": ""},
            "layers": [{"settings": settings, "vector_style": None, "visible": visible},
                       {"settings": {}, "vector_style": None, "visible": True}]}


def _layers():
    return [dm.LayerSpec(name="Layer 1", variable="tas"), dm.LayerSpec(name="Layer 2")]


def test_kept_by_uid_and_brought_back():
    layers = _layers()
    snap = S.make(_page(alpha=0.6, cmap="RdBu"), layers, JPEG, "Blue and red")
    assert set(snap.state["layers"]) == {layers[0].uid, layers[1].uid}
    assert snap.picture == JPEG and snap.name == "Blue and red"
    now = _page(cmap="magma", projection="Robinson")
    back = S.restored(snap, now, layers)
    assert back["layers"][0]["settings"] == {"alpha": 0.6, "cmap": "RdBu"}
    assert back["map"]["projection"] == "PlateCarree"
    assert now["layers"][0]["settings"] == {"cmap": "magma"}, "the page's own: untouched"


def test_a_layer_added_since_is_left_as_it_is():
    layers = _layers()
    snap = S.make(_page(alpha=0.6), layers, JPEG)
    new = dm.LayerSpec(name="Layer 3")
    now = _page(cmap="magma")
    now["layers"] = [now["layers"][0], {"settings": {"cmap": "x"}, "visible": False}]
    back = S.restored(snap, now, [layers[0], new])
    assert back["layers"][0]["settings"] == {"alpha": 0.6}
    assert back["layers"][1] == {"settings": {"cmap": "x"}, "visible": False}
    assert S.known_layers(snap, [new]) == 0 and S.known_layers(snap, layers) == 2


def test_names_from_what_changed():
    layers = _layers()
    first = S.make(_page(), layers, JPEG, S.auto_name(1, None, _page(), layers))
    assert first.name == "1 · First"
    assert S.auto_name(2, first, _page(cmap="magma"), layers) == "2 · Colormap → magma"
    assert S.auto_name(3, first, _page(), layers) == "3 · Same as 1"


def test_plot_file_round_trip_and_checks():
    layers = _layers()
    snaps = [S.make(_page(alpha=0.6), layers, JPEG, "One"),
             S.make(_page(), layers, PNG, "Two")]
    again = S.from_doc(copy.deepcopy(S.to_doc(snaps)))
    assert [s.name for s in again] == ["One", "Two"]
    assert again[0].picture == JPEG and again[1].picture == PNG
    assert again[0].state["layers"][layers[0].uid]["settings"] == {"alpha": 0.6}
    # Hostile or broken rows: skipped, or without the picture.
    bad = [{"state": "x"}, 7, {"state": {"layers": []}, "name": "N" * 500,
                                "picture": base64.b64encode(b"GIF89a....").decode(),
                                "id": "../../etc"},
           {"state": {}, "picture": "not base64 !!"}]
    rows = S.from_doc(bad)
    assert len(rows) == 2
    assert rows[0].picture == b"" and len(rows[0].name) == S.MAX_NAME
    assert rows[0].sid == "etc" and rows[0].state["layers"] == {}
    assert rows[1].picture == b""
    assert S.from_doc("nope") == []
    assert len(S.from_doc([S.to_doc(snaps)[0]] * 40)) == S.MAX_SNAPSHOTS


def test_only_pictures_it_knows():
    assert S.picture_ok(JPEG) and S.picture_ok(PNG)
    assert not S.picture_ok(b"GIF89a") and not S.picture_ok(b"")
    assert not S.picture_ok(b"\xff\xd8\xff" + b"0" * S.MAX_PICTURE)
    assert S.make(_page(), _layers(), b"<svg>").picture == b""


def test_kept_in_the_plot_file(tmp_path):
    from esdtools.core import plot_state
    layers = _layers()
    snaps = [S.make(_page(alpha=0.6), layers, JPEG, "One")]
    path = str(tmp_path / "plot.pstudio")
    doc = plot_state.make(layers, {}, {}, path, "1.0", tools={"snapshots": S.to_doc(snaps)})
    plot_state.write(path, doc)
    tools = {}
    plot_state.read(path, tools=tools)
    again = S.from_doc(tools.get("snapshots"))
    assert [s.name for s in again] == ["One"] and again[0].picture == JPEG
