# Testing ground (hapitech.dev/testing-ground)

A full-window browser range for trying game assets. Edit `main.js`, then `npm install && npm run build`.
The page is `templates/testing_ground.html`; styles, model and bundle are in `static/testing-ground/`.
The model comes from `assets/pistol/export/pistol_web.glb` (exported from Blender). `?debug=1` exposes `window.__range` for tests.

The download button is grey until `<instance>/testing-ground/release.json` says `{"ready": true, "file": "<zip>", "version": "v2"}`
and the zip sits beside it. Build the zip with `assets/pistol/source/build/package.sh v2 <folder>`.
Comments become dashboard tasks: read them with `flask open-tasks`.
