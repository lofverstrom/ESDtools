"""
modes.py

Colormap Studio's panels, one file each (it was all in this file, 5 300
lines):

    mode_common.py      what they share: sizes and styles, small builders,
                        keys for boxes (BoxKeysMixin), filling blanks,
                        picking a colormap, a colormap as chips
    mode_splice.py      SpliceMode:      fractions of several colormaps end to end
    mode_discretize.py  DiscretizeMode:  one colormap into N boxes, then edited
    mode_scratch.py     ScratchMode:     colors dragged from a palette onto boxes
    mode_rebalance.py   RebalanceMode:   where one colormap's colors sit along the bar
    mode_image.py       FromImageMode:   a colormap read from a picture of a colorbar
    mode_about.py       HowToMode and CitationMode

This module gathers every name of theirs, so `import modes` and
`from modes import ...` keep working; new code imports from the file itself.
"""
from __future__ import annotations

import mode_about
import mode_common
import mode_discretize
import mode_image
import mode_rebalance
import mode_scratch
import mode_splice

PARTS = (mode_common, mode_splice, mode_discretize, mode_scratch, mode_rebalance, mode_image,
         mode_about)

for _part in PARTS:
    globals().update({k: v for k, v in vars(_part).items() if not k.startswith("__")})
del _part
