// The 3D mouse (SpaceMouse), with nothing to click: 3Dconnexion's own library, 3DconnexionJS, talks to
// the driver's local server, and the driver then moves the view with the speeds and buttons set in
// 3Dconnexion's settings. The page checks for the driver by itself and connects when it answers.
// A dot in the toolbar shows how it stands; clicking it says what to do. The dot shows only once the
// driver answers: someone with no 3D mouse driver never hears about one.
//
// The library file isn't in the kit: 3Dconnexion's license doesn't let us pass it on. Once the driver
// answers, and only then, the page gets it through pins.js: this computer's offline copy if there is
// one, else jsDelivr, its hash checked either way. It tries once per page load; if it can't, the dot
// shows "!" and says what to do, and the page works without a 3D mouse.
import * as THREE from 'three';
import './pins.js';
import { pages } from './pages.js';

const DRIVER_URL = 'https://127.51.68.120:8181/3dconnexion/nlproxy';
// The driver's server version this was tested with: NLServer 1.5.1, from 3DxWare 10 for macOS 10.8.14.
// An older driver can't answer at all once its own certificate expires (10.8.3's ran out 2026-01-20).
const DRIVER_TESTED = '1.5.1';
const DRIVERS_PAGE = 'https://3dconnexion.com/us/drivers/';
const FAST = 5000, SLOW = 30000;          // how often to look for the driver: first minute, then after

const olderThan = (v, ref) => {           // compares the leading numbers: '1.4.4.19984' < '1.5.1'
  const a = String(v).match(/\d+/g)?.map(Number) ?? [], b = ref.split('.').map(Number);
  for (let i = 0; i < b.length; i++) if ((a[i] ?? 0) !== b[i]) return (a[i] ?? 0) < b[i];
  return false;
};
const numbers = (v) => String(v).match(/^\d+(?:\.\d+)*/)?.[0] ?? String(v);   // '1.5.1.BUILD_DATECODE' → '1.5.1'
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const link = (href, text) => `<a href="${href}" target="_blank" rel="noopener">${text}</a>`;

// What the 3Dconnexion library asks the page for and tells it (3DconnexionJS.pdf, § 3.11), on its own
// so tests can move the view the way the library does without a 3D mouse.
export function makeNavModel(view) {
  const hit = { from: new THREE.Vector3(), dir: new THREE.Vector3(0, 0, -1) };
  let pointer = new THREE.Vector2();
  view.canvas.addEventListener('pointermove', (e) => {
    const r = view.canvas.getBoundingClientRect();
    pointer = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  });
  const box = () => view.visibleBox();
  let seen = null, seenHalf = null;                  // the view as the library last read or set it

  // Section view's "Move the plane": the plane goes where the model would have gone on the screen,
  // and the view stays. The turn is about the plane's own middle, and of what's left of the step, the pan,
  // it takes the part along its normal. The library thinks the view moved, so both are taken in the
  // axes of its view and used in ours.
  function movePlane(from, to, about) {
    const p0 = new THREE.Vector3(), q0 = new THREE.Quaternion(), p1 = new THREE.Vector3(), q1 = new THREE.Quaternion(), one = new THREE.Vector3();
    from.decompose(p0, q0, one);
    to.decompose(p1, q1, one);
    const turned = p0.sub(about).applyQuaternion(q1.clone().multiply(q0.clone().invert())).add(about);
    const pan = p1.sub(turned).applyQuaternion(q1.clone().invert());
    const turn = q0.invert().multiply(q1), cam = view.camera.quaternion;       // in the view's own axes
    const n = view.cut.normal;
    view.cut.push(-pan.x * n.dot(view.right()) - pan.y * n.dot(view.up()));
    if (turn.angleTo(new THREE.Quaternion()) > 1e-6) view.cut.turn(cam.clone().multiply(turn.invert()).multiply(cam.clone().invert()));
  }

  // Matrices are 4×4, column major, as three.js keeps them; the view matrix is the camera's place and turn in the world.
  const navModel = {
    // Z up, the front view looks along +Y. The front view's pose, and the world in the library's
    // axes (x right, y up, z out of the screen).
    getCoordinateSystem: () => [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1],
    getFrontView: () => [1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1],
    getUnitsToMeters: () => 0.001,                     // mm
    getConstructionPlane: () => [0, 0, 1, 0],
    getFloorPlane: () => null,
    getPerspective: () => false,
    getViewRotatable: () => true,
    getViewMatrix() { view.camera.updateMatrixWorld(); seen = view.camera.matrixWorld.clone(); return Array.from(seen.elements); },
    // The middle of the view goes on the camera's line of sight, level with the middle of the
    // shown parts. In this flat (orthographic) view, moving along the line of sight changes nothing
    // on screen, so any such move the library makes is dropped. Kept, it piled up: the middle of the
    // view drifted far behind or in front of the model, the camera's depth range grew until the
    // grid and hidden faces drew through the parts, and the next turn swung the model off screen.
    // The library reads the view once, when a move starts, and then sends where it has taken that
    // view. A view changed by the viewer in the middle of a move (a fit from the parts list, a key,
    // the cube) would be thrown back. So each matrix counts only as a step from the one before it.
    setViewMatrix(m) {
      const dist = view.distance();
      const now = new THREE.Matrix4().compose(      // the view as it is: the camera's place is only set each frame
        view.target.clone().addScaledVector(view.back(), dist), view.camera.quaternion, new THREE.Vector3(1, 1, 1));
      const to = new THREE.Matrix4().fromArray(m);
      const from = (seen ?? now).clone(), step = to.clone().multiply(from.clone().invert());
      seen = to;
      if (!pages.shown || !view.free(true)) return;   // behind the project page, or a picture with marks: the view stays put
      const about = view.pivot?.clone() ?? (box().isEmpty() ? view.target.clone() : box().getCenter(new THREE.Vector3()));
      if (view.cut?.holds) return movePlane(from, to, about);
      const p0 = new THREE.Vector3().setFromMatrixPosition(now), q0 = view.camera.quaternion.clone();
      const pos = new THREE.Vector3();
      step.multiply(now).decompose(pos, view.camera.quaternion, new THREE.Vector3());
      const turn = view.camera.quaternion.clone().multiply(q0.invert());
      if (view.keepZUp) view.level();                  // each frame, so Z never leaves the top
      const b = box(), mid = b.isEmpty() ? view.target.clone() : b.getCenter(new THREE.Vector3());
      const fwd = view.back().negate();
      // Where the middle goes with the turn alone, before it's put level with the parts: a cutting
      // plane that stays on the screen counts from there.
      const drift = pos.clone().sub(about).sub(p0.sub(about).applyQuaternion(turn)).dot(fwd);
      const held = pos.clone().addScaledVector(fwd, dist - drift);
      view.target.copy(pos).addScaledVector(fwd, mid.sub(pos).dot(fwd));
      view.cut?.slide(held, view.target);
      view.camera.position.copy(view.target).addScaledVector(view.back(), dist);   // ready for the next ask
      view.camera.updateMatrixWorld();
    },
    getViewExtents() {
      const a = view.width / view.height, h = seenHalf = view.half, far = view.camera.far;
      return [-h * a, -h, -far, h * a, h, far];
    },
    setViewExtents(e) {                               // a zoom: also a step from the last size, as above
      const h = (e[4] - e[1]) / 2, was = seenHalf ?? view.half;
      if (!(h > 0 && Number.isFinite(h))) return;
      seenHalf = h;
      if (!pages.shown || !view.free(true)) return;
      if (view.cut?.mode === 'unlocked') { view.cut.zoom(Math.log(was / h)); return; }   // "Move the plane" or not
      view.half = THREE.MathUtils.clamp(view.half * h / was, 0.05, 1e7);   // the wheel's limits
    },
    getModelExtents() { const b = box(); return [...b.min.toArray(), ...b.max.toArray()]; },
    getPivotPosition: () => (view.pivot ?? box().getCenter(new THREE.Vector3())).toArray(),
    setPivotPosition(p) { view.pivot = new THREE.Vector3().fromArray(p); },
    setPivotVisible() {},
    getPointerPosition() {
      view.camera.updateMatrixWorld();
      return new THREE.Vector3(pointer.x, pointer.y, 0).unproject(view.camera).toArray();
    },
    // The driver's hit test, for its automatic pivot: the nearest point on a shown part along a ray.
    setLookFrom(p) { hit.from.fromArray(p); },
    setLookDirection(d) { hit.dir.fromArray(d).normalize(); },
    setLookAperture() {},
    setSelectionOnly() {},
    getLookAt() {
      view.raycaster.set(hit.from, hit.dir);
      const h = view.cut?.on ? view.cut.first(view.raycaster, view.solids()) : view.raycaster.intersectObjects(view.solids(), false)[0];
      return h ? h.point.toArray() : null;
    },
    getSelectionEmpty: () => true,
    onStartMotion() { view.stopLook(); },
    onStopMotion() {},
    setTransaction() {},
  };
  return navModel;
}

export function startSpaceMouse(view, dot, pop) {
  // lib: undefined until the driver answers, then 'loading', then the library's class or null;
  // libError: why it couldn't be had.
  const s = { lib: undefined, libError: '', driver: null, api: null, ready: false, connecting: false, error: '',
    since: performance.now(), timer: 0, html: '', told: null };
  const box = dot.parentElement;     // the dot and its "3D mouse" label
  const navModel = makeNavModel(view);
  // The last 300 things the library set, for a look in the console (viewer.nav.log) when the view
  // moves wrong: there is no way to replay a real 3D mouse.
  navModel.log = [];
  for (const k of Object.keys(navModel)) {
    if (!k.startsWith('set') || typeof navModel[k] !== 'function') continue;
    const f = navModel[k];
    navModel[k] = function (...a) {
      navModel.log.push([Math.round(performance.now()), k, JSON.parse(JSON.stringify(a))]);
      if (navModel.log.length > 300) navModel.log.shift();
      return f.apply(this, a);
    };
  }

  // The connection's own callbacks. The library has no way to drop a connection, so one given up
  // on (no answer in 10 s) may still call later: it's ignored once it isn't the current one.
  function client(ref) {             // ref.it: the library object, once made
    const mine = () => s.api === ref.it;
    return Object.assign(Object.create(navModel), {
      // The whole page counts as the view, so the mouse keeps working after a click in a panel.
      onConnect() { if (mine()) ref.it.create3dmouse(window, 'cad-apprentice viewer'); },
      on3dmouseCreated() { if (mine()) { s.connecting = false; s.ready = true; s.error = ''; show(); } },
      onDisconnect(reason) {
        if (!mine()) return;
        // Most often the driver quit or restarted: the next look finds it again, or finds none.
        console.info('3D mouse: the driver closed the connection:', reason ?? 'no reason given');
        Object.assign(s, { connecting: false, ready: false, api: null, error: '', since: performance.now() });
        show();
        later();
      },
    });
  }

  // What to tell the person: one thing to do, first. Version numbers and reasons go to the console.
  function state() {
    if (s.ready) return 'ok';
    if (s.driver?.hung) return s.driver.waiting ? 'fixing' : 'hung';   // the agent has first go (serve.py)
    if (!s.driver?.ok) return 'none';              // no driver (yet): say nothing
    if (s.libError) return 'bad';
    if (s.error) return s.driver.version && olderThan(s.driver.version, DRIVER_TESTED) ? 'old' : 'stuck';
    return 'wait';
  }

  const get = link(DRIVERS_PAGE, 'Download the latest');
  // A driver that is running but not answering: on a Mac its server can be restarted alone, with no reboot.
  const mac = /Mac/i.test(navigator.userAgentData?.platform || navigator.platform || '');
  const HUNG = mac
    ? '<b>Restart the 3Dconnexion driver.</b> It is running but not answering.' +
      '<br><br>Ask your agent, or paste this in Terminal:' +
      '<br><code>killall 3DxNLServer; sleep 1; open -a /Applications/3Dconnexion/3DxNLServer/3DxNLServer.app</code>' +
      '<br>The 3D mouse connects again in a few seconds. If that does not help, restart your computer.'
    : '<b>Restart your computer.</b> The 3Dconnexion driver is running but not answering.';
  const SAY = {   // state: dot colour, its tip, the popup's line
    ok: ['ok', '3D mouse: ready', ['ok', '<b>Ready.</b> Push or twist the 3D mouse to move the view.']],
    old: ['warn', '3D mouse: update its driver', ['fix', `<b>Your 3Dconnexion driver is out of date.</b> ${get}.`]],
    stuck: ['warn', '3D mouse: driver not responding', ['fix', '<b>Restart your computer.</b> The 3Dconnexion driver is on but not responding.']],
    hung: ['warn', '3D mouse: driver not responding', ['fix', HUNG]],
    fixing: ['warn', '3D mouse: driver not responding', ['', '<b>The 3Dconnexion driver is running but not answering.</b> Your agent has been told and may restart it. If nothing changes in a few minutes, this message will say what to do.']],
    wait: ['wait', '3D mouse: connecting…', ['', 'Connecting to your 3D mouse…']],
  };

  function show() {
    const st = state();
    box.hidden = st === 'none';
    if (st === 'none') { pop.hidden = true; return; }
    // The library that couldn't be had: "!", and the message, which names the file and says what to do.
    const said = s.libError.charAt(0).toUpperCase() + s.libError.slice(1);
    const [cls, title, [c, h]] = st === 'bad' ? ['bad', said, ['fix', esc(said)]] : SAY[st];
    dot.className = `dot ${cls}`;
    box.title = title;
    const html = `<p class="${c}">${h}</p>`;
    if (html !== s.html) pop.innerHTML = s.html = html;
    // An old driver has a sure fix, and a hung one has had its time with the agent: its note opens
    // unasked, once per project and driver version (or hang).
    // The server keeps what was told, notes/.told.json.
    const once = st === 'old' ? s.driver.version : st === 'hung' ? s.driver.since : null;
    const key = `3dmouse-${st}`;
    if (once && s.told && s.told[key] !== once) {
      s.told[key] = once;
      fetch('told', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ [key]: once }) })
        .catch(() => {});
      pop.hidden = false;
    }
  }

  // Looks for the driver every few seconds. The library can't say if a 3D mouse is plugged in (the
  // driver connects without one), so a running driver counts as one.
  async function probe() {
    if (s.ready) { show(); return later(); }
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 2500);
    try {
      const r = await fetch(DRIVER_URL, { signal: ctl.signal, cache: 'no-store' });
      s.driver = { ok: true, version: (await r.json()).version };
    } catch {
      try {   // the driver sends no CORS header, so a readable request can fail even when it answers
        await fetch(DRIVER_URL, { mode: 'no-cors', signal: ctl.signal, cache: 'no-store' });
        s.driver = { ok: true };
      } catch { s.driver = { ok: false }; }
    } finally { clearTimeout(timer); }
    if (!s.driver.ok) {   // off, or on and not answering? Only the viewer's server, on this computer, can tell.
      try {
        const r = await fetch('driver-state', { cache: 'no-store' });
        const d = await r.json();
        if (d.state === 'hung') s.driver = { ok: false, hung: true, waiting: !!d.waiting, since: d.since };
      } catch { /* no answer: it counts as off */ }
    }
    if (s.driver.version) console.info('3D mouse: driver version', numbers(s.driver.version), '(tested with', DRIVER_TESTED + ')');
    if (s.driver.ok && s.lib === undefined) loadLib();
    if (s.driver.ok && typeof s.lib === 'function' && !s.api) connect();
    show();
    later();
  }

  function later() {
    clearTimeout(s.timer);
    s.timer = setTimeout(probe, s.ready || performance.now() - s.since < 60000 ? FAST : SLOW);
  }

  function connect() {
    s.connecting = true;           // an earlier error stays on show until a connection works
    const ref = {};
    const api = ref.it = s.api = new s.lib(client(ref));
    if (!api.connect()) { s.api = null; s.connecting = false; s.error = 'the library could not start a connection'; return; }
    setTimeout(() => {              // no answer in 10 s: let the next check try again
      if (s.api === api && !s.ready) { s.api = null; s.connecting = false; s.error = 'no connection in 10 s'; console.info('3D mouse:', s.error); show(); }
    }, 10000);
  }

  box.addEventListener('click', (e) => {     // the dot or its label opens and closes the popup
    if (!pop.contains(e.target)) pop.hidden = !pop.hidden;
  });
  document.addEventListener('pointerdown', (e) => { if (!pop.hidden && !box.contains(e.target)) pop.hidden = true; });

  show();
  fetch('told.json', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null))
    .then((told) => { s.told = told; show(); }, () => {});   // no answer: nothing opens unasked
  probe();
  return navModel;

  // Once per page load. The bytes are checked against pins.js before they run; the module has no
  // imports of its own, so it runs from a Blob URL, dropped as soon as it's read.
  async function loadLib() {
    s.lib = 'loading';
    const pin = self.cadPins.files.mouse;
    try {
      const bytes = await self.cadPins.get(pin);
      const url = URL.createObjectURL(new Blob([bytes], { type: 'text/javascript' }));
      let lib;
      try {
        lib = (await import(url))._3Dconnexion;
      } catch (e) {
        throw new Error(`${pin.name} didn't start (${e.message}). ${self.cadPins.ASK}`);
      } finally { URL.revokeObjectURL(url); }
      if (typeof lib !== 'function') throw new Error(`${pin.name} didn't start. ${self.cadPins.ASK}`);
      s.lib = lib;
    } catch (e) {
      s.lib = null;
      s.libError = e.message;
      console.info('3D mouse:', e.message);
    }
    if (s.lib && s.driver?.ok && !s.api) connect();
    show();
  }
}
