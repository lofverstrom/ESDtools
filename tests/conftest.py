"""Shared by every test: the caches of worked-out fields (core/lru.py:
time means, monthly means, masks, significance ...) emptied before each
test. They are keyed by file path, and many tests use the same made-up
path ("f.nc") for different data."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
# Climate Analysis is greyed for users (core/features.py); tested as its
# developers use it.
os.environ.setdefault("PLOTSTUDIO_ANALYSIS", "1")
os.environ.setdefault("PLOTSTUDIO_MULTIPANEL", "1")


@pytest.fixture(autouse=True)
def _fresh_caches():
    from esdtools.core import lru
    for cache in list(getattr(lru, "_ALL", [])):
        cache.clear()
    yield
