// The two files the viewer gets from jsDelivr, each pinned to one version and its hash, and the one
// way to get them: this computer's offline copy if there is one, else jsDelivr; either way the bytes
// must match the hash below before anything uses them. viewer/README.md, "Online libraries",
// lists them; "Running offline" sets up the offline copies.
//
// A plain script, not a module: the STEP worker loads it with importScripts (occt-import-js.js is
// a plain script, so the worker can't be a module) and the page with import. It sets self.cadPins.
// To use your own build of a file, change its hash here (and put the file in the offline folder).
(() => {
  const CDN = 'https://cdn.jsdelivr.net/npm/';
  const ASK = "Ask your agent to set up cad-apprentice for offline use, or follow 'Running offline' in viewer/README.md.";
  const files = {
    step: {
      name: 'the STEP reader (occt-import-js.wasm)',
      path: 'occt-import-js@0.0.23/dist/occt-import-js.wasm',
      integrity: 'sha256-MzkfydlOpchppnGEiL8KmkZCIrrJvcdk3+FpDO8oGVI=',
    },
    mouse: {
      name: 'the 3D mouse library (3dconnexion.module.min.js)',
      path: '@3dconnexion/3dconnexionjs@0.8.1/build/3dconnexion.module.min.js',
      integrity: 'sha384-fucYUeT/sXWMzTgvIhE6NLyMIXB3o/bVydgwey99iuwQmSsO5PQHBHXbm/7QaPy8',
    },
  };

  const ALGO = { sha256: 'SHA-256', sha384: 'SHA-384', sha512: 'SHA-512' };
  const base64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf)));
  async function matches(bytes, pin) {
    const [algo, want] = pin.integrity.split(/-(.*)/s);
    return base64(await crypto.subtle.digest(ALGO[algo], bytes)) === want;
  }

  // The file's bytes, as an ArrayBuffer. Throws an Error whose message names the file and says what
  // to do; it starts in lower case, to follow "Can't open x.step: ". An offline copy with other
  // bytes is an error: whoever put it there wants that copy, so it doesn't quietly fall back to jsDelivr.
  async function get(pin) {
    // The viewer's server says whether it has an offline copy, so a missing one is no 404 in the
    // console. A server that can't say (an older one) is asked for the copy itself, as before.
    const has = await fetch(`vendor-has/${pin.path}`, { cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : null)).catch(() => null);
    const local = has?.has === false ? null
      : await fetch(`vendor/${pin.path}`, { cache: 'no-store' }).catch(() => null);
    if (local?.ok) {
      let bytes = null;
      try {
        if (self.crypto?.subtle) {
          const b = await local.arrayBuffer();
          if (await matches(b, pin)) bytes = b;
        } else {
          // No crypto.subtle (it's there on 127.0.0.1 and localhost): the browser checks a second
          // read, and that read's bytes are the ones used.
          const r = await fetch(local.url, { cache: 'no-store', integrity: pin.integrity });
          if (r.ok) bytes = await r.arrayBuffer();
        }
      } catch { bytes = null; }
      if (bytes) return bytes;
      throw new Error(`the offline copy of ${pin.name} doesn't match the kit's hash. ${ASK}`);
    }
    // integrity: the browser refuses bytes that don't match. Nothing of the person's goes with it.
    const r = await fetch(CDN + pin.path, { integrity: pin.integrity, credentials: 'omit', referrerPolicy: 'no-referrer' })
      .catch(() => null);
    const bytes = r?.ok ? await r.arrayBuffer().catch(() => null) : null;
    if (bytes) return bytes;
    throw new Error(`couldn't get ${pin.name} from jsDelivr. ${ASK}`);
  }

  self.cadPins = Object.freeze({ CDN, ASK, files: Object.freeze(files), get });
})();
