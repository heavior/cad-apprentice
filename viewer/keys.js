// The viewer's keys, written once for the Mac and the PC. A key is written like 'Mod+Shift+V':
// Mod is ⌘ on a Mac and Ctrl on a PC, as in OpenSCAD. Each key is OpenSCAD's for the same thing,
// Fusion's where OpenSCAD has none, or our own where neither has one (README § Keys).

const platform = navigator.userAgentData?.platform || navigator.platform || '';
export const MAC = /mac|iphone|ipad/i.test(platform);

// The keys: each one is what its button does.
export const KEYS = {
  fit: 'Mod+Shift+V',       // OpenSCAD: View All
  iso: 'Mod+0',             // OpenSCAD: Diagonal
  top: 'Mod+4', bottom: 'Mod+5', left: 'Mod+6', right: 'Mod+7', front: 'Mod+8', back: 'Mod+9',
  update: 'F5',             // OpenSCAD: Preview
  stop: 'Escape',           // Fusion: Esc stops a command
  measure: 'D',             // OpenSCAD: Measure Distance
  section: 'S',             // neither has one
  undo: 'Mod+Z',
};

const MAC_ORDER = ['Ctrl', 'Alt', 'Shift', 'Mod'];     // the Mac's own order: ⌃⌥⇧⌘
const PC_ORDER = ['Mod', 'Ctrl', 'Alt', 'Shift'];      // a PC's: Ctrl+Alt+Shift+key
const MAC_SIGNS = { Ctrl: '⌃', Alt: '⌥', Shift: '⇧', Mod: '⌘' };
const WORDS = { Escape: 'Esc', Delete: 'Delete', Enter: 'Enter' };

const parse = (spec) => {
  const bits = spec.split('+');
  const key = bits.pop();
  return { key, mods: new Set(bits) };
};

// How the key reads on this computer: ⇧⌘V on a Mac, Ctrl+Shift+V on a PC.
export function keyName(spec) {
  const { key, mods } = parse(spec);
  const name = WORDS[key] ?? key;
  if (MAC) return MAC_ORDER.filter((m) => mods.has(m)).map((m) => MAC_SIGNS[m]).join('') + name;
  return [...PC_ORDER.filter((m) => mods.has(m)).map((m) => (m === 'Mod' ? 'Ctrl' : m)), name].join('+');
}

// A tooltip with its key at the end: "Fit all visible parts in view (⇧⌘V)".
export const tip = (text, spec) => (spec ? `${text} (${keyName(spec)})` : text);

// Whether a key press is this key, with exactly these modifiers. A letter goes by what it types, so ⌘Z is
// where a French or German keyboard has its Z; digits, and letters on a keyboard that types no Latin
// ones, by the key's place (e.code). Option changes what a letter types too: then its place counts.
export function isKey(e, spec) {
  const { key, mods } = parse(spec);
  const cmd = MAC ? e.metaKey : e.ctrlKey;
  const ctrl = MAC ? e.ctrlKey : false;          // on a PC Ctrl is Mod
  if (cmd !== mods.has('Mod') || e.shiftKey !== mods.has('Shift') || e.altKey !== mods.has('Alt')) return false;
  if (ctrl !== mods.has('Ctrl') || (!MAC && e.metaKey)) return false;
  if (/^[A-Z]$/.test(key)) return /^[a-z]$/i.test(e.key) && !e.altKey ? e.key.toUpperCase() === key : e.code === `Key${key}`;
  if (/^[0-9]$/.test(key)) return e.code === `Digit${key}` || e.code === `Numpad${key}`;
  return e.key === key;
}

// Buttons written in the page with data-tip="…" data-key="fit" get their title, key included.
export function fillTips(root = document) {
  for (const b of root.querySelectorAll('[data-tip]')) b.title = tip(b.dataset.tip, KEYS[b.dataset.key]);
}
