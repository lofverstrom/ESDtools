"""
features.py

Parts of the project not yet open to everyone, in one place.

Climate Analysis is still being developed and checked, so in Plot Studio its
buttons are greyed (Load Data's Analyze, Pre-process's, the layer menu's,
the region series' "Open in Climate Analysis…") and its tile in All apps
says it is being developed. Started from the command line anyway, it says
that it isn't supported and to proceed with caution.

For its own development, set the environment variable PLOTSTUDIO_ANALYSIS=1
(e.g. ``PLOTSTUDIO_ANALYSIS=1 python main.py``): everything is as before.

The Multi-panel page (and the Plot page's "＋ Add to figure" and "Make a
series…", which fill it) is UNDER DEVELOPMENT too: its code stays (please
don't remove it in a clean-up), but its sidebar button and those two are
hidden unless PLOTSTUDIO_MULTIPANEL=1. Its place in the sidebar is meant for
the exercises (instruction) mode.

Exercises (the sidebar's Exercise button: ui/exercise_window.py,
ui/exercise_editor.py, core/exercise.py, core/grading.py) are SET ASIDE for
version 1.0.0: their code stays and is tested (please don't remove it in a
clean-up; it is coming back), but the button and Help's section on them are
hidden unless PLOTSTUDIO_EXERCISES=1. A saved plot that carries an exercise
still opens it.

The advanced Python script (Export › "Python script, advanced": an exact copy
of the plot with its settings at the end, export/export_code.py) is SET ASIDE
for 1.0.0 too: not in the Export menu unless PLOTSTUDIO_ADVANCED_SCRIPT=1.
Its code stays (please don't remove it: the other exports and Load share
it), and Load still opens such a script.
"""
from __future__ import annotations

import os

#: The environment variable that opens Climate Analysis (for its development).
ANALYSIS_ENV = "PLOTSTUDIO_ANALYSIS"

#: What a greyed Analysis button says (its tooltip), and All apps' tile.
ANALYSIS_NOTE = ("Climate Analysis is being developed and checked, and isn't "
                 "available yet.")

#: What Climate Analysis says when it is started anyway (the command line).
ANALYSIS_WARNING = ("Climate Analysis is still being developed and checked: it isn't "
                    "supported yet, and its results may be wrong. Please proceed with "
                    "caution, and check anything you use it for.")


def analysis_enabled() -> bool:
    """Whether Climate Analysis is open (PLOTSTUDIO_ANALYSIS=1)."""
    return str(os.environ.get(ANALYSIS_ENV, "")).strip().lower() in ("1", "yes", "on", "true")


#: The environment variable that shows the Multi-panel page (under development).
MULTIPANEL_ENV = "PLOTSTUDIO_MULTIPANEL"


#: The environment variable that shows the Exercise button (set aside for 1.0.0).
EXERCISES_ENV = "PLOTSTUDIO_EXERCISES"


def exercises_enabled() -> bool:
    """Whether the sidebar shows Exercise (PLOTSTUDIO_EXERCISES=1)."""
    return str(os.environ.get(EXERCISES_ENV, "")).strip().lower() in ("1", "yes", "on", "true")


#: The environment variable that offers the advanced script (set aside for 1.0.0).
ADVANCED_SCRIPT_ENV = "PLOTSTUDIO_ADVANCED_SCRIPT"


def advanced_script_enabled() -> bool:
    """Whether Export offers the advanced script (PLOTSTUDIO_ADVANCED_SCRIPT=1)."""
    return str(os.environ.get(ADVANCED_SCRIPT_ENV, "")).strip().lower() in (
        "1", "yes", "on", "true")


def multipanel_enabled() -> bool:
    """Whether the Multi-panel page is shown (PLOTSTUDIO_MULTIPANEL=1)."""
    return str(os.environ.get(MULTIPANEL_ENV, "")).strip().lower() in ("1", "yes", "on", "true")
