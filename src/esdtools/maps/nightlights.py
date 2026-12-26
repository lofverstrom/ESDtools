"""
nightlights.py

Day and night: where the sun is, and NASA's Earth at Night image.

The night-lights overlay is NASA's Black Marble 2016 color map (Visible
Earth), an equirectangular picture of the Earth's lights at night:

    Low / Medium detail   BlackMarble_2016_01deg   3,600 x 1,800
    High detail           BlackMarble_2016_3km    13,500 x 6,750

Each is downloaded once into Cartopy's data folder and stored like the
shaded relief (relief.py): shrunk to the chosen stored size (never below
3,600 pixels across, so the small image is always kept whole), as an
uncompressed .npy file with smaller overviews, so that zoomed views read
only what they show and whole-globe views read a small image. The image is given an alpha channel from the sun's
altitude: fully transparent in daylight, fading in through civil twilight,
and fully shown once the sun is 6 degrees below the horizon. Cartopy's
Nightshade draws the shading itself.

As with relief.py, the helper is kept as source text so that an exported
script can carry an identical copy. It needs relief.CROP_SOURCE too.
No Qt in this module.
"""
from __future__ import annotations

import os
from typing import Dict, Tuple

from esdtools.maps import relief

#: detail -> (file stem, width in pixels).
SOURCES: Dict[str, Tuple[str, int]] = {
    "low": ("BlackMarble_2016_01deg", 3600),
    "high": ("BlackMarble_2016_3km", 13500),
}

HELPER_SOURCE = '''
_NASA = "144000/144898/"
NIGHT_LIGHTS = {
    # detail: (file stem, [download URLs, tried in order])
    "low": ("BlackMarble_2016_01deg", [
        "https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/"
        + _NASA + "BlackMarble_2016_01deg.jpg",
        "https://eoimages.gsfc.nasa.gov/images/imagerecords/" + _NASA
        + "BlackMarble_2016_01deg.jpg",
    ]),
    "high": ("BlackMarble_2016_3km", [
        "https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/"
        + _NASA + "BlackMarble_2016_3km.jpg",
        "https://eoimages.gsfc.nasa.gov/images/imagerecords/" + _NASA
        + "BlackMarble_2016_3km.jpg",
    ]),
}


def night_lights_folder():
    import os
    import cartopy
    return os.path.join(cartopy.config["data_dir"], "raster", "nasa")


def night_lights_cache_path(which):
    """Where the Black Marble image is kept at `size`."""
    return world_image_path(night_lights_folder(), NIGHT_LIGHTS[which][0])


def sun_position(when):
    """(latitude, longitude) in degrees where the sun is overhead at `when` (UTC).

    The low-precision solar coordinates of the Astronomical Almanac: good to
    a few hundredths of a degree, which is plenty for a map.
    """
    import datetime
    import math

    if when.tzinfo is not None:
        when = when.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    days = (when - datetime.datetime(2000, 1, 1, 12)).total_seconds() / 86400.0
    anomaly = math.radians((357.529 + 0.98560028 * days) % 360.0)
    mean_lon = (280.459 + 0.98564736 * days) % 360.0
    ecl_lon = math.radians(mean_lon + 1.915 * math.sin(anomaly)
                           + 0.020 * math.sin(2 * anomaly))
    tilt = math.radians(23.439 - 0.00000036 * days)
    right_asc = math.degrees(math.atan2(math.cos(tilt) * math.sin(ecl_lon), math.cos(ecl_lon)))
    declination = math.degrees(math.asin(math.sin(tilt) * math.sin(ecl_lon)))
    sidereal = (18.697374558 + 24.06570982441908 * days) % 24.0
    lon = (right_asc - 15.0 * sidereal + 540.0) % 360.0 - 180.0
    return declination, lon


def night_lights_image(detail, when, extent, central_longitude=0, opacity=1.0,
                       max_pixels=1500000, image_detail="half"):
    """NASA's Earth at Night where it is night at `when`, over extent = (lon0, lon1, lat0, lat1).

    Downloads the image the first time and keeps it whole; `image_detail`
    ("full", "half", "quarter") chooses how much of its resolution this map
    reads, as for the shaded relief. Returns
    (rgba, img_extent) for ax.imshow(..., origin="upper",
    transform=ccrs.PlateCarree(central_longitude=central_longitude)).
    Daylit areas are transparent; the lights fade in through civil twilight
    (sun 0.83 to 6 degrees below the horizon). `opacity` scales the result.
    """
    import math
    import os
    import shutil
    import urllib.request
    import numpy as np

    stem, urls = NIGHT_LIGHTS[detail]
    folder = night_lights_folder()

    def fetch():
        jpg = os.path.join(folder, stem + ".jpg")
        if not os.path.exists(jpg):
            error = None
            for url in urls:
                try:
                    with urllib.request.urlopen(url) as response, \\
                            open(jpg + ".part", "wb") as out:
                        shutil.copyfileobj(response, out, 1 << 20)
                    os.replace(jpg + ".part", jpg)
                    break
                except OSError as exc:
                    error = exc
            else:
                raise error
        return jpg, [jpg]

    path = prepare_world_image(folder, stem, fetch)
    img, img_extent, rows, cols, shape = crop_world_image(
        path, extent, central_longitude, max_pixels, image_detail)
    h, w = shape                      # the rows and columns are of this image
    lat = np.radians(90.0 - (rows + 0.5) / h * 180.0)[:, None]
    lon = np.radians((cols + 0.5) / w * 360.0 - 180.0)[None, :]
    sun_lat, sun_lon = (math.radians(v) for v in sun_position(when))
    sin_alt = (np.sin(lat) * math.sin(sun_lat)
               + np.cos(lat) * math.cos(sun_lat) * np.cos(lon - sun_lon))
    altitude = np.degrees(np.arcsin(np.clip(sin_alt, -1.0, 1.0)))
    alpha = np.clip((-0.83 - altitude) / (6.0 - 0.83), 0.0, 1.0) * float(opacity)
    rgba = np.dstack([img, np.round(alpha * 255.0).astype(np.uint8)])
    return np.ascontiguousarray(rgba), img_extent
'''

_ns: Dict[str, object] = {}
exec(relief.CROP_SOURCE + HELPER_SOURCE, _ns)  # noqa: S102
# The crops kept in memory between redraws, as for relief (relief.remembering_crops).
_ns["crop_world_image"] = relief.remembering_crops(_ns["crop_world_image"])
night_lights_image = _ns["night_lights_image"]
night_lights_cache_path = _ns["night_lights_cache_path"]
night_lights_folder = _ns["night_lights_folder"]
sun_position = _ns["sun_position"]


def is_cached(which: str) -> bool:
    """True when the image for `which` ("low"/"high") needs no download."""
    try:
        return os.path.exists(night_lights_cache_path(which))
    except Exception:  # noqa: BLE001 - no Cartopy: nothing to download either
        return True


def pixels_text(which: str, detail: str = relief.DEFAULT_DETAIL) -> str:
    """How many pixels of the image a map reads at `detail`, as text."""
    width = SOURCES[which][1]
    w, h = relief.drawn_pixels(width, width // 2, detail)
    return f"{w:,} \u00D7 {h:,}"
