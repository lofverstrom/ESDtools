"""export/movie.py: the PNG frames kept beside a movie at a resolution of
their own (the Movie page's "at ... px wide"), the movie's shape, the figure
the same (its resolution scaled to the size)."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from esdtools.export import movie  # noqa: E402


def _job(**kw):
    base = dict(layers=[], store=None, state={}, opts={}, deltas=[0], width_px=1600,
                height_px=900, dpi=160.0)
    base.update(kw)
    return movie.MovieJob(**base)


def test_frames_size():
    assert movie.frames_size(_job()) == (1600, 900, 160.0), "0: the movie's"
    assert movie.frames_size(_job(frames_width_px=1600)) == (1600, 900, 160.0)
    w, h, dpi = movie.frames_size(_job(frames_width_px=3200))
    assert (w, h) == (3200, 1800) and np.isclose(dpi, 320.0), "twice as sharp, same figure"
    w, h, dpi = movie.frames_size(_job(frames_width_px=800))
    assert (w, h) == (800, 450) and np.isclose(dpi, 80.0)


def test_frame_drawn_again_only_when_its_size_differs():
    calls = []
    real = movie.mr.render

    def render(state, datas, w, h, dpi, opts):
        calls.append((w, h, dpi))
        return np.zeros((h, w, 4), np.uint8)
    movie.mr.render = render
    try:
        picture = np.ones((900, 1600, 3), np.uint8)
        same = movie.frame_rgb(_job(), [], {}, picture)
        assert same is picture and calls == [], "the movie's own picture"
        big = movie.frame_rgb(_job(frames_width_px=2400), [], {}, picture)
        assert big.shape == (1350, 2400, 3) and calls == [(2400, 1350, 240.0)]
    finally:
        movie.mr.render = real
