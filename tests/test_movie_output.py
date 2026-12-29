"""export/movie.py's outputs: WebM (VP9) beside MP4 and GIF, a GIF kept
under a size (frames made smaller, then fewer), the poster frame beside the
movie, and the sizes for slides, square and phone."""
from __future__ import annotations

import os

import numpy as np
import pytest

from esdtools.export import movie


def _frames(n=12, w=320, h=200, seed=0):
    rng = np.random.default_rng(seed)
    return [rng.integers(0, 255, (h, w, 3), dtype=np.uint8) for _ in range(n)]


def test_webm_needs_an_ffmpeg_with_vp9():
    assert movie.FORMATS["webm"][1] == "webm" and movie.ENCODERS["webm"] == "libvpx-vp9"
    ok, why = movie.available("webm")
    assert ok or "WebM" in why
    assert movie.available("gif") == (True, "")


def test_a_webm_is_written(tmp_path):
    if not movie.available("webm")[0]:
        pytest.skip("no ffmpeg with VP9 here")
    path = str(tmp_path / "a.webm")
    w = movie.open_writer(path, "webm", 6, 64, 40)
    for f in _frames(4, 64, 40):
        w.write(f)
    w.close()
    with open(path, "rb") as fh:
        assert fh.read(4) == b"\x1a\x45\xdf\xa3", "a Matroska / WebM file"


def test_a_gif_kept_under_a_size(tmp_path):
    big = str(tmp_path / "big.gif")
    w = movie.open_writer(big, "gif", 6, 320, 200)
    for f in _frames():
        w.write(f)
    w.close()
    full = os.path.getsize(big)
    small = str(tmp_path / "small.gif")
    cap = full // 3
    w = movie.open_writer(small, "gif", 6, 320, 200, gif_max_bytes=cap)
    for f in _frames():
        w.write(f)
    w.close()
    assert os.path.getsize(small) <= cap
    assert w.shrunk.startswith("Made smaller to fit")
    from PIL import Image
    with Image.open(small) as im:
        assert im.size[0] < 320


def test_a_gif_that_fits_is_left_as_it_is(tmp_path):
    path = str(tmp_path / "fits.gif")
    w = movie.open_writer(path, "gif", 6, 64, 40, gif_max_bytes=50_000_000)
    for f in _frames(3, 64, 40):
        w.write(f)
    w.close()
    assert w.shrunk == ""


def test_the_poster_frame():
    assert movie.poster_index("", 10) == -1
    assert [movie.poster_index(k, 10) for k in ("first", "middle", "last")] == [0, 4, 9]
    assert movie.poster_path("/x/movie.mp4") == "/x/movie_poster.png"


def test_sizes_for_slides_square_and_phone():
    t = movie.SIZE_TARGETS
    assert t["slides"][1:] == (1920, (16.0, 9.0))
    assert t["square"][1:] == (1080, (1.0, 1.0))
    assert t["phone"][1:] == (1080, (9.0, 16.0))
