// The notes badge (#unseen), on the 3D page and the research page: notes no agent has taken yet.
// Claude Code hears each note as it's saved; other agents (Codex, Gemini, Cursor…) take them only
// when they next look. A note left untaken for a while gets a badge with a sentence to send the
// agent: it names the kit's skill, in words, not a command. Once the notes are taken it says so and goes.
const $ = (id) => document.getElementById(id);
const POLL = 2000;                  // ms between looks at the notes
const SEEN_AFTER = 8;               // s a note may wait before the badge shows

export function startUnseen() {
  let unseenShown = false;
  $('unseen-btn').onclick = () => {
    const pop = $('unseen-pop');
    pop.hidden = !pop.hidden;
    $('unseen-btn').setAttribute('aria-expanded', String(!pop.hidden));
  };
  $('unseen-copy').onclick = () => {
    const b = $('unseen-copy');
    const cant = () => { b.textContent = 'Select it and copy'; };
    if (!navigator.clipboard) { cant(); return; }
    navigator.clipboard.writeText($('unseen-cmd').textContent).then(() => {
      b.textContent = 'Copied';
      setTimeout(() => { b.textContent = 'Copy'; }, 2000);
    }, cant);
  };

  async function notesStatus() {
    try {
      const r = await fetch('notes-status', { cache: 'no-store' });
      if (r.ok) showUnseen(await r.json());
    } catch { /* the viewer stopped: the banner says so */ }
    setTimeout(notesStatus, POLL);
  }

  function showUnseen(s) {
    const box = $('unseen');
    if (s.unseen > 0 && (unseenShown || s.oldest_s >= SEEN_AFTER)) {     // shown: keep the count true
      clearTimeout(box.timer);
      box.classList.remove('done');
      $('unseen-btn').textContent = s.unseen === 1 ? "1 note your agent hasn't seen" : `${s.unseen} notes your agent hasn't seen`;
      $('unseen-btn').disabled = false;
      $('unseen-cmd').textContent = s.prompt;
      box.hidden = false;
      unseenShown = true;
    } else if (s.unseen === 0 && unseenShown) {
      unseenShown = false;
      box.classList.add('done');
      $('unseen-btn').textContent = 'Your agent has them';
      $('unseen-btn').disabled = true;
      $('unseen-pop').hidden = true;
      $('unseen-btn').setAttribute('aria-expanded', 'false');
      box.timer = setTimeout(() => { box.hidden = true; box.classList.remove('done'); }, 3000);
    }
  }
  notesStatus();
}
