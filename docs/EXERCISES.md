# Exercises

> **Set aside in version 1.0.0.** The code is kept and tested, but the
> sidebar's Exercise button is hidden. To use exercises, start Plot Studio with
> `PLOTSTUDIO_EXERCISES=1 plot-studio` (see `src/esdtools/core/features.py`).

Plot Studio can show an exercise's instructions beside the work: the sidebar's
**Exercise** button (a section of its own) opens an exercise file and its
window. The window is read-only: the tasks, a **Show a hint** button per task
(hints are counted, against the allowance the instructor set), a **Done** switch
and **My notes** per task, notes for the whole exercise, **Submit** (the plot
saved, with the exercise, the hints used and the notes in it), and, once
submitted, **Show solution** (the solution's plot, in place of the student's).

The student's progress is kept with the saved plot and on the computer too
(Qt settings, by the exercise's title and task texts, whatever the file is
called): closing the exercise or Plot Studio and opening it again doesn't
give the hints back. The hints shown never go down: the most any copy says.

## Instructors

**Teacher (test) mode**: `python main.py --teacher` (or `--testmode`, or
`PLOTSTUDIO_TEACHER=1`). Every hint, as often as you like (**Start over**
hides them again and clears the Done switches and notes), the solution
before submitting, and nothing kept on the computer: for trying an exercise
out while writing it.

With no exercise open (or **Open another**), the Exercise button offers:

* **Write an exercise** / **Change an exercise**: title, introduction, hints
  allowed, and the steps (add, remove, move up and down): each a title, what
  to do (simple HTML), hints one per line, and **Checked when grading**.
  **Use the plot on screen** saves the plot as `<name>_solution.pstudio`
  beside the exercise; the checks are then picked from the solution's facts
  (core/grading.py): a layer's data file, variable, how it is drawn, map or
  section, timestep, level, colormap, levels, each Pre-process step; the
  map's projection, centre, zoom and region; the titles.
* **Check submissions**: an exercise, then one or more students' plots. Each
  is compared with the solution, step by step (✓ / ✗, theirs and the
  solution's), with the hints they used, the steps they ticked and their
  notes; several give a summary table first. Numbers match within a small
  tolerance (a map's centre within a degree, the zoom within 10 %); texts
  whatever their case and spaces.

Hints are written scrambled (base64, `hints_enc`), so they aren't read at a
glance: a nudge, not a lock. The solution is a plot like any other: keep it
to yourself for graded work.


## The file (`*.exercise`, JSON)

```json
{
  "format": "plotstudio-exercise", "version": 1,
  "title": "Antarctic sea surface temperature in winter",
  "intro": "What it is about (simple HTML: <b>, <i>, <br>, lists).",
  "max_hints": 4,
  "start_plot": "",
  "solution_plot": "SST_Antarctica.pstudio",
  "tasks": [
    {"title": "Open the data", "text": "What to do, and where.",
     "hints": ["A first hint", "A second, more direct one"],
     "checks": ["layer1.file", "layer1.variable"]}
  ]
}
```

* `max_hints`: hints allowed over the whole exercise (`null`: any number).
* `hints`: plain, as written by hand; the app's editor writes `hints_enc`
  (the same list, scrambled) instead.
* `checks`: what grading compares with the solution for this task (keys of
  core/grading.facts).
* `start_plot`, `solution_plot`: saved plots (`.pstudio`), relative to the
  exercise file, so a folder of exercises can be moved or shared whole.

## Next

* Checks with a tolerance the instructor sets per check, and partial credit.
* A class list: submissions named by student, exported as a table (CSV).
