# Contributing to cad-apprentice

Thanks for helping. Bug reports, fixes, new step types, rule fixes and doc fixes are all welcome.

## Report a problem

Open an issue at [github.com/heavior/cad-apprentice/issues](https://github.com/heavior/cad-apprentice/issues).
Say what you asked for, what happened, and paste the last lines of the run's log. Leave out anything
private about your design.

## Send a change

1. Fork the repository, clone it and make your change on a branch. Run
   `python3 fusion/tools/fusion_outputs.py setup` from your clone and restart Fusion, so Fusion runs
   your copy of the kit.
2. Keep the change general. Shapes, sizes and names from your own design stay in your design's
   script; only steps, helpers and checks that other designs can use go into the library.
3. **A rule** has an ID: its file's prefix and a number, like DESIGN-5. Code cites it. The prefix is a
   word a reader knows at a glance (BASIC, DESIGN, FUSION, PRINT), never a clipped code like DES. A new
   rule takes the next free number in its file, and the table in [rules.md](rules.md) lists each prefix. First
   read the older rules on the same topic, and change or merge any the new rule clashes with in the
   same change, so no two rules say different things.
   - **Self-contained, no links.** A rule holds everything needed to follow it and links to no outside
     page. Agents then work from the rule alone, which keeps them fast and cuts web requests during a
     design or an audit. Each number still has a source, or the rule says "not verified"; the source
     goes in `sources/<file>.md`, named like the rule file (`rules/design.md` → `sources/design.md`,
     `fusion/rules.md` → `sources/fusion.md`), with the rules it backs. Links to other files in the
     kit are fine.
   - **No copying.** Before you send a new rule or a change, check that no wording is copied from a
     source, in the rule or in a sources file. Put it in your own words; quote nothing. Error messages
     a tool prints are fine to quote: they are what the agent will see.
   - **No names** of companies, people, products or part numbers in a rule: say "a forum expert" or
     "the maker's blog". Names go only in the sources files. The tools the kit drives are the
     exception: Fusion, OpenSCAD, BOSL2, Bambu Studio and the printer and filaments its settings
     template is made for, and the two sites a design is published on, MakerWorld and Thingiverse.
4. Run the tests that cover what you changed (below).
5. Open a pull request. Say what the change does and which design needed it.

Add your change's line to [CHANGELOG.md](CHANGELOG.md) under `## Unreleased`, as
[Releases](#releases) says.

## Run the tests

- **Without Fusion,** from the kit folder:
  `python3 fusion/lib/cad_apprentice/test_precheck.py`,
  `python3 fusion/lib/cad_apprentice/test_ranges.py` and
  `python3 fusion/lib/cad_apprentice/test_thin.py`.
- **Library changes,** in Fusion through the runner add-in: the tests in
  [fusion/tests/README.md](fusion/tests/README.md). They run in throwaway designs.
- **`tools/cad.py` and the installer:** `python3 -m unittest discover tools`.
- **OpenSCAD tools,** with OpenSCAD and BOSL2 installed: `python3 -m unittest discover openscad/tests`.
- **3MF tools:** `python3 3dprinting/tests/run_tests.py`, as
  [3dprinting/3mf-test-scenarios.md](3dprinting/3mf-test-scenarios.md) says.
- **Viewer:** in `viewer/`, `python3 -m unittest test_serve test_serve_more` and the browser tests, as
  [viewer/README.md](viewer/README.md#files) says.

## If an AI agent makes the change

Point it at the skill, [skills/cad-apprentice/SKILL.md](skills/cad-apprentice/SKILL.md), and its
[Evolving the library](skills/cad-apprentice/SKILL.md#evolving-the-library) section. A new step type
follows Adding a step type in [fusion/lib/README.md](fusion/lib/README.md). This prompt works:

```
Read CONTRIBUTING.md and the cad-apprentice skill. Make the change, run the tests that cover it,
and open a pull request that says what the change does and which design needed it.
```

## Releases

Each version that reaches `main` is a [GitHub Release](https://github.com/heavior/cad-apprentice/releases).
[.github/workflows/release.yml](.github/workflows/release.yml) makes it on the push that brings a new
version in `.claude-plugin/plugin.json`. It tags the commit `v<version>` and uses that version's
section of [CHANGELOG.md](CHANGELOG.md) as the notes, plus a link to every change since the last
release. Nobody tags or publishes by hand.

**Between releases, every change logs itself.** A change that reaches `main` adds its line under
`## Unreleased` in CHANGELOG.md, and updates README.md, in the same pull request or merge.

**How to write a CHANGELOG line.** The reader uses the kit, has never opened its files, and
doesn't know what the change was about. Each line has to make sense to them on its own.

- **One line for each thing the person notices.** Several commits on one feature make one line.
  Leave out tests, refactors, typo fixes and docs that only follow the code.
- **Start with what the person gets, from their side,** in a few bold words: "**Your parts are
  ready as soon as you save new sizes in the viewer.**" Not "**Save rebuilds the parts.**" (which
  Save? rebuilds how?), and never "**customize.py rebuild thread.**"
- **Name everything so a newcomer can find it:** "Save in the viewer's Customize panel", not
  "Save"; "your agent", not "the watcher".
- **Then one or two short sentences** on what they can do now, or what no longer goes wrong. Not
  how it works inside.
- **Keep out the kit's insides:** file names, functions, flags, settings keys, folder names,
  ticket and TODO numbers. A command the person types may stay, in code.
- **A new or changed rule** puts its ID in parentheses at the end: "(PRINT-18)".
- **A change that makes an old design, setup or note need work** starts with "**Needs work:**" and
  says what to do.
- **Order:** new things first, then changes, then fixes. Small fixes share one "**Fixes:**" line.
- **Test it:** read the line to someone who uses the kit. If they ask "what's that?", rewrite it.

| Not this | This |
|---|---|
| `serve.py --watch` streams notes/ events to the agent | **Your agent sees your notes right away.** A note you take in the viewer reaches your agent the moment you save it; you don't have to tell it to look. |
| Save rebuilds the parts | **Your parts are ready as soon as you save new sizes in the viewer.** After Save in the Customize panel, the viewer builds the parts again; you don't wait for your agent. |
| Fixed `scad_run` race on `out/running` | **Fixes:** two builds of the same OpenSCAD design started at once no longer spoil each other's files. |

**How to update README.md.** The README is the kit's front page; after each change it says what
the kit can do now.

- **A new thing the person sees or does** gets a line under Key features, in the group it belongs
  to, in the same plain words as its CHANGELOG line. A changed thing updates its line; a removed
  thing comes out.
- **The how-to goes in the part's own README** (the viewer's, OpenSCAD's, the 3D printing one); the
  main README says what it does and links there.
- **Commands, install steps and prerequisites stay true.** Run each new or changed command once,
  as written.
- **Pictures:** a change that changes how the viewer or a demo looks gets its picture taken again,
  into `pictures/`. At most 1600 px wide and under 1 MB. A picture that only backs a claim shows
  small, with `<img width="380">`.
- **A new section** gets a link in the Contents line at the top.

**The version number.** `0.MINOR.PATCH` until 1.0.

- **PATCH** (0.6.0 → 0.6.1): fixes, and new things inside what's already there: a new viewer panel,
  a new rule, a better tool.
- **MINOR** (0.6.x → 0.7.0): a new skill, a new CAD program, a new install path, or anything that
  makes an old design, setup or note need work. Say what needs work in its line.
- **1.0** is the maintainer's call.

**Cutting a release** is the maintainer's job. A contributor's part ends with the pull request and its
`## Unreleased` line.

1. Merge into `main` everything meant for it, and run the tests in [Run the tests](#run-the-tests).
2. In one commit, `Release <version>`:
   - rename `## Unreleased` to `## <version> <YYYY-MM-DD>` and read its lines once more as a person
     using the kit would, against How to write a CHANGELOG line above; add a new, empty
     `## Unreleased` above it;
   - read README.md's Key features and How to start against those lines: each new thing is there,
     nothing gone is still there, and the pictures show the viewer as it is now;
   - set the version in `.claude-plugin/plugin.json` and in the root `plugin.json`;
   - in the root `plugin.json`, write `release_notes` new: one sentence on this release, then the
     plugin's standing description.
3. Show the maintainer the README.md changes since the last release
   (`git diff v<last version> -- README.md`) and the new CHANGELOG section, and wait for their OK.
   An agent cutting the release never pushes before it.
4. Run `python3 -m unittest discover tools`. It checks the two manifests agree, that the newest
   version in CHANGELOG.md is the manifests' version, and that its section has notes.
5. Push `main`. Check the release appeared: `gh release view v<version>`. If the workflow failed,
   fix it and push again; it releases only a version that has no release yet.

## License

By contributing, you agree that your work is shared under the [MIT License](LICENSE).
