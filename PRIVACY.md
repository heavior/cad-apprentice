# Privacy

cad-apprentice runs on your computer. It collects nothing and sends nothing to the kit's author or to
anyone else. It has no account, no analytics and no tracking.

The kit's own code goes online in one place: the viewer downloads two optional files from
jsDelivr, a public store of files. Those requests carry your IP address, as any download does, and
nothing of your design. Programs you agree to install during setup come from their own sites
(below).

## In short

- **Personal data collected:** none.
- **Who receives it:** jsDelivr gets the viewer's requests for its two optional files. Your agent
  and Autodesk Fusion send their own data, under their own policies (see below).
- **How long it's kept:** the kit keeps no data of yours anywhere but your own computer. Files it
  writes there stay until you delete them.
- **Your controls:** remove the plugin (or, if you used the installer, the kit folder and its skill
  links), the runner add-in, the kit's data folder and the design folders in Fusion's Scripts
  folder, and nothing of the kit is left. [Uninstall](README.md#uninstall) lists each one.

## What leaves your computer

Apart from the viewer's requests to jsDelivr, none of it is sent by the kit's own code. It comes from the tools the kit works with:

- **Your AI agent** (Claude Code, Codex or another) sends what you type, the files it reads and the
  pictures of your design to its own model provider. That provider's privacy policy applies.
- **Autodesk Fusion** saves each version of your design to your Autodesk cloud, as it does for any
  design you save. Autodesk's privacy policy applies.
- **Your slicer** (Bambu Studio, OrcaSlicer or another) has its own account and its own privacy
  policy. The kit only opens the print project in it, and quits it on your yes. From the slicer's
  app folder it reads only its version and app id, and the names of its filament settings; it
  sends the slicer nothing else.
- **The viewer** stays on your computer. Its server listens on your computer only, and the page
  and the three.js library it uses come from that server, apart from the two files from jsDelivr below. The page also asks the 3Dconnexion
  driver on your own computer for the 3D mouse: every 5 seconds for the first minute, then every
  30 seconds.
- **jsDelivr** serves the viewer's two optional files: the STEP reader, when the viewer opens a
  STEP file, and 3Dconnexion's 3D mouse library, when the 3Dconnexion driver answers. Your browser
  asks for each once, then keeps it in its cache. It sends no cookies and no page address, only that it came
  from a page on your own computer; jsDelivr sees your IP address and browser, as any website does
  ([jsDelivr's privacy policy](https://www.jsdelivr.com/terms/privacy-policy)). Nothing of your
  design is sent. Both files are optional: without them the viewer works, with no STEP files and no
  3D mouse. With [offline copies](viewer/README.md#running-offline) in place, nothing
  goes to jsDelivr. The files: [Online libraries](viewer/README.md#online-libraries).
- **GitHub** serves the kit's files when you install or update the kit. Nothing of yours is sent.
- **PyPI** serves the build tool the installer needs, once, when you run it with `uvx`, and the
  Python libraries a few jobs need, such as numpy, when they run. Nothing of yours is sent.
- **Setup installs you agree to** come from their own sites: OpenSCAD from openscad.org, BOSL2 from
  GitHub, Pillow from PyPI or Homebrew, and the viewer's offline copies from jsDelivr. Nothing of
  yours is sent.

## What stays on your computer

The kit writes only on your computer: your design's scripts, pictures and STL files in your project
folder, and the viewer's notes and the part colors you pick there; `kit.txt`, `preferences.json` (the program and the slicer you chose; an older kit's `cad.txt` is still read), run requests, logs, the key the viewer marks your notes with and, if you set them up, the viewer's offline copies in
`~/Library/Application Support/cad-apprentice/`; in agents with no way to watch the viewer, if you let the agent add it, a short block in your project's `AGENTS.md` or `GEMINI.md` with the command that reads your viewer notes; in the Claude desktop app, the viewer's entry in
`.claude/launch.json` in the folder your agent works in; the picture of a viewer note on the clipboard; a
folder for each design in Fusion's Scripts folder (its entry file, its last run's log, pictures and
STLs); and a copy of the runner add-in in Fusion's AddIns folder. If you installed the plugin, your agent keeps a copy of it in its own plugin folder. If you ran the installer, it cloned the kit from GitHub into a folder you picked and linked its skills into the skills folder of each agent it found (`~/.agents/skills`, `~/.claude/skills`).
[Where it writes](SETUP.md#where-it-writes) lists every
place.

While the viewer runs, only your computer can reach it (`127.0.0.1`), and web pages can't. Any
program on your computer can, including one run by another user of the Mac. Such a program could
read the project the viewer shows, its research photos included, add notes to it or change its
parts' colors in the viewer or the design's parameters. The viewer stops an hour after its last page closes.

## Contributing back

The kit never sends your library changes anywhere, and your agent isn't told to. If your agent added
something useful to the library, please consider contributing it back:
[Contributing](README.md#contributing) has a prompt to give your agent.

## Questions

Open an issue in the kit's repository.
