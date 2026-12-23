"""The CPU and memory readout (core/resources.py), with and without psutil."""
from esdtools.core import resources


def test_readout_with_whatever_is_installed():
    resources.text()                           # the first CPU reading is a baseline
    cpu, mem, _peak = resources.usage()
    assert 0.0 <= cpu <= 100.0
    assert mem > 0
    t = resources.text()
    assert t.startswith("CPU ") and "memory" in t


def test_readout_without_psutil(monkeypatch):
    monkeypatch.setattr(resources, "psutil", None)
    resources._last = None
    resources.usage()
    sum(i * i for i in range(200000))          # a little work between readings
    cpu, mem, peak = resources.usage()
    assert peak and 0.0 <= cpu <= 100.0 and mem > 0
    assert "peak memory" in resources.text()


def test_sizes():
    assert resources._size(1.5 * 1024 ** 3) == "1.5 GB"
    assert resources._size(300 * 1024 ** 2) == "300 MB"
