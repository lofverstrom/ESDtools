"""
map_render.py

Draws the Plot page's figure: Projection Studio's map, then the data layers
on top, each with its own settings. No Qt in here.

Two halves, because they belong on different threads:

* `prepare_layers()` reads each layer's 2-D slice out of its file. It runs
  on the UI thread, since netCDF reads should not race the UI's own reads,
  and it is quick: one horizontal slice per layer.
* `render()` builds a matplotlib Figure and draws everything. It touches no
  Qt and no files except Natural Earth's (downloaded once by Cartopy), so it
  runs on a worker thread and the window stays responsive.

Layer settings live in `LayerSpec.settings`; `DEFAULTS` says what each plot
type uses and what it starts from. The helpers for levels, value range and
colormaps are plain functions, so they can be tested without a map.

This module is the one name the rest of Plot Studio imports
(`from esdtools.render import map_render as mr`); the code itself is
in smaller modules next to it, each importing only the ones above it:

    defaults.py   plot types' settings and figure options, z-orders, key and colorbar places
    layer_data.py reading each layer's slice (prepare_layers), masks, probe
    levels.py     levels, value range, colormaps, norms, tick labels
    grids.py      grids on the map: cyclic longitudes, quick paths, meshes, view_subset
    recording.py  recording what is drawn, for Save plot as Python
    colorbars.py  colorbars: ticks, text sizes, placing them
    fields.py     filled, gridded and contour layers, hatching, contour labels
    vectors.py    arrows, barbs, streamlines, the reference arrow
    figure.py     build_figure: map, layers, fills, overlays, titles, colorbars, centering
    layered.py    layered drawing (LayerCache): redraw only the layer that changed
    draw.py       render / render_view / save: the worker-thread entry points

A change goes in the module that holds the code; this list of names only
needs a line when a new name is to be used from outside the render package.
"""
from __future__ import annotations

from esdtools.render.defaults import (  # noqa: F401
    bare_state, CBAR_DEFAULTS, cbar_geometry, CONTINUOUS_STEPS, DEFAULT_OPTIONS, DEFAULTS,
    DRAW_KIND_WORDS, DRAW_ORDERS, HATCH_PATTERNS, HATCH_RULES, key_band_pt, key_bands, key_place, KEY_POSITIONS,
    MAX_LEVELS, MINOR_MODES, NORMS, options_for, OVERLAY_ZORDER, POINTS_PER_PIXEL,
    settings_for, split_cmap, text_part, TEXT_PART_FIELDS, TICK_DIRS, title_gap, ZORDER,
    ZORDER_OVER_FILL, ZORDER_UNDER_FILL,
)
from esdtools.render.layer_data import (  # noqa: F401
    LayerData, layer_settings, mask_field, mask_selection, _prepare_key, hold_key,
    kept_while_hidden, needed_now, prepare_layers, probe,
)
from esdtools.render.levels import (  # noqa: F401
    auto_extend, centers_to_edges, cmap_label, cmap_package, contour_levels, eval_numbers,
    field_levels, fill_units, finite_minmax, key_label, KEY_LABEL_DEFAULT,
    levels_and_ticks, levels_for, log_levels, make_cmap, make_norm, manual_levels,
    midpoint_norm_class, parse_levels, parse_tick_labels, SEABORN_CMAPS, ticks_in_range,
    interval_levels, spacing_set_aside,
    typed_ticks, value_range, ticks_at_levels, levels_slice, TICKS_AT_LEVELS,
)
from esdtools.render.grids import (  # noqa: F401
    _cyclic, is_cyclic, _lon_pm180, _plate_carree_image, _projected_grid,
    _regular_for_streamplot, view_box, view_subset,
)
from esdtools.render.colorbars import (  # noqa: F401
    _Bar, cbar_font_sizes, _cbar_scale, cbar_text_room, _place_colorbars,
    style_colorbar_ticks, tick_marks,
)
from esdtools.render.fields import (  # noqa: F401
    contour_label_options, draw_order, manual_places, stack, _draw_contour, _draw_field, fill_mask, hatch_mask,
    hatch_spec, kind_zorder, label_contours, layer_zorder, significance_spec, SIG_MARKS,
)
from esdtools.render.vectors import (  # noqa: F401
    ANGLES, earth_to_map_components, _nice_key, nice_key, PIVOTS,
)
from esdtools.render.figure import (  # noqa: F401
    build_figure, _frame_words, overlay_colors, record_figure, record_stride, title_texts,
)
from esdtools.render.layered import (  # noqa: F401
    composite, LayerCache, _over,
)
from esdtools.render.draw import (  # noqa: F401
    capture_vector_scale, colorbar_axes, colorbars_bbox, render, render_view, save,
    save_geometry, SAVE_PARTS, vector_scales_from, is_raster,
)
from esdtools.render.vectors import _VECTOR_CAPTURE  # noqa: F401,E402
