"""
relief.py

Shaded-relief backgrounds at more than one resolution, and the storage of
large whole-world images (shared with the night lights).

Cartopy's own `ax.stock_img()` is a single 720 x 360 picture, so it stays
blocky however much detail you ask for. For Medium and High detail the map
uses Natural Earth's shaded-relief rasters instead:

    Medium  NE1_50M_SR_W     10,800 x 5,400   (84 MB download)
    High    NE1_LR_LC_SR_W   16,200 x 8,100   (183 MB download)

Each is downloaded once into Cartopy's data folder and kept there, whole, as
an uncompressed .npy file that can be memory-mapped: cropping a region then
reads only that region from disk. Smaller overview copies (each half the one
before, averaged) are stored beside it, so that a view that doesn't need
every pixel reads a small, properly averaged image instead of every sixth
pixel of a large one. Nothing on disk is ever thrown away without asking.

How much of that detail a map uses is a separate choice, made when drawing:
`detail` is "full", "half" (the default) or "quarter", and divides the pixels
the map reads by 1, 4 or 16. Half looks the same as full except when zoomed
in a long way, and reads a quarter of the data.

Only the part of the image that is on screen is read, and it is thinned to at
most `max_pixels`, because Cartopy's image warping builds a k-d tree over
every source pixel and would crawl on the full raster.

The helpers are kept as source text so that an exported script can carry an
identical copy and run on its own; the app executes the same text.
"""
from __future__ import annotations

import os
import threading
from collections import OrderedDict
from typing import Dict, List, Optional, Tuple

#: Natural Earth scale -> (file stem, download size in MB, width in pixels).
SOURCES: Dict[str, Tuple[str, int, int]] = {
    "50m": ("NE1_50M_SR_W", 84, 10800),
    "10m": ("NE1_LR_LC_SR_W", 183, 16200),
}

#: How much each detail setting divides the width of what a map reads by.
DETAILS: Dict[str, int] = {"full": 1, "half": 2, "quarter": 4}
DEFAULT_DETAIL = "half"

#: Crops a whole-world image to a lon/lat box. Shared by the shaded relief and
#: the night lights, and copied into exported scripts that use either.
CROP_SOURCE = '''
WORLD_IMAGE_DETAILS = {"full": 1, "half": 2, "quarter": 4}


def world_image_path(folder, stem):
    """The stored whole-world image: the copy as downloaded, or a smaller one
    an earlier version of Projection Studio left behind."""
    import os
    full = os.path.join(folder, stem + ".npy")
    if os.path.exists(full):
        return full
    for tag in (".half", ".third"):
        older = os.path.join(folder, stem + tag + ".npy")
        if os.path.exists(older):
            return older
    return full


def world_overview_path(path, level):
    """The overview of `path` that is `level` (2, 4, 8, ...) times smaller."""
    return path[:-4] + ".x%d.npy" % level


def _save_npy(array, path):
    import os
    import numpy as np
    part = "%s.%d.part.npy" % (path[:-4], os.getpid())
    np.save(part, array)
    os.replace(part, path)


def store_world_image(image, path, max_pixels=1500000):
    """Store a whole-world PIL image as it is, with smaller overviews.

    Each overview halves the one before (averaging), until one has no more
    than max_pixels. The image itself is written last, so its presence means
    the set is complete.
    """
    import numpy as np
    image = image.convert("RGB")
    small, level = image, 1
    while small.width * small.height > max_pixels and small.width > 1:
        small = small.reduce(2)
        level *= 2
        _save_npy(np.asarray(small), world_overview_path(path, level))
    _save_npy(np.asarray(image), path)


def add_world_overviews(path, max_pixels=1500000):
    """Add any missing overviews of a stored image."""
    import os
    import numpy as np
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    data = np.load(path, mmap_mode="r")
    h, w = data.shape[:2]
    level, pixels, needed = 1, w * h, []
    while pixels > max_pixels and w // level > 1:
        level *= 2
        pixels = (w // level) * (h // level)
        needed.append(level)
    if all(os.path.exists(world_overview_path(path, lv)) for lv in needed):
        return
    small = Image.fromarray(np.asarray(data))
    for lv in needed:
        small = small.reduce(2)
        target = world_overview_path(path, lv)
        if not os.path.exists(target):
            _save_npy(np.asarray(small), target)


def prepare_world_image(folder, stem, fetch):
    """The path of the stored image, downloading and converting it if needed.

    fetch() must return (a picture Pillow can open, [files to delete
    afterwards]). The picture is stored as it comes, at its own size.
    """
    import os
    from PIL import Image
    path = world_image_path(folder, stem)
    if os.path.exists(path):
        return path
    Image.MAX_IMAGE_PIXELS = None              # these images are legitimately huge
    os.makedirs(folder, exist_ok=True)
    picture, leftovers = fetch()
    with Image.open(picture) as image:
        store_world_image(image, path)
    for name in leftovers:
        if os.path.exists(name):
            os.remove(name)
    return path


def world_image_level(path, extent, max_pixels=1500000):
    """The stored image, or the overview of it that suits cropping `extent`."""
    import os
    import numpy as np
    data = np.load(path, mmap_mode="r")
    h, w = data.shape[:2]
    pixels = world_crop_pixels(w, h, extent)
    # The smallest overview that still has max_pixels for this crop; if that
    # one isn't there, the nearest larger (crop_raster thins whatever it gets).
    level = 1
    while (pixels / float(level * level) > max_pixels
           and os.path.exists(world_overview_path(path, level * 2))):
        level *= 2
    if level > 1:
        data = np.load(world_overview_path(path, level), mmap_mode="r")
    return data


def world_crop_pixels(w, h, extent):
    """How many source pixels of a w x h world image the lon/lat box covers."""
    lon0, lon1, lat0, lat1 = extent
    return (min(max(lon1 - lon0, 0.0), 360.0) / 360.0 * w
            * min(max(lat1 - lat0, 0.0), 180.0) / 180.0 * h)


def crop_world_image(path, extent, central_longitude=0, max_pixels=1500000,
                     detail="half"):
    """Cut a lon/lat box out of a stored whole-world image at `detail`.

    `detail` ("full", "half", "quarter") divides the pixels read by 1, 4 or
    16; `max_pixels` caps them as well. Only the part of the image the box
    covers is ever read. Returns what crop_raster() returns, plus the shape
    (rows, columns) of the whole image the rows and columns refer to.
    """
    import numpy as np
    data = np.load(path, mmap_mode="r")
    h, w = data.shape[:2]
    factor = WORLD_IMAGE_DETAILS[detail]
    pixels = world_crop_pixels(w, h, extent)
    budget = max(1.0, min(float(max_pixels), pixels / float(factor * factor)))
    level = world_image_level(path, extent, budget)
    img, img_extent, rows, cols = crop_raster(level, extent, central_longitude, budget)
    return img, img_extent, rows, cols, level.shape[:2]


def crop_raster(data, extent, central_longitude=0, max_pixels=1500000):
    """Cut extent = (lon0, lon1, lat0, lat1) out of a whole-world image.

    data is a (rows, columns, channels) array covering 180W-180E and 90N-90S.
    The crop is thinned to at most max_pixels. Returns (image, img_extent,
    rows, cols): img_extent is for imshow with
    transform=ccrs.PlateCarree(central_longitude=central_longitude), and
    rows/cols are the source pixel indices that were used.
    """
    import math
    import numpy as np

    h, w = data.shape[:2]
    lon0, lon1, lat0, lat1 = extent
    c0 = int(math.floor((lon0 + 180.0) / 360.0 * w))
    c1 = int(math.ceil((lon1 + 180.0) / 360.0 * w))
    c1 = min(c1, c0 + w)
    r0 = max(0, int(math.floor((90.0 - lat1) / 180.0 * h)))
    r1 = min(h, int(math.ceil((90.0 - lat0) / 180.0 * h)))
    step = max(1, math.ceil(math.sqrt((c1 - c0) * (r1 - r0) / float(max_pixels))))
    cols = np.arange(c0, c1, step) % w          # wraps across the date line
    rows = np.arange(r0, r1, step)
    img = np.ascontiguousarray(data[rows[:, None], cols[None, :]])
    img_extent = (c0 / w * 360.0 - 180.0 - central_longitude,
                  (c0 + len(cols) * step) / w * 360.0 - 180.0 - central_longitude,
                  90.0 - (r0 + len(rows) * step) / h * 180.0, 90.0 - r0 / h * 180.0)
    return img, img_extent, rows, cols
'''

RELIEF_SOURCE = '''
RELIEF_SOURCES = {
    # scale: (file stem, [download URLs, tried in order])
    "50m": ("NE1_50M_SR_W", [
        "https://naciscdn.org/naturalearth/50m/raster/NE1_50M_SR_W.zip",
        "https://www.naturalearthdata.com/http//www.naturalearthdata.com/download/50m/raster/NE1_50M_SR_W.zip",
    ]),
    "10m": ("NE1_LR_LC_SR_W", [
        "https://naciscdn.org/naturalearth/10m/raster/NE1_LR_LC_SR_W.zip",
        "https://www.naturalearthdata.com/http//www.naturalearthdata.com/download/10m/raster/NE1_LR_LC_SR_W.zip",
    ]),
}


def relief_folder():
    import os
    import cartopy
    return os.path.join(cartopy.config["data_dir"], "raster", "natural_earth")


def relief_cache_path(scale):
    """Where the Natural Earth relief raster is kept."""
    return world_image_path(relief_folder(), RELIEF_SOURCES[scale][0])


def relief_image(scale, extent, central_longitude=0, max_pixels=1500000,
                 detail="half"):
    """Natural Earth shaded relief covering extent = (lon0, lon1, lat0, lat1).

    Downloads the raster the first time and keeps it whole. `detail`
    ("full", "half", "quarter") chooses how much of its resolution this map
    reads. Returns (rgb, img_extent) for ax.imshow(..., origin="upper",
    transform=ccrs.PlateCarree(central_longitude=central_longitude)).
    lon1 may exceed 180 for regions that cross the date line; pass
    central_longitude=180 for those so the image never straddles the seam.
    """
    import os
    import shutil
    import urllib.request
    import zipfile

    stem, urls = RELIEF_SOURCES[scale]
    folder = relief_folder()

    def fetch():
        zpath = os.path.join(folder, stem + ".zip")
        if not os.path.exists(zpath):
            error = None
            for url in urls:
                try:
                    with urllib.request.urlopen(url) as response, \\
                            open(zpath + ".part", "wb") as out:
                        shutil.copyfileobj(response, out, 1 << 20)
                    os.replace(zpath + ".part", zpath)
                    break
                except OSError as exc:
                    error = exc
            else:
                raise error
        with zipfile.ZipFile(zpath) as z:
            member = next(n for n in z.namelist() if n.lower().endswith((".tif", ".tiff")))
            tif = z.extract(member, folder)
        return tif, [tif, zpath]

    path = prepare_world_image(folder, stem, fetch)
    img, img_extent = crop_world_image(
        path, extent, central_longitude, max_pixels, detail)[:2]
    return img, img_extent
'''

#: Everything an exported script needs for shaded relief.
HELPER_SOURCE = CROP_SOURCE + RELIEF_SOURCE

# ---------------------------------------------------------------------------
# In the app: the last few crops kept in memory
# ---------------------------------------------------------------------------
#: How many crops (relief and night lights together) are kept; each is at
#: most crop_pixels() pixels, a few MB.
CROPS_KEPT = 6
_crops: "OrderedDict[tuple, tuple]" = OrderedDict()
_crops_lock = threading.Lock()


def remembering_crops(crop):
    """crop_world_image, remembering its last CROPS_KEPT results.

    Every redraw of the map (a new time step, a new color) cuts the same
    piece out of the same stored image again: read from disk, thinned and
    copied. Kept here, that is done once per view. The key has the file's
    modification time, so a re-downloaded image is read again. Only in the
    app: exported scripts get the plain function (HELPER_SOURCE)."""
    def cached(path, extent, central_longitude=0, max_pixels=1500000, detail="half"):
        try:
            stamp = os.path.getmtime(path)
        except OSError:
            stamp = None
        key = (str(path), stamp, tuple(round(float(v), 4) for v in extent),
               round(float(central_longitude), 4), int(max_pixels), str(detail))
        with _crops_lock:
            hit = _crops.get(key)
            if hit is not None:
                _crops.move_to_end(key)
                return hit
        out = crop(path, extent, central_longitude, max_pixels, detail)
        for part in out:
            if hasattr(part, "setflags"):
                part.setflags(write=False)        # shared: nobody may change it
        with _crops_lock:
            _crops[key] = out
            while len(_crops) > CROPS_KEPT:
                _crops.popitem(last=False)
        return out
    return cached


def forget_crops() -> None:
    with _crops_lock:
        _crops.clear()


_ns: Dict[str, object] = {}
exec(HELPER_SOURCE, _ns)  # noqa: S102
# relief_image (below) looks crop_world_image up in _ns: the remembering one.
_ns["crop_world_image"] = remembering_crops(_ns["crop_world_image"])
crop_raster = _ns["crop_raster"]
crop_world_image = _ns["crop_world_image"]
world_image_path = _ns["world_image_path"]
world_overview_path = _ns["world_overview_path"]
world_image_level = _ns["world_image_level"]
world_crop_pixels = _ns["world_crop_pixels"]
store_world_image = _ns["store_world_image"]
add_world_overviews = _ns["add_world_overviews"]
prepare_world_image = _ns["prepare_world_image"]
relief_folder = _ns["relief_folder"]
relief_cache_path = _ns["relief_cache_path"]
relief_image = _ns["relief_image"]


# ---------------------------------------------------------------------------
# What is on disk, for the app (not exported)
# ---------------------------------------------------------------------------
def size_files(path: str) -> List[str]:
    """A stored image and all the overviews of it that exist."""
    out = [path] if os.path.exists(path) else []
    level = 2
    while level <= 4096:
        overview = world_overview_path(path, level)
        if os.path.exists(overview):
            out.append(overview)
        level *= 2
    return out


def remove_files(path: str) -> int:
    """Delete a stored image and its overviews; how many bytes went."""
    forget_crops()
    freed = 0
    for name in size_files(path):
        try:
            freed += os.path.getsize(name)
            os.remove(name)
        except OSError:
            pass
    return freed


def image_size(path: str) -> Optional[Tuple[int, int]]:
    """(width, height) of a stored image, or None when it isn't there."""
    if not os.path.exists(path):
        return None
    try:
        import numpy as np
        data = np.load(path, mmap_mode="r")
        return int(data.shape[1]), int(data.shape[0])
    except Exception:  # noqa: BLE001 - a half-written or foreign file
        return None


def drawn_pixels(width: int, height: int, detail: str = DEFAULT_DETAIL) -> Tuple[int, int]:
    """The most a map reads from a width x height image at `detail`."""
    factor = DETAILS.get(detail, 1)
    return max(1, width // factor), max(1, height // factor)


def disk_mb(width: int) -> int:
    """About how much disk a whole-world image `width` pixels across takes,
    overviews included."""
    w, h, total, level = width, width // 2, 0, 1
    while True:
        pixels = (w // level) * (h // level)
        total += pixels * 3
        if pixels <= 1500000:
            break
        level *= 2
    return max(1, round(total / 1e6))


def is_cached(scale: str) -> bool:
    """True when the raster for `scale` needs no download."""
    if scale not in SOURCES:
        return True
    try:
        return os.path.exists(relief_cache_path(scale))
    except Exception:  # noqa: BLE001 - no Cartopy: nothing to download either
        return True
