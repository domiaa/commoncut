# CommonCut for AutoCAD (AutoLISP)

## Install (once)
1. In AutoCAD type `APPLOAD`, pick **CommonCut.lsp**, click **Load**.
2. To load it every time: in the same window click **Contents...** under *Startup Suite*,
   **Add...** CommonCut.lsp.

## Use
| Command | What it does |
|---|---|
| `CG` | Grid: select a whole block of parts. Rows are lined up on the left, each row is pulled together, then the rows are pulled together. Every common line stops 10 mm short of the outline and of the lines it meets, so no two cut lines intersect (bridges are added along long lines). |
| `CJ` | Joint: select two or more shapes. They stay where they are and become ONE contour, connected by a neck of the joint width in the middle of the facing edges. Facing edges can be at any angle (straight and parallel); the two neck lines are horizontal for steep edges and vertical for flat ones. No common line. Each shape is joined to the nearest facing one (up to 100 mm apart). |
| `CJW` | Set the joint (neck) width, default 20 mm. |
| `CCSET` | Set kerf (default 2.2 mm), trim at each end (10 mm), and bridges: every stretch of common line between part corners that is over 1000 mm gets a 10 mm uncut gap, 1 in its middle above 1000 mm, 2 from 2000 mm, and so on (both numbers adjustable, gap 0 = off). |

Holes and text inside the moved shape move with it. `Ctrl+Z` undoes one whole run.

Shapes must be closed polylines (`JOIN` or `PEDIT` loose lines first, `CONVERTPOLY` old
polylines). The facing edges must be straight. Cut the COMMON_CUT lines without kerf
compensation.

Every outline made by `CG` or `CJ` is put on layer **COMMON_CUT** (red) together with the common lines, so parts already done stand out from parts not done yet. Holes stay on their own layer.
