# Labeling guide

This guide explains how to label laser-stripe centerlines with stripe-label: opening a dataset for the first time, labeling image by image, what to do when auto-init is wrong, and how to combine the work of several annotators. Installation is covered in the [README](../README.md); `F1` opens a short version inside the program.

[中文](labeling-guide.zh.md)

## 1. Opening a dataset for the first time

1. Start the program and click **Open image folder**. Pick the folder that holds the images. Subfolders are read recursively; jpg / jpeg / png / bmp / tif all work, color images are converted to grayscale.
2. Confirm the label folder. By default it sits next to the image folder and is called `<folder name>_labels`.
3. Type your name. It is stored with every image you label, so that several annotators can be told apart.
4. Click **Batch auto-init** on the toolbar. The program computes a line for every image first. This takes a moment (about half a second per 1920×1080 image); there is a progress bar and you can cancel.

To come back to this dataset later, click **Open project file** and pick `<folder name>.stripelabel.json`. One image folder can have several project files (for example two annotators, each with their own label folder): click "Open image folder" again and choose "Save a new project".

## 2. The per-image loop: look → fix → space

- **Look**: press `0` to see the whole image and sweep it from left to right — is the green line centered in the bright stripe? Zoom in with the wheel wherever you are not sure.
- **Fix**: with the operations in section 4.
- **Space**: mark as reviewed, save, go to the next image. When the status bar shows "alerts N", the first press of space only jumps to the first alert so you can look at it; press again to save. Alerts are reminders, they never block saving.

The file list on the right: ✓ reviewed, ● labeled but not reviewed, ○ no label yet. `U` jumps to the next unreviewed image.
If you leave an image with unsaved changes, they are saved automatically — it just does not count as reviewed.

## 3. Conventions

- **The centerline is the midpoint at half maximum**: in each column, find the two half-maximum crossings of the bright band and take their midpoint. For a full, symmetric stripe this is the geometric center; a saturated flat top does not matter.
- **The labeled range is the whole stripe**, including the straight parts on both sides. Only the leftmost 6 and the rightmost 7 columns are left out.
- **Mark columns as invalid when no center can be seen**: completely covered by arc light or spatter, or the stripe really ends there. Invalid columns are stored as `-1` and are outside the valid range. When in doubt, do not mark them invalid.
- **Automatic operations never overwrite values you set or control points.** If you make a mistake, press `Ctrl+Z`.
- **Control points are automatically joined into a line, and every column the line crosses counts as labelled** — no need to label column by column. A new control point immediately connects to the control points on either side, and the links follow when you drag it. Where the stripe is broken, press `B` to cut just that link (section 4).
- No stripe at the ends is normal: the stored range is the intent ("the whole stripe"), so the first and last valid columns may be narrower.

## 4. Fixing operations

| Situation | What to do |
|---|---|
| A short span is off | Left-drag to select it → `F`: re-find the center near the current position in every column |
| A few columns are wrong | `Ctrl+click` at the correct position: sets a control point (yellow dot) and locks that column |
| A curve or corner is wrong as a whole | `Ctrl+click` 3–5 points along it → select the span → `I`: a smooth curve through the points (only the columns between the first and last point are filled) |
| An image only has isolated points, not joined yet | Select → `I`: joins the control points into a line. A new point already connects to its neighbours by itself |
| The stripe is broken; two stretches must not be joined | `Ctrl+click` a point at each end of the break → select the stretch in between → `B`: cuts only the link between those two points; both stay. Adding other points inside the cut does not rejoin it; to rejoin, select and press `I` |
| Tracking lost over a span (the line follows a reflection or arc light) | `Ctrl+click` one correct spot → select the lost span → `Shift+F`: re-track from there |
| There is no stripe in these columns | Right-drag across them, or select and press `Delete`. `Ctrl+right-drag` restores |
| A whole span is shifted up or down | Select it → `Shift+↑/↓` (1 px) or `Ctrl+Shift+↑/↓` (0.1 px), or middle-drag inside the selection |
| Almost the same as the previous image | `C`: copy the previous label; columns that differ a lot are highlighted in yellow |
| Only part of the stripe is labeled | `E`: extend to the whole stripe |
| Selection no longer wanted | `X` |

The profile panel at the bottom right shows the brightness profile of the current column. The green, orange and magenta dots on its right edge are the positions of the three center definitions in that column; the line at the top shows the column's contrast and FWHM.

## 5. Auto-init finds no line, or leaves many holes

The default auto-init parameters were tuned on one kind of image: 1920×1080, stripe about 9–12 rows wide (FWHM), saturated peak. For dimmer, thicker or thinner stripes, or a very different resolution, the defaults may find no line at all or leave many holes. Change the parameters then:

1. Pan and zoom so that a piece of the stripe sits in the middle of the main view, then click on the stripe. The top of the profile panel shows that column's **contrast** and **FWHM**.
2. Click **Auto-init parameters…** on the toolbar. The dialog shows every parameter with its default and an explanation, plus four buttons:

   | Situation | Button |
   |---|---|
   | Dim stripe (contrast below 140), no line at all | **Recipe: dim stripe** |
   | Thick stripe (FWHM above about 20 rows), or a resolution much higher than 1920×1080 | **Recipe: thick stripe** |
   | Very thin line (FWHM below 2.5 rows) | **Thin line: no penalty** |
   | Back to the defaults | **Restore defaults** |

3. Click OK. The parameters are written to the project file, and the current image — if it has no manual edits and is not reviewed — is recomputed with them right away.
4. Click **Batch auto-init** to recompute the other images too. Only images whose label is pure automatic and not reviewed are recomputed; edited or reviewed ones are not touched.

The dialog names the offending item when the values do not satisfy `thin-line line < wide-band line < maximum width < 2 × fit half window`. Lower thresholds also admit more distractors (arc light, spatter) — check a few images after changing them. To edit the project file by hand instead, see "Project file" in the README.

## 6. Several annotators, and how to combine their work

One project file per person: the same `images_dir`, different `annotator` and `labels_dir`, and an `include` list that splits the images (for example `["seq_a/*"]`). Everyone hands their label folder to the person who combines them. That person uses the command line:

```bash
stripe-label stats --project p.stripelabel.json --by annotator     # how much each person labeled and reviewed
stripe-label auto --project p.stripelabel.json                     # auto-init for the images nobody has labeled yet
stripe-label merge --out merged a_labels b_labels                  # merge; conflicts are listed in merged/_merge_conflicts.json
stripe-label audit --project p.stripelabel.json --out audit.csv    # one row per image, to pick the suspicious ones
```

`merge` takes the union by relative path. If two people both reviewed the same image and their labels differ, it is a conflict: by default the one saved later is kept and both sides are recorded in the conflict list; with `--keep-first` the folder given first on the command line wins.

The CSV written by `audit` has one row per image: valid share, number of holes, manual share, control points, alerts, largest jump. Sorted by alerts and holes, the first few rows are the ones most worth another look.

## 7. Troubleshooting

- **No image after opening the project**: `images_dir` in the project file is wrong, or the images were moved. Create a new project file with "Open image folder".
- **The status bar says "Save failed (edits are still in memory)"**: the label folder is read-only, or a file is locked by sync or antivirus software. Press `Ctrl+S` to retry; if it keeps failing, use another label folder.
- **You want invalid columns back**: select them → `Ctrl+right-drag`, or press `Ctrl+Z`.
- **Space says "no valid columns yet"**: auto-init found nothing. Change the parameters as in section 5, or `Ctrl+click` three points along the stripe, select the span and press `I`.
- **Wrong UI language**: switch with the "Language" box on the toolbar; it is remembered at the next start.
- **Right after opening a project: "The label folder cannot be written right now"**: the program cannot create files in the label folder, so nothing you label now can be saved — do not start labeling. The dialog names the folder and the likely cause. If it says the program is running at Low integrity (the folder it lives in was labelled that way by sandboxing software), run the `icacls` command shown in the dialog on the program file, then start the program again.
- **The status bar says "Save denied"**: your edits are still in memory — do not close the window. Fix the folder as advised, then press `Ctrl+S` to retry. If the message says the label was "put aside in…", there is a recovery copy and closing the window loses nothing — the program will offer to restore it next time the project is opened.
- **An error dialog appeared**: the details are in the log file named in the dialog; attach it when you report a problem.
