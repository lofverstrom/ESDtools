"""app/quitting.py: after the last window, nothing of the program stays
behind: stores closed, busy threads waited for a little, then the end."""
import threading
import time

from esdtools.app import quitting
from esdtools.core import data_model as dm


def test_finish_waits_then_ends():
    ended = []
    stop = threading.Event()
    t = threading.Thread(target=stop.wait, args=(30,), daemon=False)
    t.start()
    try:
        t0 = time.monotonic()
        quitting.finish(0, grace=0.2, exit_now=ended.append)
        assert ended == [0] and time.monotonic() - t0 < 5
    finally:
        stop.set()
        t.join()
    # Nothing busy (threads of other tests, a pytest run's, aren't this one's).
    real = quitting.busy_threads
    quitting.busy_threads = lambda: [x for x in real() if x is t]
    try:
        assert quitting.finish(3, grace=0.1, exit_now=ended.append) == 3 and ended == [0]
    finally:
        quitting.busy_threads = real


def test_stores_closed():
    store = dm.DatasetStore()
    closed = []
    store.close_all = lambda: closed.append(1)
    dm.close_every_store()
    assert closed
