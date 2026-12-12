// The Customizer panel: the design's parameters, set by hand, and a preview of the model built with
// them (customize.py renders it; the scene then lists the preview's files in place of the saved parts).
// A right panel 340 px wide on a wide window; a sheet over the bottom on a narrow one (under 700 px).
// The values live in the server; this page keeps its own copy while the person edits.

const SLIDE_WAIT = 200;      // ms a slider, a list or a switch rests before the render starts
const TYPE_WAIT = 700;       // ms a typed box rests before the render starts (Enter or leaving it: at once)
const FAST = 300;            // ms between looks at the render while one runs
const QUEUE_WARN = 15;       // seconds a Fusion preview may sit in the runner's queue before the panel asks why
const SLOW = 2000;           // ms between looks otherwise (the design file may change)
const WIDE = matchMedia('(min-width: 700px)');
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

// Why v can't be p's value, or ''. The same words as customize.py's wrong().
export function wrong(p, v) {
  const lo = p.low, hi = p.high;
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
    default: return `this kind of value (${p.kind}) is not supported`;
  }
}

// A typed number: '' and '-' and '1e' are not numbers yet.
const readNum = (s) => (/^\s*[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?\s*$/i.test(s) ? Number(s) : NaN);

export class Customize {
  constructor(box, openButton, { sceneNow, toast, commenting }) {
    this.box = box;
    this.openButton = openButton;
    this.sceneNow = sceneNow;          // reads the scene now, not on its next 2 s look
    this.toast = toast;
    this.commenting = commenting;      // () => true once a mark locks the view: no changes then
    this.status = null;                // the server's last /customize.json
    this.at = 0;                       // when it came (ms), to count the render's seconds
    this.vals = null;                  // the values the panel shows
    this.bad = new Map();              // name → why its typed value can't be used
    this.rows = new Map();             // name → { p, row, set(v), reset, err }
    this.timer = null;                 // a render waiting for the values to rest
    this.sending = 0;                  // POSTs on their way
    this.posts = 0;                    // POSTs sent so far: a look sent before the last one is old news
    this.unsent = false;               // values changed here and not sent yet (live off, or the comments open)
    this.offline = false;              // the server stopped answering
    this.telling = false;
    this.live = true;                  // set per project and engine when the first status comes (take())
    this.liveFor = null;
    this.sig = '';                     // the parameters the controls were built for
    this.open = localStorage.getItem('cz-open') !== 'no';
    this.build();
    WIDE.addEventListener('change', () => this.layout());
    addEventListener('resize', () => this.layout());
    new ResizeObserver(() => this.layout()).observe(box);
    this.poll();
  }

  // ----- the frame: head, status, fields, foot -----
  build() {
    const b = this.box;
    this.chip = el('span', { className: 'chip' });
    // The chip says where the preview is; a screen reader hears it change, as it hears the words.
    this.chip.setAttribute('aria-live', 'polite');
    this.chip.setAttribute('aria-atomic', 'true');
    this.head = el('button', { id: 'cz-head', type: 'button' },
      el('span', { className: 'cz-name', textContent: 'Customize' }), this.chip, el('span', { className: 'cz-arrow' }));
    this.head.onclick = () => this.setOpen(!this.open);
    this.bar = el('div', { className: 'cz-progress', hidden: true }, el('span'));
    this.say = el('div', { id: 'cz-status', role: 'status' });
    this.say.setAttribute('aria-live', 'polite');
    this.fields = el('div', { id: 'cz-fields' });
    this.design = el('div', { className: 'cz-design' });
    this.liveBox = el('input', { type: 'checkbox', className: 'cz-switch', id: 'cz-live', checked: this.live });
    this.liveBox.setAttribute('role', 'switch');
    this.liveBox.onchange = () => this.setLive(this.liveBox.checked);
    this.liveRow = el('label', { className: 'cz-liverow', htmlFor: 'cz-live',
      title: 'On: the model updates a moment after each change. Off: it updates when you press Update.' },
    this.liveBox, el('span', { textContent: 'Update live' }));
    this.set = el('fieldset', { id: 'cz-set' }, this.liveRow, this.fields, this.design);
    this.update = el('button', { type: 'button', textContent: 'Update', title: 'Render the model with these values (Enter in a box does it too)' });
    this.update.onclick = () => this.send();
    this.resetAll = el('button', { className: 'plain', type: 'button', textContent: 'Reset all',
      title: 'Every value back to the one the model was built with' });
    this.resetAll.onclick = () => this.change(this.status.baseline, SLIDE_WAIT, true);
    this.tell = el('button', { className: 'plain', type: 'button', textContent: 'Tell my agent',
      title: 'Send these values to your agent now, as a note' });
    this.tell.onclick = () => this.tellAgent();
    this.foot = el('div', { id: 'cz-foot' }, this.update, this.resetAll, this.tell);
    this.body = el('div', { id: 'cz-body' }, this.say, this.set);
    this.grip = this.makeGrip();
    b.append(this.grip, this.head, this.bar, this.body, this.foot);
    this.openButton.onclick = () => this.setOpen(true);
    addEventListener('keydown', (e) => {
      // Escape stops a render, unless it's closing something else (the comments, a list).
      if (e.key === 'Escape' && !document.body.classList.contains('commenting') && ['rendering', 'busy'].includes(this.status?.state)
          && !e.target.closest('select')) this.cancel();
    });
  }

  // The marks were saved, discarded or undone: values held back by them go out now.
  resume() {
    if (this.unsent && this.live) this.send(); else this.show();
  }

  setLive(on) {
    this.live = on;
    localStorage.setItem(this.mine('live'), on ? 'on' : 'off');
    // A change still resting goes out now (on) or waits for Update (off), never on its own timer.
    if (this.timer) { clearTimeout(this.timer); this.timer = null; this.unsent = true; }
    if (on && this.unsent) this.send();
    this.show();
  }

  // The browser-store key for one of the person's choices in this project.
  mine(name) { return `cz:${this.status?.project ?? ''}:${name}`; }

  setOpen(open) {
    this.open = open;
    localStorage.setItem('cz-open', open ? '' : 'no');
    this.layout();
    if (open && WIDE.matches) this.head.focus();
    // Closed from its head: the panel is gone, so the focus goes to the button that opens it again.
    else if (!open && WIDE.matches && (this.box.contains(document.activeElement) || document.activeElement === document.body)) this.openButton.focus();
  }

  // ----- the size: the person drags the panel's left edge (wide window) or the sheet's top (phone) -----
  // The size is kept in the browser for every project; a double-click on the edge puts the usual one back.
  limits(wide) {
    return wide ? [260, Math.max(260, Math.min(innerWidth - 300, Math.round(innerWidth * 0.7)))]
      : [140, Math.max(140, innerHeight - 160)];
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
    g.setAttribute('aria-label', 'Resize the Customizer');
    g.onpointerdown = (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      g.setPointerCapture(e.pointerId);
      const wide = WIDE.matches, r = this.box.getBoundingClientRect();
      const from = wide ? e.clientX : e.clientY, size = wide ? r.width : r.height;
      g.classList.add('dragging');
      document.body.classList.add('dragging-cz');
      g.onpointermove = (m) => this.resizeTo(size + from - (wide ? m.clientX : m.clientY));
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

  // Where the panel sits, and how much of the window the view gets.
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
    this.grip.title = wide ? 'Drag to make the panel wider or narrower. Double-click: the usual width.'
      : 'Drag to make the sheet taller or shorter. Double-click: the usual height.';
    this.box.hidden = !shown || (wide && !this.open);
    this.openButton.hidden = !shown || !wide || this.open;
    this.box.classList.toggle('folded', !this.open);
    this.head.setAttribute('aria-expanded', String(this.open));
    this.head.title = this.open ? 'Hide the Customizer' : 'Show the Customizer';
    const root = document.documentElement.style;
    root.setProperty('--cz-side', shown && wide && this.open ? `${this.box.offsetWidth}px` : '0px');
    root.setProperty('--cz-sheet', shown && !wide ? `${this.box.offsetHeight}px` : '0px');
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
        if (!r.ok) throw new Error(`the server said ${r.status}`);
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
      if (s && this.unsent && this.live && !this.sending && !this.timer && !this.error && !this.commenting()) this.send();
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
    const sig = JSON.stringify([s.params, s.baseline, s.why]);
    if (sig !== this.sig) {
      // New parameters (the design changed): the controls again, with the server's values.
      this.sig = sig;
      const mine = this.unsent ? this.vals : null;
      this.vals = s.values ? { ...s.values } : null;
      if (mine && this.vals) {
        // Edits not sent yet (live off) stay, where the parameter still takes them.
        for (const p of s.params ?? []) if (p.name in mine && !wrong(p, mine[p.name])) this.vals[p.name] = mine[p.name];
        this.unsent = !sameVals(this.vals, s.values);
      } else this.unsent = false;
      this.bad.clear();
      this.fill();
    } else if (!this.timer && !this.sending && !this.unsent && !this.bad.size && s.values && !sameVals(s.values, this.vals)) {
      // Another page changed them, or the server kept them across a reload of this one.
      this.vals = { ...s.values };
      for (const [k, r] of this.rows) r.set(this.vals[k]);
    }
    this.show();
    this.layout();
  }

  async post(path, body) {
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const answer = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(answer.error ?? `the server said ${r.status}`);
    return answer;
  }

  // The values changed in the panel: a render once they rest for `wait` ms (0: now).
  change(values, wait, all = false) {
    this.vals = all ? { ...values } : { ...this.vals, ...values };
    this.error = '';
    if (all) { this.bad.clear(); for (const [k, r] of this.rows) { r.set(this.vals[k]); r.mark(''); } }
    clearTimeout(this.timer);
    this.timer = null;
    if (this.bad.size) { this.show(); return; }       // a box says what's wrong; nothing renders (D4)
    if (!this.live) { this.unsent = true; this.show(); return; }    // waits for Update (D8)
    this.timer = setTimeout(() => this.send(), wait);
    this.show();
  }

  async send() {
    clearTimeout(this.timer);
    this.timer = null;
    if (this.bad.size || this.commenting()) { this.unsent = !this.bad.size; this.show(); return; }
    this.sending++;
    this.posts++;
    this.unsent = false;
    this.show();
    // One POST at a time, in order: each takes the values as they are when it goes, so the last one
    // the server gets is the newest.
    const go = async () => {
      try {
        this.take(await this.post('customize', { values: this.vals }));
        this.error = '';
      } catch (e) {
        // Not taken: the values still wait to go out (the next change, or Update, sends them).
        this.unsent = true;
        if (e instanceof TypeError) { this.offline = true; this.error = ''; }   // no answer at all
        else this.error = `The values were not sent: ${e.message}`;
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
    this.tell.disabled = true;
    try {
      const a = await this.post('customize/tell', {});
      this.toast(`Sent to your agent: ${a.saved}.`);
    } catch (e) {
      this.toast(`Not sent: ${e.message}`);
    } finally { this.telling = false; this.show(); }
  }

  // ----- the controls -----
  fill() {
    const s = this.status;
    this.rows.clear();
    this.fields.replaceChildren();
    this.design.textContent = s.design ? `${s.kind === 'fusion' ? 'Fusion' : 'OpenSCAD'} · ${s.design}` : '';
    this.design.title = s.design ? 'The design these values go into. The file itself never changes.' : '';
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
    this.foot.hidden = !params.length;
  }

  // A block's head says how many of its values differ from the built ones, so a folded change shows.
  counts() {
    for (const { body, count } of this.groups?.values() ?? []) {
      const n = body.querySelectorAll('.cz-row.changed').length;
      count.textContent = n ? `${n} changed` : '';
    }
  }

  row(p) {
    const id = `czp-${p.name}`;      // czp-: never one of the panel's own ids (cz-head, cz-set…)
    const label = el('label', { htmlFor: id, textContent: p.label || p.name, title: `${p.name}${p.help ? ` — ${p.help}` : ''}` });
    const reset = el('button', { type: 'button', className: 'cz-reset1', textContent: '↺' });
    reset.setAttribute('aria-label', `${p.label} back to the built value`);
    const err = el('div', { className: 'cz-err', id: `${id}-err`, hidden: true });
    const help = p.help && p.help !== p.label ? el('div', { className: 'cz-help', id: `${id}-help`, textContent: p.help }) : null;
    // A value the person can't set here: a row OpenSCAD leaves out (kind "problem"), or one with no
    // value of its own (a formula in Fusion). It shows, with why, and is never sent.
    const fixed = p.kind === 'problem' || (p.value == null && this.status.baseline?.[p.name] == null);
    // The built value outside what the design allows: the design's own, so it doesn't stop a render;
    // the row says so.
    const baseWhy = !fixed && this.status.baseline && p.name in this.status.baseline ? wrong(p, this.status.baseline[p.name]) : '';
    const why = [p.problem || (fixed && p.kind !== 'problem' ? 'Set by the design (a formula): can\'t be changed here.' : ''),
      baseWhy ? `The built value ${this.text(this.status.baseline[p.name])} isn't ${baseWhy}: your agent may fix the design.` : '']
      .filter(Boolean).join(' ');
    const problem = why ? el('div', { className: 'cz-problem', id: `${id}-problem`, textContent: why }) : null;
    const ctl = el('div', { className: 'cz-ctl' });
    const dot = el('span', { className: 'cz-dot', title: 'Changed: not the value the model was built with' });
    dot.setAttribute('role', 'img');
    dot.setAttribute('aria-label', 'changed');
    const top = el('div', { className: 'cz-top' }, label, dot, reset);
    const row = el('div', { className: 'cz-row' }, top, ctl, help, problem, err);
    const r = { p, row, err };
    r.mark = (why) => {
      if (why) this.bad.set(p.name, why); else this.bad.delete(p.name);
      err.textContent = why ? `Needs ${why}. Not rendered.` : '';
      err.hidden = !why;
      row.classList.toggle('wrong', !!why);
      for (const i of ctl.querySelectorAll('input:not([type=range])')) i.setAttribute('aria-invalid', String(!!why));
    };
    const base = () => this.status.baseline[p.name];
    r.changed = () => { row.classList.toggle('changed', !!this.vals && !same(this.vals[p.name], base())); this.counts(); };
    reset.title = `Back to ${this.text(base())}, the value the model was built with`;
    reset.onclick = () => { r.mark(''); r.set(base()); this.change({ [p.name]: base() }, 0); };
    // Each kind: its inputs, set(v) to show a value, and the events that send one.
    const word = (w) => p.options?.find((o) => String(o.value).toLowerCase() === w);
    const kind = fixed ? 'fixed' : p.kind === 'choice' && p.switch && word('yes') && word('no') ? 'switch' : p.kind;
    if (fixed) reset.hidden = true;
    const edit = (v, wait) => { r.mark(wrong(p, v)); this.change({ [p.name]: v }, wait); };
    if (kind === 'number') {
      const box = el('input', { id, type: 'text', inputMode: 'decimal', className: 'cz-num', autocomplete: 'off' });
      const ranged = isNum(p.low) && isNum(p.high) && p.high > p.low;
      const slider = ranged ? el('input', { type: 'range', min: p.low, max: p.high, step: p.step || 'any', tabIndex: -1 }) : null;
      if (slider) { slider.setAttribute('aria-hidden', 'true'); ctl.append(slider); }
      // No range: − and + step it, as OpenSCAD's own Customizer does (D3).
      const nudge = (sign, big) => {
        const now = readNum(box.value);
        if (!isNum(now)) return;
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
      if (slider) slider.oninput = () => { const v = Number(slider.value); box.value = say(v); edit(v, SLIDE_WAIT); };
      box.oninput = () => { const v = readNum(box.value); if (slider && isNum(v)) slider.value = v; edit(v, TYPE_WAIT); };
      box.onkeydown = (e) => {
        if (e.key === 'Enter') { const v = readNum(box.value); r.mark(wrong(p, v)); if (!this.bad.size) this.send(); }
        if ((e.key === 'ArrowUp' || e.key === 'ArrowDown') && isNum(readNum(box.value))) {
          e.preventDefault();
          nudge(e.key === 'ArrowUp' ? 1 : -1, e.shiftKey);
        }
      };
      box.onblur = () => {
        const v = readNum(box.value);
        if (!wrong(p, v)) { box.value = say(v); if (this.timer) this.send(); }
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
        b.onkeydown = (e) => { if (e.key === 'Enter') { r.mark(wrong(p, read())); if (!this.bad.size) this.send(); } };
        b.onblur = () => { if (!wrong(p, read()) && this.timer) this.send(); };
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
      box.onkeydown = (e) => { if (e.key === 'Enter' && !this.bad.size) this.send(); };
      box.onblur = () => { if (this.timer && !this.bad.size) this.send(); };
    } else if (kind === 'fixed') {
      ctl.append(el('span', { className: 'cz-fixed', textContent: p.value == null ? '—' : this.text(p.value) }));
      r.set = () => {};
    } else {
      ctl.append(el('span', { className: 'cz-help', textContent: `Can't be set here (${p.kind}).` }));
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
    this.rows.set(p.name, r);
    return r;
  }

  text(v) {
    if (isNum(v)) return say(v);
    if (Array.isArray(v)) return `[${v.map(say).join(', ')}]`;
    return typeof v === 'string' ? `"${v}"` : String(v);
  }

  // ----- the status: the chip in the head, the bar, the words under it -----
  show() {
    const s = this.status;
    if (!s) return;
    const commenting = this.commenting();
    this.set.disabled = commenting;
    const changed = this.vals && s.baseline ? Object.keys(s.baseline).filter((k) => !same(this.vals[k], s.baseline[k])) : [];
    for (const r of this.rows.values()) r.changed();
    this.resetAll.disabled = commenting || !changed.length;
    this.tell.disabled = commenting || this.telling;
    this.liveBox.checked = this.live;
    this.update.hidden = this.live;
    this.update.disabled = commenting || !s.available || this.bad.size > 0;
    const rendering = ['rendering', 'stopping'].includes(s.state);
    const waiting = !!this.timer || this.sending > 0 || this.unsent;
    const stale = waiting || this.bad.size > 0 || (s.values && s.shown && !sameVals(this.vals, s.shown));
    const secs = s.elapsed != null ? Math.round(s.elapsed + (performance.now() - this.at) / 1000) : 0;
    // A problem says what to do in a few words, and hovering it gives the detail. One the person can't
    // fix from here (files, scripts, a crash) is the agent's: the box says so, with a button to send it.
    let chip, tone, words = [], err = '', short = '', detail = '', agent = false;
    if (this.offline) {
      chip = 'Server stopped'; tone = 'warn';
      words.push(`The viewer's server has stopped, and with it ${s.kind === 'fusion' ? 'any preview in Fusion' : 'any render'}. Start it again and this panel picks up where it was${this.unsent ? (this.live ? ': your values go out then' : ': press Update then to render your values') : ''}.`);
    } else if (!s.available) {
      chip = 'Needs your agent'; tone = 'warn'; detail = err = s.why; agent = true;
      short = s.short || 'Fix the Customizer';
    } else if (s.state === 'busy') {
      chip = 'Waiting'; tone = 'busy';
      words.push(`${s.busy_why[0].toUpperCase()}${s.busy_why.slice(1)}.`);
    } else if (rendering) {
      // A Fusion render says where it really is: still in the runner's queue, or building, with the
      // step the build log names now. A request Fusion doesn't take soon is named as the likely cause.
      const st = s.stage;
      const stuck = st?.step === 'queued' && st.for >= QUEUE_WARN;
      chip = s.state === 'stopping' ? 'Stopping…' : st?.step === 'queued' ? `Waiting for Fusion… ${secs} s`
        : st?.step === 'building' ? `Building in Fusion… ${secs} s`
        : s.kind === 'fusion' ? `Sending to Fusion… ${secs} s` : `Rendering… ${secs} s`;
      tone = stuck ? 'warn' : 'busy';
      if (s.state === 'stopping' && s.busy_why) words.push(`${s.busy_why[0].toUpperCase()}${s.busy_why.slice(1)}.`);
      if (stuck) words.push(`Fusion hasn't taken this preview after ${Math.round(st.for)} s. Is Fusion open with the CadApprenticeRunner add-in running (Utilities > Add-Ins)?`);
      else if (st?.step === 'building' && st.now) words.push(`Now: ${st.now}`);
    } else if (s.queued && !this.unsent) {
      chip = 'Sending…'; tone = 'busy';
    } else if (this.bad.size) {
      chip = 'Not updated yet'; tone = 'warn';
      words.push(`Fix the value${this.bad.size > 1 ? 's' : ''} marked in red: nothing renders until then.`);
    } else if (waiting) {
      chip = 'Not updated yet'; tone = 'warn';
      if (this.unsent && !this.sending) words.push(this.live ? 'These values render once the marks are saved or discarded.' : 'Press Update to render these values.');
    } else if (s.last && !s.last.ok && stale) {
      agent = !s.last.cancelled && !s.last.you;
      chip = s.last.cancelled ? 'Stopped' : agent ? 'Needs your agent' : s.last.short || 'Render failed';
      tone = s.last.cancelled ? 'warn' : 'bad';
      err = s.last.cancelled ? '' : s.last.error;
      short = s.last.cancelled ? '' : s.last.short || (agent ? 'Fix the preview' : '');
      detail = err;
      words.push(s.last.cancelled ? 'Stopped. The model on screen is from the last values that rendered.'
        : `The model on screen is from the last values that rendered.${agent ? '' : ' Change a value to try again.'}`);
    } else if (stale) {
      chip = 'Not updated yet'; tone = 'warn';
    } else if (s.previewing) {
      chip = s.last?.seconds != null ? `Preview · ${s.last.seconds} s` : 'Preview'; tone = 'on';
      // A step over its time limit doesn't stop a preview; the agent can make it faster.
      const slow = s.last?.slow || [];
      if (slow.length) {
        agent = true; short = 'A step is slow in Fusion';
        detail = err = `the preview built, but ${slow.length === 1 ? 'a step' : `${slow.length} steps`} took longer than ${slow.length === 1 ? 'its' : 'their'} time limit: ${slow.join('; ')}`;
      }
    } else {
      chip = 'Built values'; tone = '';
    }
    if (commenting) words = ['Save or discard your marks to change values.'];
    const urge = this.unsent && !this.bad.size;
    this.update.classList.toggle('primary', urge);
    this.update.classList.toggle('plain', !urge);
    if (this.error || this.readError) { err = this.error || `The panel can't read the Customizer's state: ${this.readError}`; short = ''; agent = false; }
    for (const c of [this.chip, this.openButton.querySelector('.chip')]) {
      c.textContent = chip;
      c.className = `chip ${tone}`;
      c.title = detail ? `${detail[0].toUpperCase()}${detail.slice(1)}` : '';
    }
    this.bar.hidden = !(rendering || s.state === 'busy');
    this.bar.classList.toggle('waiting', s.state === 'busy');
    const kids = [];
    const full = err ? `${err[0].toUpperCase()}${err.slice(1)}` : '';
    if (err && agent) {
      const send = el('button', { type: 'button', className: 'plain', textContent: 'Tell my agent',
        title: 'Leave this for your agent as a note in the project' });
      send.onclick = () => this.tellAgent();
      send.disabled = this.telling || commenting;
      kids.push(el('div', { className: 'cz-error agent', title: full },
        el('span', {}, el('strong', { textContent: 'Tell your agent: ' }), `${short}.`), send));
    } else if (err) {
      kids.push(el('div', { className: 'cz-error', title: full }, ...(short ? [el('strong', { textContent: `${short}. ` })] : []), full));
    }
    if (words.length) kids.push(el('p', { textContent: words.join(' ') }));
    if (rendering || s.state === 'busy') {
      const stop = el('button', { type: 'button', className: 'plain', textContent: 'Cancel', title: 'Stop this render (Esc)' });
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
