// Words more than one part of the page says, kept in one place so they can't drift apart.

// While a comment has marks, the view can't move: the marks point at what's in it.
export const VIEW_LOCKED = 'Save or discard your marks to move the view';

// While a comment has marks, the parameters can't change: the marks point at the model as it is.
export const MEASURE_LOCKED = 'Save or discard your comment to measure';
export const VALUES_LOCKED = 'Save or discard your marks to customize the model';
export const SECTION_LOCKED = 'Save or discard your marks to change the cut';

// The picture went on the clipboard, or didn't.
export const NO_CLIPBOARD = 'This window may not let the page use the clipboard.';

// Words a file can hold: without half letters (a cut emoji) and control characters, which break an SVG
// and can't be written as UTF-8.
export const clean = (s) => String(s).replace(/\p{Cs}/gu, '').replace(/[\0-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]/g, '');

// The viewer's server gave no answer: it stopped, or the note didn't get through in time.
export const NO_ANSWER = "the viewer's server doesn't answer";

// The kit's viewer code changed under a running server; both pages say it in their banner.
export const SERVER_OLD = 'The viewer was updated while it ran. Ask your agent to restart it, then reload this page.';

// Why a request failed, from its HTTP status, for when the server's answer says nothing itself.
export function httpWhy(status) {
  return { 403: "only this viewer's own pages may do that", 404: 'not found', 405: 'not allowed', 408: 'the upload stopped partway',
    413: 'too big to send', 415: 'the page sent the wrong kind of data' }[status] ?? `error ${status}`;
}

// Names people read. A design's parts have names for code, "wheel_cover_fr"; the page shows "Front right
// wheel cover". Only what's shown changes: the part keeps its own name in the files and the notes.
const CAPS = /^(3d|ac|dc|diy|gps|hdmi|io|lcd|led|nfc|oled|pcb|rc|rgb|sd|usb)(s?)$/;
const SIDES = { l: 'left', r: 'right' };
const CORNERS = { fl: 'front left', fr: 'front right', rl: 'rear left', rr: 'rear right' };
// A name with spaces, or that starts with a capital, was written for people: it stays, less its underscores.
const forCode = (s) => /^[a-z0-9][A-Za-z0-9_-]*$/.test(s) && /[a-z]/.test(s);
const tokens = (s) => s.replace(/([a-z]{2,})([A-Z][a-z])/g, '$1_$2').split(/[_-]+/).filter(Boolean);
const spoken = (words) => {
  const s = words.map((x) => x.replace(/^[A-Z][a-z]+$/, (y) => y.toLowerCase())
    .replace(CAPS, (_, a, b) => a.toUpperCase() + b).replace(/^m(?=\d+(x\d+)?$)/, 'M')).join(' ');
  return s[0].toUpperCase() + s.slice(1);
};

// The names of one level of the list, for people. labels: the ones the agent wrote, which win.
// "_r" is "right" only beside a twin with "_l", and "_fr" is "front right" only beside another corner:
// on its own a letter can mean anything. Two parts that would read the same keep their own names.
export function humanNames(names, labels = []) {
  const split = names.map((n) => {
    const [, base, twin] = /^(.*?)( \(\d+\))?$/s.exec(n);
    return forCode(base) ? { words: tokens(base), twin: twin ?? '' } : null;
  });
  const ends = new Map();          // "wheel cover" → the last words that follow it here
  for (const s of split) {
    if (!s || s.words.length < 2) continue;
    const stem = s.words.slice(0, -1).join(' ');
    ends.set(stem, (ends.get(stem) ?? new Set()).add(s.words.at(-1)));
  }
  const out = split.map((s, i) => {
    if (labels[i]) return labels[i];
    if (!s) return /[^_ ]_+[^_ ]/.test(names[i]) && !names[i].includes(' ') ? names[i].replace(/_+/g, ' ').trim() : names[i];
    const stem = s.words.slice(0, -1), end = s.words.at(-1), beside = ends.get(stem.join(' '));
    const table = [SIDES, CORNERS].find((t) => Object.hasOwn(t, end) && Object.keys(t).filter((k) => beside?.has(k)).length > 1);
    return spoken(table ? [table[end], ...stem] : s.words) + s.twin;
  });
  const count = new Map();
  for (const o of out) count.set(o, (count.get(o) ?? 0) + 1);
  return out.map((o, i) => (count.get(o) > 1 && !labels[i] ? names[i] : o));
}
