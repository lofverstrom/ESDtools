"""Titles' clock words: {now}, {date_now}, {time_now}, {today}, {year_now},
{now_utc}, $now, and a format of one's own ({now:%d %b %Y})."""
import datetime
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from esdtools.core import timeline as T  # noqa: E402

WHEN = datetime.datetime(2026, 12, 21, 15, 42)


def test_each_word():
    assert T.now_words("Made {now}", WHEN) == "Made 2026-12-21 15:42"
    assert T.now_words("{date_now} at {time_now}", WHEN) == "2026-12-21 at 15:42"
    assert T.now_words("{today}", WHEN) == "21 December 2026"
    assert T.now_words("© {year_now}", WHEN) == "© 2026"
    assert T.now_words("$now", WHEN) == "2026-12-21 15:42"


def test_own_format():
    assert T.now_words("{now:%d %b %Y, %H:%M}", WHEN) == "21 Dec 2026, 15:42"
    assert T.now_words("{date_now:%A}", WHEN) == "Monday"


def test_utc():
    aware = datetime.datetime(2026, 12, 21, 15, 42, tzinfo=datetime.timezone(
        datetime.timedelta(hours=-7)))
    assert T.now_words("{now_utc}", aware) == "2026-12-21 22:42 UTC"


def test_other_words_untouched_and_filled_with_the_frame():
    assert T.now_words("{date} {nowhere} $\\alpha$", WHEN) == "{date} {nowhere} $\\alpha$"
    out = T.fill("{var} ({date_now})", {"var": "tas"})
    assert out.startswith("tas (") and len(out) == len("tas (2026-12-21)")
