// Sending a note to the agent, the same from every page: the 3D page, the 2D viewer and the note boxes.

import { httpWhy } from './words.js';

export const TOAST_FOR = 12000;        // ms the page says a note is saved

// Sends the note. Throws with the reason when it isn't saved.
export async function postNote(body) {
  const res = await fetch('/notes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const answer = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(answer.error ?? httpWhy(res.status));
}

// What the page says once it's saved. copied: its picture went on the clipboard as well.
export const saved = (copied = false) => `Note saved for your agent.${copied ? ' The picture is on the clipboard too.' : ''}`;
