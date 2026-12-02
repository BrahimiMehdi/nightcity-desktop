# Night City TERMINAL — animation plugin contract

Every `*.py` file in this folder (not starting with `_`) is loaded in filename order.
Use a numeric prefix to set the order: `01_breach.py`, `02_optic.py`, ...

```python
import numpy as np

class Anim:
    name = 'BREACH_PROTOCOL'   # header title (UPPER_SNAKE, short)
    file = 'ICE.v4'            # small sub-label after "//"
    fps = 12                   # 8-20; keep CPU low (target < 5% of one core)

    def __init__(self, cols, rows):
        # grid size in character cells (about 126 x 34 on the real widget)
        self.cols, self.rows = cols, rows

    def frame(self, t):
        # t = seconds since this animation was selected (float)
        # return (chars, colors):
        #   chars  -> numpy array shape (rows, cols), dtype '<U1' (one character per cell)
        #   colors -> numpy array shape (rows, cols), int palette index (0 = empty)
        ...

    # optional: crisp vector extras drawn on top of the text, in grid-local pixels
    # def overlay(self, cr, w, h, t, cw, ch): ...   (cr = cairo context)

    # optional: called once before --render to fast-forward stateful animations
    # def warmup(self, t): ...
```

Palette indices (shared, do not invent new colours):

| idx | colour | | idx | colour |
|----|----|---|----|----|
| 0 | empty | | 7 | red 35% |
| 1 | steel 35% | | 8 | red 65% |
| 2 | steel 65% | | 9 | red 100% (#ff2a4d) |
| 3 | steel 100% | | 10 | white 65% |
| 4 | teal 35% | | 11 | white 100% |
| 5 | teal 65% | | 12 | amber 65% |
| 6 | teal 100% (#2de2e6) | | 13 | amber 100% |

Style rules: dark, sparse, cyberpunk / netrunner / terminal. Red + teal dominate; white and amber
only as highlights. Vectorise with numpy (no per-cell Python loops in hot paths over ~4000 cells
at 12+ fps). Characters must exist in JetBrainsMono Nerd Font (ASCII, box-drawing, blocks are fine).

Preview one frame:  `python3 ../nightcity-term.py --render /tmp/x.png --anim N --t 4`
List animations:     `python3 ../nightcity-term.py --list`

## Other modes

A mode other than Night City (see `VIBES` in `nightcity-theme/nightcity_theme.py`) has its own set in
`anims/<mode>/`, e.g. `anims/clair-obscur/`. Same contract and the same palette indices; only the
meaning of the colours follows the active preset (for Clair Obscur: 4-6 lake red, 7-9 gilt,
10-11 ivory). The style rules above are Night City's: a mode sets its own. In such a mode these
plugins come first in the panel, then any video clips of the mode, then its shaders.
