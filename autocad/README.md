# CommonCut for AutoCAD (AutoLISP)

## Install (once)
1. In AutoCAD type `APPLOAD`, pick **CommonCut.lsp**, click **Load**.
2. To load it every time: in the same window click **Contents...** under *Startup Suite*,
   **Add...** CommonCut.lsp.

## Use
| Command | What it does |
|---|---|
| `CC` | Select two or more closed polylines in a row. From left to right, each one moves onto the one before it with a kerf gap. The two facing edges become one common line (layer COMMON_CUT, red) on the kerf centre, shortened at both ends. The outer edges become one closed outline. |
| `CCV` | Same for a column: from the bottom up, each shape moves down. |
| `CCG` | Grid: select a whole block of parts. Rows are lined up on the left, each row is pulled together, then the rows are pulled together. Every common line stops 10 mm short of the outline and of the lines it meets, so no two cut lines intersect (bridges are added along long lines). |
| `CCSET` | Set kerf (default 2.2 mm), trim at each end (10 mm), and bridges: every stretch of common line between part corners that is over 1000 mm gets a 10 mm uncut gap, 1 in its middle above 1000 mm, 2 from 2000 mm, and so on (both numbers adjustable, gap 0 = off). |

Select a whole row at once (window or click each). One row per run.
Holes and text inside the moved shape move with it. `Ctrl+Z` undoes one `CC`.

Shapes must be closed polylines (`JOIN` or `PEDIT` loose lines first, `CONVERTPOLY` old
polylines). The facing edges must be straight. Cut the COMMON_CUT lines without kerf
compensation.
