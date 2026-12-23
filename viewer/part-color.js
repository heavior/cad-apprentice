// A part's color, picked from its square in the parts list. The browser's own color picker opens on the
// part's color, the part changes as the person moves in it, and the server keeps the choice in the
// project's view-style.json (POST /color), so it is there after a reload, for the agent too.
//
// A pick lies over the scene's color until a scene asked for after its save comes in (settle). From then
// on the file says the color, so a later change by the agent shows.
import { httpWhy } from './words.js';

const ANSWER_IN = 10_000;              // ms a save may take: the next one waits for it

const WAIT = 300;                      // ms after the last move in the picker until it is saved

export class PartColors {
  // paint(key): draws the part kept under that path again, with the pick this has for it or with none.
  constructor({ paint, toast }) {
    this.paint = paint;
    this.toast = toast;
    // A part's path in view-style.json → its pick: value, the color to keep (null: none of its own), and
    // look, { color, vcol } as a leaf has them; n, its last save's number; done, the last one that worked.
    this.picks = new Map();
    this.page = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
    this.n = 0;
    addEventListener('pagehide', () => this.send(true));
  }

  look(key) { return this.picks.get(key)?.look; }

  // Opens the picker over the square. One input per opening, tied to its part: a late event of the last
  // one can't color this one. It isn't in the list, which is drawn again while the picker is open.
  open(leaf, square) {
    const key = leaf.key;
    const start = { color: leaf.color, vcol: leaf.vcol };
    const pick = this.picks.get(key);
    const own = pick ? pick.value !== null : leaf.styled;
    this.input?.remove();
    const input = this.input = Object.assign(document.createElement('input'), { type: 'color', className: 'color-pick', tabIndex: -1 });
    input.setAttribute('aria-hidden', 'true');
    const first = input.value = `#${start.color.toString(16).padStart(6, '0')}`;
    const at = square.getBoundingClientRect();
    Object.assign(input.style, { left: `${at.left}px`, top: `${at.top}px`, width: `${at.width}px`, height: `${at.height}px` });
    let last = first;
    input.oninput = () => {
      if (input !== this.input || input.value === last) return;
      last = input.value;
      // Back at the color it had: the part has no color of its own again, unless it had one before. A
      // STEP file's part gets the file's own colors back.
      if (last === first) this.set(key, own ? first : null, start);
      else this.set(key, last, { color: parseInt(last.slice(1), 16), vcol: false });
    };
    input.onchange = () => { input.oninput(); this.send(); };    // the picker closed
    document.body.append(input);
    input.click();
  }

  set(key, value, look) {
    if (!this.picks.has(key)) this.picks.set(key, { n: 0, done: null });
    Object.assign(this.picks.get(key), { value, look, waiting: true });
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.send(), WAIT);
    this.paint(key);
  }

  // Saves what waits, one at a time; leaving: all at once, since the page is going away.
  async send(leaving = false) {
    clearTimeout(this.timer);
    const next = () => [...this.picks].find(([, p]) => p.waiting);
    if (leaving) { while (next()) this.save(...next()); return; }
    if (this.sending) return;
    this.sending = true;
    try { while (next()) await this.save(...next()); } finally { this.sending = false; }
  }

  async save(key, pick) {
    const { value, look } = pick;
    const n = pick.n = ++this.n;       // the server drops a save older than the last one it took
    pick.waiting = false;
    let why = null;
    try {
      const r = await fetch('color', { method: 'POST', keepalive: true, signal: AbortSignal.timeout(ANSWER_IN), headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: key, color: value, page: this.page, n }) });
      if (!r.ok) why = (await r.json().catch(() => ({}))).error ?? httpWhy(r.status);
    } catch { why = 'the viewer stopped'; }
    if (why === null) {
      if (!(pick.done?.n > n)) pick.done = { n, value, look, at: performance.now() };
      return;
    }
    this.toast(`Couldn't save the color: ${why}`);
    if (pick.waiting || pick.n !== n) return;      // a newer one is on its way
    // Back to the last color that was saved, or to the project's.
    if (pick.done) Object.assign(pick, { n: pick.done.n, value: pick.done.value, look: pick.done.look });
    else this.picks.delete(key);
    this.paint(key);
  }

  // The scene on the page is now one asked for at `asked`: the picks saved before that are in it.
  settle(asked) {
    for (const [key, p] of this.picks) {
      if (p.waiting || p.done?.n !== p.n || p.done.at >= asked) continue;
      this.picks.delete(key);
      this.paint(key);
    }
  }
}
