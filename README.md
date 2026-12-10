# commoncut: common-line cutting for NestFab plasma sheets

NestFab nests the parts but does not detect common lines. This tool post-processes the
nested sheet DXFs: where two parts face each other one kerf apart, it removes both part
edges over the shared stretch and puts ONE cut line on the centre of the gap. You get a new
DXF per sheet, a PNG preview, and an Excel report of cut length, pierces and time saved.

## 0. Windows program (CommonCut.exe)

Build it once: on a Windows PC with Python 3.10+ (python.org, tick "Add python.exe to PATH"),
double-click **build_exe.bat**. After a few minutes you get `dist\CommonCut.exe` plus
`dist\commoncut_config.json`. Copy both anywhere; the PC that uses the exe does not need Python.

Use it: open CommonCut.exe (or drag DXF files onto its icon), **Import DXF...**, type the
thickness if it is not in the file name, press **RUN COMMON CUT**. Each sheet is saved next
to the original as **`<name> COMMON CUT.dxf`** (plus a PNG preview), and
`COMMON CUT report.xlsx` is written in the same folder. Edit `commoncut_config.json` next to
the exe to put in your own kerf / speeds.

## 1. Install the command-line version (optional)

Python 3.9 or newer, then in this folder:

    pip install -r requirements.txt

## 2. Auto-pull: moving parts together

Parts nested at a normal spacing (for example 8-10 mm) are moved so that straight, facing
edges sit exactly one kerf apart, and then those edges are merged into one cut line.
A part moves straight toward its neighbour, with its holes and marking text. A move is
refused if the part would come closer than one kerf to any other part or leave the plate
(the smallest edge margin of the original nest is kept), or if it would break a common
edge it already has. Max move is 30 mm by default (GUI box, `--max-pull`, or `max_pull` in
the settings). Turn it off with the GUI tick box or `--no-pull`. Part positions then differ
from the NestFab nest, so check the PNG preview. Straight edges only: arcs, holes and the
plate edge are never merged.

## 2b. One outline, shortened common lines

After pulling, every pair of touching edges becomes ONE common line, and the outer edges of
the joined parts become ONE closed outline (four plates side by side -> one rectangle with
three lines inside). Each common line is shortened by **10 mm at both ends** (GUI box,
`--trim`, or `common_trim` in the settings; 0 = full length). Those 10 mm stay uncut and
hold the parts together until you break them apart.

## 3. Run

    python -m commoncut cut "D:\Nests\PL10" -o "D:\Nests\PL10\CC"
    python -m commoncut cut sheet_S355_10mm_01.dxf -t 10          (one file, thickness given)
    commoncut.bat cut "D:\Nests\PL10"                                (Windows shortcut)

Thickness is read from the file name (`10mm`, `PL10`, `t10`, `THK10`) or given with `-t`.

Output per sheet in the output folder:

| File | What |
|---|---|
| `<sheet>_CC.dxf` | new geometry on layers `COMMON_CUT` (red), `OUTER`, `INNER` (holes), `MARKING` (text, marking layers), `SHEET`, `OPEN` (unclosed geometry to check) |
| `<sheet>_CC.png` | preview: red = common cut |
| `common_cut_report.xlsx` | one row per sheet + totals: common length, cut length before/after, pierces, time |

## 4. Settings per thickness

    python -m commoncut config my_settings.json
    python -m commoncut cut "D:\Nests" -c my_settings.json

`table` holds, per thickness: `kerf`, `common_cut` (true/false), `speed_mm_min`, `pierce_s`.
**The default numbers are typical plasma values, not your machine's.** Put in your own cut
chart (torch, amperage, consumables). By default common cut is ON up to 12 mm and OFF for
15 and 20 mm, because plasma bevel and the "bad side" of the cut matter more on thick
plate. `--force` overrides that for one run. Other settings: `tolerance` (0.3 mm),
`min_common_length` (20 mm), `marking_layers` (regex list: MARK, TEXT, ENGRAV, ...),
`ignore_layers`.

## 5. In the CAM / machine

* Cut `COMMON_CUT` lines **without kerf compensation** (centre line). Cut `OUTER` and
  `INNER` with your normal compensation (outer: outside, holes: inside).
* The pierce numbers in the report are an estimate: one pierce per group of joined parts
  plus one per hole. The real number depends on the cutting sequence in your CAM.
* Thin parts that end up fully surrounded by common lines can tip up: use micro-joints or
  cut those last.

## 6. Part list grouping

    python -m commoncut partlist partlist.xlsx          (or .csv; ; , and tab all work)

Finds the header row and columns automatically (Part/Mark, Qty, Profile/Section, Thickness,
Grade, Length, Weight). Plate thickness is taken from a Thickness column or from profiles
like `PL10*200`. Writes `<name>_grouped.xlsx`: a Summary by plate thickness / section and
grade, plus one sheet per group.

## 7. Test

    python -m commoncut samples -o samples   (synthetic sheets)
    python -m pytest tests
