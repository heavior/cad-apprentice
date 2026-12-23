// A right-click menu: a small card at the pointer with one button per command, as Fusion's (R22).
// One at a time. It closes on a click outside, Esc, the wheel or a scroll outside it, the window losing focus or
// changing size, or a command. Its keys are heard first and go no further while it's open, so Esc
// closes only the menu, not Measure's picks or the comment tool.

import { MAC } from './keys.js';

let open = null;          // { el, done } while a menu is open

// items: [{ label, run, icon }], the icon an SVG's text or none. Nothing opens for none.
export function openMenu(x, y, items) {
  closeMenu();
  if (!items.length) return;
  const el = document.createElement('div');
  el.className = 'menu card';
  el.setAttribute('role', 'menu');
  el.tabIndex = -1;
  el.oncontextmenu = (e) => e.preventDefault();       // not the browser's own menu over this one
  // After an arrow key, the item under a pointer that hasn't moved isn't lit: the keys scroll a tall
  // menu under it, and the browser then tells of the pointer entering whatever item came under it.
  // Where the mouse is isn't known until it says so; a pixel's wobble isn't a move.
  let keyed = false, at = null;
  const moved = (e) => {
    if (e.pointerType === 'touch') return;
    if (keyed && at) {      // measured from where it was at the key, so a slow glide adds up to a move
      if (Math.abs(e.clientX - at.x) <= 1 && Math.abs(e.clientY - at.y) <= 1) return;
      keyed = false;                                               // it moved: the item under it is lit
      const t = document.elementFromPoint(e.clientX, e.clientY)?.closest('button');
      if (t && el.contains(t)) t.focus({ preventScroll: true });
    }
    at = { x: e.clientX, y: e.clientY };
  };
  const icons = items.some((it) => it.icon);          // then every label starts in line, icon or not
  for (const it of items) {
    const b = document.createElement('button');
    b.setAttribute('role', 'menuitem');
    b.tabIndex = -1;
    if (icons) {
      const pic = document.createElement('span');
      pic.className = 'pic';
      pic.setAttribute('aria-hidden', 'true');
      pic.innerHTML = it.icon ?? '';
      b.append(pic);
    }
    b.append(it.label);
    b.onclick = () => { closeMenu(); it.run(); };
    b.onpointerenter = (e) => { moved(e); if (!keyed) b.focus({ preventScroll: true }); };
    b.onpointerleave = (e) => { moved(e); if (!keyed) el.focus({ preventScroll: true }); };   // one item lit at a time: the focused one
    el.append(b);
  }
  document.body.append(el);
  // Below and right of the pointer, kept 8 px inside the window; near an edge it goes the other way.
  // In a window shorter than the menu its top stays in the window and the menu scrolls (the style's
  // max-height).
  const { width: w, height: h } = el.getBoundingClientRect();
  const clamp = (v, a, b) => Math.max(Math.min(v, b), a);
  el.style.left = `${clamp(x + w <= innerWidth - 8 ? x : x - w, 8, innerWidth - w - 8)}px`;
  el.style.top = `${clamp(y + h <= innerHeight - 8 ? y : y - h, 8, innerHeight - h - 8)}px`;
  const was = document.activeElement;
  el.focus({ preventScroll: true });

  // A click outside only closes it, as Fusion's and the Mac's menus: the press and its click go no
  // further. A right-click elsewhere closes it and opens that place's menu.
  const outside = (e) => {
    if (el.contains(e.target)) return;
    closeMenu();
    if (e.button !== 0 || (MAC && e.ctrlKey)) return;      // on a Mac a Ctrl-click is a right-click
    e.preventDefault();
    e.stopImmediatePropagation();
    // Its click, and a double-click it starts (one fits the view to a part), go nowhere either.
    const swallow = (c) => { c.preventDefault(); c.stopImmediatePropagation(); };
    const stop = () => {
      removeEventListener('pointerup', stop, true);
      removeEventListener('pointercancel', stop, true);
      setTimeout(() => removeEventListener('click', swallow, true));
      setTimeout(() => removeEventListener('dblclick', swallow, true), 500);
    };
    addEventListener('click', swallow, true);
    addEventListener('dblclick', swallow, true);
    addEventListener('pointerup', stop, true);
    addEventListener('pointercancel', stop, true);
  };
  const keys = (e) => {
    // A function key or a shortcut closes the menu and does what it does (F5 updates the Customizer's view).
    if (/^F\d+$/.test(e.key) || ((e.metaKey || e.ctrlKey) && e.key !== 'Meta' && e.key !== 'Control')) { closeMenu(); return; }
    e.stopImmediatePropagation();
    const all = [...el.querySelectorAll('button')], i = all.indexOf(document.activeElement);
    if (e.key === 'Escape' || e.key === 'Tab') { e.preventDefault(); closeMenu(); return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const n = e.key === 'ArrowDown' ? (i + 1) % all.length : (i <= 0 ? all.length : i) - 1;
      keyed = true;
      all[n].focus({ preventScroll: true });
      all[n].scrollIntoView({ block: 'nearest' });     // in a menu taller than the window, which scrolls
      return;
    }
    if ((e.key === 'Enter' || e.key === ' ') && i < 0) { e.preventDefault(); all[0].click(); }
  };
  const shut = () => closeMenu();
  const wheeled = (e) => { if (el.contains(e.target)) keyed = false; else closeMenu(); };   // the wheel scrolls a tall menu
  const scrolled = (e) => { if (!el.contains(e.target)) closeMenu(); };
  addEventListener('pointerdown', outside, true);
  addEventListener('pointermove', moved, true);
  addEventListener('keydown', keys, true);
  addEventListener('wheel', wheeled, { capture: true, passive: true });
  addEventListener('scroll', scrolled, true);
  addEventListener('blur', shut);
  addEventListener('resize', shut);
  open = {
    el,
    done: () => {
      removeEventListener('pointerdown', outside, true);
      removeEventListener('pointermove', moved, true);
      removeEventListener('keydown', keys, true);
      removeEventListener('wheel', wheeled, { capture: true });
      removeEventListener('scroll', scrolled, true);
      removeEventListener('blur', shut);
      removeEventListener('resize', shut);
      if (el.contains(document.activeElement)) (was?.isConnected ? was : document.body).focus?.({ preventScroll: true });
      el.remove();
    },
  };
}

export function closeMenu() {
  const m = open;
  open = null;
  m?.done();
}

export const menuOpen = () => !!open;
