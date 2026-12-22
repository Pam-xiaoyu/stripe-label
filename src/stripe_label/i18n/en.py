# -*- coding: utf-8 -*-
"""English UI texts. Key set must match zh_CN.py exactly (locked by tests)."""

TEXTS = {
    # Menus / toolbar
    "menu_file": "File",
    "menu_help": "Help",
    "act_open_folder": "Open image folder…",
    "act_open_project": "Open project file…",
    "act_save": "Save",
    "act_save_next": "Save & next",
    "act_auto_batch": "Batch auto-init…",
    "act_guide": "Labeling guide",
    "act_about": "About",
    "act_exit": "Exit",
    "lbl_definition": "Definition",
    "lbl_language": "Language",
    # Files panel
    "files_title": "Files {done}/{total}",
    "files_all_reviewed": "— all reviewed",
    "files_all": "All",
    "files_pending": "Pending",
    "files_done": "Reviewed",
    "files_search": "Search…",
    "files_legend": "✓ reviewed · ● labeled · ○ none",
    # Status bar
    "status_saved": "Saved → {path}",
    "status_alerts": "alerts {n}",
    "status_index": "image {i}/{total} · {name}",
    "status_unsaved": "unsaved",
    "status_reviewed": "reviewed",
    # View corner hint
    "view_pos": "col {x} · y {y} · {z}×",
    "profile_fit": "contrast {contrast:.0f} · FWHM {fwhm:.1f} px",
    "hint_no_selection": "no selection: L-drag in the main view",
    "hint_deleted": "deleted {n} cols (Ctrl+Z to undo)",
    "hint_invalidated": "invalidated {n} cols",
    "hint_restored": "restored {n} cols",
    "hint_copied": "copied previous frame ({n} cols differ >2px)",
    "hint_no_prev": "no previous-frame labels",
    "hint_refit": "refit {n} cols",
    "hint_retrack": "retracked from col {seed}",
    "hint_no_seed": "seed col has no value: Ctrl+click the stripe first",
    "hint_extended": "extended to full stripe",
    "hint_already_full": "already full width",
    "hint_narrow": "narrow span: press E to extend to full stripe",
    "hint_smoothed": "smoothed {n} cols",
    "hint_line_fill": "filled straight line",
    "hint_interpolated": "interpolated through control points",
    "hint_need_points": "fewer than 2 control points",
    "hint_cut": "cut {n} link(s); both end points kept (Ctrl+Z to undo)",
    "hint_no_link": "no link between two control points in the selection: Ctrl+click a point at each end of the break, then select the stretch in between",
    "hint_auto": "auto init ({mode})",
    "hint_auto_oldgt": "no stripe detected: this is the OLD reference label — correct every span before accepting",
    "hint_loaded": "loaded saved labels",
    # Dialogs
    "dlg_open_folder_title": "Choose image folder",
    "dlg_labels_title": "Choose label output folder",
    "dlg_labels_hint": "Labels are stored here, mirrored and same-named as images (default: a sibling folder 'labels')",
    "dlg_annotator_title": "Annotator",
    "dlg_annotator_label": "Name (stored in each image's metadata for merge/stats):",
    "dlg_open_project_title": "Open project file",
    "dlg_project_filter": "Project files (*.stripelabel.json)",
    "dlg_help_title": "Labeling guide",
    "dlg_about_title": "About stripe-label",
    "dlg_about_body": "stripe-label {version}\nSemi-automatic laser-stripe centerline annotation\nauto init + fine manual correction\nLicense: MIT",
    "msg_no_images": "No images in that folder (jpg/jpeg/png/bmp/tif)",
    "msg_project_error": "Cannot read project file: {err}",
    "msg_auto_batch_done": "Batch auto-init done: {done} images, {skipped} skipped, {failed} with no stripe found",
    "msg_auto_batch_title": "Batch auto-init",
    "msg_loading": "loading…",
    "msg_loading_name": "loading… {name}",
    "status_busy": "working…",
    "status_saving": "saving…",
    "status_output": "label file → {path}",
    "status_save_failed": "Save failed (edits are still in memory; Ctrl+S to retry): {err}",
    "status_load_failed": "Failed to load: {err}",
    "status_save_denied": "Save denied: the system does not let this program write into the label folder. {what}\n{err}",
    "status_save_denied_kept": "Your edits are still in memory — do not close the window; Ctrl+S retries.",
    "status_save_denied_recovered": "This label was put aside in {path}; you will be offered to restore it next time the project is opened.",
    "status_saved_to_recovery": "The label folder cannot be written, so the edits of this image were put aside in:\n{path}\n\nYou will be offered to restore them next time this project is opened.",
    "msg_unwritable_title": "The label folder cannot be written right now",
    "msg_unwritable_body": "Files cannot be created in this folder, so labels cannot be saved:\n{dirs}\n\n{hint}",
    "hint_low_integrity": "Cause: this program is running at Windows' Low integrity level (the folder it lives in was most likely labelled that way by sandboxing software); such a process cannot write into ordinary folders.\nClose the program, run\nicacls \"<program file>\" /setintegritylevel M\nin a command prompt (if access is denied, first run icacls \"<program file>\" /grant \"%USERNAME%:(WO)\"), then start it again.",
    "hint_unwritable_generic": "Check whether it is read-only, locked by another program, or not writable by the current user.",
    "msg_recovery_title": "Restore labels that could not be saved",
    "msg_recovery_body": "{n} label(s) could not be written into the label folder last time and were put aside in\n{folder}\n\nRestore them into the label folder now? \"No\" keeps them aside and asks again next time.",
    "msg_recovery_done": "Restored {n} label(s).",
    "msg_recovery_failed": "{n} label(s) could not be restored (the label folder still cannot be written); their copies are kept.",
    "status_empty_label": "no valid columns yet: Ctrl+click the correct position (or add 3 points and press I), then press space",
    "status_already_saved": "no unsaved changes",
    "hint_alert_at": "alert at column {x}: check it, then press space again to accept",
    "hint_auto_none": "no stripe found: Ctrl+click a point, select the span, Shift+F to retrack",
    "dlg_labels_path_label": "Labels go to this folder (mirrored, same name as images; may be a new folder):",
    "dlg_browse": "Browse…",
    "act_aip": "Auto-init parameters…",
    "dlg_aip_title": "Auto-init parameters",
    "dlg_aip_intro": "These values decide whether auto-init finds the stripe. The defaults were tuned on 1920×1080 images with a saturated stripe 9–12 rows wide; change them here for dim, thick or thin stripes, or a very different resolution. Changes are written to the project file.",
    "dlg_aip_measured": "Current column: contrast {contrast:.0f} · FWHM {fwhm:.1f} px",
    "dlg_aip_no_measure": "No stripe measured at the current column. Put a piece of the stripe in the middle of the main view and click it; its contrast and width show up here and the recipe buttons become available.",
    "aip_min_contrast": "Minimum contrast (min_contrast)",
    "aip_min_contrast_tip": "Bands with a lower contrast (peak minus background, 0–255) are not treated as the stripe. Default 140; for a dim stripe use 60 % of its contrast.",
    "aip_prominence": "Peak prominence (prominence)",
    "aip_prominence_tip": "Prominence threshold for finding peaks. Default 60; for a dim stripe use 25 % of its contrast.",
    "aip_max_fwhm": "Maximum width (max_fwhm, rows)",
    "aip_max_fwhm_tip": "Candidates wider than this are dropped. Default 24; for a thick stripe use 2.5 × its width.",
    "aip_wide_fwhm": "Wide-band line (wide_fwhm, rows)",
    "aip_wide_fwhm_tip": "Candidates wider than this get a penalty (suppresses wide saturated arc light). Default 16; for a thick stripe use 1.5 × its width.",
    "aip_thin_fwhm": "Thin-line line (thin_fwhm, rows)",
    "aip_thin_fwhm_tip": "Candidates narrower than this get a penalty (suppresses thin specular lines). Default 2.5; set 0 for a very thin stripe.",
    "aip_fit_radius": "Fit half window (fit_radius, rows)",
    "aip_fit_radius_tip": "Rows above and below the center used by the per-column fit. Default 14; for a thick stripe use 1.5 × its width.",
    "aip_refit_radius": "Refit half window (refit_radius, rows)",
    "aip_refit_radius_tip": "Rows above and below the current position used by F. Default 8; for a thick stripe use its width.",
    "btn_aip_defaults": "Restore defaults",
    "btn_aip_recipe_dim": "Recipe: dim stripe",
    "btn_aip_recipe_thick": "Recipe: thick stripe",
    "btn_aip_recipe_thin": "Thin line: no penalty",
    "dlg_aip_invalid": "Invalid values: {err}",
    "hint_aip_saved": "Auto-init parameters saved to the project file",
    "msg_crashed": "The program hit an error: {err}\n\nDetails were written to {log}",
    "err_aip_object": "auto_init must be an object (key/value pairs)",
    "err_aip_unknown": "auto_init has unknown parameters {unknown}; allowed: {allowed}",
    "err_aip_number": "auto_init.{name} must be a finite number, got {value}",
    "err_aip_integer": "auto_init.{name} is a row count and must be an integer, got {value}",
    "err_aip_positive": "auto_init.{name} must be greater than 0",
    "err_aip_wide_lt_max": "auto_init needs 0 < wide_fwhm < max_fwhm",
    "err_aip_thin_lt_wide": "auto_init needs 0 ≤ thin_fwhm < wide_fwhm (set thin_fwhm to 0 to disable the thin-line penalty)",
    "err_aip_fit_min": "auto_init.fit_radius must be at least 4 and refit_radius at least 2 (rows)",
    "err_aip_max_lt_fit": "auto_init.max_fwhm must be smaller than 2 × fit_radius, otherwise the half-maximum crossings fall outside the fit window",
    "dlg_ok": "OK",
    "dlg_cancel": "Cancel",
    "dlg_project_save_as": "Save project file as",
    "btn_open_existing": "Open existing project",
    "btn_new_project": "Save a new project",
    "msg_project_exists": "This image folder already has a project file:\n{path}\n\nOpen it, or save a new project? (save new for a second annotator or a different label folder)",
    "msg_project_overwrite": "A project file already exists. Overwrite it?\n{path}",
    "msg_project_save_failed": "Could not write the project file:\n{path}\n\nReason: {err}\n\nChoose another location.",
    "msg_auto_batch_canceled": "Batch auto-init canceled: {done} done, {skipped} skipped, {failed} with no stripe found",
    # Guide
    "guide_body": (
        "<h3>Per-image loop: look → fix → space</h3>"
        "<p>The labeling span is the <b>whole stripe</b> (both straight sections too); "
        "columns buried by arc light or spatter are marked invalid.</p>"
        "<p><b>① Look (10s)</b>: sweep the main view left to right — is the green line centered "
        "in the bright stripe? (wheel zooms, arrow keys pan)</p>"
        "<p><b>② Fix — common operations</b>:</p>"
        "<table>"
        "<tr><td>a small span is off</td><td>L-drag to select → <b>F</b> (refit nearby)</td></tr>"
        "<tr><td>a few columns wrong</td><td><b>Ctrl+click</b> at the correct position</td></tr>"
        "<tr><td>an arc is mis-shaped</td><td>Ctrl+click 3–5 points along it (a new point connects to its neighbours) → select → <b>I</b> (smooth curve)</td></tr>"
        "<tr><td>the stripe is broken</td><td>Ctrl+click a point at each end of the break → select the stretch in between → <b>B</b> (cut just that link; both points stay)</td></tr>"
        "<tr><td>a span lost tracking</td><td>Ctrl+click a correct spot → select the bad span → <b>Shift+F</b> retrack from it</td></tr>"
        "<tr><td>a span is unwanted</td><td>select → <b>Del</b> (=invalid; Ctrl+Z to undo)</td></tr>"
        "<tr><td>oops</td><td><b>Ctrl+Z / Ctrl+Y</b></td></tr>"
        "</table>"
        "<p><b>③ Accept</b>: <b>Space</b>. If there are alerts the first press just jumps to one; press again to save and move on.</p>"
        "<p><b>④ Next image</b>: space advances; if adjacent frames look the same press <b>C</b> to copy the previous line.</p>"
        "<h3>More</h3>"
        "<ul>"
        "<li><b>Links</b>: control points are automatically joined into a line, and every column the line "
        "crosses counts as labelled — no need to label column by column. If an image only has isolated points "
        "not joined yet: select → <b>I</b> joins them all at once, then <b>B</b> where the stripe is broken</li>"
        "<li>Pan: arrow keys / middle-drag (when nothing is selected); Zoom: wheel (anchored at the cursor), "
        "0 = fit image, 1/2/3 = 4/8/16×; switching images returns to fit</li>"
        "<li>Bottom-left thumbnail: the white box is what the main view shows; click or drag inside it to move the view</li>"
        "<li>Move selection: Shift+↑/↓ by 1 px, Ctrl+Shift+↑/↓ by 0.1 px, middle-drag inside; X clears the selection</li>"
        "<li>R-drag = invalid paint, Ctrl+R-drag = restore; T smooth, L line fill</li>"
        "<li>E extend to full stripe; O old labels; K alt definitions; G brightness; N next alert</li>"
        "<li>Auto-init finds no line or leaves many holes: <b>Auto-init parameters…</b> on the toolbar; "
        "pick the recipe from the measured contrast and width</li>"
        "<li>D/A next/previous; U next pending; click the file list to jump; Ctrl+S save only</li>"
        "</ul>"
        "<h3>Convention</h3>"
        "<p>Automatic operations (refit, retrack, copy previous, extend) never overwrite "
        "manually set values or pinned points; edited columns are marked manual, "
        "automatic ones auto, interpolated links interp, columns removed by hand (Del, R-drag, B) cut — "
        "a cut is never refilled by linking or refitting. All per-column in the metadata.</p>"
    ),
}
