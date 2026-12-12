# occt-import-js, the viewer's STEP reader

The viewer reads STEP files with [occt-import-js](https://github.com/kovacsv/occt-import-js)
0.0.23, a build of [Open CASCADE Technology](https://dev.opencascade.org/) (OCCT) for the browser.
The small files here are the npm package's `dist/` files, unchanged:

| File | What it is | SHA-256 |
|---|---|---|
| `occt-import-js.js` | loads the library | `3fb44ce11d00611f9b3f3c5775d520ebab48930c1f08279b7b1316f05f0d3379` |
| `license.occt-import-js.txt` | its license, LGPL 2.1 | |
| `license.occt.txt` | OCCT's license, LGPL 2.1 | |

npm's checksum for the package (`occt-import-js-0.0.23.tgz`), sha512:
`RFfYQXYFX5C1mB1Aywm0ShcUKzXOr/VzTnlzhBSDJOR6YCAPt1HYCzeXWg1vwwjn/cUxwqRNhhtf1dlewoZYCQ==`

## The library itself, from jsDelivr

The library itself, `occt-import-js.wasm` (7.6 MB), isn't in the kit: it's over the 5 MiB a plugin
directory takes. The page gets it when a STEP file is opened, from this computer's offline copy if
there is one, else from

https://cdn.jsdelivr.net/npm/occt-import-js@0.0.23/dist/occt-import-js.wasm

It's the same package's file, byte for byte. Its SHA-256 is
`33391fc9d94ea5c869a6718488bf0a9a464222bac9bdc764dfe1690cef281952`
(`sha256-MzkfydlOpchppnGEiL8KmkZCIrrJvcdk3+FpDO8oGVI=` in `../pins.js`), and the page uses it only
when its bytes match. To check it yourself:

```bash
curl -sL https://cdn.jsdelivr.net/npm/occt-import-js@0.0.23/dist/occt-import-js.wasm | shasum -a 256
```

Why it's safe, and how to keep an offline copy: the kit's README, "What the viewer downloads, and
why it's safe" and "Offline or behind a firewall".

## License

Both are under the GNU Lesser General Public License 2.1, in the two license files here. The rest
of the viewer is under the kit's own license. The library is a separate file the page loads, not
mixed into the viewer's code, so you can swap in your own build: put your `occt-import-js.js` here,
put your `occt-import-js.wasm` in the offline folder (`python3 viewer/serve.py --lib-folder`
prints it) under `occt-import-js@0.0.23/dist/`, and change the wasm's hash in `../pins.js` to your
build's.

The source code:
- occt-import-js 0.0.23: [github.com/kovacsv/occt-import-js, tag 0.0.23](https://github.com/kovacsv/occt-import-js/tree/0.0.23)
- the OCCT it builds, 7.6.1: the release's `occt` submodule, commit
  [d2abb6d844231cb8f29be6894440874a4700e4a5](https://github.com/Open-Cascade-SAS/OCCT/commit/d2abb6d844231cb8f29be6894440874a4700e4a5)

## Updating it

```bash
npm pack occt-import-js@<version>          # prints the file name; npm checks its checksum
tar -xzf occt-import-js-<version>.tgz
cp package/dist/occt-import-js.js package/dist/license.occt-import-js.txt package/dist/license.occt.txt viewer/occt/
openssl dgst -sha256 -binary package/dist/occt-import-js.wasm | openssl base64 -A   # the new hash
```

Then change the wasm's version and hash in `../pins.js`, update the version, the checksums and the
source links here, and run the viewer's tests. An offline copy of the old version isn't used any
more: download the new one for offline use. `step-worker.js` uses `ReadFile`, `wasmBinary` and the
`brep_faces` of each mesh.
