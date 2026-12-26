"""
movie.py

Stepping through time into a movie (MP4 or GIF), or into one image per
frame. Each frame is read, pre-processed and drawn exactly as the Plot page
draws it, with the layers moved in time as timeline.py describes. No Qt:
the Movie page runs `make_movie` on a worker thread.

MP4 needs ffmpeg: the imageio-ffmpeg package brings its own
(pip install imageio-ffmpeg), or one on the PATH is used. GIF needs only
Pillow, which comes with matplotlib.
"""
from __future__ import annotations

import dataclasses
import os
import shutil
import subprocess
import tempfile
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.core import data_model as dm
from esdtools.render import map_render as mr
from esdtools.core import perf
from esdtools.core import timeline

#: format key -> (menu words, extension)
FORMATS = {"mp4": ("MP4 video (H.264)", "mp4"), "gif": ("Animated GIF", "gif")}
#: How each frame's colors are ranged.
COLOR_MODES = {
    "held": "Held: every frame uses the current step's range",
    "span": "Span: the range over all frames (reads every frame twice)",
    "each": "Each frame its own range (the colorbar changes)",
}


def ffmpeg_path() -> Optional[str]:
    """ffmpeg from imageio-ffmpeg, else one on the PATH, else None."""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.exists(exe):
            return exe
    except Exception:                          # noqa: BLE001 - not installed
        pass
    return shutil.which("ffmpeg")


_MP4_CHECK: Optional[Tuple[bool, str]] = None


def _check_mp4() -> Tuple[bool, str]:
    """Whether an ffmpeg that can write H.264 is here (asked once: it runs
    ffmpeg to list its encoders)."""
    global _MP4_CHECK
    if _MP4_CHECK is not None:
        return _MP4_CHECK
    exe = ffmpeg_path()
    if exe is None:
        _MP4_CHECK = (False, "MP4 needs ffmpeg, which isn't installed: pip install "
                             "imageio-ffmpeg (it brings its own), or install ffmpeg")
        return _MP4_CHECK
    try:
        out = subprocess.run([exe, "-hide_banner", "-encoders"], capture_output=True,
                             text=True, timeout=15)
        ok = out.returncode == 0 and "libx264" in (out.stdout + out.stderr)
        why = "" if ok else (f"the ffmpeg found ({exe}) can't write H.264 (libx264); "
                             "pip install imageio-ffmpeg brings one that can")
    except (OSError, subprocess.SubprocessError) as exc:
        ok, why = False, f"ffmpeg ({exe}) didn't run: {exc}"
    _MP4_CHECK = (ok, why)
    return _MP4_CHECK


def available(fmt: str) -> Tuple[bool, str]:
    """(usable, why not) for a movie format."""
    if fmt == "mp4":
        ok, why = _check_mp4()
        if not ok:
            return False, why
    return True, ""                            # (GIF: Pillow, which matplotlib needs)


# ---------------------------------------------------------------------------
# Writers
# ---------------------------------------------------------------------------
class Mp4Writer:
    """Frames piped to ffmpeg as raw RGB; H.264, playable everywhere."""

    def __init__(self, path: str, fps: float, width: int, height: int, quality: int = 18):
        exe = ffmpeg_path()
        if exe is None:
            raise RuntimeError(available("mp4")[1])
        self.size = (width, height)
        self._log = tempfile.TemporaryFile()
        # H.264 wants even sizes: pad by a pixel where needed.
        cmd = [exe, "-y", "-loglevel", "error", "-f", "rawvideo", "-vcodec", "rawvideo",
               "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", f"{fps:g}", "-i", "-",
               "-an", "-vcodec", "libx264", "-pix_fmt", "yuv420p", "-crf", str(int(quality)),
               "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-movflags", "+faststart", path]
        self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                      stderr=self._log)

    def write(self, rgb: np.ndarray) -> None:
        rgb = _fit(rgb, self.size)
        try:
            self._proc.stdin.write(np.ascontiguousarray(rgb, dtype=np.uint8).tobytes())
        except BrokenPipeError:
            self.close()
            raise

    def close(self) -> None:
        if self._proc.stdin and not self._proc.stdin.closed:
            try:
                self._proc.stdin.close()
            except BrokenPipeError:
                pass
        code = self._proc.wait()
        if code != 0:
            self._log.seek(0)
            tail = self._log.read().decode(errors="replace").strip().splitlines()[-4:]
            raise RuntimeError("ffmpeg failed: " + (" ".join(tail) or f"exit code {code}"))

    def abort(self) -> None:
        try:
            self._proc.kill()
        except OSError:
            pass


class GifWriter:
    """An animated GIF, looping, via Pillow (frames are kept until the end)."""

    def __init__(self, path: str, fps: float, width: int, height: int):
        self.path, self.size = path, (width, height)
        self.duration = int(round(1000.0 / max(fps, 0.1)))
        self._frames: List[Any] = []
        self._palette = None

    def write(self, rgb: np.ndarray) -> None:
        from PIL import Image
        img = Image.fromarray(_fit(rgb, self.size), "RGB")
        # One palette for the whole movie, from the first frame (its colorbar
        # holds every color of the colormap), and no dithering: a color is the
        # same in every frame, so a continuous colorbar doesn't shimmer as it
        # would with a palette (and dither pattern) of each frame's own.
        if self._palette is None:
            self._palette = img.quantize(colors=255, method=Image.Quantize.MEDIANCUT,
                                         dither=Image.Dither.NONE)
        self._frames.append(img.quantize(palette=self._palette, dither=Image.Dither.NONE))

    def close(self) -> None:
        if not self._frames:
            raise RuntimeError("no frames were drawn")
        first, rest = self._frames[0], self._frames[1:]
        # optimize=False: Pillow would otherwise trim each frame's palette.
        first.save(self.path, format="GIF", save_all=True, append_images=rest,
                   duration=self.duration, loop=0, disposal=1, optimize=False)

    def abort(self) -> None:
        self._frames = []


def open_writer(path: str, fmt: str, fps: float, width: int, height: int):
    if fmt == "mp4":
        return Mp4Writer(path, fps, width, height)
    if fmt == "gif":
        return GifWriter(path, fps, width, height)
    raise ValueError(f"unknown movie format {fmt!r}")


def _fit(rgb: np.ndarray, size: Tuple[int, int]) -> np.ndarray:
    """Every frame the first frame's size (a stray pixel of difference is
    cropped or padded with the edge)."""
    w, h = size
    rgb = np.asarray(rgb)[..., :3]
    if rgb.shape[:2] == (h, w):
        return rgb
    out = np.empty((h, w, 3), dtype=np.uint8)
    hh, ww = min(h, rgb.shape[0]), min(w, rgb.shape[1])
    out[...] = rgb[:1, :1]
    out[:hh, :ww] = rgb[:hh, :ww]
    return out


# ---------------------------------------------------------------------------
# Frames
# ---------------------------------------------------------------------------
@dataclasses.dataclass
class MovieJob:
    """Everything needed to make a movie, taken from the window when the
    button is pressed (the worker only reads it)."""

    layers: List[dm.LayerSpec]
    store: dm.DatasetStore
    state: Dict[str, Any]              # the map (Projection Studio's view state)
    opts: Dict[str, Any]               # figure options (titles, axes, fills, detail)
    deltas: List[int]                  # steps from the current one, in order
    path: str = ""                     # the movie; "" for frames only
    fmt: str = "mp4"
    fps: float = 6.0
    width_px: int = 1200
    height_px: int = 800
    dpi: float = 150.0
    colors: str = "held"               # see COLOR_MODES
    held: Dict[int, Tuple[float, float]] = dataclasses.field(default_factory=dict)
    #: Each vector layer's arrow scale and reference-arrow value, taken from
    #: the reference figure (the first frame) and held fixed for every frame,
    #: so arrows and the reference arrow don't change size frame to frame.
    #: Only fills in for a layer whose own Scale / Length is left on auto.
    #: Given (the Plot page's locked arrows), those are kept as given.
    held_vectors: Dict[int, Dict[str, float]] = dataclasses.field(default_factory=dict)
    frames_dir: str = ""               # also keep each frame here ("" = don't)
    #: The kept frames' width in pixels (their own resolution; the height
    #: follows the movie's shape). 0: the movie's.
    frames_width_px: int = 0
    frames_pattern: str = timeline.DEFAULT_PATTERN
    frames_ext: str = "png"


def read_frame(job: MovieJob, times, delta: int) -> Tuple[List[mr.LayerData], List[str]]:
    """The layers to draw at `delta` steps on: read, pre-processed, only the
    visible ones (hidden layers aren't read at all), with the held color ranges."""
    specs = timeline.shifted(job.layers, times, delta)
    datas, problems = mr.prepare_layers(specs, job.store, skip_hidden=True)
    out = []
    for d in datas:
        if not job.layers[d.index].visible:
            continue
        held = job.held.get(d.index)
        if held is not None and d.kind in ("filled", "gridded", "contour"):
            d.settings = dict(d.settings, _held_range=tuple(held))
        held_vec = job.held_vectors.get(d.index) if d.kind == "vector" else None
        if held_vec:
            updates = {}
            if d.settings.get("arrow_scale") is None and "arrow_scale" in held_vec:
                updates["arrow_scale"] = held_vec["arrow_scale"]
            if d.settings.get("key_value") is None and "key_value" in held_vec:
                updates["key_value"] = held_vec["key_value"]
            if updates:
                d.settings = dict(d.settings, **updates)
        out.append(d)
    return out, problems


def vector_scales(job: MovieJob, times) -> Dict[int, Dict[str, float]]:
    """Each vector layer's arrow scale and reference-arrow value, from the
    reference figure (the movie's first frame — the same state the Plot
    page's preview showed), so a movie's arrows don't grow or shrink from
    frame to frame the way independent auto-scaling would let them."""
    if not job.deltas or not any(l.plot_type == "vector" for l in job.layers):
        return {}
    specs = timeline.shifted(job.layers, times, job.deltas[0])
    datas, _problems = mr.prepare_layers(specs, job.store, skip_hidden=True)
    datas = [d for d in datas if job.layers[d.index].visible]
    return mr.capture_vector_scale(job.state, datas, job.width_px, job.height_px, job.dpi,
                                   job.opts)


def span_ranges(job: MovieJob, times, progress=None, cancelled=None) -> Dict[int, Tuple[float, float]]:
    """The color range of each field and contour layer over all frames."""
    spans: Dict[int, Tuple[float, float]] = {}
    for n, delta in enumerate(job.deltas):
        if cancelled is not None and cancelled():
            break
        specs = timeline.shifted(job.layers, times, delta)
        datas, _p = mr.prepare_layers(specs, job.store, skip_hidden=True)
        for d in datas:
            if d.kind not in ("filled", "gridded", "contour"):
                continue
            s = dict(d.settings)
            s.pop("_held_range", None)
            lo, hi = mr.value_range(d.whole.z, s)
            a, b = spans.get(d.index, (lo, hi))
            spans[d.index] = (min(a, lo), max(b, hi))
        if progress is not None:
            progress(n + 1, len(job.deltas), "Finding the color range")
    return spans


def frames_size(job: MovieJob) -> Tuple[int, int, float]:
    """(width, height, dpi) of the frames kept as PNGs: their own width, the
    movie's shape, and the same figure (text and lines the same share of it)
    at a resolution scaled to match."""
    fw = int(job.frames_width_px or 0)
    if fw <= 0 or fw == int(job.width_px):
        return int(job.width_px), int(job.height_px), float(job.dpi)
    k = fw / float(job.width_px)
    return fw, max(1, int(round(job.height_px * k))), float(job.dpi) * k


def frame_rgb(job: MovieJob, datas, opts, movie_rgb: np.ndarray) -> np.ndarray:
    """A kept frame: the movie's own picture when the sizes agree, else the
    frame drawn again at the PNGs' resolution."""
    fw, fh, fdpi = frames_size(job)
    if (fw, fh) == (int(job.width_px), int(job.height_px)):
        return movie_rgb
    rgba = mr.render(job.state, datas, fw, fh, fdpi, opts)
    return np.ascontiguousarray(rgba[..., :3])


def make_movie(job: MovieJob, progress: Optional[Callable[[int, int, str], None]] = None,
               cancelled: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """Draw every frame and write the movie (and/or the frames). Returns
    {"path", "frames", "problems", "cancelled"}; raises on a failure."""
    times = timeline.layer_times(job.layers, job.store)
    if job.colors == "span":
        job.held = span_ranges(job, times, progress, cancelled)
    elif job.colors == "each":
        job.held = {}
    # From the first frame, except arrows locked on the Plot page ("Lock
    # lengths across time steps"): those keep what the Plot page holds.
    locked = dict(job.held_vectors or {})
    job.held_vectors = vector_scales(job, times)
    job.held_vectors.update(locked)
    writer = None
    written: List[str] = []
    problems: List[str] = []
    stopped = False
    if job.frames_dir:
        os.makedirs(job.frames_dir, exist_ok=True)
    # Written under a temporary name (same extension, so ffmpeg knows the format)
    # and renamed at the end: never a half-written movie under the real name.
    root, ext = os.path.splitext(job.path)
    tmp = f"{root}.part{ext}" if job.path else ""
    try:
        for n, delta in enumerate(job.deltas):
            if cancelled is not None and cancelled():
                stopped = True
                break
            words = timeline.frame_tokens(job.layers, times, delta, n + 1)
            with perf.job(f"movie frame {n + 1}/{len(job.deltas)}"):
                datas, probs = read_frame(job, times, delta)
                problems += [p for p in probs if p not in problems]
                opts = dict(job.opts, frame=words)
                rgba = mr.render(job.state, datas, job.width_px, job.height_px, job.dpi, opts)
            rgb = np.ascontiguousarray(rgba[..., :3])
            if job.path:
                if writer is None:
                    writer = open_writer(tmp, job.fmt, job.fps, rgb.shape[1], rgb.shape[0])
                writer.write(rgb)
            if job.frames_dir:
                from PIL import Image
                name = timeline.frame_file_name(job.frames_pattern, words, job.frames_ext)
                out = os.path.join(job.frames_dir, name)
                Image.fromarray(frame_rgb(job, datas, opts, rgb), "RGB").save(out)
                written.append(out)
            if progress is not None:
                progress(n + 1, len(job.deltas), f"Frame {n + 1} of {len(job.deltas)}"
                         + (f"  ·  {words['date']}" if words.get("date") else ""))
        if writer is not None:
            if stopped:
                writer.abort()
            else:
                writer.close()
                os.replace(tmp, job.path)
    except BaseException:
        if writer is not None:
            writer.abort()
        raise
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return {"path": job.path if (job.path and not stopped) else "", "frames": written,
            "problems": problems, "cancelled": stopped}


def lead_steps(layers: Sequence[dm.LayerSpec], store: dm.DatasetStore
               ) -> Tuple[Optional[timeline.LayerTime], int, int]:
    """(lead layer's time, first reachable step, last reachable step), steps
    0-based on the lead layer's own axis."""
    times = timeline.layer_times(layers, store)
    t = timeline.lead(times)
    if t is None:
        return None, 0, 0
    lo, hi = timeline.step_range(times)
    return t, t.index + lo, t.index + hi


def deltas_for(lead_index: int, first: int, last: int, every: int) -> List[int]:
    """Steps from the current one for lead-layer steps first..last (both
    included) every `every` steps; backwards when last < first."""
    every = max(1, int(every))
    step = every if last >= first else -every
    return [i - lead_index for i in range(first, last + (1 if step > 0 else -1), step)]
