<div align="center">

# 🗺️ Georeference & Mosaic

**Turn a stack of scanned or PDF map sheets into one georeferenced, seamless web-map mosaic — in your browser.**

Place every sheet on a live map · trim each one to its real map with a magic wand · let the jigsaw engine fit the
overlaps · render a Cloud Optimized GeoTIFF ready for the web.

![The Georeference tab: the sheet on the left, the mosaic on the map on the right](docs/screenshot-georeference.jpg)

</div>

---

## ✨ Highlights

| | |
|---|---|
| 🎯 **Three ways to georeference** | Move / scale / rotate with handles · control points (shift, similarity, affine, projective) · 4 corners for skewed scans |
| 🧩 **Automatic jigsaw** | Overlapping sheets are cut along the middle of the overlap; hand-drawn areas, insets and locked cuts are respected; nothing but duplicates is ever dropped |
| 🪄 **Magic wand** | One click removes the white outside the plan (or any colour region); Shift+click adds it back |
| ✏️ **Full mask editing** | Freehand / point-by-point add, erase, redraw, vertex editing, undo, snapping to neighbours |
| 📦 **Web-ready output** | One COG — EPSG:3857, RGBA, WebP, 2048-px tiles, overviews — plus a `cities_entry.json` snippet for web viewers |
| 🖥️ **Comfortable UI** | Resizable sidebar and panes, side-by-side or stacked layout, light / dark theme, basemap switcher, keyboard shortcuts |
| 🔌 **Project-agnostic** | Any set of sheets, any WGS84 UTM zone — everything project-specific lives in `project.json` |

<table><tr>
<td width="50%"><img src="docs/screenshot-masks.jpg" alt="Masks tab"><br><sub><b>Masks</b> — usable area (magenta) on the sheet, the jigsaw on the map</sub></td>
<td width="50%"><img src="docs/screenshot-dark.jpg" alt="Dark theme"><br><sub><b>Dark theme</b> — toggle in the header, remembered per browser</sub></td>
</tr></table>

## 🚀 Quick start

> **Needs:** Windows with **QGIS** or **OSGeo4W** (its Python brings GDAL, NumPy, OpenCV, Shapely) and a browser.
> No installs, no internet needed except for the map background tiles. Stuck? See **[AGENTS.md](AGENTS.md)**.

```bat
:: 1 · create a project from a folder of sheets (PDF / JPG / PNG / TIF)
new_project.bat "D:\Projects\My plans" --sources "D:\Scans\My plans" --recursive --epsg 32643 ^
                --name "My plans" --boundaries "D:\GIS\wards.geojson" --label-field name

:: 2 · open the app (the browser opens at the project's port)
start_app.bat "D:\Projects\My plans"

:: 3 · render the mosaic
render_cog.bat "D:\Projects\My plans"
```

- **`--epsg`** — the WGS84 UTM zone of the area: `326zz` north / `327zz` south (Mumbai = `32643`).
- Sheets that already carry a georeference (GeoTIFF, GeoPDF, world file) start **placed**; all others start **unplaced**.
- Re-running `new_project.bat` on a project only **adds** new files — placements and masks are kept.
- You can also drag a project folder onto `start_app.bat`.

## 🧭 Workflow

### 1 · Georeference
Pick a sheet in the list. The sheet is on the left, the map on the right.

| Mode | How |
|---|---|
| **Move / scale / rotate** | Drag the sheet. <kbd>Q</kbd>/<kbd>E</kbd> rotate, <kbd>+</kbd>/<kbd>−</kbd> scale, arrows nudge. Yellow corners scale + rotate; <kbd>Alt</kbd> (or *free corners*) moves one corner only. |
| **Control points** | Click a point on the sheet, then the same place on the map. 1 = shift · 2 = similarity · 3+ = affine · 4+ = projective. Residuals are listed live. |
| **4 corners** | Pick the sheet's 4 corners on the left, drag them into place on the right — a projective fit for skewed scans or photographs. |

**Save** (<kbd>S</kbd>) writes the transform and the GCP VRTs, and rebuilds the jigsaw. *Others* shows the rest of the
mosaic as jigsaw pieces or whole sheets.

### 2 · Masks
Every sheet has a magenta **area** — the part of the scan that is real map, stored in sheet pixels so it follows the
sheet — and a yellow **cut**, the piece of the mosaic it supplies.

- **🪄 Wand** (<kbd>M</kbd>) — click the white outside the plan; everything connected within *tol* of that colour is cut
  out. *keep>* keeps islands bigger than that size (px²). <kbd>Shift</kbd>+click adds instead.
- **Add / Erase / Redraw / Vertices** on either pane (left edits the area, right edits the cut).
- **Confirm** (<kbd>C</kbd>) locks a cut and jumps to the next sheet; **in jigsaw** switches a sheet off (duplicates are found automatically).
- After a save the app tells you if another sheet's locked cut is blocking your area — and offers to unlock it.

### 3 · Render
```bat
render_cog.bat "<project>" [--res 0.5] [--quality 75] [--block 2048] [--overviews 11] [--threads 6]
```
Every included sheet is warped from its full-resolution source to EPSG:3857, cut to its jigsaw piece and merged into
`render/<name>_COG_0.5m_3857_webp.tif` (WebP, pixel-interleaved, tiled, overviews 2…2ⁿ). A sheet that comes out blank
(a PDF that failed to render) is retried automatically. Low on RAM? `set COG_THREADS=6` first.

## ⌨️ Shortcuts

| Georeference | Masks | Anywhere |
|---|---|---|
| <kbd>Q</kbd> <kbd>E</kbd> rotate · <kbd>+</kbd> <kbd>−</kbd> scale · arrows nudge · <kbd>S</kbd> save | <kbd>P</kbd> pan · <kbd>A</kbd> add · <kbd>X</kbd> erase · <kbd>R</kbd> redraw · <kbd>V</kbd> vertices · <kbd>M</kbd> wand · <kbd>S</kbd> save · <kbd>C</kbd> confirm · <kbd>N</kbd> next · <kbd>W</kbd> whole sheet · <kbd>Ctrl</kbd>+<kbd>Z</kbd> undo | <kbd>?</kbd> help · <kbd>[</kbd> sheet list · drag the bars between panels to resize, double-click to reset |

## ⚙️ `project.json`

```jsonc
{
  "name": "My plans",
  "epsg": 32643,                       // WGS84 UTM zone the app works in
  "port": 8770,                        // give each project its own to run several at once
  "center": [72.87, 19.08], "zoom": 12,
  "sources_root": ".",                 // the "rel" paths in sheets.json are relative to this
  "groups": {"CITY": "City", "WESTERN": "Western suburbs"},       // list groups: key -> label, in order
  "boundaries": {"file": "boundaries.geojson", "label_field": "name", "title": "Wards"},
  "render": {"res": 0.5, "quality": 75, "block": 2048, "overviews": 11,
             "cog_name": "", "display_name": "", "cog_url_prefix": "https://<your-bucket>/"}
}
```
Sheets are grouped by their `zone` in `sheets.json` (by default the source file's folder) and labelled by `ward`
(by default the file name) — edit `sheets.json` to change either.

## 📁 Layout

```
Georeference_and_Mosaic/
├─ start_app.bat · new_project.bat · render_cog.bat · _env.bat   launchers (find OSGeo4W / QGIS)
├─ georef_app/
│  ├─ server.py        local web server + API
│  ├─ new_project.py   create / extend a project
│  ├─ masks.py         jigsaw engine (areas → cuts)
│  ├─ render_cog.py    warp + cut + COG
│  └─ static/          the web app (Leaflet, polygon-clipping, wand, UI — all served locally)
├─ docs/               screenshots
├─ README.md
└─ AGENTS.md           setup & troubleshooting guide (for people and AI assistants)

<project>/
├─ project.json · sheets.json · boundaries.geojson (optional)
├─ thumbs/NNN.png               previews (placements and areas are in these pixels)
├─ manual/NNN.json · manual/vrt/ saved georeferences + GCP VRTs of the full-resolution sources
├─ masks/NNN.json · masks/cutlines/ · masks/jigsaw.geojson   areas, cuts, jigsaw (open in QGIS)
└─ render/                      warped sheets, the COG, cities_entry.json
```

<sub>Built on <a href="https://leafletjs.com">Leaflet</a>, <a href="https://github.com/mfogel/polygon-clipping">polygon-clipping</a> and <a href="https://gdal.org">GDAL</a>. Map data © OpenStreetMap contributors.</sub>
