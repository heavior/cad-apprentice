# occt-import-js, shipped with the viewer

The viewer reads STEP files with [occt-import-js](https://github.com/kovacsv/occt-import-js)
0.0.23, a build of [Open CASCADE Technology](https://dev.opencascade.org/) (OCCT) for the browser.
The files here are the npm package's `dist/` files, unchanged:

| File | What it is | SHA-256 |
|---|---|---|
| `occt-import-js.js` | loads the library | `3fb44ce11d00611f9b3f3c5775d520ebab48930c1f08279b7b1316f05f0d3379` |
| `occt-import-js.wasm` | the library itself, 7.6 MB | `33391fc9d94ea5c869a6718488bf0a9a464222bac9bdc764dfe1690cef281952` |
| `license.occt-import-js.txt` | its license, LGPL 2.1 | |
| `license.occt.txt` | OCCT's license, LGPL 2.1 | |

npm's checksum for the package (`occt-import-js-0.0.23.tgz`), sha512:
`RFfYQXYFX5C1mB1Aywm0ShcUKzXOr/VzTnlzhBSDJOR6YCAPt1HYCzeXWg1vwwjn/cUxwqRNhhtf1dlewoZYCQ==`

## License

Both are under the GNU Lesser General Public License 2.1, in the two license files here. The rest
of the viewer is under the kit's own license. The library is a separate file the page loads, not
mixed into the viewer's code, so you can swap in your own build: put your `occt-import-js.js` and
`occt-import-js.wasm` here in place of these.

The source code:
- occt-import-js 0.0.23: [github.com/kovacsv/occt-import-js, tag 0.0.23](https://github.com/kovacsv/occt-import-js/tree/0.0.23)
- the OCCT it builds, 7.6.1: the release's `occt` submodule, commit
  [d2abb6d844231cb8f29be6894440874a4700e4a5](https://github.com/Open-Cascade-SAS/OCCT/commit/d2abb6d844231cb8f29be6894440874a4700e4a5)

## Updating it

```bash
npm pack occt-import-js@<version>          # prints the file name; npm checks its checksum
tar -xzf occt-import-js-<version>.tgz
cp package/dist/occt-import-js.js package/dist/occt-import-js.wasm \
   package/dist/license.occt-import-js.txt package/dist/license.occt.txt viewer/occt/
```

Then update the version, the checksums and the source links above, and run the viewer's tests.
`step-worker.js` uses `ReadFile` and the `brep_faces` of each mesh.
