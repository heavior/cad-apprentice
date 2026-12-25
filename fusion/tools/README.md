# Tools

The command-line tools around a design: start it, check it, run it, collect what it made, and turn
it into pictures and a print project. `<kit>` below stands for the kit's folder.

## fusion_outputs.py: start, run and collect a design

`NAME` is the design's script name, the folder in Fusion's Scripts folder (for example
`BuildBikeHolder`).

| Command | What it does |
| --- | --- |
| `python3 <kit>/fusion/tools/fusion_outputs.py new NAME PROJECT_DIR --doc "Design name"` | starts a design from [../template/](../template/): writes the entry file, its manifest and a starter `build.py` to `PROJECT_DIR/scripts/fusion/NAME/`, and copies the entry file and manifest to Fusion's Scripts folder. `--doc` is the name the design is saved under in Fusion. It refuses a name that is already there. |
| `python3 <kit>/fusion/tools/fusion_outputs.py prep NAME --mode MODE` | checks the code, clears last run's log, pictures, STLs and stop file, writes `mode.txt`, and brings Fusion to the front. For a run by hand with ▶. |
| `python3 <kit>/fusion/tools/fusion_outputs.py run NAME --mode MODE` | does `prep`, then has the runner add-in run the script with no click. Prints the log as it grows. Exits 0 only when the log ends in `DONE` and no check after it failed. Run it in a background shell. `--unsaved-ok TAB` (once per tab) lets it start while that tab has unsaved changes, once the person says they may be lost. When the run ends, pass or fail, the runner closes, unsaved, every tab the run opened and never saved, and `run` lists them; `--keep-tabs` keeps them. |
| `python3 <kit>/fusion/tools/fusion_outputs.py collect NAME PROJECT_DIR` | copies the STLs and `params.json` (the parameters, for the viewer's Customizer) to `PROJECT_DIR/stl/`, `view_*.png` to `pictures/` and `sketch_*.png` to `pictures/sketches/`, then lists the files there that this run didn't make. `--prune` deletes those from disk. |

Options:

- `--mode` has no default, so a run never saves a second design by accident:
  - `new` builds in a new tab and saves it as a new design. Only for the first build.
  - `saved` updates the saved design and saves a new version. The normal round.
  - `clean` wipes the saved design's timeline and builds it all again. For big changes.
  - `check` is `saved`, plus a rerun that should change nothing, plus the parameter test.
  - `night` builds in a new tab and does the same checks, never saves, and closes the tab at the
    end, pass or fail. The pictures, STLs and log stay on disk.
  - `check:width,height` (or `night:...`) runs the parameter test on those parameters only.
  - `probe:FILE` runs a throwaway test script once, in place of the design. The entry file then sets
    `mode.txt` back to `saved`.
  - No `mode.txt` at all (a run with ▶ after a crash) means `saved`. On a first build that stops with
    "no saved design", and `new` stops if a design with that name is already saved.
- `--no-check` skips the code checks, for a one-off rerun of an older script that fails them.
- `--wait MINUTES` (`run` only): give up after this many minutes with no new log line. Default 30.

How `run` behaves:

- **One run per design at a time.** A second `run` of the same design stops at once, since its `prep`
  would delete the first one's log and pictures. The lock (`run.lock` in the design's Scripts
  folder) is left by a killed run only; the next run clears it.
- **Stopped before Fusion starts it,** `run` takes its request back and prints "request withdrawn,
  nothing ran". Once Fusion has started, the run finishes there.
- **A request has an expiry,** the `--wait` time. The runner refuses one older than that, so a
  request left behind never starts hours later.
- **Exit 1 with `CHECK FAILED`** when the build reached `DONE` but a check after it logged `TRIAL
  FAILED`, `RANGE TOO WIDE`, `RERUN CHANGED SOMETHING` or `LOOSE PIECES`. The lines are printed.
- **A preview from the viewer's Customizer holds the design too.** `run` waits for it, up to 12
  minutes, and writes `run.waiting` meanwhile so the viewer starts no new one. Any other run of the
  design still stops `run` at once.
- **A crash during a run:** `run` requests aren't run again after a crash. Other requests are,
  at most twice. A request file that isn't JSON goes to `~/Library/Application Support/cad-apprentice/run/bad/`.

## fusion_preview.py: the viewer's Customizer

The viewer runs it; you rarely do. It builds the design with the person's values in an unsaved
Fusion tab, through the runner add-in, and writes the STLs to the viewer's folder.

| Command | What it does |
| --- | --- |
| `python3 <kit>/fusion/tools/fusion_preview.py SCRIPT_DIR --params` | prints the parameters from `PROJECT_DIR/stl/params.json`: favorites in the **Parameters** tab, the rest in **More** |
| `python3 <kit>/fusion/tools/fusion_preview.py SCRIPT_DIR OUTDIR --values '{"width": 60}'` | builds with those values and writes `OUTDIR/result.json`: the STLs, or the error |
| `python3 <kit>/fusion/tools/fusion_preview.py SCRIPT_DIR --close` | closes the preview tab, unsaved |

`SCRIPT_DIR` is `PROJECT_DIR/scripts/fusion/NAME`. The build runs in `preview` mode: the first one
opens a new tab and later ones reuse it while the code is the same, so they change only what the
values changed. The person's tab comes back to the front after each. A preview waits while the
agent's `run` holds the design. It needs a design with the preview mode (the template's `Entry.py`
and `build.py`) and one normal round, for `params.json`; it says which is missing.

## Checks

It is plain Python and needs no Fusion. `prep` and `run` call it on the design's code and the
library.

- **[precheck.py](../lib/cad_apprentice/precheck.py)** reads a build script and finds step-key
  mistakes that would stop a run halfway: a key written twice, a fixed key inside a loop, a key in `uses=` that no step has, a
  chamfer after a round. It also stops an STL export that skips the library's `write_stl`, so every
  STL is made at High mesh refinement. `python3 <kit>/fusion/lib/cad_apprentice/precheck.py <file or folder>`

## Runner scripts

These run inside Fusion, through the runner add-in ([../runner/](../runner/)). Each run is a request
file the agent drops into `~/Library/Application Support/cad-apprentice/run/requests/<id>.json`: `{"id": ..., "file": ...,
"args": {...}}`, plus `"unsaved_ok": [tab names]` for tabs whose unsaved changes the person has said may be lost (the runner refuses to start while any other tab has some), and `"keep_tabs": true` to keep the tabs the run opens and never saves (the runner closes them, unsaved, when the run ends, and lists them in the result's `closed_tabs`). `file` is relative to `<kit>/fusion/`. The add-in calls the file's `main(args)` and writes
the result to `~/Library/Application Support/cad-apprentice/run/results/<id>.json`. Write the request as `.tmp` first, then rename
it, so the add-in never reads half a file.

- **[run_design.py](run_design.py)** runs a design's entry file, the same file ▶ runs. `args`:
  `{"name": NAME}`; `fusion_preview.py` adds `mode`, `out` and `values`, or sends
  `"mode": "preview_close"`. `fusion_outputs.py run` uses it; you rarely call it yourself.
- **[gallery_shots.py](gallery_shots.py)** takes gallery pictures of a saved design without changing
  it: it inserts the design as a linked part into a new tab, takes the pictures there, and closes that
  tab unsaved. `args`: `doc` (the saved design's tab name), `out` (folder), `size` `[w, h]`, and
  `shots`, each `{name, eye, target}` in mm, with `fov` or `extent`, `edges`, `fit` and `size` as
  options. How to use it is in the [cad-apprentice-pictures skill](../../skills/cad-apprentice-pictures/SKILL.md).

## Picture tool

- **[trim_picture.py](trim_picture.py)** cuts the white space around a picture down to the model
  plus a margin. `python3 <kit>/fusion/tools/trim_picture.py in.png out.png [ratio] [pad]`. Ratio `0`
  keeps the model's own shape; a width:height ratio pads with white to that shape.

## 3MF tools

For the print project, a `.3mf` in Bambu Studio's format. They need nothing installed, except numpy
when `update_3mf.py` moves paint or height ranges to a changed mesh (`uv run --no-project --with numpy python3 ...`). No slicer
is needed to build or change it, only to open it. How to use them in a design round:
[../../3dprinting/rules.md](../../3dprinting/rules.md).

- **[slicer.py](../../3dprinting/slicer.py)** finds the slicers on a Mac (in `/Applications`, one
  folder deep there, and `~/Applications`), says which ones open the `.3mf`, and keeps the one the
  person chose as `slicer` in `preferences.json`. `update_3mf.py` and `ranges_3mf.py` use its
  running check: they refuse while a slicer it knows or the saved one runs, or when it can't tell
  (the list of running apps can't be read, `preferences.json` is broken, or it's not a Mac).
  `python3 <kit>/3dprinting/slicer.py` lists what it found, the saved pick and what's running.
  `--use APP` saves a pick (a path, or a name from the list). `--open FILE [--app APP]` opens the
  file in the saved slicer, the `--app` one, or the one compatible slicer found; it refuses while a
  slicer runs or when it can't tell. `--quit`, only on the person's yes, quits every running slicer by its app id and
  checks again. Without the scripts: `open -a "<slicer app>" FILE`, and ask before quitting.

- **[build_3mf.py](../../3dprinting/build_3mf.py)** makes a new `.3mf` from STLs, one plate per object,
  with the settings of a template project. It won't overwrite a `.3mf` that exists.
  `python3 <kit>/3dprinting/build_3mf.py OUT.3mf --approved "<the person's OK>" [--settings-from REF.3mf] [--slots SLOTS] [--object NAME=PART,PART] [--filament PART=N] [--down OBJECT=-y] [--seams seams.json] a.stl b.stl ...`
  `--settings-from` takes the settings from another project instead of the template folder,
  `3dprinting/template_3mf/`. `--seams` paints the seams the design asks for.
- **[update_3mf.py](../../3dprinting/update_3mf.py)** swaps new STLs into an existing `.3mf` and
  keeps everything the person set up in it: settings, turns, copies, plates, paint, height ranges, layer heights.
  `python3 <kit>/3dprinting/update_3mf.py PROJECT.3mf --approved "<the person's OK>" [--down PART=-y] [--seams seams.json] [--heights PART:OLD=NEW] a.stl b.stl ...`
  `--down` turns only a new part; a part already in the project keeps its turn. `--seams` replaces
  the seam paint of the parts the file names. `--heights` says where the end of a height range goes,
  when the script can't tell from the shape.
- **[ranges_3mf.py](../../3dprinting/ranges_3mf.py)** adds, changes or clears colour bands by height in
  an existing `.3mf`. With no change asked it lists the filament slots and each part's bands.
- **[paint_3mf.py](../../3dprinting/paint_3mf.py)** holds what both use for paint, and the format of
  `seams.json`. It has no command of its own.
- **[heights_3mf.py](../../3dprinting/heights_3mf.py)** works out where height ranges go on a changed
  part, for `update_3mf.py`. It has no command of its own.
- **[make_template.py](../../3dprinting/make_template.py)** makes the empty template project from a
  tuned one: global settings only, one empty plate, no parts. It writes the template unpacked, as
  the folder `3dprinting/template_3mf/`; an `OUT` ending in `.3mf` gets one zipped file instead.
  `python3 <kit>/3dprinting/make_template.py FROM.3mf [OUT] [--filament N=OTHER.3mf:M]`
  `--filament` puts filament M of `OTHER.3mf` into slot N, when `FROM` has the wrong filament there.
