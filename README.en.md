# stripe-label

[中文](README.md)

A semi-automatic annotation tool for laser-stripe centerlines: the algorithm draws the whole line first, and you only fix where it is wrong.

![Screenshot](docs/screenshot_en.png)

Given an image with a roughly horizontal laser stripe, the tool computes the stripe center in every column
(by default the midpoint of the profile at half maximum) and overlays the line on a zoomable view.
You look at it, fix it with six operations (refit a selection, click to set a point, spline through control points,
re-track, delete, undo), press space to mark the image reviewed, and move on. The UI is in Chinese and English.

## What images it is for

- Laser-stripe images from a single camera (structured light). The stripe must be **roughly horizontal** with one
  center per column; vertical or very steep parts (more than 8 rows between adjacent columns) break the line.
- Any resolution; color images are converted to grayscale; jpg / jpeg / png / bmp / tif.
- The default auto-init parameters were tuned on **1920×1080 images with a saturated stripe about 9–12 rows wide
  (FWHM)**. For dimmer, thicker or thinner stripes, or a very different resolution, change the parameters in the
  project file first (see "Auto-init parameters"); otherwise the tool may not find any line at all.

## Installation

Python 3.10 or newer.

```bash
pip install git+https://github.com/Pam-xiaoyu/stripe-label
stripe-label                      # start the GUI
```

From source:

```bash
git clone https://github.com/Pam-xiaoyu/stripe-label
cd stripe-label
python -m venv .venv
.venv\Scripts\activate            # Windows; on Linux / macOS: source .venv/bin/activate
pip install -e .
stripe-label
```

On Linux, PySide6 needs the system OpenGL, font and xkb libraries. Minimal servers and containers usually need:

```bash
sudo apt install libgl1 libegl1 libxkbcommon0 libfontconfig1 libdbus-1-3 libglib2.0-0 libxcb-cursor0
```

For running the tests on a machine without a display, the first six are enough (the tests use the offscreen platform,
`QT_QPA_PLATFORM=offscreen`). Opening a window on a desktop additionally needs the X11 xcb libraries; on Ubuntu the
one usually missing is `libxcb-cursor0`.

**Windows, without Python**: download `StripeLabel-<version>-win-x64.zip` from [Releases](https://github.com/Pam-xiaoyu/stripe-label/releases), unzip it and
double-click `StripeLabel.exe`. The command-line subcommands work from the unzip folder too (`StripeLabel.exe auto …`).
The program is not code-signed; if an antivirus blocks it, add the folder to its allow list.

## Quick start

1. Click **Open image folder** and pick the folder that holds the images (subfolders are read recursively).
2. Confirm the label folder (by default `<folder name>_labels` next to the image folder) and type your name.
3. For each image: **look** → **fix** → **space**.
   - Look: is the green line centered in the bright stripe? Mouse wheel zooms, arrow keys pan, `0` fits the image.
   - Fix: see the table below.
   - Space: mark as reviewed, save, go to the next image. If there are alerts, the first press only jumps to one;
     press again to save.
4. When you are done, the labels are in the label folder, same names and same folder structure as the images.

**Batch auto-init** on the toolbar computes the line for every image that is not reviewed yet (reviewed images are
left alone) — useful once at the start, before fixing image by image. The in-program guide (`F1`) is the short version; the full one is the
[labeling guide](docs/labeling-guide.en.md).

### Operations

| To do this | Do this |
|---|---|
| Pan / zoom | Arrow keys, middle-drag; wheel (anchored at the cursor); `0` fit, `1` `2` `3` = 4 / 8 / 16× |
| Select a span | Left-drag; `X` clears the selection |
| A short span is off | Select it → `F` (refit near the current position) |
| A few columns are wrong | `Ctrl+click` at the correct position |
| A curve has the wrong shape | `Ctrl+click` 3–5 points along it → select → `I` (smooth curve through the points) |
| An image only has isolated points | Select → `I`: joins the control points into a line (a new point already connects to its neighbours by itself) |
| The stripe is broken in the middle | `Ctrl+click` a point at each end of the break → select the stretch in between → `B` (cuts just that link; both points stay) |
| Tracking lost over a span | `Ctrl+click` one correct spot → select the span → `Shift+F` (re-track from there) |
| Drop a whole span | Select it → `Delete` (marks it invalid) |
| Move the selected span | `Shift+↑/↓` 1 px; `Ctrl+Shift+↑/↓` 0.1 px; middle-drag inside the selection |
| Mark invalid / restore | Right-drag / `Ctrl+right-drag`; `V` toggles the selection between invalid and restored |
| Copy the previous image | `C` |
| Extend to the whole stripe | `E` |
| Undo / redo | `Ctrl+Z` / `Ctrl+Y` |
| Move between images | `D` / `A` next / previous; `U` next unreviewed; click the file list |
| More | `N` next alert; `T` smooth the selection; `L` straight line between its ends; `G` cycle brightness; `O` show the reference labels; `K` reference lines of the other two definitions |

Control points are automatically joined into a line (or several lines), and every column the line crosses counts as labelled — no need to label column by column.
Automatic operations (refit, re-track, copy previous, extend) never overwrite values you set by hand or control points, and columns you removed (`Delete`, right-drag, `B`) are never joined up again.

## Output format

An image `images/a/b/c.jpg` maps to two files:

- `labels/a/b/c.txt`: the label. Line 1 has one center row per image column (two decimals, pixel coordinates,
  `-1` = invalid); line 2 is `x1 y1 x2 y2` (first and last valid column with rounded rows); from line 3 on,
  `# key: value` comments.
- `labels/_meta/a/b/c.json`: metadata. `reviewed`, `annotator`, `tool_version`, `span` (the labeled range `[x1, x2]`),
  `pinned` (columns with control points), `src` (where each column came from, run-length encoded as
  `[start, end, code]`: 0 invalid / 1 automatic / 2 manual / 3 interpolated / 4 removed by hand (cut, `Delete`, right-drag)).

Reading a label:

```python
import numpy as np

def read_label(path, width):
    lines = [ln.strip() for ln in open(path, encoding="utf-8") if ln.strip()]
    y = np.array([float(v) for v in lines[0].split()])
    assert y.size == width, "label width does not match the image"
    ok = y != -1
    return np.where(ok, y, np.nan), ok      # center row (NaN where invalid), mask of valid columns
```

## Project file

"Open image folder" writes `<folder name>.stripelabel.json` in the parent of the image folder. It is plain text and
can be edited by hand:

```json
{
 "version": 1,
 "images_dir": "../datasets/demo/images",
 "labels_dir": "../datasets/demo_labels",
 "reference_dir": null,
 "settings": {
  "definition": "midline",
  "annotator": "Alice"
 },
 "include": []
}
```

| Field | Meaning |
|---|---|
| `images_dir` | image folder, read recursively |
| `labels_dir` | label folder, mirrored after the images; metadata goes to its `_meta/` (override with `meta_dir`) |
| `reference_dir` | optional. Read-only reference labels, shown with `O`; used as a fallback (with a warning) where no stripe is detected |
| `settings.definition` | center definition: `midline` (midpoint at half maximum, default), `band` (intensity centroid of the band), `ridge` (1-D Steger ridge) |
| `settings.annotator` | annotator name, written into every image's metadata |
| `settings.label_set` | optional. A name written into the label file comments |
| `settings.auto_init` | optional. Auto-init parameters, see the next section |
| `include` | optional. List of wildcards on the file name or the relative path (e.g. `["seq_a/*", "frame_01*"]`) |

Paths are stored relative to the project file where possible, so the whole folder can be moved or copied.
One image folder can have several project files (one per annotator): click "Open image folder" again and choose
"Save a new project".

## Auto-init parameters

Auto-init finds bright bands and center candidates in every column, then picks one coherent line with dynamic
programming. The thresholds can be changed per dataset, either with **Auto-init parameters…** on the toolbar (defaults,
the measured values and recipe buttons — see the [labeling guide](docs/labeling-guide.en.md)) or by editing
`settings.auto_init` in the project file. Anything you leave out keeps its default:

| Parameter | Default | Meaning |
|---|---|---|
| `min_contrast` | 140 | bands with a lower contrast (peak minus background, 0–255) are not treated as the stripe |
| `prominence` | 60 | prominence threshold for finding peaks |
| `max_fwhm` | 24 | candidates wider than this (rows) are dropped |
| `wide_fwhm` | 16 | candidates wider than this get a penalty (suppresses wide saturated arc light) |
| `thin_fwhm` | 2.5 | candidates narrower than this get a penalty (suppresses thin specular lines); 0 disables |
| `fit_radius` | 14 | half window of the per-column fit (rows) |
| `refit_radius` | 8 | half window used by `F` (rows) |

**Measure first, then set:** pan and zoom so that a piece of the stripe sits in the middle of the main view, then click
on the stripe to put the current column there. The top of the profile panel shows that column's **contrast** and **FWHM**.

Where the defaults fail, and what to change (`c` = measured contrast, `f` = measured FWHM in rows):

| Symptom | Change |
|---|---|
| Dim stripe (`c` below 140), no line at all | `min_contrast` = 0.6 `c`, `prominence` = 0.25 `c` |
| Thick stripe (`f` above about 20), no line at all, or columns vanish after `F` | `max_fwhm` = 2.5 `f`, `wide_fwhm` = 1.5 `f`, `fit_radius` = 1.5 `f`, `refit_radius` = `f` (rounded) |
| Very thin line (`f` below 2.5) | `thin_fwhm` = 0 |
| Resolution much higher than 1920×1080 | same as "thick stripe": `f` grows with resolution |

These recipes were verified on synthetic images (contrast 40–200, FWHM 1.6–56 rows, 1–6× resolution: at least 95 %
of the columns found, median error within 0.2 px). The values must satisfy
`thin_fwhm < wide_fwhm < max_fwhm < 2 × fit_radius`; a mistake is reported when the project is opened, naming the
parameter — when the project is opened, or when you press OK in the dialog. Changes made in the dialog take effect at
once; if you edit the project file by hand, reopen it with **Open project file**. Labels you already saved are not
touched; the new values only apply to images not labeled yet and to unreviewed images recomputed by batch auto-init.

Lower thresholds also admit more distractors (arc light, spatter) — check a few images after changing them.

## Several annotators

One project file per person: the same `images_dir`, different `annotator` and `labels_dir`, and an `include` list
that splits the images. Everyone hands their label folder to the person who combines them, who uses the command line:

```bash
stripe-label stats --project p.stripelabel.json --by annotator     # how much each person labeled and reviewed
stripe-label auto --project p.stripelabel.json                     # auto-init for the images nobody has labeled yet
stripe-label merge --out merged a_labels b_labels                  # merge; conflicts listed in merged/_merge_conflicts.json
stripe-label audit --project p.stripelabel.json --out audit.csv    # one row per image, to pick the suspicious ones
```

`merge` takes the union by relative path. If two people both reviewed the same image and their labels differ, the one
saved later is kept by default; with `--keep-first` the folder given first wins. The full workflow is in the labeling guide.

## Known limitations

- Only roughly horizontal stripes with a single value per column; vertical parts break.
- The default auto-init parameters were tuned on one kind of image. Other images need different parameters, and even
  then some datasets keep holes and missed spans that must be fixed by hand. On samples from three other public
  stripe datasets the defaults found only part of the stripe in many images; changing the parameters helped but did
  not fix it.
- Color images are converted to grayscale.
- The standalone build is Windows-only for now. On other systems install from source, or run
  `python packaging/build_exe.py` yourself.

## Development

```bash
git clone https://github.com/Pam-xiaoyu/stripe-label
cd stripe-label
python -m venv .venv && .venv\Scripts\activate       # Linux / macOS: source .venv/bin/activate
pip install -e ".[dev]"
pytest -q                                           # offscreen GUI tests, no display needed
python -m ruff check src tests
python tests/selfcheck_gui.py --images IMAGE_FOLDER [--labels LABEL_FOLDER --meta META_FOLDER]
                                                    # real-window self-check (a window opens); works on a copy of the labels
python docs/screenshot.py                           # regenerate the README screenshots (synthetic image)
stripe-label --screenshot shot.png --project P --lang en       # render the UI on your own data, no window
python packaging/build_exe.py                    # Windows standalone build into dist/
```

Tested on Windows and Linux (Ubuntu 24.04) with Python 3.10–3.13.

## License

MIT.
