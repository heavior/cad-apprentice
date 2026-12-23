// How commenting looks, in one place for every page that has it (the 3D page, and the 2D viewer of the
// research and design pages): the bar, its messages, the marks' layer, the box a text is typed in and
// the question before marks are dropped. annotate.js puts it in the page. A page's own styles say only
// where the bar and the layer go.
//
// It's a script and not a .css file so a kit update works on a server started before it: such a server
// gives the page any script beside it (serve.py, page_file).
export const CSS = `
  .exit { display: flex; gap: 8px; border-radius: 10px; padding: 3px; margin: -3px; transition: box-shadow .25s, background .25s; }
  .exit.glow { background: rgba(255,212,59,.35); box-shadow: 0 0 0 2px #ffd43b, 0 0 22px 6px rgba(255,212,59,.75); animation: glow 0.9s ease-in-out infinite alternate; }
  @keyframes glow { from { box-shadow: 0 0 0 2px #ffd43b, 0 0 10px 2px rgba(255,212,59,.5); } }
  /* the bar's message hangs under it, below Discard and Save, and wraps instead of being cut off */
  .amsg { position: absolute; top: calc(100% + 8px); right: 12px; max-width: min(380px, calc(100% - 24px)); padding: 8px 12px; border-radius: 8px; background: #1b2a4a; color: #fff; font-size: 13px; line-height: 1.35; box-shadow: 0 6px 18px rgba(0,0,0,.3); pointer-events: none; }
  .amsg:empty { display: none; }
  .amsg.lock { box-shadow: 0 0 0 2px #ffd43b, 0 6px 18px rgba(0,0,0,.3); }
  .amsg.bad { color: #ffa8a8; box-shadow: 0 0 0 2px #e03131, 0 6px 18px rgba(0,0,0,.3); }
  .abubble { position: fixed; z-index: 30; max-width: 260px; padding: 8px 12px; border-radius: 8px; background: #1b2a4a; color: #fff; font-size: 13px; line-height: 1.35; box-shadow: 0 0 0 2px #ffd43b, 0 6px 18px rgba(0,0,0,.3); pointer-events: none; }
  /* the toolbar is navy so it stands out from the light picture; its own text colors are set here. Its
     line height too, so the bar is as high on every page */
  .abar { --ink: #fff; --soft: #b4c2da; --line: #34466b; color: var(--ink); background: #1b2a4a; border-bottom: 1px solid #34466b; box-shadow: 0 2px 10px rgba(0,0,0,.35); position: relative; z-index: 1; padding: 6px 12px; display: flex; flex-direction: column; gap: 6px; font-size: 13px; line-height: 1.35; }
  .arow { display: flex; align-items: center; gap: 8px 14px; flex-wrap: wrap; }
  .arow .grow { flex: 1; }
  .group { display: flex; align-items: center; gap: 3px; flex-wrap: wrap; }
  .tool { display: flex; align-items: center; gap: 4px; border: 1px solid transparent; background: none; border-radius: 6px; padding: 4px 8px; }
  .tool svg { width: 18px; height: 18px; }
  .tool.on { border-color: #fff; background: #fff; color: #1b2a4a; }
  .tool:hover:not(.on) { background: rgba(255,255,255,.12); }
  /* in full, whatever a page's own buttons look like */
  .abar .plain { background: none; color: #fff; border: 1px solid #8a9bbb; border-radius: 6px; padding: 5px 10px; }
  .abar .plain:hover { background: rgba(255,255,255,.12); }
  .abar .primary, #ask .primary { background: #339af0; color: #fff; border: 0; border-radius: 6px; padding: 6px 12px; font-weight: 600; }
  .abar .primary:disabled { opacity: .5; }
  #ask .primary { background: var(--accent); }
  #ask .plain { background: #fff; color: var(--ink); border: 1px solid var(--line); border-radius: 6px; padding: 5px 10px; }
  .color { width: 22px; height: 22px; padding: 0; border-radius: 50%; border: 2px solid #fff; box-shadow: 0 0 0 1px var(--line); }
  .color.on { box-shadow: 0 0 0 2px var(--ink); }
  .color.custom { background: radial-gradient(circle, var(--picked, transparent) 52%, transparent 54%),
    conic-gradient(#e03131, #f08c00, #fab005, #2f9e44, #1098ad, #1971c2, #7048e8, #c2255c, #e03131); }
  .abar input[type=color] { position: absolute; width: 0; height: 0; opacity: 0; border: 0; padding: 0; }
  .width { width: 30px; height: 26px; border: 1px solid transparent; background: none; border-radius: 6px; display: grid; place-items: center; }
  .width span { display: block; width: 18px; background: var(--ink); border-radius: 4px; }
  .width.on { border-color: #fff; background: #fff; }
  .width.on span { background: #1b2a4a; }
  /* the picture and its marks */
  .astage { position: absolute; inset: 0; overflow: hidden; touch-action: none; background: #e9ecef; outline: none; }
  .paper { position: absolute; }
  .afit { position: absolute; right: 12px; top: 12px; }
  .paper canvas, .paper svg { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
  .paper svg { touch-action: none; }
  .atext { position: absolute; border: 1px dashed var(--accent); background: rgba(255,255,255,.85); font-weight: 600; font-family: Helvetica, Arial, sans-serif; padding: 0; margin: -1px; line-height: 1.15; outline: none; resize: none; overflow: hidden; white-space: pre-wrap; tab-size: 1; overflow-wrap: break-word; display: block; box-sizing: content-box; }
  /* "Discard your marks?" (askDiscard) */
  #ask { border: 1px solid var(--line); border-radius: 10px; padding: 14px 18px 12px; box-shadow: 0 10px 34px rgba(0,0,0,.22); color: var(--ink); font-size: 13px; line-height: 1.35; }
  #ask::backdrop { background: rgba(33,37,41,.35); }
  #ask p { margin: 0 0 12px; font-weight: 600; }
  .ask-foot { display: flex; justify-content: flex-end; gap: 8px; }
  .ask-foot button { min-height: 34px; }
  @media (max-width: 860px) { .tool span { display: none; } }
`;
