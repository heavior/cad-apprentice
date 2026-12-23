// The 3D page and the project page in one tab, both kept loaded: a switch only shows one and hides the
// other, so the parts, the camera, the scroll and a text half typed are as they were left. The page the
// tab opened with (the host) stays, and each other one loads once, at the first switch to it, in a frame
// over the whole window. The address, the title, Back and Forward go with the page shown, so a reload or a
// link to it opens that one. A hidden page keeps its size and goes on taking the agent's changes.
//
// Each page imports this and says its title with pages.title(). A plain link to another of PAGES switches;
// a click that asks for a new tab or window opens one, as on any link.

import { isKey } from './keys.js';

const PAGES = ['/', '/research', '/design'];
const plain = (path) => (path === '/index.html' ? '/' : path);
const here = plain(location.pathname);

// The host's own `pages` when this page is in one of its frames, else null. An app's preview pane shows
// the viewer in a frame of its own: that one is not ours, and frameElement is null for another site's.
const host = window.frameElement?.dataset.page ? window.parent.pages : null;

const frames = new Map();            // the host's: path → its frame
let at = here;                       // the host's: the page shown
let pushed = null;                   // the host's: the page the last step in the history was made for
let own = document.title;
const onShow = [], onFail = [];
let waiting = [];                    // for the next time this page is shown
const FIELD = 'textarea, input, select';
let typing = null;                   // this page's field that had the keys when it was left
let pressed = null;                  // the one that had them when a link was pressed: the press takes them from it
document.addEventListener('pointerdown', (e) => {
  const had = document.activeElement;
  pressed = e.target.closest?.('a[href]') && had?.matches(FIELD) ? had : null;
}, true);

function show(path) {
  if (path === at) return;
  leave();
  at = path;
  if (path !== here && !frames.has(path)) frames.set(path, load(path));
  // Hidden with visibility, not display: a frame with no size would refit the 3D view and lose the scroll.
  document.body.style.visibility = path === here ? '' : 'hidden';
  // No second scrollbar beside the frame's; its room stays, so the page's lines don't break anew.
  const root = document.documentElement;
  if (path === here) root.style.overflow = root.style.paddingRight = '';
  else if (!root.style.overflow) {
    root.style.paddingRight = `${innerWidth - root.clientWidth}px`;
    root.style.overflow = 'hidden';
  }
  for (const [p, f] of frames) f.style.visibility = p === path ? 'visible' : 'hidden';
  retitle();
  focus();
  if (path === here) pages.showing(); else frames.get(path).contentWindow.pages?.showing();
}

// The page shown is about to be hidden. An open question is answered with Cancel: a dialog out of sight
// would take every click and key from the page over it.
function leave() {
  let doc = document;
  if (at !== here) try { doc = frames.get(at).contentDocument; } catch { doc = null; }
  for (const d of doc?.querySelectorAll('dialog[open]') ?? [])
    if (d.dispatchEvent(new Event('cancel', { cancelable: true }))) d.close();
  if (at === here) pages.leaving(); else try { frames.get(at).contentWindow.pages?.leaving(); } catch { /* still loading */ }
}

function load(path) {
  const f = document.createElement('iframe');
  f.dataset.page = path;
  f.title = path === '/' ? '3D model' : 'Project';
  f.src = path;
  f.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;border:0;background:#fff;z-index:2147483647';
  f.addEventListener('load', () => {
    let ours = false, answered = true;
    try { ours = f.contentWindow.pages?.here === path; } catch { answered = false; }   // the browser's own error page
    if (ours) { if (at === path) { retitle(); focus(); } return; }
    f.remove();
    frames.delete(path);
    if (at !== path) return;
    // An error, or the server sent another page (no model any more): open it as a plain link would.
    if (answered) { location.assign(path); return; }
    // No server: this page stays, with all it holds, and says so. The step the switch made in the history goes.
    if (pushed === path) history.back(); else history.replaceState(null, '', here);
    pushed = null;
    show(here);
    for (const g of onFail) g();
  });
  document.documentElement.append(f);     // not in the body: the project page rebuilds it (research.js, refresh)
  return f;
}

// The keys go to the page shown.
function focus() {
  if (at !== here) { frames.get(at).contentWindow.focus(); return; }
  if (document.activeElement?.dataset?.page) document.activeElement.blur();
  window.focus();
}

function retitle() {
  let t = own;
  if (at !== here) try { t = frames.get(at).contentDocument.title || own; } catch { /* still loading */ }
  if (document.title !== t) document.title = t;
}

function go(path) {
  if (path === at) return;
  history.pushState(null, '', path);
  pushed = path;
  show(path);
}

export const pages = window.pages = {
  here,
  // The page the person sees: a hidden one takes no input, a 3D mouse's included.
  get shown() { return (host ? host.at : at) === here; },
  get at() { return at; },
  go: host ? host.go : go,
  retitle,
  title(text) {
    own = text;
    if (!host) { retitle(); return; }
    document.title = text;
    host.retitle();
  },
  onShow(f) { onShow.push(f); },
  // Runs f now, or when this page is shown next: a message's time starts when the person can read it.
  whenShown(f) { if (pages.shown) f(); else waiting.push(f); },
  onFail(f) { onFail.push(f); },
  leaving() {
    const had = document.activeElement;
    typing = had?.matches(FIELD) ? had : pressed;
    pressed = null;
  },
  showing() {
    if (typing?.isConnected) typing.focus({ preventScroll: true });
    typing = null;
    const now = waiting;
    waiting = [];
    for (const f of [...onShow, ...now]) f();
  },
};

if (!host) addEventListener('popstate', () => {
  const path = plain(location.pathname);
  pushed = null;
  if (PAGES.includes(path)) show(path);
});

document.addEventListener('click', (e) => {
  if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  const a = e.target.closest?.('a[href]');
  if (!a || a.hasAttribute('download') || (a.target && a.target !== '_self')) return;
  const to = new URL(a.href);
  const path = plain(to.pathname), same = to.origin === location.origin;
  if (same && path === here && to.hash) {                  // a place on this page: the tab's address names it too
    if (host) window.parent.history.replaceState(null, '', to.pathname + to.search + to.hash);
    return;
  }
  if (same && PAGES.includes(path) && !to.hash) { e.preventDefault(); pages.go(path); return; }
  if (host) { e.preventDefault(); window.parent.location.assign(a.href); }   // elsewhere: the tab goes, not the frame
});

// In a frame the browser would print the host around it.
if (host) document.addEventListener('keydown', (e) => {
  if (isKey(e, 'Mod+P')) { e.preventDefault(); window.print(); }
});
