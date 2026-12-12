#!/usr/bin/env python3
"""Pictures of a project, taken in the viewer: the parts as the viewer draws them, on white, cropped
tight, no panels, cube, buttons or grid. Works on any project serve.py can show (view.json, or the
STLs and STEPs in stl/).

    pictures.py PROJECT OUTDIR [--views iso,front,top,side] [--prefix NAME] [--long 2000]
    pictures.py PROJECT OUTDIR --eye X,Y,Z --at X,Y,Z --name NAME [--size 1600x1200] [--fov 40]
    pictures.py PROJECT OUTDIR --shots shots.json

Views of the whole model (iso, iso_back, front, back, side, left, top, bottom) are orthographic and
fit the shown parts: the picture takes the model's own shape, --long px on its long side. The flat
ones (all but the two iso views) get a scale bar under the picture: in an orthographic view one mm
is the same number of pixels everywhere, so the bar is true for anything facing the camera.
A close-up looks from an eye point at a target point (mm) with a perspective camera, --fov degrees
from the picture's top to its bottom, no scale bar (lengths shrink with distance).

--shots takes a JSON list of shots, all in one browser:
    {"name": "tower", "eye": [x, y, z], "at": [x, y, z], "size": [1200, 1800], "fov": 40,
     "show": ["towers"], "hide": ["cables"], "edges": true, "crop": true}
    {"name": "bridge_iso", "view": "iso", "long": 2400, "edges": false}
"view" may also be a direction [x, y, z] from the model toward the camera. "show" keeps only those
parts (a group's name keeps the group), "hide" hides parts. "edges" (default on) draws the parts'
sharp edges as dark lines, as the viewer does; "crop" (default on) crops to the model plus a margin.

Needs playwright and its Chromium (headless, WebGL in software):
    uv run --no-project -q --with playwright==1.61.0 python viewer/pictures.py ...
    uv run --no-project -q --with playwright==1.61.0 playwright install chromium   (once)
Other tools call take(), which runs this file that way when playwright isn't importable, and says
why when it can't (no uv, no Chromium). Writes only the PNGs in OUTDIR; the project is not changed.
"""
import argparse
import base64
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLAYWRIGHT = 'playwright==1.61.0'
ARGS = ['--enable-unsafe-swiftshader', '--use-angle=swiftshader']
DRIVER = 'https://127.51.68.120:8181/**'       # the 3D mouse driver's address: never asked
# From the model toward the camera, Z up. front looks from -Y, side from +X: OpenSCAD's views.
VIEWS = {'iso': (1, -1, 1), 'iso_back': (-1, 1, 1), 'front': (0, -1, 0), 'back': (0, 1, 0),
         'side': (1, 0, 0), 'left': (-1, 0, 0), 'top': (0, 0, 1), 'bottom': (0, 0, -1)}
FLAT = ('front', 'back', 'side', 'left', 'top', 'bottom')
LONG = 2000            # px on the long side of a whole-model view
SIZE = (1600, 1200)    # px of a close-up
FOV = 40               # degrees, top to bottom, of a close-up
PAD = 0.04             # the margin round a cropped picture, share of its long side
MAX_PX = 8000          # WebGL's canvas limit in software is 8192
LOAD_S = 180           # seconds to load the parts

# Done loading: every part that isn't hidden has its mesh or its error (test_viewer.py's LOADED).
LOADED = '''() => window.viewer && viewer.parts.leaves.size > 0 && !viewer.view.bounds.isEmpty()
  && [...viewer.parts.leaves.values()].every((l) => !l.loading && (l.obj || l.state === 'hidden' || l.error))'''

# The page side: shows the parts a shot asks for, sets the camera, draws without the grid and hands
# back the canvas as a PNG. The canvas is drawn at the picture's size, whatever the window's.
PAGE = r'''async () => {
  const THREE = await import('three');
  const v = viewer.view, P = viewer.parts;
  const leaves = () => [...P.leaves.values()];
  const named = (l, list) => list.some((x) => l.path === x || l.name === x || l.path.startsWith(x + ' / '));
  window.__pic = {
    parts() { return leaves().map((l) => ({ path: l.path, state: l.state, error: l.error || null })); },
    // Which parts show: all those view.json shows, or only `show`, less `hide`. Unknown names come back.
    pick(show, hide) {
      const all = leaves();
      const unknown = [...(show || []), ...(hide || [])].filter((x) => !all.some((l) => named(l, [x])));
      if (!this.start) this.start = new Map(all.map((l) => [l.path, l.state]));
      for (const l of all) {
        let on = show ? named(l, show) : this.start.get(l.path) !== 'hidden';
        if (hide && named(l, hide)) on = false;
        const want = on ? 'shown' : 'hidden';
        if (l.state !== want) P.set([l], want);
      }
      return unknown;
    },
    // The shown parts' extent along the view's right and up axes, from their vertices: exact for
    // an orthographic view, so the fit needs no second try.
    extent(right, up) {
      let r0 = Infinity, r1 = -Infinity, u0 = Infinity, u1 = -Infinity;
      const p = new THREE.Vector3();
      for (const m of v.solids()) {
        m.updateWorldMatrix(true, false);
        const a = m.geometry.attributes.position, e = m.matrixWorld.elements;
        for (let i = 0; i < a.count; i++) {
          p.fromBufferAttribute(a, i).applyMatrix4(m.matrixWorld);
          const r = p.dot(right), u = p.dot(up);
          if (r < r0) r0 = r; if (r > r1) r1 = r; if (u < u0) u0 = u; if (u > u1) u1 = u;
        }
      }
      return r0 <= r1 ? [r0, r1, u0, u1] : null;
    },
    basis(back) {
      back = back.clone().normalize();
      const up0 = Math.abs(back.z) > 0.99 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(0, 0, 1);
      const right = new THREE.Vector3().crossVectors(up0, back).normalize();
      const up = new THREE.Vector3().crossVectors(back, right);
      return { right, up, back, q: new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(right, up, back)) };
    },
    shoot(s) {
      for (const l of leaves()) if (l.obj) l.obj.children[1].visible = s.edges !== false;
      const sphere = v.visibleBox().getBoundingSphere(new THREE.Sphere());
      let cam, w, h, mmpx = null, b;
      if (s.eye) {
        const eye = new THREE.Vector3(...s.eye), at = new THREE.Vector3(...s.at);
        b = this.basis(eye.clone().sub(at));
        [w, h] = s.size;
        const far = eye.distanceTo(sphere.center) + sphere.radius;
        cam = new THREE.PerspectiveCamera(s.fov, w / h, Math.max(far * 1e-5, 0.01), far * 1.01);
        cam.position.copy(eye);
        v.target.copy(at);
      } else {
        b = this.basis(new THREE.Vector3(...s.dir));
        const e = this.extent(b.right, b.up);
        if (!e) return { error: 'no part is shown' };
        const ew = Math.max(e[1] - e[0], 1e-6), eh = Math.max(e[3] - e[2], 1e-6);
        // The long side gets s.long px; the short one follows the model, at least a tenth of it.
        const k = (1 - 2 * s.pad);
        if (ew >= eh) { w = s.long; h = Math.max(Math.round(s.long * eh / ew), Math.round(s.long / 10)); }
        else { h = s.long; w = Math.max(Math.round(s.long * ew / eh), Math.round(s.long / 10)); }
        mmpx = Math.max(ew / (w * k), eh / (h * k));
        const mid = b.right.clone().multiplyScalar((e[0] + e[1]) / 2).addScaledVector(b.up, (e[2] + e[3]) / 2);
        // The middle of the view: on the model's mid line, level with the sphere's center along back.
        const target = mid.addScaledVector(b.back, sphere.center.dot(b.back));
        const dist = 2 * sphere.radius + 1;
        cam = new THREE.OrthographicCamera(-w / 2 * mmpx, w / 2 * mmpx, h / 2 * mmpx, -h / 2 * mmpx, 0.1, 2 * dist);
        cam.position.copy(target).addScaledVector(b.back, dist);
        v.target.copy(target);
      }
      cam.quaternion.copy(b.q);
      cam.updateProjectionMatrix();
      cam.updateMatrixWorld();
      // The viewer's own camera turned the same way, for its light, which rides on it.
      v.camera.quaternion.copy(b.q);
      v.frame(performance.now(), true);
      if (v.grid) v.grid.visible = false;
      const r = v.renderer, was = r.getSize(new THREE.Vector2()), ratio = r.getPixelRatio();
      r.setPixelRatio(1);
      r.setSize(w, h, false);
      r.render(v.scene, cam);
      const shot = document.createElement('canvas');
      shot.width = w; shot.height = h;
      shot.getContext('2d').drawImage(v.canvas, 0, 0);     // in the task it was drawn in
      r.setPixelRatio(ratio);
      r.setSize(was.x, was.y, false);
      if (v.grid) v.grid.visible = true;
      for (const l of leaves()) if (l.obj) l.obj.children[1].visible = true;
      v.dirty = true;
      const out = this.finish(shot, s.crop, s.pad, s.bar && mmpx);
      return { png: out.toDataURL('image/png'), w: out.width, h: out.height, mmpx };
    },
    // Crops to the model plus a margin; a scale bar in a strip of its own under the picture.
    finish(c, crop, pad, mmpx) {
      if (crop) {
        const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let l = c.width, t = c.height, r = -1, b = -1;
        for (let y = 0; y < c.height; y++) for (let x = 0; x < c.width; x++) {
          const k = (y * c.width + x) * 4;
          if (d[k] < 247 || d[k + 1] < 247 || d[k + 2] < 247) { if (x < l) l = x; if (x > r) r = x; if (y < t) t = y; if (y > b) b = y; }
        }
        if (r >= 0) {
          const m = Math.round(Math.max(c.width, c.height) * pad);
          l = Math.max(l - m, 0); t = Math.max(t - m, 0); r = Math.min(r + 1 + m, c.width); b = Math.min(b + 1 + m, c.height);
          const o = document.createElement('canvas');
          o.width = r - l; o.height = b - t;
          o.getContext('2d').drawImage(c, l, t, r - l, b - t, 0, 0, r - l, b - t);
          c = o;
        }
      }
      if (!mmpx) return c;
      const k = Math.max(1, Math.min(c.width, 3000) / 1000), strip = Math.round(60 * k);
      const o = document.createElement('canvas');
      o.width = c.width; o.height = c.height + strip;
      const g = o.getContext('2d');
      g.fillStyle = '#fff'; g.fillRect(0, 0, o.width, o.height);
      g.drawImage(c, 0, 0);
      // A round length (1, 2 or 5 times a power of ten), about a quarter of the picture's width.
      const want = Math.max(c.width / 4, 120 * k) * mmpx, p = 10 ** Math.floor(Math.log10(want));
      const mm = [5, 2, 1].map((f) => f * p).find((x) => x <= want) ?? p;
      const w = Math.round(mm / mmpx), x0 = Math.round(20 * k), y = o.height - Math.round(24 * k);
      g.fillStyle = '#000';
      g.fillRect(x0, y - 4 * k, w, 4 * k);
      g.fillRect(x0, y - 12 * k, 2 * k, 12 * k);
      g.fillRect(x0 + w - 2 * k, y - 12 * k, 2 * k, 12 * k);
      g.font = `${Math.round(18 * k)}px Helvetica, Arial, sans-serif`;
      g.textBaseline = 'bottom';
      g.fillText(mm >= 1000 ? `${mm / 1000} m` : `${+mm.toPrecision(6)} mm`, x0 + w + 10 * k, y + 2 * k);
      return o;
    },
  };
}'''


class Failed(Exception):
    pass


def missing():
    """Why pictures can't be taken in this Python, or None: playwright and its Chromium are here."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return 'playwright is not installed in this Python'
    try:
        with sync_playwright() as pw:
            path = pw.chromium.executable_path
    except Exception as e:  # noqa: BLE001 - any failure here means no browser
        return 'playwright did not start: %s' % e
    if not path or not os.path.exists(path):
        return ('Chromium for playwright is not installed (once: uv run --no-project -q --with %s playwright '
                'install chromium)' % PLAYWRIGHT)
    return None


def plan(shots):
    """Shots with every default filled in, checked. Raises Failed on a bad one."""
    out = []
    names = set()
    for s in shots:
        s = dict(s)
        name = s.get('name') or (s.get('view') if isinstance(s.get('view'), str) else None)
        if not name or not all(c.isalnum() or c in '_-.' for c in name):
            raise Failed('shot %s: give a "name" of letters, digits, _ - or .' % json.dumps(s))
        if name in names:
            raise Failed('two shots are called %s' % name)
        names.add(name)
        s['name'] = name
        s.setdefault('edges', True)
        s.setdefault('crop', True)
        s['pad'] = float(s.get('pad', PAD))
        if s.get('eye') is not None or s.get('at') is not None:
            for k in ('eye', 'at'):
                if not (isinstance(s.get(k), (list, tuple)) and len(s[k]) == 3):
                    raise Failed('shot %s: a close-up needs "eye" and "at", each [x, y, z] in mm' % name)
            if math.dist(s['eye'], s['at']) < 1e-6:
                raise Failed('shot %s: the eye and the target are the same point' % name)
            s['size'] = [int(x) for x in s.get('size', SIZE)]
            s['fov'] = float(s.get('fov', FOV))
            if not (0 < s['fov'] < 170):
                raise Failed('shot %s: fov %g: give degrees between 0 and 170' % (name, s['fov']))
            s['flat'] = False
        else:
            view = s.get('view', 'iso')
            if isinstance(view, str):
                if view not in VIEWS:
                    raise Failed('no view called %s; the views are %s' % (view, ', '.join(VIEWS)))
                s['dir'] = list(VIEWS[view])
                s['flat'] = view in FLAT
            else:
                s['dir'] = [float(x) for x in view]
                s['flat'] = False
            s['long'] = int(s.get('long', LONG))
            s['size'] = None
        px = s['size'] or [s['long']]
        if min(px) < 16 or max(px) > MAX_PX:
            raise Failed('shot %s: pictures are 16 to %d px a side' % (name, MAX_PX))
        s.setdefault('bar', s['flat'])
        out.append(s)
    return out


def shoot(project, outdir, shots, log=print):
    """Takes the shots of one project in this Python (playwright needed). Returns [(png, error or None)]."""
    sys.path.insert(0, str(HERE))
    import serve
    from playwright.sync_api import sync_playwright
    shots = plan(shots)
    os.makedirs(outdir, exist_ok=True)
    srv = serve.make_server(project, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:%d/' % srv.server_address[1]
    errors = []
    done = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=ARGS)
            try:
                ctx = browser.new_context(viewport={'width': 1280, 'height': 800})
                ctx.route(DRIVER, lambda r: r.abort())
                # Nothing is written into the project and nothing is built: no notes, no choices
                # kept, no Customizer.
                ctx.route(lambda u: u.split('?')[0].endswith(('/told.json', '/mouse.json')),
                          lambda r: r.fulfill(status=200, content_type='application/json', body='{}'))
                ctx.route(lambda u: u.split('?')[0].endswith('/customize.json'),
                          lambda r: r.fulfill(status=404, content_type='application/json', body='{"error": "off"}'))
                ctx.route(lambda u: True, lambda r: r.fulfill(status=200, content_type='application/json', body='{}')
                          if r.request.method == 'POST' else r.fallback())
                page = ctx.new_page()
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(url)
                page.add_style_tag(content='body > *:not(#stage) { display: none !important; } '
                                           '#stage { inset: 0 !important; }')
                page.wait_for_function(LOADED, timeout=LOAD_S * 1000)
                page.evaluate(PAGE)
                bad = [p for p in page.evaluate('() => __pic.parts()') if p['error']]
                for p in bad:
                    log('part %s did not load: %s' % (p['path'], p['error']))
                for s in shots:
                    png = os.path.join(outdir, s['name'] + '.png')
                    unknown = page.evaluate('([a, b]) => __pic.pick(a, b)', [s.get('show'), s.get('hide')])
                    if unknown:
                        done.append((png, 'no part called %s; the parts are %s' % (', '.join(unknown), ', '.join(
                            p['path'] for p in page.evaluate('() => __pic.parts()')))))
                        continue
                    page.wait_for_function(LOADED, timeout=LOAD_S * 1000)
                    r = page.evaluate('(s) => __pic.shoot(s)', s)
                    if r.get('error'):
                        done.append((png, r['error']))
                        continue
                    with open(png, 'wb') as f:
                        f.write(base64.b64decode(r['png'].split(',', 1)[1]))
                    done.append((png, None))
                if errors:
                    # A late error (a fetch after the last shot) doesn't undo pictures already on disk.
                    if not any(e is None for _, e in done):
                        raise Failed('the viewer page failed: %s' % '; '.join(errors[:3]))
                    log('the viewer page reported: %s' % '; '.join(errors[:3]))
            finally:
                browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
    return done


def kill_group(p):
    """Ends a process started in its own group, with everything it started."""
    try:
        if os.name == 'posix':
            os.killpg(p.pid, signal.SIGKILL)
        else:
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(p.pid)], capture_output=True)
    except OSError:
        pass
    try:
        p.kill()
        p.communicate(timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def take(project, outdir, shots, timeout=600):
    """For other tools: the shots, in this Python when it has playwright, else through uv.
    Returns (made, why): made is [(png, error or None)]; why says why no picture could be taken, else None."""
    try:
        import playwright  # noqa: F401
        here = True
    except ImportError:
        here = False
    if here:
        why = missing()
        if why:
            return [], why
        try:
            return shoot(project, outdir, shots, log=lambda s: None), None
        except Failed as e:
            return [], str(e)
        except Exception as e:  # noqa: BLE001 - a browser that won't start, a page that won't load
            return [], 'the viewer could not take pictures: %s' % e
    uv = shutil.which('uv')
    if not uv:
        return [], ('the pictures need playwright, and neither it nor uv is installed (uv: '
                    'https://docs.astral.sh/uv/, then once: uv run --no-project -q --with %s playwright install '
                    'chromium)' % PLAYWRIGHT)
    os.makedirs(outdir, exist_ok=True)
    # The spec lives outside OUTDIR, so the folder holds only PNGs and two takes don't share it.
    fd, spec = tempfile.mkstemp(prefix='shots-', suffix='.json')
    with os.fdopen(fd, 'w', encoding='utf8') as f:
        json.dump(list(shots), f)
    # Its own process group: on a timeout uv, its Python and the headless Chromium all go, so none
    # writes PNGs after this returns.
    group = {'start_new_session': True} if os.name == 'posix' else {
        'creationflags': getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)}
    try:
        p = subprocess.Popen([uv, 'run', '--no-project', '-q', '--with', PLAYWRIGHT, 'python', __file__,
                              str(project), str(outdir), '--shots', spec, '--json'],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **group)
        try:
            stdout, stderr = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_group(p)
            return [], 'the pictures took over %d s' % timeout
    finally:
        os.remove(spec)
    r = subprocess.CompletedProcess(p.args, p.returncode, stdout, stderr)
    last = (r.stdout.strip().splitlines() or [''])[-1]
    try:
        out = json.loads(last)
    except ValueError:
        said = (r.stderr.strip() or r.stdout.strip()).splitlines()
        return [], 'the viewer could not take pictures: %s' % (said[-1] if said else 'exit %d' % r.returncode)
    return [tuple(x) for x in out.get('made', [])], out.get('why')


def numbers(text, n, what):
    try:
        v = [float(x) for x in text.split(',')]
        assert len(v) == n
        return v
    except (ValueError, AssertionError):
        raise SystemExit('%s %s: give %d numbers with commas' % (what, text, n))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('project')
    ap.add_argument('outdir')
    ap.add_argument('--views', default='iso,front,top,side')
    ap.add_argument('--prefix', help='file names PREFIX_VIEW.png (default: the view alone)')
    ap.add_argument('--long', type=int, default=LONG, help='px on the long side of a whole-model view')
    ap.add_argument('--eye')
    ap.add_argument('--at')
    ap.add_argument('--name', default='close_up')
    ap.add_argument('--size', default='%dx%d' % SIZE)
    ap.add_argument('--fov', type=float, default=FOV)
    ap.add_argument('--no-edges', action='store_true')
    ap.add_argument('--shots')
    ap.add_argument('--json', action='store_true', help='print one JSON line: {"made": [[png, error]], "why": ...}')
    a = ap.parse_args()
    if a.shots:
        shots = json.loads(Path(a.shots).read_text(encoding='utf8'))
    elif a.eye or a.at:
        if not (a.eye and a.at):
            raise SystemExit('a close-up needs both --eye and --at')
        try:
            size = [int(x) for x in a.size.lower().split('x')]
            assert len(size) == 2
        except (ValueError, AssertionError):
            raise SystemExit('--size %s: give width x height in pixels, like 1600x1200' % a.size)
        shots = [{'name': a.name, 'eye': numbers(a.eye, 3, '--eye'), 'at': numbers(a.at, 3, '--at'),
                  'size': size, 'fov': a.fov, 'edges': not a.no_edges}]
    else:
        shots = [{'name': ('%s_%s' % (a.prefix, v)) if a.prefix else v, 'view': v, 'long': a.long,
                  'edges': not a.no_edges} for v in a.views.split(',')]
    why = missing()
    made = []
    if not why:
        try:
            made = shoot(a.project, a.outdir, shots, log=(lambda s: None) if a.json else print)
        except Failed as e:
            why = str(e)
        except Exception as e:  # noqa: BLE001
            why = 'the viewer could not take pictures: %s' % e
    if a.json:
        print(json.dumps({'made': made, 'why': why}))
        sys.exit(0)
    if why:
        raise SystemExit(why)
    bad = 0
    for png, err in made:
        print(png if not err else 'FAILED %s: %s' % (os.path.basename(png), err))
        bad += bool(err)
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
