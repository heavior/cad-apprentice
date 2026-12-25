// Section view's bar (README § Section view): along the bottom of the view on a wide window, in the
// sheet on a narrow one. section.js has the plane; this has its controls and their words.
import { KEYS, tip } from './keys.js';
import { SECTION_LOCKED } from './words.js';
import { WIDE } from './customize.js';

const $ = (id) => document.getElementById(id);
const GAP = 12;                    // px to the view's edges and to the cards beside the bar
const SLIDER = 100, SHORT = 50;    // px the slider gets at least, and on the narrowest view
const WIDEST = 860;                // px: a longer slider helps nobody
const PADLOCK = (d) => `<svg viewBox="0 0 16 16"><rect x="3" y="7" width="10" height="7" rx="1.5" fill="currentColor"/><path d="${d}" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>`;
const SHUT = `${PADLOCK('M5 7V5a3 3 0 0 1 6 0v2')}<span class="wl">Locked</span>`, OPEN = `${PADLOCK('M5 7V5a3 3 0 0 1 5.8-1')}<span class="wl">Lock</span>`;
const TIGHTER = ['tight', 'tighter', 'dots', 'tightest'];     // each drops more words, on a narrower view (index.html)
const SCALE = 222;                 // px, the scale's card at its longest (app.js): its length changes with the zoom
const ASK = 'Click the part you want to look inside';
const place10 = (v) => (v > 0 ? Math.floor(Math.log10(v)) : 0);
// A depth in mm, no longer than its box, with more decimals on a tiny model; and the step of its arrows.
const short = (v, span) => +v.toFixed(Math.abs(v) >= 1000 ? 0 : Math.abs(v) >= 100 ? 1 : Math.min(Math.max(2, 2 - place10(span)), 9));
const stepOf = (span) => (span >= 5 || !(span > 0) ? 0.5 : 10 ** (place10(span) - 1));

export class SectionBar {
  // dock(on): the bar went into the side panel's sheet, or left it. turned(on): Section view went on or off.
  // blocked(): a key was pressed on a control while a comment's marks hold the cut.
  constructor(section, view, { dock = () => {}, turned = () => {}, blocked = () => {} } = {}) {
    Object.assign(this, { section, view, dock, turned });
    this.box = $('secbar');
    this.button = $('t-section');
    this.was = false;                // on, when last shown
    this.asked = false;              // asking for a part, when last shown
    this.typing = false;
    let keyed = false;               // the last thing done to it came from the keyboard
    for (const e of [this.box, this.button]) {
      e.addEventListener('keydown', () => { keyed = true; }, true);
      e.addEventListener('pointerdown', () => { keyed = false; }, true);
    }
    const act = (fn) => (e) => { if (!view.locked) fn(e); else if (keyed) blocked(); this.show(); };
    this.button.onclick = act(() => section.toggle(keyed));
    $('sec-close').onclick = act(() => section.off());
    $('sec-lock').onclick = act(() => (section.mode === 'locked' ? section.unlock() : section.lock()));
    $('sec-flip').onclick = act(() => section.flip());
    $('sec-reset').onclick = act(() => section.reset(keyed));
    $('sec-slider').oninput = act((e) => section.setSlider(e.target.value / 1000));
    const depth = $('sec-depth');
    depth.oninput = () => { this.typing = !view.locked; this.show(); };
    depth.onchange = act(() => { this.typing = false; if (depth.value !== '') section.setDepth(Number(depth.value)); });
    depth.onkeydown = (e) => {       // Esc puts the plane's own number back
      if (e.key !== 'Escape' || !this.typing) return;
      e.preventDefault();
      this.typing = false;
      this.show();
    };
    depth.onblur = () => { this.typing = false; this.show(); };
    section.onShow = () => this.show();
    WIDE.addEventListener('change', () => this.place());
    const sized = new ResizeObserver(() => this.place());
    for (const id of ['stage', 'corner', 'cubebox', 'panel']) sized.observe($(id));
    this.show();
  }

  // The controls as the plane is.
  show() {
    const s = this.section, held = this.view.locked, locked = s.mode === 'locked', here = s.on || s.asking;
    this.button.disabled = !here && !s.ready;
    this.button.classList.toggle('on', here);
    this.button.classList.toggle('locked', held);
    this.button.setAttribute('aria-pressed', String(here));
    this.button.title = held ? SECTION_LOCKED : this.button.disabled ? 'Nothing to cut yet: no part has loaded' : tip(this.button.dataset.tip, KEYS.section);
    this.box.classList.toggle('locked', held);
    const lock = $('sec-lock');
    if (lock.dataset.locked !== String(locked)) { lock.dataset.locked = String(locked); lock.innerHTML = locked ? SHUT : OPEN; }
    lock.classList.toggle('on', locked);
    lock.setAttribute('aria-pressed', String(locked));
    const title = (e, words) => { e.title = held ? SECTION_LOCKED : words; };
    title(lock, locked ? 'Locked: the plane turns with the model. Click to unlock it' : 'Lock the plane to the model and save it');
    const slider = $('sec-slider'), depth = $('sec-depth');
    const none = !s.on ? '' : !s.anyShown ? 'Every part is hidden' : s.flat ? 'The model is flat this way: turn the plane to cut it' : '';
    slider.disabled = depth.disabled = !!none;
    slider.value = Math.round(s.slider * 1000);
    const mm = short(s.depth, s.span);        // below 0 or past the span: the plane is clear of the model
    if (!this.typing) depth.value = mm;
    slider.setAttribute('aria-valuetext', `${mm} mm`);
    depth.step = stepOf(s.span);
    for (const e of [slider, depth]) title(e, none || e.dataset.tip);
    $('sec-depth-l').title = slider.title;
    for (const id of ['sec-flip', 'sec-reset', 'sec-away']) title($(id), $(id).dataset.tip);
    title($('sec-close'), tip($('sec-close').dataset.tip, KEYS.section));
    for (const e of [this.button, ...this.box.querySelectorAll('button, input')]) {
      if (held) e.setAttribute('aria-disabled', 'true'); else e.removeAttribute('aria-disabled');
    }
    const gone = s.allGone;
    const moved = $('sec-away').hidden === gone || this.box.hidden === here || this.asked !== s.asking;
    $('sec-away').hidden = !gone;
    const focused = this.box.contains(document.activeElement);
    this.box.hidden = !here;
    this.box.classList.toggle('asking', s.asking);
    if (this.asked !== s.asking) $('sec-ask').textContent = s.asking ? ASK : '';      // new words: a screen reader says them
    if (focused && !here) this.button.focus();            // it was on a control that just went away
    else if (focused && s.asking && !this.asked) $('sec-close').focus();
    this.asked = s.asking;
    if (this.was !== s.on) { this.was = s.on; this.turned(s.on); }
    if (moved) this.place();
  }

  // Puts the bar in its place, and tells the plane what the panels cover.
  place() {
    this.arrange();
    this.section.covered = this.covered();
    this.view.dirty = true;
  }

  // How far the panels reach into the view from its sides, in px: each counts on the side where it takes the least, and
  // only when half the view is left.
  covered() {
    const at = $('stage').getBoundingClientRect(), free = { left: at.left, right: at.right, top: at.top, bottom: at.bottom };
    for (const id of ['secbar', 'panel', 'corner', 'cubebox']) {
      const c = $(id).getBoundingClientRect();
      if (!c.width || c.left >= free.right || c.right <= free.left || c.top >= free.bottom || c.bottom <= free.top) continue;
      const w = free.right - free.left, h = free.bottom - free.top;
      const [cut] = [['left', c.right, (c.right - free.left) / w, free.right - c.right > at.width / 2], ['right', c.left, (free.right - c.left) / w, c.left - free.left > at.width / 2],
        ['top', c.bottom, (c.bottom - free.top) / h, free.bottom - c.bottom > at.height / 2], ['bottom', c.top, (free.bottom - c.top) / h, c.top - free.top > at.height / 2]]
        .filter((v) => v[3]).sort((a, b) => a[2] - b[2]);
      if (cut) free[cut[0]] = cut[1];
    }
    return { left: free.left - at.left, right: at.right - free.right, top: free.top - at.top, bottom: at.bottom - free.bottom };
  }

  // Where the bar goes: between the tools and the view cube if one row fits there, else below them
  // both, which move up (--sec-low, index.html); on a narrow window, on top of the sheet. The zoom, and
  // what the bar says of the plane, don't move it: it keeps room for the longest scale and for its label.
  arrange() {
    const box = this.box, stage = $('stage'), root = document.documentElement.style, wide = WIDE.matches;
    const inSheet = !wide && !box.hidden;
    if (wide === box.classList.contains('part')) {
      const at = box.contains(document.activeElement) ? document.activeElement : null, body = box.querySelector('.s-body');
      box.classList.toggle('part', !wide);
      // The controls in the order they are drawn, for the Tab key.
      const moved = [$('sec-away'), $('sec-flip'), $('sec-reset')];
      if (wide) { stage.append(box); body.append(...moved); }
      else {
        box.removeAttribute('style');
        box.classList.remove(...TIGHTER);
        $('cz-grip').after(box);
        $('sec-close').before(...moved);
      }
      this.dock(inSheet);
      at?.focus({ preventScroll: true });                // moving an element takes the focus off it
    } else this.dock(inSheet);
    if (!wide || box.hidden) { root.removeProperty('--sec-top'); root.removeProperty('--sec-low'); return; }
    const at = stage.getBoundingClientRect(), corner = $('corner').getBoundingClientRect(), cube = $('cubebox').getBoundingClientRect();
    const left = Math.max(corner.right, corner.left + SCALE) - at.left + GAP, room = cube.left - at.left - GAP - left, all = at.width - 2 * GAP;
    const fits = (px, steps) => {
      box.classList.remove(...TIGHTER);
      for (const c of [null, ...steps]) { if (c) box.classList.add(c); if (this.need() <= px) return true; }
      return false;
    };
    const away = $('sec-away'), hidden = away.hidden;
    away.hidden = false;                   // while it asks, index.html keeps it out of sight
    const between = fits(room, ['tight', 'tighter', 'dots']);
    if (!between) fits(all, TIGHTER);
    const width = Math.min(Math.max(this.need(), this.asked ? 0 : Math.min(between ? room : all, WIDEST)), all);
    away.hidden = hidden;
    const from = between ? left + (room - width) / 2 : GAP + (all - width) / 2;
    Object.assign(box.style, { left: `${from}px`, width: `${width}px`, bottom: `${GAP}px` });
    const high = box.offsetHeight;
    root.setProperty('--sec-top', `${GAP + high + (between ? 0 : GAP + Math.max(corner.height, cube.height))}px`);      // the messages go above it all
    if (between) root.removeProperty('--sec-low'); else root.setProperty('--sec-low', `${high + GAP}px`);
  }

  // The width one row takes with the slider at its shortest.
  need() {
    const slider = this.box.classList.contains('tightest') ? SHORT : SLIDER, gap = parseFloat(getComputedStyle(this.box).columnGap) || 8;
    let w = 0, n = 0;
    for (const e of this.box.querySelectorAll('.s-head > *, .s-body > *')) {
      if (!e.offsetParent) continue;
      w += e.id === 'sec-slider' ? slider : e.offsetWidth;
      n++;
    }
    return Math.ceil(w + gap * (n - 1) + 18);     // its gaps, its sides and its border
  }
}
