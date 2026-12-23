"""
averages.py

Step: averages. A time mean (over every step, a range of steps, or chosen
months, weighted by the length of each step or equally) and a zonal mean
(for the Section and Hovmöller views). They change *which* data is read
rather than the values, so slicing.py does them while reading; this step
holds their settings, and the loader of an exported script reads the mean.
"""
from __future__ import annotations

from typing import Any, Dict

from esdtools.core.steps import Step, register

TIME_MEANS = {"none": "No time mean", "all": "Mean over every step",
              "range": "Mean over a range of steps",
              "months": "Seasonal climatology: the mean over chosen months",
              "monthly": "Monthly climatology",
              "yearly": "Year by year: chosen months each year"}
#: Handy month sets for the time mean.
SEASONS = {"DJF": [12, 1, 2], "MAM": [3, 4, 5], "JJA": [6, 7, 8], "SON": [9, 10, 11],
           "ANN": list(range(1, 13))}


def active(p: Dict[str, Any]) -> bool:
    return p.get("time_mean", "none") != "none" or bool(p.get("zonal_mean"))


register(Step(
    key="averages", title="Averages", card="averages", stage="read", order=10,
    defaults={
        "time_mean": "none",    # none | all | range | months | monthly | yearly
        # range: first and last step (0-based, both included); monthly: the
        # base period the months are averaged over
        "time_mean_start": 0,
        "time_mean_stop": -1,   # -1: the last step
        # months: which (1-12); monthly: the months it has (all 12, or a season's)
        "time_mean_months": [12, 1, 2],
        # months: only within the steps time_mean_start..time_mean_stop (a
        # base period such as 1981-2010; a series' seasons keep the template's)
        "time_mean_in_range": False,
        "time_weights": "length",         # length (of each step: days per month) | equal
        # yearly: a season that the record has only part of (a DJF with no
        # December before the first January): drop | keep (the months there are)
        "season_ends": "drop",
        "zonal_mean": False,    # average along longitude (Section and Hovmöller views)
        # The step's rank among the same time of every year (core/ranks.py),
        # 1 = the highest on record: for every step on its own or Year by year.
        "rank": False,
        # Its colors: the record colors (core/ranks.record_style), or the layer's own.
        "rank_colors": True,
        # Only where the step is a record (the highest or the lowest of all).
        "rank_records": False,
    },
    description="Average over time (every step, a range, or chosen months such as DJF), "
                "weighted by the length of each step; or by month, a monthly climatology "
                "(each month's mean over the years, one step per month: all 12, or a "
                "season's); or along longitude (a zonal mean) for a Section or Hovmöller.",
    active=active))
