# Plot Studio in a notebook

`esdtools.notebook` draws Plot Studio's maps from Python: in Jupyter,
JupyterLab, VS Code, Google Colab, or a plain script. The layers, the reading
and pre-processing, the map and the drawing are the app's own code, so a map
made here looks exactly like the same plot saved from the app. Nothing here
opens a window or needs Qt; the app itself is unchanged.

## Getting started

The app runs from its folder without being installed (`python main.py` finds
its code there), but a notebook needs to be told where it is. Either install
it once into the Python environment the notebook uses (its code stays where it
is, so changes and updates are picked up; the app runs as before):

```bash
conda activate pygui
cd path/to/esdtools        # the folder the code was downloaded to
pip install -e . --no-deps
```

or, without installing, start the notebook with

```python
import sys
sys.path.insert(0, "path/to/esdtools/src")
```

The notebook's Python must be the environment Plot Studio's libraries are
in (xarray, Cartopy, ...): in Jupyter, the kernel shown at the top right. To
offer the pygui environment as a kernel: `conda activate pygui`, then
`python -m ipykernel install --user --name pygui`.

docs/notebook_example.ipynb finds the code by itself when it is opened from the
app's folder.

## A first map

```python
from esdtools import notebook as cp

cp.variables("ws.3hr.CARRA2.20130427.nc")      # what the file holds

p = cp.plot("ws.3hr.CARRA2.20130427.nc", "ws", time=1,
            projection="North Polar Stereo", title="Wind speed")
p                                               # the map shows below the cell
```

## More layers, steps, the map

```python
p.add("u10.nc", "u10,v10", style="arrows")      # wind arrows over it
p.step()                                        # the next time step (p.step(-1): back)
p.time("2013-04-27 12")                         # a date and hour (the first step that starts with it)
p.region("Greenland")                           # zoom to a region (cp.regions())
p.projection("Robinson")                        # cp.projections() lists them
p.style(1, cmap="viridis", n_levels=15)         # layer 1's style (p.settings(1) lists them)
p.hide(2); p.show(2)                            # a layer off and on
p.when                                          # the date each layer shows
```

Each of these returns the plot, so calls chain and the last one shows the map:
`p.step().region("Greenland")`.

Steps are counted as the app counts them: `time=1` is the first, `time=-1` the
last. A date such as `"1995-06"` picks the first step that starts with it.

## Saving

```python
p.save("ws.png", dpi=200)                       # PNG, JPEG, PDF, SVG ... as Save figure
p.to_pstudio("ws.pstudio")                          # open it in the app: python main.py ws.pstudio
q = cp.open("figure1.pstudio")                    # a plot saved in the app
fig = p.figure()                                # a matplotlib Figure
d = p.data()                                    # each layer's data (lon, lat, z or u, v)
```

Figures use every point of the data, as the app's saved figures do.

## Google Colab

Colab can't see the files on your computer: put the data on Google Drive
(and mount it in the notebook) or read it from the web (an OPeNDAP or THREDDS
address works as a file name). Plot Studio never asks for or keeps a
password or key; sign in to anything in the notebook yourself.

## Not yet

Sections and Hovmöller diagrams, the Studios, and the interactive controls
(a time slider, menus) are the app's for now. Nothing in the notebook changes
the app: it only uses its code.
