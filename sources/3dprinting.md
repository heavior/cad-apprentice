# Sources: print prep

Where the rules in [3dprinting/rules.md](../3dprinting/rules.md) come from, and which rules each source
backs. Only the seams have outside sources; the other rules come from building print projects with a
person. The rules themselves don't link here or anywhere else; this file is for a person checking a
rule or updating it.

## Seams

Read 2026-12-23 for rule BAMBU-20.

- [Seam position](https://help.prusa3d.com/article/seam-position_151069): Prusa's help, the slicer looks for a corner first, a sharp edge hides the seam, a seam on the back suits an object seen from one side, and the seam is a weak spot.
- [Seam painting](https://help.prusa3d.com/article/seam-painting_168620): Prusa's help, painted seams go inside the paint and blocked areas get none.
- [Seam settings](https://www.orcaslicer.com/wiki/print_settings/quality/quality_settings_seam): OrcaSlicer's wiki, an aligned seam looks for the least visible spot and works well with painting; a seam scattered around the wall suits a part that needs strength.
- [Z seam placement](https://www.sovol3d.com/blogs/news/3d-printer-z-seam-placement-alignment-and-surface-finish-tips): Sovol's blog, a printer maker with no sources of its own: the back for display and wall-mounted parts, a panel line or a pocket to hide it, not on a curved front.

Not backed by a source: keeping the seam off a wall that slides, fits or seals. The rule says so.

Tried with Bambu Studio's command line on 2026-12-23: every outer wall started on the painted line, and
on the layers above the paint the slicer went back to its own spot.
