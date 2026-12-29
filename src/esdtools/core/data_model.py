"""
data_model.py

Everything Plot Studio knows about data, with no Qt in it. The code is in
five modules; this one offers all their names, so `from esdtools.core import
data_model as dm` works as it always has:

    layer_spec.py     plot types, LayerSpec, hatching only, shared colorbars
    variables.py      what each dimension is, VarInfo, coordinates, vectors
    time_axis.py      time and level labels, time bounds
    opening.py        opening files and patterns, DatasetInfo, DatasetStore
    layer_checks.py   what stops a layer drawing, its names, reading its slice

The settings changed while the app runs (IN_PIECES, BIG_FILE_BYTES) are set
on core/opening.py, the module that reads them.
"""
from esdtools.core.layer_spec import (  # noqa: F401
    _DIM_GROUP_NOTES, _SIGNIFICANCE_NAME, auto_dots, auto_hatching_only, clash_note, DataError,
    default_colorbars, DEFAULT_VECTOR_STYLE, dim_group_note, dim_group_sort_key,
    HATCH_ONLY_KINDS, hatching_only, LayerSpec, looks_like_significance, PICKS,
    PLOT_TYPE_ALIASES, PLOT_TYPE_ORDER, PLOT_TYPE_WORDS, plot_type_words, PLOT_TYPES, PlotType,
    POINT_NAME_WORDS, point_names, SECTION_ONLY_GROUP, series_dim, SERIES_VIEWS,
    set_hatching_only, set_series_view, SHADED_KINDS, shaded_layers, shown_view, VECTOR_STYLES,
    VIEW_NOTES, VIEWS, WHERE_MODES,
)
from esdtools.core.variables import (  # noqa: F401
    _attr, _coord_role, _coord_values, _is_time_values, _named_like, _PAIR_PATTERNS,
    _staggered_partner, _unstructured_coords, _within, coord_score, describe_variable,
    dimension_role, find_vector_partner, geographic_coords, LAT_NAMES, LAT_UNITS, LEVEL_NAMES,
    LON_NAMES, LON_UNITS, stagger_latlon, staggered_coords, TIME_NAMES, UNIT_ATTRS, units_of,
    VarInfo, vector_role, VERTICAL_STD, VERTICAL_UNITS,
)
from esdtools.core.time_axis import (  # noqa: F401
    decimal_years, _date_parts, _days_from_civil, _seconds, _TIME_BOUNDS_NAME, bounds_midpoints,
    climatology_bounds, decode_like, entry_labels, find_time_bounds, format_level_values,
    format_time_values, looks_like_time_bounds, MAX_TIME_NUMBER, shift_time_axis, shift_times,
    time_axis_from_bounds, time_numbers, TimeLabel,
)
from esdtools.core.opening import (  # noqa: F401
    _anything_to_draw, _brace_expand, _by_first_time, _chronological, _first_time,
    _friendly_error, _in_pieces, _LOCKING_SET, _open_many, _open_with_xarray, _STORES,
    _time_name, CHUNK_CACHE_MB, close_every_store, complete_path, DatasetInfo, DatasetStore,
    detect_format, dim_labels, expand_pattern, files_to_pattern, formula_key, FORMULA_VERSION,
    in_pieces, is_pattern, larger_chunk_cache, normalize_path, PIECE_STEPS, quick_engine,
    REGEX_PREFIX, set_file_locking, time_axis_key, TIME_AXIS_VERSION,
)
from esdtools.core.layer_checks import (  # noqa: F401
    _anomaly_base, _chunked_time_mean, _name_key, _TIME_MEANS, AUTO_NAME, layer_problems,
    link_levels_by_uid, moves_in_time, name_taken, rename_layers, rename_problem,
    section_problems, select_slice, selection_for, TIME_MEAN_CHUNK, time_mean_slice,
)
