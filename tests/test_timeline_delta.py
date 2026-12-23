"""timeline.delta_to: a layer's own step turned into steps of the time bar
(a time-series window's click): Year by year one place a year; lined up by
time, the pace-setter's places nearest the date."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.core import timeline as TL  # noqa: E402


def _monthly(pos=0, index=0, n=36):
    return TL.LayerTime(pos, index, n, [f"m{i}" for i in range(n)],
                        values=[30.0 * i for i in range(n)])          # days


def _yearly(pos=1, index=0):
    # DJF seasons by their Decembers: steps 11, 23 (of a monthly file).
    return TL.LayerTime(pos, index, 2, ["DJF 2000/01", "DJF 2001/02"],
                        values=[330.0, 690.0], steps=[11, 23])


def test_own_places():
    y = _yearly(pos=0)
    assert TL.delta_to([y], 0, 23) == 1
    assert TL.delta_to([y], 0, 25) == 1, "a later month of the same winter"
    assert TL.delta_to([y], 0, 2) == 0, "before the first: the first"
    m = _monthly(index=14)
    assert TL.delta_to([m], 0, 20) == 6
    assert TL.delta_to([m], 5, 20) is None


def test_lined_up_by_time():
    old = TL.ALIGN
    TL.ALIGN = "hold"
    try:
        times = [_monthly(pos=0, index=3), _yearly(pos=1)]
        assert TL.by_time(times), ([TL._timed(t) for t in times], TL.ALIGN, TL.moving(times))
        assert TL.lead(times).pos == 0, TL.lead(times)
        assert TL.delta_to(times, 1, 23) == 20, "the monthly layer's December 2001"
        assert TL.delta_to(times, 0, 30) == 27
    finally:
        TL.ALIGN = old
