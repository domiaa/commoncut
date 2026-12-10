# CommonCut for AutoCAD (AutoLISP)

## Install (once)
1. In AutoCAD type `APPLOAD`, pick **CommonCut.lsp**, click **Load**.
2. To load it every time: in the same window click **Contents...** under *Startup Suite*,
   **Add...** CommonCut.lsp.

## Use
| Command | What it does |
|---|---|
| `CC` | Select two closed polylines side by side. The right one moves to the left one with a kerf gap. The two facing edges become one common line (layer COMMON_CUT, red) on the kerf centre, shortened at both ends. The outer edges become one closed outline. |
| `CCV` | Same for one shape above the other: the top one moves down. |
| `CCSET` | Set kerf (default 2.2 mm) and the trim at each end (default 10 mm). |

To make a row of parts, run `CC` on the result and the next part, and so on.
Holes and text inside the moved shape move with it. `Ctrl+Z` undoes one `CC`.

Shapes must be closed polylines (`JOIN` or `PEDIT` loose lines first, `CONVERTPOLY` old
polylines). The facing edges must be straight. Cut the COMMON_CUT lines without kerf
compensation.
