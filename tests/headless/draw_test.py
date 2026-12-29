import sys
import os
import types
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src")); os.chdir(ROOT)
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MPoly
# --- fake cartopy.crs / geodesic / shapely -------------------------------
class CRS:
    def __init__(self, central_longitude=0.0): self.c = central_longitude
    def transform_point(self, x, y, src): return float(x), float(y)
    def transform_points(self, src, x, y):
        x = np.asarray(x, float); y = np.asarray(y, float)
        return np.column_stack([((x + 180) % 360) - 180, y, np.zeros_like(x)])
ccrs = types.ModuleType("cartopy.crs"); ccrs.PlateCarree = CRS; ccrs.Geodetic = CRS
geo = types.ModuleType("cartopy.geodesic")
class Geodesic:
    def circle(self, lon, lat, radius, n_samples=180, endpoint=False):
        t = np.linspace(0, 2*np.pi, n_samples, endpoint=endpoint); r = radius / 111e3
        return np.column_stack([lon + r*np.cos(t), lat + r*np.sin(t)])
    def inverse(self, a, b):                           # (flat: enough for drawing)
        a, b = np.atleast_2d(a).astype(float), np.atleast_2d(b).astype(float)
        dx, dy = b[:, 0] - a[:, 0], b[:, 1] - a[:, 1]
        az = np.degrees(np.arctan2(dx, dy))
        return np.column_stack([np.hypot(dx, dy) * 111e3, az, az])
    def direct(self, p, az, s):
        p = np.atleast_2d(p).astype(float); a = np.radians(az)
        return np.column_stack([p[:, 0] + s * np.sin(a) / 111e3, p[:, 1] + s * np.cos(a) / 111e3,
                                np.degrees(a)])
geo.Geodesic = Geodesic
cartopy = types.ModuleType("cartopy"); cartopy.crs = ccrs; cartopy.geodesic = geo
sys.modules.update({"cartopy": cartopy, "cartopy.crs": ccrs, "cartopy.geodesic": geo})
shapely = types.ModuleType("shapely"); sg = types.ModuleType("shapely.geometry")
class LineString:
    def __init__(self, c): self.c = np.asarray(c); self.is_valid = True; self.kind = "line"
class Polygon(LineString):
    def __init__(self, c): super().__init__(c); self.kind = "poly"
    def buffer(self, d): return self
sg.LineString, sg.Polygon = LineString, Polygon
shapely.geometry = sg; sys.modules.update({"shapely": shapely, "shapely.geometry": sg})
# --- a GeoAxes stand-in -------------------------------------------------------
fig, ax = plt.subplots()
ax.projection = CRS()
added = []
def add_geometries(geoms, crs, **kw):
    for g in geoms:
        added.append((g.kind, kw))
        if g.kind == "poly":
            ax.add_patch(MPoly(g.c + [crs.c, 0], closed=True, facecolor=kw["facecolor"], edgecolor=kw["edgecolor"], linewidth=kw["linewidth"], linestyle=kw["linestyle"], zorder=kw["zorder"]))
        else:
            ax.plot(g.c[:, 0] + crs.c, g.c[:, 1], color=kw["edgecolor"], lw=kw["linewidth"], ls=kw["linestyle"], zorder=kw["zorder"])
ax.add_geometries = add_geometries
from esdtools.render import overlays as ov
items = ov.normalize_all([
 {"kind": "marker", "points": [[10, 20]], "label": "Here", "label_side": "above"},
 {"kind": "marker", "points": [[12, 22]], "edge": "none", "marker": "*"},
 {"kind": "text", "points": [[-30, 10]], "text": "Box", "box": "box", "rotation": 30, "bold": True},
 {"kind": "text", "points": [[-30, 0]], "text": "Halo", "box": "halo", "align": "left"},
 {"kind": "arrow", "points": [[0, 0], [30, 10]]},
 {"kind": "arrow", "points": [[170, 0], [-170, 10]], "great_circle": True, "style": "--"},
 {"kind": "line", "points": [[-50, -20], [-40, -10], [-30, -20]], "great_circle": True},
 {"kind": "polygon", "points": [[0, -30], [20, -30], [10, -20]]},
 {"kind": "rect", "points": [[40, 0], [60, 20]], "fill": "none"},
 {"kind": "ellipse", "points": [[-60, 30]], "size": [10, 5]},
 {"kind": "circle", "points": [[60, -30]], "size": [800]},
 {"kind": "polygon", "points": [[0, 0], [1, 0], [0, 1]], "visible": False},
])
ov.draw_all(ax, items)
ax.set_xlim(-180, 180); ax.set_ylim(-90, 90)
fig.canvas.draw()
print("geometries:", [(k, kw["facecolor"], kw["edgecolor"]) for k, kw in added])
print("patches:", len(ax.patches), "lines:", len(ax.lines), "texts:", len(ax.texts))
import tempfile; fig.savefig(os.path.join(tempfile.mkdtemp(), "draw_test.png"), dpi=80)
# the exported code runs too
ns = {"ax": ax, "ccrs": ccrs, "np": np}
import matplotlib.patheffects as patheffects; ns["patheffects"] = patheffects
src = "\n".join(ov.helper_source(ov.needs(items)) + ov.code_lines(items))
exec(src, ns)
fig.canvas.draw()
print("exported code ran; patches:", len(ax.patches), "texts:", len(ax.texts))
print("DRAW TESTS PASSED")
