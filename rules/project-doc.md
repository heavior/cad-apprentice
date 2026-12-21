# Rules: The project document

Every design, in any CAD tool: the files a project keeps, so a person or a fresh session can pick it
up, change it and trust it. The index, the rules that win and the map of rule IDs are in
[rules.md](../rules.md).

Until a tool writes the document, the agent writes it by hand and keeps it current each iteration.

- DOC-1. **Each design is a folder with four things:**

  ```
  <project>/
    build.py (or the model file)   the script, with a comment on each block and on each parameter
    README.md                      the project document (rule DOC-2)
    decisions.md                   the person's decisions, nothing else (rule BASIC-9)
    pictures/                      renders, the ends of ranges, views, slices, the person's sketches
  ```

  With the viewer (`viewer/README.md`) it also holds `stl/`, `view.json` and `notes/`, the person's
  notes. Keep `notes/` with the project: the notes are part of how the design got its shape.
  With notes planned (rule BASIC-13) it holds `plan.md`, the notes list and the plan, and `history/`,
  a file per part with every note on it (rule BASIC-14).

  A demo or a project in another repository may keep pictures and scripts where they already live,
  as long as the README links them.
- DOC-2. **The README has these sections, in this order:**

  | Section | What's in it |
  |---|---|
  | What it is | One paragraph, the main picture, and the spec (rule BASIC-8) with the setup (rule DESIGN-19) |
  | Where it stands | One line: the stage (rule BASIC-8), and what's next |
  | How to change it | A table of the parameters the person tunes: what each changes in plain words, default, range, unit, and pictures as rule DOC-3 says |
  | How it's built | Each part: a paragraph, a picture, and a slice where the inside matters. For more than one part, how they go together: the order and the hardware (rule DESIGN-24) |
  | Why it's like this | Each design reason, linked to its entry in `decisions.md` or to a rule ID |
  | Printing | Printer, filament, orientation, supports, and grams and time per part when a slice gave them; a pause layer, the glue, and how often a screw into plastic can come out (rules PRINT-9, PRINT-15, PRINT-16) |
  | Tests | Which checks and parameter mixes ran, the date, pass or fail |
  | Not done or not checked | Each open item, with what would settle it |
  | Footer | The script's hash and "update this document after editing the script" |

  A section with nothing yet says so in one line ("Not printed yet."), so a reader knows it wasn't
  forgotten.
- DOC-3. **Pictures only where they help.** In "How to change it", only parameters that change the
  shape get pictures at the ends of their range; the rest share one "small settings" row with no
  pictures. Reuse the parameter test's pictures where it took them.
- DOC-4. **Pictures have a scale:** a mm grid or a scale bar, and a line that says the view and which
  axis is up. Then a sketch the person draws on top turns into numbers.
- DOC-5. **Hand-written text is kept short:** the meanings, the reasons, the "Where it stands" line and
  the open items. Everything else comes from the script, the design and the last test run, so it can't
  drift. A parameter's meaning lives in one place, its comment in the script, and the table repeats
  it.
- DOC-6. **The document says only what's true and checked.** Each number has its source or says
  "not verified" (rule BASIC-10). A check that didn't run goes under "Not done or not checked", never
  under "Tests". When the script changes, update the rows and pictures the change touched, and the
  footer's hash (the first 12 characters of `shasum -a 256` on the script). A hash that doesn't
  match the script tells the reader the document is stale.
- DOC-7. **Picking up a design: read `README.md`, then `decisions.md`, then the script,** before
  asking the person anything. What those answer isn't asked again (rule BASIC-9).
- DOC-8. **Keep the person's own edits.** The person may edit the script, the parameters or the design
  by hand. Before the next change, find what they changed and keep it. In Fusion, take it into the
  build script (rule FUSION-23), so later changes rebuild it instead of breaking it. If an edit was
  a choice, log it in `decisions.md` and say so.
