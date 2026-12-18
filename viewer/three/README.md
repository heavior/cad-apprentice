# three.js, shipped with the viewer

[three.js](https://threejs.org/) 0.170.0, MIT License (`LICENSE`), copied unchanged from the npm
package `three@0.170.0` (`build/three.module.min.js`, `examples/jsm/loaders/STLLoader.js`,
`examples/jsm/geometries/DecalGeometry.js`). It ships here so the viewer works without the
internet. Only two optional files come from jsDelivr, hash-checked: the STEP reader and the 3D mouse library (`../pins.js`, and "Online libraries" in
`../README.md`).

To move to a newer version, take the same three files from the new package and check the npm
checksum (`npm view three@<version> dist`), then run the viewer tests.
