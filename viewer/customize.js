// The Customizer panel: the design's parameters, set by hand, and a preview of the model built with
// them (customize.py renders it; the scene then lists the preview's files in place of the saved parts).
// A right panel 340 px wide on a wide window; a sheet over the bottom on a narrow one (under 700 px).
// The Customize tool in the tool bar (bottom left) opens and closes it, and shows its state (D32–D34).
// Its head: Discard and Save, as in the comments bar (D35); Save writes the design file after a
// dialog where the person ticks the values to save (D37).
// The values live in the server; this page keeps its own copy while the person edits.

import { KEYS, isKey, tip } from './keys.js';
import { VALUES_LOCKED, httpWhy } from './words.js';

const SLIDE_WAIT = 200;      // ms a slider, a list or a switch rests before the render starts
const TYPE_WAIT = 700;       // ms a typed box rests before the render starts (Enter or leaving it: at once)
const FAST = 300;            // ms between looks at the render while one runs
const QUEUE_WARN = 15;       // seconds a Fusion preview may sit in the runner's queue before the panel asks why
const SLOW = 2000;           // ms between looks otherwise (the design file may change)
const REBUILD_SHOWN = 600;   // seconds a failed rebuild after a Save stays in the status line
// A Save's rebuild waits for the agent's round (D10).
const SAVED_WAITING = 'Saved. The parts rebuild once your agent\'s build ends';
export const WIDE = matchMedia('(min-width: 700px)');
const MORE = 'More';
// A group whose name says "optional" ("Towers (optional)") starts folded, like More (D25).
const OPTIONAL = /\boptional\b/i;

const el = (tag, props = {}, ...kids) => {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids.filter((k) => k != null));
  return e;
};
// A number as people write it: 150, 19.2, 0.045 (no 19.200000000000003).
export const say = (x) => String(+(+x).toPrecision(12));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
// Two sets of values, name by name (their keys may come in another order).
const sameVals = (a, b) => !!a && !!b && Object.keys(b).length === Object.keys(a).length
  && Object.keys(b).every((k) => same(a[k], b[k]));
const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
// What a preview waits for, and since when (D9): since is epoch seconds (status()'s busy_since).
const waitingSince = (since) => {
  const t = new Date(since * 1000);
  const clock = `${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}`;
  return `Waiting for your agent's build to finish, since ${clock} (${Math.max(0, Math.floor((Date.now() / 1000 - since) / 60))} min). Then the preview starts.`;
};
// The values without the drivers the page poses (a driver moves the parts and builds nothing): the ones
// the model is built from.
const unposed = (v, poses) => v && Object.fromEntries(Object.entries(v).filter(([k]) => !poses?.includes(k)));
// The first NOT_TOGETHER box of the joint table (rule SCAD-34) the values sit in: its two drivers, or null.
function together(table, vals) {
  for (const box of table?.not_together ?? []) {
    const inside = ([n, lo, hi]) => { const v = isNum(vals?.[n]) ? vals[n] : table.drivers[n]?.value; return isNum(v) && lo <= v && v <= hi; };
    if (box.every(inside)) return box.map(([n]) => n);
  }
  return null;
}

// Why v can't be p's value, or ''. The same words as customize.py's wrong().
// ranges false: only the kind of value counts, not the design's limits.
export function wrong(p, v, ranges = true) {
  const lo = ranges ? p.low : null, hi = ranges ? p.high : null;
  switch (p.kind) {
    case 'number':
      if (!isNum(v)) return 'a number';
      if (isNum(lo) && v < lo) return `at least ${say(lo)}`;
      if (isNum(hi) && v > hi) return `at most ${say(hi)}`;
      return '';
    case 'bool': return typeof v === 'boolean' ? '' : 'true or false';
    case 'choice': return p.options.some((o) => o.value === v) ? '' : 'one of the choices';
    case 'text': case 'font': case 'color': {
      if (typeof v !== 'string') return 'text';
      const most = p.maxlength || 1000;
      if ([...v].length > most) return `at most ${most} characters`;   // characters, as Python counts them
      if (/[\x00-\x1f]/.test(v)) return 'one line of text';
      return '';
    }
    case 'vector': {
      const n = Array.isArray(p.value) ? p.value.length : 0;
      if (!Array.isArray(v) || v.length !== n || !v.every(isNum)) return `${n} numbers`;
      if (isNum(lo) && v.some((x) => x < lo)) return `each at least ${say(lo)}`;
      if (isNum(hi) && v.some((x) => x > hi)) return `each at most ${say(hi)}`;
      return '';
    }
    default: return 'the panel can\'t change this kind of parameter. Ask your agent to change it';
  }
}

// The design's limit v breaks ('at most 200'), or '': a value of the right kind outside its range.
// The panel builds with it once the person says yes (customize.py's outside()).
export const outside = (p, v) => (wrong(p, v, false) ? '' : wrong(p, v));

// A typed number: '' and '-' and '1e' are not numbers yet.
const readNum = (s) => (/^\s*[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?\s*$/i.test(s) ? Number(s) : NaN);

export class Customize {
  constructor(box, tool, { sceneNow, toast, commenting, pose }) {
    this.box = box;
    this.tool = tool;                  // the Customize button in the tool bar
    this.sceneNow = sceneNow;          // reads the scene now, not on its next 2 s look
    this.toast = toast;
    this.commenting = commenting;      // () => true once a mark locks the view: no changes then
    this.pose = pose;                  // (values) => poses the moving parts at these values (parts.js)
    this.table = null;                 // the scene's joint table, when the design has moving parts
    this.status = null;                // the server's last /customize.json
    this.at = 0;                       // when it came (ms), to count the render's seconds
    this.vals = null;                  // the values the panel shows
    this.bad = new Map();              // name → why its typed value can't be used
    this.out = new Map();              // name → the limit its value breaks: built only after a yes
    this.okd = new Map();              // name → the value outside its limits the person said yes to
    this.rows = new Map();             // name → { p, row, set(v), reset, err }
    this.exact = null;                 // a dragged part's driver at its exact value: {name: value}
    this.loose = {};                   // dragged drivers the panel has no slider for: {name: value}
    this.facts = '';                   // how the design moves, as joints() last had it
    this.keptLoose = null;             // { facts, values }: the loose ones from before a reload
    this.timer = null;                 // a render waiting for the values to rest
    this.sending = 0;                  // POSTs on their way
    this.posts = 0;                    // POSTs sent so far: a look sent before the last one is old news
    this.unsent = false;               // values changed here and not sent yet (live off, or the comments open)
    this.offline = false;              // the server stopped answering
    this.telling = false;
    this.saving = false;               // the Save dialog is open
    this.live = true;                  // set per project and engine when the first status comes (take())
    this.liveFor = null;
    this.sig = '';                     // the parameters the controls were built for
    this.open = localStorage.getItem('cz-open') !== 'no';
    this.docked = false;               // the Measure panel is open: it shares this panel, on top
    this.cutting = false;              // Section view's bar is in the sheet, over Measure (narrow window)
    this.build();
    WIDE.addEventListener('change', () => this.layout());
    addEventListener('resize', () => this.layout());
    new ResizeObserver(() => this.layout()).observe(box);
    this.poll();
  }

  // ----- the frame: head, status, fields -----
  build() {
    const b = this.box;
    this.chip = el('span', { className: 'chip' });
    // The chip says where the preview is; a screen reader hears it change, as it hears the words.
    this.chip.setAttribute('aria-live', 'polite');
    this.chip.setAttribute('aria-atomic', 'true');
    this.count = el('span', { className: 'cz-changed' });
    // Reset: ↺ right after "2 changed", shown only while something is (D36).
    this.resetAll = el('button', { id: 'cz-reset', type: 'button', textContent: '↺', hidden: true,
      title: 'Reset all parameters' });
    this.resetAll.setAttribute('aria-label', 'Reset all parameters');
    this.resetAll.onclick = () => this.change(this.status.defaults, SLIDE_WAIT, true);
    // The head: the title with Discard and Save, as in the comments bar (D35); under it the status line.
    this.title = el('h2', { className: 'cz-name', textContent: 'Customize', tabIndex: -1 });
    this.discard = el('button', { className: 'plain', type: 'button', textContent: 'Discard',
      title: 'Reset all parameters and close' });
    this.discard.onclick = () => this.discardAll();
    this.saveButton = el('button', { className: 'primary', type: 'button', textContent: 'Save',
      title: 'Save parameters to the design file' });
    this.saveButton.onclick = () => this.openSave();
    this.head = el('div', { id: 'cz-head' },
      el('div', { className: 'cz-titlerow' }, this.title, el('span', { className: 'exit' }, this.discard, this.saveButton)),
      el('div', { className: 'cz-line' }, this.chip, this.count, this.resetAll));
    this.bar = el('div', { className: 'cz-progress', hidden: true }, el('span'));
    this.say = el('div', { id: 'cz-status', role: 'status' });
    this.say.setAttribute('aria-live', 'polite');
    this.fields = el('div', { id: 'cz-fields' });
    this.design = el('div', { className: 'cz-design' });
    this.liveBox = el('input', { type: 'checkbox', className: 'cz-switch', id: 'cz-live', checked: this.live });
    this.liveBox.setAttribute('role', 'switch');
    this.liveBox.onchange = () => this.setLive(this.liveBox.checked);
    // The live row: the switch, then Update (only while live is off).
    this.update = el('button', { type: 'button', textContent: 'Update' });
    this.update.onclick = () => this.send();
    this.liveRow = el('div', { className: 'cz-liverow' },
      el('label', { htmlFor: 'cz-live', title: 'On: the model updates a moment after each change. Off: it updates when you press Update.' },
        this.liveBox, el('span', { textContent: 'Update live' })),
      el('span', { className: 'grow' }), this.update);
    this.apart = el('div', { className: 'cz-help', id: 'cz-apart', hidden: true });
    this.set = el('fieldset', { id: 'cz-set' }, this.liveRow, this.fields, this.apart, this.design);
    this.body = el('div', { id: 'cz-body' }, this.say, this.set);
    this.grip = this.makeGrip();
    // The Measure panel rides on top, over a bar that sets its share of the height (README § Measure).
    const m = document.getElementById('measure');
    this.split = this.makeSplit(m);
    b.append(this.grip, ...(m ? [m, this.split] : []), this.head, this.bar, this.body);
    this.tool.onclick = () => this.setOpen(!this.open);
    addEventListener('keydown', (e) => {
      // F5 updates the view, as OpenSCAD's Preview, while the panel is open (else the browser reloads).
      if (isKey(e, KEYS.update) && this.open && this.status && !this.box.hidden) {
        e.preventDefault();         // with a dialog open too: a reload would lose it and the values
        if (!document.querySelector('dialog[open]') && !this.update.disabled) this.send();
        return;
      }
      // Escape stops a render, unless it's closing something else (the comments, a list, the dialog,
      // a part's drag).
      if (e.key === 'Escape' && !e.defaultPrevented && !document.body.classList.contains('commenting') && !this.saving && !this.asking && ['rendering', 'busy'].includes(this.status?.state)
          && !e.target.closest('select')) this.cancel();
    });
  }

  // The marks were saved, discarded or undone: values held back by them go out now.
  resume() {
    if (this.unsent && this.live && !this.asks().length) this.send(); else this.show();
  }

  setLive(on) {
    this.live = on;
    localStorage.setItem(this.mine('live'), on ? 'on' : 'off');
    // A change still resting goes out now (on) or waits for Update (off), never on its own timer.
    if (this.timer) { clearTimeout(this.timer); this.timer = null; this.unsent = true; }
    if (on && this.unsent && !this.asks().length) this.send();
    this.show();
  }

  // The browser-store key for one of the person's choices in this project.
  mine(name) { return `cz:${this.status?.project ?? ''}:${name}`; }

  // The Customize tool turns the panel on and off (D33). Off only hides it: the values stay in the model.
  setOpen(open) {
    const inside = this.box.contains(document.activeElement);
    this.open = open;
    localStorage.setItem('cz-open', open ? '' : 'no');
    this.layout();
    if (open && WIDE.matches) this.title.focus();
    // Closed: the panel is gone, so the focus goes to the tool that opens it again.
    else if (!open && (inside || document.activeElement === document.body)) this.tool.focus();
  }

  // Discard: every value back to the design file's, rendered at once (live or not: the panel closes,
  // so no Update could send them), then the panel closes (D35).
  discardAll() {
    const d = this.status?.defaults;
    if (d && !sameVals(this.vals, d)) {
      this.change(d, 0, true);
      if (!this.live) this.send();
    }
    this.setOpen(false);
  }

  // ----- the size: the person drags the panel's left edge (wide window) or the sheet's top (phone) -----
  // The size is kept in the browser for every project; a double-click on the edge puts the usual one back.
  limits(wide) {
    return wide ? [260, Math.max(260, Math.min(innerWidth - 300, Math.round(innerWidth * 0.7)))]
      : ((lo) => [lo, Math.max(lo, innerHeight - 160)])((this.docked && this.open ? 240 : 140) + this.cutHeight());   // both: room for each one's head and rows
  }

  // The person's size for this kind of window, inside today's limits, or null for the usual one.
  kept(wide) {
    const v = +localStorage.getItem(wide ? 'cz-width' : 'cz-height');
    if (!v) return null;
    const [lo, hi] = this.limits(wide);
    return Math.min(hi, Math.max(lo, v));
  }

  resizeTo(px) {
    const wide = WIDE.matches, [lo, hi] = this.limits(wide);
    localStorage.setItem(wide ? 'cz-width' : 'cz-height', String(Math.round(Math.min(hi, Math.max(lo, px)))));
    this.layout();
  }

  makeGrip() {
    const g = el('div', { id: 'cz-grip', tabIndex: 0 });
    g.setAttribute('role', 'separator');
    g.setAttribute('aria-label', 'Resize the side panel');
    g.onpointerdown = (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      g.setPointerCapture(e.pointerId);
      const wide = WIDE.matches, r = this.box.getBoundingClientRect();
      const from = wide ? e.clientX : e.clientY, size = wide ? r.width : r.height;
      // A shorter sheet takes its height from Measure first, down to its head and a row; only then from Customize.
      const m = document.getElementById('measure'), both = !wide && this.open && m && !m.hidden;
      const mFrom = both ? m.getBoundingClientRect().height : 0, kept = localStorage.getItem('measure-height');
      g.classList.add('dragging');
      document.body.classList.add('dragging-cz');
      g.onpointermove = (v) => {
        const to = size + from - (wide ? v.clientX : v.clientY);
        if (both) {
          if (to < size) localStorage.setItem('measure-height', String(Math.round(Math.max(64, mFrom - (size - to)))));
          else if (kept) localStorage.setItem('measure-height', kept); else localStorage.removeItem('measure-height');
        }
        this.resizeTo(to);
      };
      g.onpointerup = g.onpointercancel = () => {
        g.classList.remove('dragging');
        document.body.classList.remove('dragging-cz');
        g.onpointermove = g.onpointerup = g.onpointercancel = null;
      };
    };
    g.ondblclick = () => { localStorage.removeItem(WIDE.matches ? 'cz-width' : 'cz-height'); this.layout(); };
    g.onkeydown = (e) => {
      const wide = WIDE.matches, more = wide ? 'ArrowLeft' : 'ArrowUp', less = wide ? 'ArrowRight' : 'ArrowDown';
      if (e.key !== more && e.key !== less) return;
      e.preventDefault();
      const r = this.box.getBoundingClientRect();
      this.resizeTo((wide ? r.width : r.height) + (e.key === more ? 20 : -20));
    };
    return g;
  }

  // The Measure panel opens and closes: the side panel shows for it too.
  setDocked(on) {
    this.docked = on;
    this.layout();
  }

  // Section view's bar goes into the sheet, or leaves it.
  setSection(on) {
    if (this.cutting === on) return;
    this.cutting = on;
    this.layout();
  }

  cutHeight() { return this.cutting ? document.getElementById('secbar').offsetHeight : 0; }

  // The bar between Measure and Customize: drag it, or the arrow keys on it, to share the height.
  // Kept in the browser; a double-click puts the usual share back.
  makeSplit(m) {
    const g = el('div', { id: 'm-split', tabIndex: 0, title: 'Drag to resize. Double-click to reset.' });
    g.setAttribute('role', 'separator');
    g.setAttribute('aria-orientation', 'horizontal');
    g.setAttribute('aria-label', 'Resize Measure and Customize');
    const set = (px) => {
      const hi = Math.max(80, this.box.clientHeight - 140 - this.cutHeight());
      localStorage.setItem('measure-height', String(Math.round(Math.min(hi, Math.max(64, px)))));
      this.layout();
    };
    g.onpointerdown = (e) => {
      if (e.button !== 0 || !m) return;
      e.preventDefault();
      g.setPointerCapture(e.pointerId);
      const from = e.clientY, size = m.getBoundingClientRect().height;
      g.classList.add('dragging');
      document.body.classList.add('dragging-cz');
      g.onpointermove = (v) => set(size + v.clientY - from);
      g.onpointerup = g.onpointercancel = () => {
        g.classList.remove('dragging');
        document.body.classList.remove('dragging-cz');
        g.onpointermove = g.onpointerup = g.onpointercancel = null;
      };
    };
    g.ondblclick = () => { localStorage.removeItem('measure-height'); this.layout(); };
    g.onkeydown = (e) => {
      if (!m || (e.key !== 'ArrowUp' && e.key !== 'ArrowDown')) return;
      e.preventDefault();
      set(m.getBoundingClientRect().height + (e.key === 'ArrowDown' ? 20 : -20));
    };
    return g;
  }

  // Measure got new rows that its dragged height hides: forget that height, so it fits them (up to 45%).
  fitMeasure() {
    const m = document.getElementById('measure');
    if (!m || m.hidden || !localStorage.getItem('measure-height')) return;
    if (m.scrollHeight > m.clientHeight + 1) { localStorage.removeItem('measure-height'); this.layout(); }
  }

  layout() {
    const s = this.status, shown = !!s && !s.none;
    const wide = WIDE.matches;
    document.body.classList.toggle('cz-wide', wide);
    const w = this.kept(true), h = this.kept(false);
    if (w) this.box.style.setProperty('--cz-w', `${w}px`); else this.box.style.removeProperty('--cz-w');
    if (h) this.box.style.setProperty('--cz-h', `${h}px`); else this.box.style.removeProperty('--cz-h');
    this.box.classList.toggle('sized', !wide && !!h);
    const [lo, hi] = this.limits(wide);
    this.grip.setAttribute('aria-orientation', wide ? 'vertical' : 'horizontal');
    this.grip.setAttribute('aria-valuemin', lo);
    this.grip.setAttribute('aria-valuemax', hi);
    this.grip.setAttribute('aria-valuenow', Math.round(wide ? this.box.offsetWidth : this.box.offsetHeight));
    this.grip.title = 'Drag to resize. Double-click to reset.';
    const mine = shown && this.open, seen = mine || this.docked || this.cutting;
    this.box.hidden = !seen;
    this.box.classList.toggle('cz-off', !mine);           // Measure alone: the Customize part hides
    // Measure is as tall as its rows, never more: up to 45% of the panel, or up to the height the person dragged the bar to.
    const mh = +localStorage.getItem('measure-height');
    if (mh) this.box.style.setProperty('--m-h', `${mh}px`); else this.box.style.removeProperty('--m-h');
    const m = document.getElementById('measure');
    if (m && !m.hidden) {
      this.split.setAttribute('aria-valuemin', '60');
      this.split.setAttribute('aria-valuemax', String(Math.max(80, this.box.clientHeight - 140 - this.cutHeight())));
      this.split.setAttribute('aria-valuenow', String(Math.round(m.offsetHeight)));
    }
    this.tool.hidden = !shown;
    this.tool.classList.toggle('on', shown && this.open);
    this.tool.setAttribute('aria-pressed', String(shown && this.open));
    this.tool.setAttribute('aria-expanded', String(shown && this.open));
    const root = document.documentElement.style;
    // Measure alone floats over the model on a wide window (the model keeps its width); the sheet always takes its room.
    root.setProperty('--cz-side', mine && wide ? `${this.box.offsetWidth}px` : '0px');
    root.setProperty('--cz-sheet', seen && !wide ? `${this.box.offsetHeight}px` : '0px');
  }

  // ----- the server -----
  async poll() {
    let next = SLOW;
    this.pollTimer = null;
    this.polling = true;
    try {
      const mark = this.posts;
      let s = null;
      try {
        const r = await fetch('customize.json', { cache: 'no-store' });
        if (!r.ok) throw new Error(httpWhy(r.status));
        s = await r.json();
        if (this.readError) { this.readError = ''; this.show(); }
      } catch (e) {
        // Only no answer at all means the server stopped; an answer the panel can't use is a page error.
        if (e instanceof TypeError) throw e;
        if (this.readError !== e.message) { this.readError = e.message; this.show(); }
      }
      if (s && this.offline) {
        // The server is back. A new one starts from the built values and has no preview open, so
        // the values on this page wait to go out again, as if just changed.
        this.offline = false;
        if (this.vals && s.values && !sameVals(this.vals, s.values)) this.unsent = true;
      }
      // Asked before a change went out: its values are older than that change's answer.
      if (s && mark === this.posts) this.take(s);
      // A value outside its limits waits for Enter, Update or F5: the question never pops up on its own.
      if (s && this.unsent && this.live && !this.sending && !this.timer && !this.error && !this.commenting()
          && !this.asks().length) this.send();
      if (s && this.status) {
        if (['rendering', 'busy', 'stopping'].includes(this.status.state) || this.sending || this.timer) next = FAST;
      }
    } catch {
      // The server stopped: the panel says so, and app.js puts up its banner.
      if (!this.offline) { this.offline = true; this.show(); }
    }
    this.polling = false;
    if (this.hurry) next = FAST;
    this.hurry = false;
    this.pollTimer = setTimeout(() => this.poll(), next);
  }

  // Look again soon: a render the server just took starts a moment after its answer, and the slow
  // pace would leave the chip on "Not updated yet" for up to 2 s. One loop only: a look on its way
  // just schedules the next one sooner.
  soon() {
    if (this.polling) { this.hurry = true; return; }
    clearTimeout(this.pollTimer);
    this.pollTimer = setTimeout(() => this.poll(), FAST);
  }

  take(s) {
    const old = this.status;
    this.status = s;
    this.at = performance.now();
    if (this.liveFor !== `${s.project}:${s.kind}`) {
      // Update live starts off for Fusion (each build takes seconds and holds Fusion) and on for
      // OpenSCAD; the person's own choice is kept per project, like the folded groups.
      this.liveFor = `${s.project}:${s.kind}`;
      const kept = localStorage.getItem(this.mine('live'));
      this.live = kept ? kept === 'on' : s.kind !== 'fusion';
    }
    if (old && s.seq !== old.seq) { this.sceneNow(); this.error = ''; }
    // The design file changed under the open Save dialog: it shows the file's values again (D37).
    if (this.saving && old && !same(s.defaults, old.defaults)) this.checkSave('The design file changed. These are its new parameters.');
    const sig = JSON.stringify([s.params, s.baseline, s.defaults, s.why]);
    if (sig !== this.sig) {
      // New parameters (the design changed): the controls again, with the server's values.
      this.sig = sig;
      // Edits not sent before a reload come back the same way, if the parameters are the same.
      const kept = this.keptVals?.sig === sig && this.keptVals.vals && typeof this.keptVals.vals === 'object' ? this.keptVals.vals : null;
      this.keptVals = null;
      const mine = this.unsent ? this.vals : kept;
      this.vals = s.values ? { ...s.values } : null;
      if (mine && this.vals) {
        // Edits not sent yet (live off) stay, where the parameter still takes them.
        for (const p of s.params ?? []) if (p.name in mine && !wrong(p, mine[p.name], false)) this.vals[p.name] = mine[p.name];
        this.unsent = !sameVals(this.vals, s.values);
      } else this.unsent = false;
      this.bad.clear();
      this.out.clear();
      this.okd.clear();
      this.fill();
      for (const n of this.rows.keys()) delete this.loose[n];       // a slider has it now
    } else if (!this.timer && !this.sending && !this.unsent && !this.bad.size && s.values && !sameVals(s.values, this.vals)) {
      // Another page changed them, or the server kept them across a reload of this one.
      this.vals = { ...s.values };
      for (const [k, r] of this.rows) { r.set(this.vals[k]); if (r.edits) this.held(r); }
    }
    this.posed();
    this.show();
    this.layout();
  }

  // The scene's joint table (or null): the parts pose again at the panel's values.
  joints(table) {
    const facts = (t) => JSON.stringify([t?.moving, t?.joints, t?.drivers]);
    const now = facts(table), kept = this.keptLoose;
    if (now !== facts(this.table)) {                                // the design moves another way now
      const was = this.loose;
      this.loose = kept?.facts === now ? { ...kept.values } : {};
      if (!table && Object.keys(was).length) this.keptLoose = { facts: this.facts, values: was };   // the same table may come back
    }
    if (table) this.keptLoose = null;
    this.facts = now;
    this.table = table;
    this.posed();
  }

  // Poses the moving parts at the panel's values at once, before any answer from the server (a driver
  // builds nothing), and says so when they sit as the object never does (a NOT_TOGETHER box).
  posed() {
    const vals = { ...this.vals, ...this.loose };
    this.pose?.({ ...vals, ...this.exact });
    const box = together(this.table, vals);
    this.apart.hidden = !box;
    if (box) {
      const [a, b] = box.map((n) => this.rows.get(n)?.p.label || n);
      this.apart.textContent = `${a} and ${b} never sit like this together on the object.`;
    }
  }

  // A part dragged in the view moves its driver as the driver's slider does (README § Customize, Moving
  // parts): the parts pose at the exact value, and the slider, its box and the server get it rounded to
  // the slider's step. end: the drag is over, and the parts pose at the rounded value too. exact: the
  // value as it is, not rounded (Esc puts back the value the drag began at, whatever it was). The value
  // as shown. A driver the panel has no slider for (a design with nothing to customize) keeps its value here.
  slide(name, v, end = false, exact = false) {
    const r = this.rows.get(name);
    if (!r?.set || !this.vals) {
      this.loose[name] = v;
      this.posed();
      return v;
    }
    const { low, step } = r.p;
    const shown = step > 0 && !exact ? +((isNum(low) ? low : 0) + Math.round((v - (isNum(low) ? low : 0)) / step) * step).toPrecision(12) : v;
    this.exact = end ? null : { [name]: v };
    r.stopped = null;
    r.mark(shown);
    this.change({ [name]: shown }, SLIDE_WAIT);
    r.set(shown);
    return shown;
  }

  // What a reload should bring back: values edited but not sent yet, with the parameters they were for,
  // and the parts dragged with no slider for them.
  memory() {
    const vals = this.unsent && this.vals ? { sig: this.sig, vals: this.vals } : this.keptVals;
    const loose = Object.keys(this.loose).length ? { facts: this.facts, values: this.loose } : this.keptLoose;
    return vals || loose ? { ...vals, loose: loose ?? undefined } : null;
  }

  // What memory() kept, before the first parts come. The first status may have come already: then the
  // controls take them now.
  recall(m) {
    const l = m?.loose;
    this.keptLoose = l && typeof l.facts === 'string' && l.values && typeof l.values === 'object' ? l : null;
    this.keptVals = m?.vals ? { sig: m.sig, vals: m.vals } : null;
    if (!this.status) return;           // the first status takes them
    if (m?.sig === this.sig && !this.unsent) { this.sig = ''; this.take(this.status); }
    this.keptVals = null;               // other parameters now: nothing to put back
  }

  async post(path, body) {
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const answer = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(answer.error ?? httpWhy(r.status)), { status: r.status, answer });
    return answer;
  }

  // The values changed in the panel: a render once they rest for `wait` ms (0: now).
  change(values, wait, all = false) {
    this.vals = all ? { ...values } : { ...this.vals, ...values };
    this.posed();
    this.error = '';
    if (all) { this.bad.clear(); this.out.clear(); for (const [k, r] of this.rows) { r.set(this.vals[k]); if (r.edits) r.mark(); } }
    clearTimeout(this.timer);
    this.timer = null;
    if (this.bad.size) { this.show(); return; }       // a box says what's wrong; nothing renders (D4)
    // Waits for Update while Update live is off; a value outside its limits waits for Enter or Update, which ask first.
    if (!this.live || this.asks().length) { this.unsent = true; this.show(); return; }
    this.timer = setTimeout(() => this.send(), wait);
    this.show();
  }

  // A row shows a value it didn't type (a reload, another page): marked, and one the server holds
  // already had its yes.
  held(r) {
    const k = r.p.name, v = this.vals[k];
    r.mark(v);
    if (this.out.has(k) && same(v, this.status.values?.[k]) && this.status.allow?.includes(k)) this.okd.set(k, v);
  }

  // The values outside their limits the person hasn't said yes to yet: [name, limit].
  asks() {
    return [...this.out].filter(([k]) => !this.okd.has(k) || !same(this.okd.get(k), this.vals?.[k]));
  }

  // The values outside their limits the person said yes to, as they are now: only these may build.
  approved() {
    return [...this.out.keys()].filter((k) => this.okd.has(k) && same(this.okd.get(k), this.vals?.[k]));
  }

  async send() {
    clearTimeout(this.timer);
    this.timer = null;
    if (this.bad.size || this.commenting()) { this.unsent = !this.bad.size; this.show(); return; }
    const ask = this.asks();
    if (ask.length) {
      this.unsent = true;
      if (!await this.askOutside(ask)) { this.show(); return; }
      for (const [k] of ask) this.okd.set(k, this.vals[k]);
    }
    this.sending++;
    this.posts++;
    this.unsent = false;
    this.show();
    // One POST at a time, in order: each takes the values as they are when it goes, so the last one
    // the server gets is the newest.
    const go = async () => {
      try {
        this.take(await this.post('customize', { values: this.vals, outside: this.approved() }));
        this.error = '';
      } catch (e) {
        // Not taken: the values still wait to go out (the next change, or Update, sends them).
        this.unsent = true;
        if (e instanceof TypeError) { this.offline = true; this.error = ''; }   // no answer at all
        else this.error = `Not sent: ${e.message.replace(/\.$/, '')}.`;
      } finally {
        this.sending--;
        this.show();
        this.soon();
      }
    };
    this.chain = (this.chain ?? Promise.resolve()).then(go, go);
    return this.chain;
  }

  async cancel() {
    this.posts++;
    try { this.take(await this.post('customize/cancel', {})); } catch { /* the next look shows it */ }
    this.soon();
  }

  async tellAgent() {
    this.telling = true;
    this.show();
    try {
      const a = await this.post('customize/tell', {});
      this.toast('Sent to your agent.');
    } catch (e) {
      this.toast(`Not sent: ${e.message}`);
    } finally { this.telling = false; this.show(); }
  }

  // ----- a yes to values outside the design's limits (33) -----
  // A dialog in the page, never the browser's own: the values, their limits, and the choice.
  askOutside(ask) {
    if (this.asking) return this.asking;
    const d = this.askDlg ??= (() => {
      const box = el('dialog', { id: 'cz-outside' });
      box.setAttribute('aria-labelledby', 'cz-outside-title');
      const list = el('ul', { className: 'cz-outside-list' });
      const back = el('button', { type: 'button', className: 'plain', textContent: 'Go back' });
      const go = el('button', { type: 'button', className: 'primary', textContent: 'Build anyway' });
      box.append(el('h2', { id: 'cz-outside-title', textContent: 'Build outside the design\'s limits?' }), list,
        el('p', { className: 'cz-soft', textContent: 'The design may break or come out wrong.' }),
        el('div', { className: 'cz-save-foot' }, back, go));
      document.body.append(box);
      return { box, list, back, go };
    })();
    d.list.replaceChildren(...ask.map(([k, why]) => {
      const p = this.rows.get(k)?.p;
      const unit = p?.unit ? ` ${p.unit}` : '';
      return el('li', {}, el('strong', { textContent: p?.label || k }), `: ${this.text(this.vals[k])}${unit} (the design wants ${why})`);
    }));
    this.asking = new Promise((done) => {
      let over = false;
      const end = (yes) => { if (over) return; over = true; this.asking = null; d.box.close(); done(yes); };
      d.back.onclick = () => end(false);
      d.go.onclick = () => end(true);
      d.box.oncancel = (e) => { e.preventDefault(); end(false); };    // Esc
      d.box.onclose = () => end(false);    // Esc can close it with no cancel event (Chrome's close watcher)
      d.box.showModal();
      d.go.focus();
    });
    return this.asking;
  }

  // ----- Save (D37) -----
  // A dialog lists each value that differs from the design file: the file's value, then yours, each
  // ticked. The person picks which to write and presses Save N values. Nothing is refused: a build
  // under way or values not previewed yet are said, and the person decides.
  openSave() {
    if (this.saving) return;
    const g = this.dlg ??= this.makeSave();
    this.saving = true;
    g.file.textContent = '';
    g.warn.replaceChildren();
    g.list.replaceChildren(el('p', { className: 'cz-soft', textContent: 'Reading the design file…' }));
    g.go.disabled = true;
    g.go.textContent = 'Save';
    g.go.title = 'Reading the design file…';
    g.d.showModal();
    this.checkSave();
  }

  makeSave() {
    const d = el('dialog', { id: 'cz-save' });
    d.setAttribute('aria-labelledby', 'cz-save-title');
    const g = { d, file: el('p', { className: 'cz-soft' }), warn: el('div', { className: 'cz-save-warn' }),
      list: el('div', { className: 'cz-save-list' }),
      go: el('button', { type: 'button', className: 'primary', textContent: 'Save' }) };
    const cancel = el('button', { type: 'button', className: 'plain', textContent: 'Cancel' });
    cancel.onclick = () => this.closeSave();
    g.go.onclick = () => this.doSave();
    d.oncancel = (e) => { e.preventDefault(); this.closeSave(); };    // Esc
    d.append(el('h2', { id: 'cz-save-title', textContent: 'Save to the design file' }), g.file, g.warn, g.list,
      el('div', { className: 'cz-save-foot' }, cancel, g.go));
    document.body.append(d);
    return g;
  }

  closeSave() {
    this.saving = false;
    if (this.dlg?.d.open) this.dlg.d.close();
    this.show();
  }

  // Asks the server what Save would write: the panel's values (sent or not) against the file now.
  async checkSave(news = '') {
    const g = this.dlg;
    try {
      const a = await this.post('customize/save', { check: true, values: this.vals });
      if (this.saving) this.fillSave(a, news);
    } catch (e) {
      if (!this.saving) return;
      g.warn.replaceChildren(el('p', { className: 'cz-save-bad', textContent: `Can't read the design file (${e.message})` }));
      g.list.replaceChildren();
      g.go.disabled = true;
      g.go.title = 'Can\'t read the design file';
    }
  }

  fillSave(a, news) {
    const g = this.dlg;
    g.rows = a.rows;
    // The files these values go into: the design's, or the part a fit scene includes.
    const into = (a.into?.length ? a.into : [a.design]).flatMap((f, i) => [i ? ' and ' : '', el('strong', { textContent: f })]);
    g.file.replaceChildren('Pick the parameters to save to ', ...into, '.');
    const warn = [news,
      // With a snapshot, the agent's round renders the text it read at its start (D2); the rebuild waits for it (D10).
      a.busy ? `Your agent is building right now. ${a.snapshot ? 'Its build won\'t use your save; the parts rebuild after it ends.' : 'Saving changes the file mid-build.'}` : '',
      a.rebuilding ? 'The parts are rebuilding from your last save. Saving now builds them once more after.' : '',
      a.unbuilt ? 'The view is not updated with new parameters yet.' : ''].filter(Boolean);
    g.warn.replaceChildren(...warn.map((w) => el('p', { textContent: w })));
    const count = () => {
      const n = g.list.querySelectorAll('input:checked').length;
      g.go.textContent = `Save ${n} parameter${n === 1 ? '' : 's'}`;
      g.go.disabled = !n;
      g.go.title = n ? '' : 'Pick at least one parameter to save';
    };
    if (!a.rows.length) {
      g.list.replaceChildren(el('p', { className: 'cz-soft', textContent: 'All parameters match the design file.' }));
    } else {
      g.list.replaceChildren(...a.rows.map((r) => {
        const box = el('input', { type: 'checkbox', checked: true });
        box.dataset.name = r.name;
        box.onchange = count;
        const unit = r.unit ? ` ${r.unit}` : '';
        return el('label', { className: 'cz-save-row' }, box,
          el('span', { className: 'cz-save-name', textContent: r.label, title: r.name }),
          el('span', { className: 'cz-save-vals' }, el('s', { textContent: this.text(r.file) }), ' → ',
            el('strong', { textContent: this.text(r.yours) }), unit),
          r.outside ? el('span', { className: 'cz-save-why', textContent: `Outside its limits: the design wants ${r.outside}.` }) : null,
          r.why ? el('span', { className: 'cz-save-why', textContent: `Can't save here: ${r.why}. Saving sends it to your agent as a note.` }) : null);
      }));
    }
    count();
  }

  async doSave() {
    const g = this.dlg;
    const pick = new Set([...g.list.querySelectorAll('input:checked')].map((b) => b.dataset.name));
    const rows = g.rows.filter((r) => pick.has(r.name));
    if (!rows.length) return;
    g.go.disabled = true;
    g.go.textContent = 'Saving…';
    g.go.title = 'Saving…';
    this.posts++;
    try {
      const a = await this.post('customize/save', {
        values: Object.fromEntries(rows.map((r) => [r.name, r.yours])),
        expect: Object.fromEntries(rows.map((r) => [r.name, r.file])) });
      this.closeSave();
      this.take(a);
      const n = a.saved.length, k = a.agent.length;
      // With values left for the agent, its round builds the parts; else the viewer rebuilds them now.
      this.toast([n ? `Saved ${n} parameter${n === 1 ? '' : 's'} to ${a.into?.length ? a.into.join(' and ') : (a.design ?? 'the design file')}. ${a.rebuilding ? (a.rebuild?.state === 'waiting' ? 'The parts rebuild when your agent\'s build ends.' : 'Rebuilding the parts…') : 'Your agent rebuilds the parts next.'}` : '',
        k ? `${k} parameter${k === 1 ? '' : 's'} went to your agent to change.` : ''].filter(Boolean).join(' '));
      this.setOpen(false);
    } catch (e) {
      if (!this.saving) return;
      if (e.status === 409) { this.checkSave('The design file changed. These are its new parameters.'); return; }
      g.warn.replaceChildren(el('p', { className: 'cz-save-bad', textContent: `Couldn't save: ${e.message}.` }));
      g.go.disabled = false;
      g.go.title = '';
      g.go.textContent = `Save ${rows.length} parameter${rows.length === 1 ? '' : 's'}`;
    }
  }

  // ----- the controls -----
  fill() {
    const s = this.status;
    this.rows.clear();
    this.fields.replaceChildren();
    const params = s.params ?? [];
    // One long list: each tab of the design is a block that folds, in file order, then More. A block
    // is open unless its name says optional; the person's own fold or unfold is kept for the next visit.
    const groupOf = (p) => (p.more ? MORE : p.tab || 'Parameters');
    const names = [...new Set(params.map(groupOf))];
    const lone = names.length === 1 && names[0] !== MORE;
    this.groups = new Map();
    for (const n of names) {
      const body = el('div', { className: 'cz-gbody' });
      const count = el('span', { className: 'cz-count' });
      const g = el('details', { className: 'cz-group' }, el('summary', {}, el('span', { textContent: n }), count), body);
      g.dataset.group = n;
      if (n === MORE) g.id = 'cz-more';
      const kept = localStorage.getItem(this.mine(`fold:${n}`));
      g.open = lone || (kept ? kept === 'open' : n !== MORE && !OPTIONAL.test(n));
      g.classList.toggle('lone', lone);
      g.ontoggle = () => { if (!lone) localStorage.setItem(this.mine(`fold:${n}`), g.open ? 'open' : 'shut'); };
      this.groups.set(n, { g, body, count });
      this.fields.append(g);
    }
    // The unit column is as wide as the longest unit, and gone when no value has one.
    const unitLen = Math.max(0, ...params.map((p) => (p.unit || '').length));
    this.set.classList.toggle('units', unitLen > 0);
    this.set.style.setProperty('--unit-w', `${unitLen + 0.6}ch`);
    for (const p of params) {
      const row = this.row(p);
      this.groups.get(groupOf(p)).body.append(row.row);
    }
    this.set.hidden = !params.length;
  }

  // A block's head says how many of its values differ from the design file's, so a folded change shows.
  counts() {
    for (const { body, count } of this.groups?.values() ?? []) {
      const n = body.querySelectorAll('.cz-row.changed').length;
      count.textContent = n ? `${n} changed` : '';
    }
  }

  row(p) {
    const id = `czp-${p.name}`;      // czp-: never one of the panel's own ids (cz-head, cz-set…)
    // The file's own name in grey after the label, when the label says it another way (31).
    const label = el('label', { htmlFor: id, textContent: p.label || p.name },
      p.label && p.label !== p.name ? el('span', { className: 'cz-pname', textContent: ` (${p.name})` }) : '');
    const reset = el('button', { type: 'button', className: 'cz-reset1', textContent: '↺' });
    reset.setAttribute('aria-label', `Reset ${p.label || p.name}`);
    const err = el('div', { className: 'cz-err', id: `${id}-err`, hidden: true });
    const help = p.help && p.help !== p.label ? el('div', { className: 'cz-help', id: `${id}-help`, textContent: p.help }) : null;
    // A value the person can't set here: a row OpenSCAD leaves out (kind "problem"), or one with no
    // value of its own (a formula in Fusion). It shows, with why, and is never sent.
    const defs = this.status.defaults ?? this.status.baseline;
    const fixed = p.kind === 'problem' || (p.value == null && defs?.[p.name] == null);
    // The design file's value outside what the design allows: the design's own, so it doesn't stop a
    // render; the row says so.
    const baseWhy = !fixed && defs && p.name in defs ? wrong(p, defs[p.name]) : '';
    const why = [p.problem || (fixed && p.kind !== 'problem' ? 'Set by a formula in the design.' : ''),
      baseWhy ? `The design file's own value, ${this.text(defs[p.name])}, is outside its limits: the design wants ${baseWhy}.` : '']
      .filter(Boolean).join(' ');
    const problem = why ? el('div', { className: 'cz-problem', id: `${id}-problem`, textContent: why }) : null;
    const ctl = el('div', { className: 'cz-ctl' });
    const dot = el('span', { className: 'cz-dot' });
    dot.setAttribute('role', 'img');
    dot.setAttribute('aria-label', 'changed');
    const top = el('div', { className: 'cz-top' }, label, dot, reset);
    const row = el('div', { className: 'cz-row' }, top, ctl, help, problem, err);
    const r = { p, row, err };
    // A value of the wrong kind is red and never sent. One outside the design's limits is amber: it
    // can be built, after the person says yes (the design file's own values need no yes).
    r.mark = (v) => {
      const ours = v === undefined || same(v, this.status.baseline?.[p.name]) || same(v, this.status.defaults?.[p.name]);
      const why = ours ? '' : wrong(p, v, false);
      const out = ours || why ? '' : outside(p, v);
      if (why) this.bad.set(p.name, why); else this.bad.delete(p.name);
      if (out) this.out.set(p.name, out); else this.out.delete(p.name);
      const stop = !why && !out && r.stopped && same(v, r.stopped.at) ? r.stopped.out : '';
      err.textContent = why ? `Must be ${why}.` : out ? `Outside its limits: the design wants ${out}.`
        : stop ? `Outside its limits: the design wants ${stop}, so the parts stop at ${say(v)}.` : '';
      err.hidden = !why && !out && !stop;
      err.classList.toggle('soft', !why && !!(out || stop));
      row.classList.toggle('wrong', !!why);
      row.classList.toggle('outside', !why && !!(out || stop));
      for (const i of ctl.querySelectorAll('input:not([type=range])')) i.setAttribute('aria-invalid', String(!!why));
    };
    const base = () => (this.status.defaults ?? this.status.baseline)[p.name];
    r.changed = () => { row.classList.toggle('changed', !!this.vals && !same(this.vals[p.name], base())); this.counts(); };
    reset.title = `Reset to ${this.text(base())}`;
    dot.title = `Changed from original value (${this.text(base())})`;
    reset.onclick = () => { r.stopped = null; r.mark(); r.set(base()); this.change({ [p.name]: base() }, 0); };
    // Each kind: its inputs, set(v) to show a value, and the events that send one.
    const word = (w) => p.options?.find((o) => String(o.value).toLowerCase() === w);
    const kind = fixed ? 'fixed' : p.kind === 'choice' && p.switch && word('yes') && word('no') ? 'switch' : p.kind;
    if (fixed) reset.hidden = true;
    const edit = (v, wait) => { r.mark(v); this.change({ [p.name]: v }, wait); };
    if (kind === 'number') {
      const box = el('input', { id, type: 'text', inputMode: 'decimal', className: 'cz-num', autocomplete: 'off' });
      const ranged = isNum(p.low) && isNum(p.high) && p.high > p.low;
      const slider = ranged ? el('input', { type: 'range', min: p.low, max: p.high, step: p.step || 'any', tabIndex: -1 }) : null;
      if (slider) { slider.setAttribute('aria-hidden', 'true'); ctl.append(slider); }
      // A driver typed past its range stops at its end, and the row says so: its joints have no pose
      // beyond (rule SCAD-34), so a build outside the limits would still show the parts at the end.
      // The range is the joint table's min and max. r.stopped: {at, out}, the end and the limit broken.
      r.stopped = null;
      const stop = (v) => {
        const d = this.table?.drivers?.[p.name];
        const at = d && isNum(v) && isNum(d.min) && isNum(d.max) ? Math.min(d.max, Math.max(d.min, v)) : v;
        r.stopped = isNum(v) && at !== v ? { at, out: v > at ? `at most ${say(at)}` : `at least ${say(at)}` } : null;
        return at;
      };
      // No range: − and + step it, as OpenSCAD's own Customizer does (D3).
      const nudge = (sign, big) => {
        const now = readNum(box.value);
        if (!isNum(now)) return;
        r.stopped = null;
        let v = +(now + sign * (p.step || 1) * (big ? 10 : 1)).toPrecision(12);
        if (isNum(p.low)) v = Math.max(p.low, v);
        if (isNum(p.high)) v = Math.min(p.high, v);
        box.value = say(v);
        if (slider) slider.value = v;
        edit(v, SLIDE_WAIT);
      };
      const stepper = (sign) => {
        const b = el('button', { type: 'button', className: 'cz-step', textContent: sign < 0 ? '−' : '+' });
        b.setAttribute('aria-label', `${p.label} ${sign < 0 ? 'down' : 'up'} by ${say(p.step || 1)}`);
        b.title = `${sign < 0 ? 'Down' : 'Up'} by ${say(p.step || 1)} (Shift: × 10)`;
        b.onclick = (e) => nudge(sign, e.shiftKey);
        return b;
      };
      // − and + sit together left of the box, so the box stays in the column the sliders' boxes use.
      if (!slider) ctl.append(stepper(-1), stepper(1));
      ctl.append(box);
      if (p.step) box.title = `Steps of ${say(p.step)}${ranged ? `, ${say(p.low)} to ${say(p.high)}` : ''}`;
      r.set = (v) => { if (document.activeElement !== box) box.value = say(v); if (slider) slider.value = v; r.changed(); };
      if (slider) slider.oninput = () => { const v = Number(slider.value); r.stopped = null; box.value = say(v); edit(v, SLIDE_WAIT); };
      box.oninput = () => { const v = stop(readNum(box.value)); if (slider && isNum(v)) slider.value = v; edit(v, TYPE_WAIT); };
      box.onkeydown = (e) => {
        // preventDefault: the same key's press would land on the question's focused Build anyway.
        if (e.key === 'Enter') {
          e.preventDefault();
          const v = stop(readNum(box.value));
          if (r.stopped) box.value = say(v);
          r.mark(v);
          if (!this.bad.size) this.send();
        }
        if ((e.key === 'ArrowUp' || e.key === 'ArrowDown') && isNum(readNum(box.value))) {
          e.preventDefault();
          nudge(e.key === 'ArrowUp' ? 1 : -1, e.shiftKey);
        }
      };
      box.onblur = () => {
        const v = readNum(box.value);
        if (!wrong(p, v, false)) { box.value = say(r.stopped ? r.stopped.at : v); if (this.timer) this.send(); }
      };
    } else if (kind === 'switch' || kind === 'bool') {
      const yes = kind === 'bool' ? true : word('yes').value;
      const no = kind === 'bool' ? false : word('no').value;
      const box = el('input', { id, type: 'checkbox', className: 'cz-switch' });
      box.setAttribute('role', 'switch');
      ctl.append(el('label', { className: 'cz-switchbox' }, box, el('span', { className: 'cz-onoff' })));
      r.set = (v) => { box.checked = v === yes; ctl.querySelector('.cz-onoff').textContent = v === yes ? 'On' : 'Off'; r.changed(); };
      box.onchange = () => { ctl.querySelector('.cz-onoff').textContent = box.checked ? 'On' : 'Off'; edit(box.checked ? yes : no, SLIDE_WAIT); };
    } else if (kind === 'choice') {
      const box = el('select', { id });
      p.options.forEach((o, i) => box.append(el('option', { value: String(i), textContent: o.label ?? String(o.value) })));
      ctl.append(box);
      const odd = el('option', { value: '-1', disabled: true });
      r.set = (v) => {
        const i = p.options.findIndex((o) => same(o.value, v));
        // A value that isn't one of the choices (the design's default, say) still shows.
        if (i < 0) { odd.textContent = `${this.text(v)} (not one of the choices)`; box.append(odd); } else odd.remove();
        box.value = String(i);
        r.changed();
      };
      box.onchange = () => edit(p.options[Number(box.value)].value, SLIDE_WAIT);
    } else if (kind === 'vector') {
      const n = Array.isArray(p.value) ? p.value.length : 0;
      const boxes = Array.from({ length: n }, (_, i) => el('input', {
        id: i ? `${id}-${i}` : id, type: 'text', inputMode: 'decimal', className: 'cz-num cz-vec', autocomplete: 'off' }));
      boxes.forEach((b, i) => b.setAttribute('aria-label', `${p.label} ${'xyzw'[i] ?? i + 1}`));
      ctl.append(...boxes);
      const read = () => boxes.map((b) => readNum(b.value));
      r.set = (v) => { boxes.forEach((b, i) => { if (document.activeElement !== b) b.value = Array.isArray(v) ? say(v[i]) : ''; }); r.changed(); };
      for (const b of boxes) {
        b.oninput = () => edit(read(), TYPE_WAIT);
        b.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); r.mark(read()); if (!this.bad.size) this.send(); } };
        b.onblur = () => { if (!wrong(p, read(), false) && this.timer) this.send(); };
      }
    } else if (['text', 'font', 'color'].includes(kind)) {
      const box = el('input', { id, type: 'text', className: 'cz-text', autocomplete: 'off', spellcheck: false });
      if (p.maxlength) box.maxLength = p.maxlength;
      ctl.append(box);
      // A color: a swatch beside the box opens the system's color picker (D3). Names like "red" stay typed.
      const hex = (v) => {
        const m = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(String(v ?? '').trim());
        if (!m) return null;
        const h = m[1].length === 3 ? [...m[1]].map((c) => c + c).join('') : m[1];
        return `#${h.toLowerCase()}`;
      };
      const swatch = kind === 'color' ? el('input', { type: 'color', className: 'cz-swatch' }) : null;
      if (swatch) {
        swatch.setAttribute('aria-label', `${p.label}: pick a color`);
        swatch.title = 'Pick a color';
        swatch.oninput = () => { box.value = String(box.value).startsWith('#') || !box.value ? swatch.value : swatch.value.slice(1); edit(box.value, SLIDE_WAIT); };
        ctl.append(swatch);
      }
      const paint = (v) => { if (swatch) { const h = hex(v); swatch.value = h ?? '#000000'; swatch.classList.toggle('none', !h); } };
      r.set = (v) => { if (document.activeElement !== box) box.value = v ?? ''; paint(v); r.changed(); };
      box.oninput = () => { paint(box.value); edit(box.value, TYPE_WAIT); };
      box.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); if (!this.bad.size) this.send(); } };
      box.onblur = () => { if (this.timer && !this.bad.size) this.send(); };
    } else if (kind === 'fixed') {
      ctl.append(el('span', { className: 'cz-fixed', textContent: p.value == null ? '—' : this.text(p.value) }));
      r.set = () => {};
    } else {
      ctl.append(el('span', { className: 'cz-help', textContent: 'This panel can\'t change this kind of parameter. Ask your agent to change it.' }));
      r.set = () => {};
    }
    // The unit sits right of the box, in a column every row keeps, so the boxes line up (D23).
    ctl.append(el('span', { className: 'cz-unit', textContent: p.unit || '' }));
    const about = [help, problem, err].filter(Boolean).map((e) => e.id).join(' ');
    for (const i of ctl.querySelectorAll('input:not([type=range]), select')) {
      i.setAttribute('aria-describedby', about);
      if (!i.id) i.setAttribute('aria-label', p.label || p.name);
    }
    r.set(this.vals?.[p.name] ?? p.value);
    // Only a row the person can edit gets marks: a fixed one, or one of a kind the panel can't edit, never.
    r.edits = ['number', 'switch', 'bool', 'choice', 'vector', 'text', 'font', 'color'].includes(kind);
    if (r.edits && this.vals) this.held(r);
    this.rows.set(p.name, r);
    return r;
  }

  text(v) {
    if (isNum(v)) return say(v);
    if (Array.isArray(v)) return `[${v.map(say).join(', ')}]`;
    return typeof v === 'string' ? `"${v}"` : String(v);
  }

  // ----- the status: the chip on the status line, the bar, the words under it, the tool's state -----
  show() {
    const s = this.status;
    if (!s) return;
    const commenting = this.commenting();
    this.set.disabled = commenting;
    this.set.title = commenting ? VALUES_LOCKED : '';
    // Each control inside the greyed-out fieldset says why too, and gets its own words back after.
    // Update is left out: show() sets its title each time.
    for (const c of this.set.querySelectorAll('input, select, button, label')) {
      if (c === this.update) continue;
      if (commenting) { if (!('was' in c.dataset)) c.dataset.was = c.title; c.title = VALUES_LOCKED; }
      else if ('was' in c.dataset) { c.title = c.dataset.was; delete c.dataset.was; }
    }
    const defs = s.defaults ?? s.baseline;
    const changed = this.vals && defs ? Object.keys(defs).filter((k) => !same(this.vals[k], defs[k])) : [];
    for (const r of this.rows.values()) r.changed();
    this.count.textContent = changed.length ? `${changed.length} changed` : '';
    this.resetAll.hidden = !changed.length;
    this.resetAll.disabled = commenting;
    this.discard.disabled = commenting;
    this.saveButton.disabled = commenting || !changed.length || this.bad.size > 0 || this.offline || !s.available;
    // A greyed-out button always says why.
    const offWhy = commenting ? VALUES_LOCKED : this.offline ? 'Can\'t save: the viewer stopped'
      : !s.available ? 'Can\'t save: the Customizer can\'t start' : '';
    this.saveButton.title = offWhy || (!changed.length ? 'No changes to save'
      : this.bad.size ? 'Fix incorrect parameters (red) to save' : 'Save parameters to the design file');
    this.resetAll.title = commenting ? VALUES_LOCKED : 'Reset all parameters';
    this.discard.title = commenting ? VALUES_LOCKED : 'Reset all parameters and close';
    this.liveBox.checked = this.live;
    this.update.hidden = this.live;
    this.update.disabled = commenting || !s.available || this.bad.size > 0;
    this.update.title = commenting ? VALUES_LOCKED : !s.available ? 'Can\'t update: the Customizer can\'t start'
      : this.bad.size ? 'Fix incorrect parameters (red) to update the view' : tip('Update the view', KEYS.update);
    const rendering = ['rendering', 'stopping'].includes(s.state);
    // A driver the page poses changes the model at once, with no build.
    const built = (a, b) => sameVals(unposed(a, s.poses), unposed(b, s.poses));
    const waiting = (!!this.timer || this.sending > 0 || this.unsent) && !(s.values && built(this.vals, s.values));
    const stale = waiting || this.bad.size > 0 || (s.values && s.shown && !built(this.vals, s.shown));
    const secs = s.elapsed != null ? Math.round(s.elapsed + (performance.now() - this.at) / 1000) : 0;
    // A problem says what to do in a few words, and hovering it gives the detail. One the person can't
    // fix from here (files, scripts, a crash) is the agent's: the box says so, with a button to send it.
    let chip, tone, words = [], err = '', short = '', detail = '', agent = false;
    if (this.offline) {
      chip = 'Viewer stopped'; tone = 'warn';
      if (this.unsent) words.push(this.live ? 'Your changes go out once it\'s back.' : 'Press Update once it\'s back.');
    } else if (!s.available) {
      chip = 'Needs your agent'; tone = 'warn'; detail = err = s.why; agent = true;
      short = s.short || 'Customizer can\'t start';
    } else if (s.state === 'busy' && s.rebuild?.state === 'waiting') {
      chip = SAVED_WAITING; tone = 'busy';
      words.push('Your new values wait until your agent\'s build ends and the parts rebuild from the saved values. Then the preview starts.');
    } else if (s.state === 'busy' && s.rebuild?.state === 'running') {
      chip = `Rebuilding the parts… ${s.rebuild.seconds} s`; tone = 'busy';
      words.push('Your new values wait for the parts to rebuild from the saved ones. Then the preview starts.');
    } else if (s.state === 'busy') {
      chip = 'Waiting'; tone = 'busy';
      words.push(s.busy_since != null ? waitingSince(s.busy_since) : `${s.busy_why[0].toUpperCase()}${s.busy_why.slice(1)}.`);
    } else if (rendering) {
      // A Fusion render says where it really is: still in the runner's queue, or building, with the
      // step the build log names now. A request Fusion doesn't take soon is named as the likely cause.
      const st = s.stage;
      // Behind the agent's own run, the wait is that run's (D9), not a Fusion that doesn't answer.
      const stuck = st?.step === 'queued' && st.for >= QUEUE_WARN && s.busy_since == null;
      chip = s.state === 'stopping' ? 'Stopping…' : st?.step === 'queued' ? `Waiting for Fusion… ${secs} s`
        : st?.step === 'building' ? `Building in Fusion… ${secs} s`
        : s.kind === 'fusion' ? `Sending to Fusion… ${secs} s` : `Rendering… ${secs} s`;
      tone = stuck ? 'warn' : 'busy';
      if (s.state === 'stopping' && s.busy_why) words.push(`${s.busy_why[0].toUpperCase()}${s.busy_why.slice(1)}.`);
      if (st?.step === 'queued' && s.busy_since != null) words.push(waitingSince(s.busy_since));
      if (stuck) words.push(`Fusion hasn't started the preview after ${Math.round(st.for)} s. Is Fusion open, with the CadApprenticeRunner add-in on (Utilities > Add-Ins)?`);
      else if (st?.step === 'building' && st.now) words.push(`Now: ${st.now}`);
    } else if (s.queued && !this.unsent) {
      chip = 'Sending…'; tone = 'busy';
    } else if (this.bad.size) {
      chip = 'Not updated yet'; tone = 'warn';
      words.push('Fix incorrect parameters (red) to update the view.');
    } else if (this.live && !this.sending && this.asks().length) {
      chip = 'Not updated yet'; tone = 'warn';
      words.push('A parameter is outside the design\'s limits. Press Enter in its box to build with it.');
    } else if (waiting) {
      chip = 'Not updated yet'; tone = 'warn';
      if (this.unsent && !this.sending) words.push(this.live ? 'Your changes go out with the next change.' : 'Press Update to update the view.');
    } else if (s.last && !s.last.ok && stale) {
      agent = !s.last.cancelled && !s.last.you;
      chip = s.last.cancelled ? 'Stopped' : agent ? 'Needs your agent' : s.last.short || 'Render failed';
      tone = s.last.cancelled ? 'warn' : 'bad';
      err = s.last.cancelled ? '' : s.last.error;
      short = s.last.cancelled ? '' : s.last.short || (agent ? 'Preview failed' : '');
      detail = err;
      words.push(s.last.cancelled ? 'Rendering stopped. The model shows the last parameters that worked.'
        : `The model shows the last parameters that worked.${agent || s.last.short === 'Design changed' ? '' : ' Change a parameter to try again.'}`);
    } else if (stale) {
      chip = 'Not updated yet'; tone = 'warn';
    } else if (s.rebuild?.state === 'waiting') {
      chip = SAVED_WAITING; tone = 'busy';
    } else if (s.rebuild?.state === 'running') {
      chip = `Rebuilding the parts… ${s.rebuild.seconds} s`; tone = 'busy';
      words.push('Building the parts from the saved values. The model shows the preview until they\'re done.');
    } else if (s.rebuild?.state === 'failed' && s.rebuild.ago < REBUILD_SHOWN) {
      chip = 'Rebuild failed'; tone = 'bad'; short = 'Rebuild failed';
      detail = err = s.rebuild.error || 'the build stopped';
      words.push('Your values are saved in the design file. Your agent got a note with the build\'s log.');
    } else if (s.rebuild?.state === 'done' && s.rebuild.ago < 5 && !s.previewing) {
      chip = `Parts rebuilt · ${s.rebuild.seconds} s`; tone = 'on';
    } else if (s.previewing) {
      chip = s.last?.seconds != null ? `Preview · ${s.last.seconds} s` : 'Preview'; tone = 'on';
      // A step over its time limit doesn't stop a preview; the agent can make it faster.
      const slow = s.last?.slow || [];
      if (slow.length) {
        agent = true; short = 'A step is slow in Fusion';
        detail = err = `the preview built, but ${slow.length === 1 ? 'a step' : `${slow.length} steps`} took longer than ${slow.length === 1 ? 'its' : 'their'} time limit: ${slow.join('; ')}`;
      }
    } else {
      chip = 'Saved design'; tone = '';
    }
    if (commenting) words = [`${VALUES_LOCKED}.`];
    // One blue button at a time (D35): Update while values wait for it, else Save.
    const urge = this.unsent && !this.bad.size && !this.live;
    this.update.classList.toggle('primary', urge);
    this.update.classList.toggle('plain', !urge);
    this.saveButton.classList.toggle('primary', !urge);
    this.saveButton.classList.toggle('plain', urge);
    if (this.error || this.readError) { err = this.error || `Can't reach the Customizer (${this.readError}).`; short = ''; agent = false; }
    this.chip.textContent = chip;
    this.chip.className = `chip ${tone}${chip === SAVED_WAITING ? ' long' : ''}`;    // a sentence: it wraps
    // The design file changed since the parts on screen were built: previews use it as it was then (D8).
    const foot = s.design ? `${s.kind === 'fusion' ? 'Fusion' : 'OpenSCAD'} · ${s.design}${s.built_at ? ` as built at ${s.built_at.slice(11, 16)}` : ''}` : '';
    if (this.design.textContent !== foot) this.design.textContent = foot;
    this.design.title = s.built_at ? 'The design file changed after the parts on screen were built. Previews use the design as it was then, until the parts are built again.' : '';
    this.chip.title = detail ? `${detail[0].toUpperCase()}${detail.slice(1)}` : '';
    // The tool shows the state with the panel closed too (D34): a dot while values differ from the
    // design file's, a spinner while a preview builds, a red dot on a problem.
    const working = rendering || s.state === 'busy' || (!!s.queued && !this.unsent) || this.sending > 0
      || ['running', 'waiting'].includes(s.rebuild?.state);
    const broken = !working && (tone === 'bad' || !s.available || !!this.error || this.offline);
    const state = broken ? 'error' : working ? 'working' : changed.length ? 'changed' : '';
    this.tool.dataset.state = state;
    this.tool.title = `${this.open ? 'Close the Customizer' : 'Customize design parameters'}`
      + (state === 'error' ? `. ${chip}.` : state === 'working' ? `. ${chip}` : changed.length ? `. ${changed.length} changed.` : '');
    this.bar.hidden = !(rendering || s.state === 'busy');
    this.bar.classList.toggle('waiting', s.state === 'busy');
    const kids = [];
    const full = err ? `${err[0].toUpperCase()}${err.slice(1)}` : '';
    if (err && agent) {
      const send = el('button', { type: 'button', className: 'plain', textContent: 'Tell my agent',
        title: this.telling ? 'Sending…' : commenting ? VALUES_LOCKED : 'Send this to your agent' });
      send.onclick = () => this.tellAgent();
      send.disabled = this.telling || commenting;
      kids.push(el('div', { className: 'cz-error agent', title: full },
        el('span', {}, ...(short ? [el('strong', { textContent: `${short}. ` })] : []), full), send));
    } else if (err) {
      kids.push(el('div', { className: 'cz-error', title: full }, ...(short ? [el('strong', { textContent: `${short}. ` })] : []), full));
    }
    if (words.length) kids.push(el('p', { textContent: words.join(' ') }));
    if (rendering || s.state === 'busy') {
      const stop = el('button', { type: 'button', className: 'plain', textContent: 'Stop',
        title: s.state === 'stopping' ? 'Already stopping' : tip('Stop rendering', KEYS.stop) });
      stop.onclick = () => this.cancel();
      stop.disabled = s.state === 'stopping';
      kids.push(el('div', { className: 'cz-act' }, stop));
    }
    // Only replace what changed, so a screen reader doesn't read it all again each look.
    const key = JSON.stringify([err, short, agent, this.telling, words, rendering || s.state === 'busy', s.state]);
    if (key !== this.sayKey) { this.sayKey = key; this.say.replaceChildren(...kids); }
    this.say.hidden = !kids.length;
  }
}
