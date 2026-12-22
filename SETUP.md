# Setup

To check everything the kit needs at once: `python3 <kit>/tools/check.py`. It reports python3,
git, Pillow, Fusion, OpenSCAD and BOSL2, the slicers and the viewer's offline copies, and ends with
what to fix. It changes nothing.

Which program: `python3 <kit>/tools/cad.py` says whether Fusion and OpenSCAD are installed
and which one you chose. `python3 <kit>/tools/cad.py --use openscad` (or `fusion`, or `both`) saves
the choice as `cad` in `~/Library/Application Support/cad-apprentice/preferences.json` (a `cad.txt`
there from an older kit still counts until then). The skills read it when you ask for a design
without naming a program; with `both`, the agent asks for each design.

Printing needs no setup: the kit writes the `.3mf` itself. `python3 <kit>/3dprinting/slicer.py`
lists the slicers it finds and which ones open the file; `--use <app path>` saves yours as `slicer`
in the same `preferences.json`.

This was built on a Mac with Fusion's own Python. For OpenSCAD there is nothing to set up inside
it: run `python3 <kit>/openscad/tools/scad.py` to check that OpenSCAD (with the Manifold backend), Pillow
and BOSL2 are found, and see [openscad/README.md](openscad/README.md#what-you-need). The steps below are
for Fusion. `<kit>` below is the kit's folder: the plugin's
folder if your agent installed it as a plugin, or your own copy.

Fusion can't see where your agent keeps the kit, and a plugin's folder moves with each update. So
the kit keeps one small file where Fusion can find it,
`~/Library/Application Support/cad-apprentice/kit.txt`, with the kit's folder in it. Fusion's
runner add-in and each design's entry file read it.

1. **Point Fusion at the kit:** `python3 <kit>/fusion/tools/fusion_outputs.py setup`. It writes
   `kit.txt` and copies the runner add-in (step 4) into Fusion's AddIns folder. Then restart Fusion.
   `setup --check` says whether Fusion uses this kit, and changes nothing. After the kit is updated
   or moved, run `setup` again and restart Fusion.
2. **The library** is [fusion/lib/cad_apprentice/](fusion/lib/cad_apprentice/). A design's entry file adds `fusion/lib`
   to `sys.path` and drops `cad_apprentice` from `sys.modules` before each run. Fusion keeps Python
   running between scripts, so without that an edit here is ignored until Fusion restarts.
3. **A design's entry file** lives in Fusion's Scripts folder
   (`~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/Scripts/<Name>/<Name>.py`). It
   is a few lines: it reads `mode.txt` next to it, and runs the real script from your project.
   `python3 <kit>/fusion/tools/fusion_outputs.py new NAME PROJECT_DIR --doc "Design name"`
   makes one from [fusion/template/](fusion/template/), with a starter `build.py` in the project,
   and copies it into the Scripts folder.
4. **The runner add-in,** `CadApprenticeRunner` (recommended). On its own, Fusion runs a script only
   when someone clicks ▶ in its Scripts dialog. So without the add-in, the agent has to take over
   your mouse for every run, or wait for you to click. The add-in starts with Fusion and watches a
   folder, `~/Library/Application Support/cad-apprentice/run/requests/`: the agent drops a small
   request file there, and the add-in runs that script. You keep your mouse and screen, and runs
   still work while the computer is locked. It loads [runner.py](fusion/runner/runner.py) from the
   kit folder in `kit.txt`.
5. **Run a design:** `python3 <kit>/fusion/tools/fusion_outputs.py run NAME --mode saved` (or `clean`,
   `new`, `check`). It checks the script, drops a request for the add-in, and prints the log as it
   grows. Without the add-in, run the entry file with ▶ in Fusion's Scripts dialog.

## Commands the agent runs

It asks you before it gets the kit, installs anything, quits a
slicer or points Fusion at the kit.

- None to update the kit: you update it the way you installed it. If the skills came without the
  kit (as with `npx skills add`), it gets the kit with `git clone` and `git checkout` of the newest
  release.
- `python3 tools/check.py`, to check everything the kit needs and list what to fix.
- To install what you agreed to: OpenSCAD from openscad.org, BOSL2 with `git clone` from GitHub,
  Pillow with `brew` or `pip`, and the viewer's [offline copies](viewer/README.md#running-offline) from
  jsDelivr.
- `python3 tools/cad.py`, to see whether Fusion and OpenSCAD are installed, and to save which one
  you chose.
- `python3 3dprinting/slicer.py`, to find your slicers, save your choice and open the print project
  (`open -a`), and to quit a slicer that has the project open (`osascript`). It checks
  which slicers are running with `ps` or `pgrep`.
- `python3` on the kit's tools: `fusion_outputs.py setup`, to point Fusion at the kit;
  `fusion_outputs.py` to start, check, run and collect a design; the 3MF tools; and the tests.
- For OpenSCAD: `python3` on `openscad/tools/`: `scad.py` to find OpenSCAD and BOSL2, `scad_run.py`
  for each round and the parameter test, `project_doc.py`, `scad_pictures.py` and `scad_bundle.py`.
  They call OpenSCAD from the command line; nothing is installed inside it.
- `osascript`, to bring Fusion to the front when a run needs it there, and `pgrep -x 'Autodesk Fusion'`,
  to see whether Fusion is open.
- `viewer/serve.py`, to show the design in the viewer, and your agent app's own preview panel or
  `open` to open its page. The page is served on `127.0.0.1`, port 8770 to 8790, which only your
  computer can reach. It also asks 3Dconnexion's driver, at `127.51.68.120:8181` on your computer,
  whether a 3D mouse is there.
- Your design's build script, inside Fusion, through the runner add-in or the Scripts dialog.

## Permissions needed for Fusion

If your agent limits where its commands may write or what they
may run, allow these in its settings or when it asks:

- writing to Fusion's `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/` folder: the
  runner add-in in `AddIns/`, at setup, and each design's entry file, log and pictures in `Scripts/`;
- writing to `~/Library/Application Support/cad-apprentice/`: `kit.txt` and the run requests and
  results the runner add-in reads;
- running `osascript`, to bring Fusion to the front, and `pgrep`, to see whether Fusion is open.

Without them, setup and runs stop with "Operation not permitted". OpenSCAD needs none of these.

## Where it writes

| Place | What |
| --- | --- |
| `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/CadApprenticeRunner` | a copy of the runner add-in's two small files, made at setup |
| `~/cad-apprentice/` (or the folder you named) | only if you ran the installer or the agent downloaded the kit: the kit, a git clone |
| `~/.agents/skills/`, `~/.claude/skills/` | only if you ran the installer: a link to each of the kit's skills |
| `~/Library/Application Support/cad-apprentice/` | `kit.txt`, the kit's folder for Fusion and the skills, written at setup, by the installer or after the agent downloads the kit; `preferences.json`, the program you chose (Fusion, OpenSCAD or both) and your slicer (`cad.txt` from an older kit is still read); `run/`, run requests, results and the runner's log |
| `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/Scripts/<Name>/` | the design's entry file, its manifest and `mode.txt`; each run's log, pictures and STLs. A new run first deletes the last run's `*.log`, `*.png`, `*.stl` and `probe_*.py` there |
| your project folder | the build script or `.scad` file, pictures, STLs and the 3MF project; for OpenSCAD also `out/` (the run log, the last run and test, the picture scene, the passed versions), `stl/`, `README.md` (the project document) and `publish/`; for a real object, `out/poses/` (a build of each pose a research photo shows), `research/`, with `research/cameras.json` (each photo's camera and pose) and `research/renders/match/` (the model drawn from each photo's camera); for the viewer, `view.json`, `view-style.json` (the parts' colors in the viewer, those you pick there included) and `notes/` (your notes' pictures and marks; `.had`, the notes your agent has read; `.told.json`, the messages the page already showed you; `.server-<pid>`, while a viewer runs. Keep the dot files out of git.) |
| `~/Library/Application Support/cad-apprentice/viewer/vendor/occt-import-js@0.0.23/dist/` (on Linux under `~/.local/share/`) | the offline copy of the STEP reader, only if you set up [offline use](viewer/README.md#running-offline) |
| `~/Library/Application Support/cad-apprentice/viewer/vendor/@3dconnexion/3dconnexionjs@0.8.1/build/` (on Linux under `~/.local/share/`) | the offline copy of the 3D mouse library, only if you set it up |
| `~/Library/Application Support/cad-apprentice/viewer/notes.key` (on Linux under `~/.local/share/`) | the key the viewer marks its notes with, so the agent can tell your notes from ones that came with a project; made when the first note is saved, readable only by you, never sent anywhere |
| `AGENTS.md` or `GEMINI.md` in your project folder | in agents with no way to watch the viewer, if you let the agent add it: a short block with the command that reads your viewer notes; the rest of the file stays |
| `.claude/launch.json` in the folder your agent works in | in the Claude desktop app, an entry named `cad-apprentice viewer` that tells its preview pane how to start the viewer; your other entries are kept |
| the clipboard | the picture of a note, when you click Save in the viewer (not in the Claude desktop app's panel, which doesn't let pages use the clipboard) |
| your Autodesk cloud | the saved versions of the design the agent works on, saved by Fusion |

## What the runner add-in does

It runs inside Fusion and watches
`~/Library/Application Support/cad-apprentice/run/requests/`. Each request file names a Python file,
and the add-in runs it in Fusion. Anything that can write to that folder, or to the kit folder, can
run code in Fusion, so keep both yours.

## What it doesn't do without asking

edit or save any Fusion design other than the one it is
building, run a `clean` rebuild (it deletes what the script doesn't make, so the agent first writes your hand
edits into the script; old versions stay in the history), or export STLs for printing and the 3MF project before you approve the design.

## When something fails

- A check reads the build script before Fusion runs it and stops the run in seconds on a mistake
  that would fail it halfway.
- A step that runs past its time limit (2 seconds unless the script allows more) stops the run and
  is named in the log. A preview in the viewer's Customizer goes on and names the step for the agent. On a slow computer, `Builder(step_seconds=...)` raises every limit at once.
- `fusion_outputs.py run` exits 0 only when the log ends in `DONE` and no check after it failed.
- If a feature breaks, the design goes back to the last saved version, so the next run starts from a
  good design.
- When the log gets no new line for 30 minutes, `run` stops waiting, and the agent tells you the step
  and the Fusion call it got stuck in.
- When the runner add-in doesn't answer, the agent starts the run from Fusion's Scripts dialog
  itself, with the screen permission ([README](README.md#prerequisites-and-permissions)).
- When Fusion hangs inside a run, the agent tells you and asks before it quits Fusion.
