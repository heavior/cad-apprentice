// Sending a note to the agent, the same from every page: the 3D page, the 2D viewer and the note boxes.

import { NO_ANSWER, clean, httpWhy } from './words.js';

export const TOAST_FOR = 12000;        // ms the page says a note is saved

const WAIT = 30000;                    // ms the server may take to answer
// Words without what a file can't hold; the picture has none and is long.
const words = (key, v) => (typeof v === 'string' && key !== 'png' ? clean(v) : v);

// Sends the note. Throws with the reason when it isn't saved.
export async function postNote(body) {
  let res;
  try {
    res = await fetch('/notes', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body, words), signal: AbortSignal.timeout(WAIT) });
  } catch { throw new Error(NO_ANSWER); }
  const answer = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(answer.error ?? httpWhy(res.status));
}

// What the page says once it's saved. copied: its picture went on the clipboard as well.
export const saved = (copied = false) => `Note saved for your agent.${copied ? ' The picture is on the clipboard too.' : ''}`;
