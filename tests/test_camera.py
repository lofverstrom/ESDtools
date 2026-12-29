"""The movie's camera (export/camera.py): a globe turning round (a loop with
no jump, east as the Earth turns), and a flight between keyframes (longitudes
the short way round, the zoom by equal ratios, gentle starts and stops, the
view held before the first and after the last, keyframes in another
projection left out)."""
from __future__ import annotations

import pytest

from esdtools.export import camera as C

BASE = {"projection": "Orthographic", "params": {"central_longitude": 0.0,
                                                 "central_latitude": 20.0},
        "zoom": 1.0, "ox": 0.0, "oy": 0.0, "region": "Europe", "content": {"coastlines": True}}


def test_wrap():
    assert C.wrap(190.0) == -170.0 and C.wrap(-190.0) == 170.0 and C.wrap(180.0) == -180.0


def test_a_turning_globe_is_a_loop():
    frames = C.spin(BASE, 8)
    lons = [f["params"]["central_longitude"] for f in frames]
    assert lons == [0.0, -45.0, -90.0, -135.0, -180.0, 135.0, 90.0, 45.0], \
        "as the Earth turns: the centre steps west; the last a step short of the first"
    assert all(f["params"]["central_latitude"] == 20.0 for f in frames)
    assert all(f["region"] is None and f["content"] == BASE["content"] for f in frames)
    west = C.spin(BASE, 4, westward=True)
    assert [f["params"]["central_longitude"] for f in west] == [0.0, 90.0, -180.0, -90.0]
    two = C.spin(BASE, 4, turns=2)
    assert [f["params"]["central_longitude"] for f in two] == [0.0, -180.0, 0.0, -180.0]


def test_a_flat_map_turns_on_a_globe():
    flat = dict(BASE, projection="Robinson", params={"central_longitude": 40.0})
    frames = C.spin(flat, 2, globe=True)
    assert frames[0]["projection"] == "Orthographic"
    assert frames[0]["params"]["central_longitude"] == pytest.approx(40.0, abs=1.0)
    assert C.spin(flat, 2)[0]["projection"] == "Robinson", "or turns in its own projection"


def _view(lon, lat=0.0, zoom=1.0, proj="Orthographic"):
    return {"projection": proj, "params": {"central_longitude": lon, "central_latitude": lat},
            "zoom": zoom, "ox": 0.0, "oy": 0.0}


def test_a_flight_between_keyframes():
    frames = C.flight(BASE, [(2, _view(170.0, 0.0, 2.0)), (6, _view(-170.0, 40.0, 8.0))], 9,
                      ease=False)
    lons = [round(f["params"]["central_longitude"], 1) for f in frames]
    assert lons[:3] == [170.0, 170.0, 170.0], "held before the first keyframe"
    assert lons[4] == -180.0 and lons[6:] == [-170.0] * 3, "the short way round, then held"
    zooms = [round(f["zoom"], 3) for f in frames]
    assert zooms[4] == pytest.approx(4.0), "half way from 2× to 8× is 4×"
    assert frames[4]["params"]["central_latitude"] == pytest.approx(20.0)


def test_eased_moves_start_and_stop_gently():
    plain = C.flight(BASE, [(0, _view(0.0)), (10, _view(-100.0))], 11, ease=False)
    eased = C.flight(BASE, [(0, _view(0.0)), (10, _view(-100.0))], 11, ease=True)
    step = lambda fs, i: abs(fs[i + 1]["params"]["central_longitude"]  # noqa: E731
                             - fs[i]["params"]["central_longitude"])
    assert step(eased, 0) < step(plain, 0) and step(eased, 5) > step(plain, 5)
    assert eased[5]["params"]["central_longitude"] == pytest.approx(-50.0)


def test_keyframes_in_another_projection_are_left_out():
    keys = [(0, _view(0.0)), (5, _view(90.0, proj="Robinson")), (9, _view(-60.0))]
    assert "Robinson" in C.why_not(BASE, keys)
    frames = C.flight(BASE, keys, 10, ease=False)
    assert {f["projection"] for f in frames} == {"Orthographic"}
    assert frames[9]["params"]["central_longitude"] == pytest.approx(-60.0)
    assert C.why_not(BASE, keys[:1] + keys[2:]) == ""


def test_words_for_a_keyframe():
    assert C.describe(_view(-30.0, 45.0, 2.0)) == "Orthographic  ·  30°W, 45°N  ·  2.0×"
    assert C.is_close(_view(180.0), _view(-180.0)) and not C.is_close(_view(0.0), _view(1.0))
