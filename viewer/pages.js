// The 3D page and the project page in one tab, both kept loaded: a switch only shows one and hides the
// other, so the parts, the camera, the scroll and a text half typed are as they were left. The page the
// tab opened with (the host) stays, and each other one loads once, at the first switch to it, in a frame
// over the whole window. The address, the title, Back and Forward go with the page shown, so a reload or a
// link to it opens that one. A hidden page keeps its size and goes on taking the agent's changes.
//
// Each page imports this and says its title with pages.title(). A plain link to another of PAGES switches;
// a click that asks for a new tab or window opens one, as on any link.

const PAGES = ['/', '/research', '/design'];
const plain = (path) => (path === '/index.html' ? '/' : path);
const here = plain(location.pathname);

// The host's own `pages` when this page is in one of its frames, else null. An app's preview pane shows
// the viewer in a frame of its own: that one is not ours, and frameElement is null for another site's.
const host = window.frameElement?.dataset.page ? window.parent.pages : null;

const frames = new Map();            // the host's: path → its frame
let at = here;                       // the host's: the page shown
let own = document.title;
const onShow = [];

function show(path) {
  if (path === at) return;
  at = path;
  if (path !== here && !frames.has(path)) frames.set(path, load(path));
  // Hidden with visibility, not display: a frame with no size would refit the 3D view and lose the scroll.
  document.body.style.visibility = path === here ? '' : 'hidden';
  document.documentElement.style.overflow = path === here ? '' : 'hidden';   // no second scrollbar beside the frame's
  for (const [p, f] of frames) f.style.visibility = p === path ? 'visible' : 'hidden';
  retitle();
  focus();
  if (path === here) pages.showing(); else frames.get(path).contentWindow.pages?.showing();
}

function load(path) {
  const f = document.createElement('iframe');
  f.dataset.page = path;
  f.title = path === '/' ? '3D model' : 'Project';
  f.src = path;
  f.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;border:0;background:#fff;z-index:2147483647';
  f.addEventListener('load', () => {
    let ours = false;
    try { ours = f.contentWindow.pages?.here === path; } catch { /* the browser's own error page */ }
    if (ours) { if (at === path) { retitle(); focus(); } return; }
    // An error, or the server sent another page (no model any more): open it as a plain link would.
    f.remove();
    frames.delete(path);
    if (at === path) location.assign(path);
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
  showing() { for (const f of onShow) f(); },
};

if (!host) addEventListener('popstate', () => {
  const path = plain(location.pathname);
  if (PAGES.includes(path)) show(path);
});

document.addEventListener('click', (e) => {
  if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  const a = e.target.closest?.('a[href]');
  if (!a || a.hasAttribute('download') || (a.target && a.target !== '_self')) return;
  const to = new URL(a.href);
  const path = plain(to.pathname), same = to.origin === location.origin;
  if (same && path === here && to.hash) return;           // a place on this page
  if (same && PAGES.includes(path) && !to.hash) { e.preventDefault(); pages.go(path); return; }
  if (host) { e.preventDefault(); window.parent.location.assign(a.href); }   // elsewhere: the tab goes, not the frame
});

// In a frame the browser would print the host around it.
if (host) document.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'p') { e.preventDefault(); window.print(); }
});
