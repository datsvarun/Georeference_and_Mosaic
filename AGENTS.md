# AGENTS.md — setting up and supporting Georeference & Mosaic

Guidance for AI coding assistants (and people) helping someone install, run or troubleshoot this tool.
Read `README.md` for what the tool does; this file is about getting it working and keeping it working.

## What it is
A local web app (Python `http.server` + a static Leaflet page) for georeferencing scanned/PDF map sheets, masking them
into a seamless jigsaw, and rendering a web-map COG. Everything runs on the user's machine; nothing is uploaded.

- Code: `georef_app/` (shared by all projects). Data: one **project folder** per set of sheets (has `project.json`).
- The server takes the project folder as its first argument: `python georef_app/server.py <project> [--port N]`.
- All coordinates in project files are in the project's UTM CRS (`project.json → epsg`); the COG is EPSG:3857.

## Requirements (check these first)
| Need | How to check | Notes |
|---|---|---|
| GDAL Python with the PDF driver | `python -c "from osgeo import gdal; print(gdal.__version__, gdal.GetDriverByName('PDF'))"` | Use the **OSGeo4W / QGIS** Python on Windows. Plain pip GDAL usually has no PDF driver. |
| NumPy, OpenCV, Shapely | `python -c "import numpy, cv2, shapely"` | Bundled with OSGeo4W/QGIS. Elsewhere: `pip install numpy opencv-python-headless shapely`. |
| A browser | — | Basemap tiles need internet; everything else is served locally. |

On Windows the `.bat` launchers call `_env.bat`, which looks for OSGeo4W in `%LOCALAPPDATA%\Programs\OSGeo4W`,
`C:\OSGeo4W`, `C:\OSGeo4W64`, then `C:\Program Files\QGIS*`, and runs its `bin\o4w_env.bat`. If it isn't found:
`set O4W=C:\path\to\OSGeo4W` (the folder that contains `bin\o4w_env.bat`) and run again.

Linux / macOS: no launchers — run the Python scripts directly with a Python that has GDAL (e.g. `apt install
python3-gdal` or conda `gdal`), e.g. `python3 georef_app/server.py ~/plans/project`.

## Setting up a project — checklist
1. Collect the sheets in one folder (sub-folders become list groups). PDF (first page), JPG, PNG, TIF.
2. Find the UTM zone: `zone = floor((lon + 180) / 6) + 1`; EPSG = 32600 + zone (north) or 32700 + zone (south).
   The app's map maths is UTM-only — other CRSs are rejected by `new_project.py`.
3. Optional reference layer: any GeoJSON in WGS84 (lon/lat), e.g. administrative boundaries; pass `--boundaries`
   and the attribute to label with `--label-field`.
4. Run `new_project.bat "<project>" --sources "<folder>" --recursive --epsg <EPSG> --name "<name>" [--boundaries ...]`.
5. `start_app.bat "<project>"` → the browser opens at `http://localhost:<port>` (`project.json → port`, default 8770).
6. Verify: the sheet list fills, the map is centred on the area, thumbnails show on the left.

## Running several projects
Each project needs its own `port` in `project.json`. If a port is in use the server fails to start with
"address already in use" — change the port or stop the other server.

## Troubleshooting
| Symptom | Cause / fix |
|---|---|
| `No project.json in …` | The path given to the server is not a project folder. Create it with `new_project.py`. |
| `--epsg must be a WGS84 UTM zone` | Pick 326zz / 327zz (see step 2). |
| Sheet list empty / page blank | Check the console window for a Python traceback; check `api/sheets` in the browser returns JSON. |
| Map is grey | No internet for tiles, or the basemap is set to *None* (header ▸ layers). The tool still works. |
| PDF thumbnails fail | GDAL without the PDF driver — use the OSGeo4W/QGIS Python. |
| Masks tab says masks unavailable | `masks.py` failed to import (usually missing `cv2` / `shapely`). The traceback is printed at server start. |
| Edits to masks "don't stick" | Another sheet's **locked** cut (confirmed / hand-edited) holds that ground. The app offers to unlock it after saving; or select that sheet → *Unlock cut*. |
| Render: `Out of memory`, `Cannot allocate`, WebP errors | `set COG_THREADS=4` (and/or `set GDAL_CACHEMAX=1024`) and re-run `render_cog.bat`; close other heavy apps. |
| Render: some sheets come out white | A PDF failed to render (memory). The renderer retries blank sheets once and logs it; re-run with fewer threads. Force a sheet: `--force 012,013`. |
| COG not visible in a web viewer | Viewers need HTTP range requests (any static host / object storage works; `file://` does not). |

## Files an agent may need to touch
- `project.json` — safe to edit (name, port, groups, boundaries, render options). Restart the server after editing.
- `sheets.json` — `zone` (list group) and `ward` (label) are cosmetic and safe to edit. Do **not** renumber ids.
- `manual/<id>.json` — saved georeference (thumbnail px → project CRS). Prefer re-saving from the app; the app also
  rewrites the VRTs. `manual/vrt/<id>_pdf.vrt` is what the renderer reads.
- `masks/<id>.json` — `area` is in thumbnail pixels, `cut` in project CRS. After editing by hand call
  `POST /api/masks/rebuild` (or restart the server — it rebuilds on start).

## HTTP API (localhost only)
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/config` | `project.json` |
| GET | `/api/sheets` | sheets with their current placement (manual saves merged in) |
| POST | `/api/save` | `{id, A, H, gcps, method}` save a georeference (writes VRTs, rebuilds the jigsaw) |
| POST | `/api/export_all` | write VRTs for every placed sheet |
| GET | `/api/masks` | all mask records + last rebuild info |
| POST | `/api/mask/save` | `{id, area?, cut?, include?, unlock_cut?, reset_area?, status?}` |
| POST | `/api/masks/rebuild` | recompute every unlocked cut |

## Conventions for changes
- Keep the tool project-agnostic: no paths, place names, CRSs or ports in code — they belong in `project.json`.
- Front-end: plain JS, no build step. `index.html` (app logic), `masks.js` (Masks tab), `wand.js` (magic wand),
  `ui.js` / `ui.css` (shell: icons, splitters, layout, theme, basemaps, help). Libraries are vendored in `static/lib/`.
- Test a change by creating a small project (3–5 sheets, at least one georeferenced GeoTIFF), starting the server,
  placing a sheet, saving a mask, and rendering with `--overviews 4`.
