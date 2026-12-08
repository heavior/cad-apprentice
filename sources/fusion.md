# Sources: Fusion

Where the rules in [fusion/rules.md](../fusion/rules.md) come from, and which rules each source
backs. The rules themselves don't link here or anywhere else; this file is for a person checking a
rule or updating it.

## Sources

- [Ridiculously slow](https://forums.autodesk.com/t5/fusion-support-forum/ridiculously-slow/td-p/9892755): Fusion forum thread, a feature in error recomputed every time, and a model that used 84 features where 2 would do. Rule FUSION-6.
- [Slow performance and using components](https://forums.autodesk.com/t5/fusion-support-forum/slow-performance-and-using-components/td-p/9982720): Fusion forum thread, a ship model whose slowest features were Splits, the advice to split into print pieces late, and mirroring a half only where nothing cheaper does it. Rules FUSION-6, FUSION-17.
- [Modify parameters](https://help.autodesk.com/cloudhelp/ENU/Fusion-Model/files/SLD-MODIFY-PARAMETERS.htm): Fusion help, parameters and the functions their expressions can use, `if()` among them. Rule FUSION-15.
- [Break link between copied components](https://forums.autodesk.com/t5/fusion-design-validate-document/break-link-between-copied-and-pasted-components/m-p/9806684): Fusion forum thread, instances of one component change together. Rule FUSION-17.
- [Capture position vs moving component origins](https://forums.autodesk.com/t5/fusion-design-validate-document/timeline-capture-joint-vs-move-component-origins/m-p/13405938): Fusion forum thread, the same point about instances. Rule FUSION-17.
- [Best practices for parametric designs](https://forums.autodesk.com/t5/fusion-design-validate-document/best-practices-for-robust-parametric-designs/td-p/9112280): Fusion forum thread, measuring an offset from the far face so it never reaches 0, and a chair built as a chain of sketches that broke on most changes. Rules FUSION-18, FUSION-30.
- [Understanding Fusion bottlenecks](https://forums.autodesk.com/t5/fusion-design-validate-document/understanding-fusion-360-bottlenecks/m-p/6467830): Fusion forum thread, sketch fillets and sketch patterns slow the solver. Rules FUSION-18, FUSION-34.
- [Learn Fusion in 30 days, day 13](https://www.youtube.com/watch?v=zLL6foqTdJg): Product Design Online video, rounding with a fillet feature rather than in the sketch. Rule FUSION-18.
- [Control point splines FAQ](https://www.autodesk.com/products/fusion-360/blog/sketch-control-point-splines-faq/): Fusion blog, control-point splines and how they differ from fit-point splines. Rule FUSION-18.
- [Parametric design and workflow](https://forums.autodesk.com/t5/fusion-design-validate-document/parametric-design-and-workflow/m-p/11591521): Fusion forum thread, fit-point splines with hand-set handles are hard to keep in shape. Rule FUSION-18.
- [Sketching basics](https://www.autodesk.com/products/fusion-360/blog/sketching-basics-in-autodesk-fusion/): Fusion blog, which references a sketch can rely on, and not projecting fillet or chamfer edges. Rule FUSION-30.
- [Constraints to projected lines change](https://forums.autodesk.com/t5/fusion-design-validate-document/constraints-to-projected-lines-change-when-changing-base-sketch/td-p/11851921): Fusion forum thread, the projected-arc bug (issue 125743 in Autodesk's tracker) with an expert's reason and fix. Rule FUSION-30 (and TEST-4 in [testing.md](testing.md)).
- [Fillet best practices](https://www.autodesk.com/products/fusion-360/blog/get-smart-with-fusion-360-fillet-best-practices/): Fusion blog, one fillet per radius, biggest first, inside corners before outside. Rule FUSION-33.
- [Takes too long to compute changes](https://forums.autodesk.com/t5/fusion-support-forum/fusion-360-takes-too-long-to-compute-changes/td-p/10382576): Fusion forum thread, a honeycomb where patterning bodies ran 12 minutes and patterning one feature's faces took 35 s. Rule FUSION-34.
- [Mirror and pattern compute options](https://www.autodesk.com/products/fusion-360/blog/autodesk-fusion-mirror-and-pattern-compute-options/): Fusion blog, the Identical, Optimized and Adjust options, the 3×3 join example, and where Optimized can fail. Rule FUSION-34.

## From practice

Every other FUSION rule comes from building designs in Fusion with a person, mostly the suspension
bridge demo and the projects named in the rules. Timings in the rules were measured on those runs.
