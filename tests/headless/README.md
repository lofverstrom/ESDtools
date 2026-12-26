# Headless checks

ESD tools' windows checked without a screen: Qt is replaced by a stand-in
(`fake_pyside6.py`), matplotlib draws off screen.

    python tests/headless/run_all.py          every check, several at once
    python tests/headless/run_all.py legend   only files whose name has "legend"
    python tests/headless/run_all.py -j 1     one at a time

`run_all.py` finds every `*_test.py` here by itself: a new file needs no list.

## On the real Qt too

The stand-in can drift from the real Qt (a dialog's `exec()`, the Enter key
...). The checks listed in `real_qt.txt` also run on the real Qt, off
screen, in the CI:

    python tests/headless/run_all.py --real-qt         those in real_qt.txt
    python tests/headless/run_all.py --real-qt --all   every check, and a list
                                                       of those that pass

A check that reaches into the stand-in itself (`common.F`) can't run on the
real Qt; one that opens a window and waits is stopped after 3 minutes.

## Writing a check

Name the file for **what it checks** (`legend_test.py`), not for when it was
written. Start with `import common` (the stand-in Qt, the paths, `src()`),
put each check in a `check_...` function, and end with
`common.checks(check_a, check_b, name="legend")`. Check behaviour (what a
click or a value does, what is drawn) rather than the words in the source;
a source check is only for wiring that can't be reached otherwise.

## History

The checks were first written one file per round of changes
(`roundNN_test.py`); they have all been folded into the topic files above
and the round files deleted. New checks go in the file of their topic.
