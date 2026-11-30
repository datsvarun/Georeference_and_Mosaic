"""Create a Georeference & Mosaic project from a set of scanned / PDF sheets.

    python new_project.py <project folder> --sources <folder or file glob> [--sources ...] --epsg 32643
                          [--name "My plans"] [--port 8770] [--boundaries wards.geojson --label-field name]
                          [--center LON LAT --zoom 12] [--group-by folder|none] [--thumb-max 3000] [--recursive]

Sources: PDF (one page per file), JPG/PNG/TIF. Sheets that already carry a georeference (GeoTIFF, GeoPDF, world file)
start placed (reprojected to --epsg); the rest start "unplaced" and are placed in the app's Georeference tab.
--epsg must be a WGS84 UTM zone (326zz north, 327zz south) - the app does its map maths in UTM.
Re-running on an existing project adds new source files and leaves existing sheets, placements and masks alone.

Writes into the project folder:
  project.json      settings (edit freely: name, groups, boundaries, render options ...)
  sheets.json       one record per sheet (id, file, rel path, group, label, thumbnail size, start placement)
  thumbs/<id>.png   preview images (long side <= --thumb-max px)
  manual/vrt/       GCP VRTs of sheets that start georeferenced
  masks/            jigsaw records (created for placed sheets; the app adds the others as you place them)
"""
import os, sys, re, json, glob, argparse
import numpy as np, cv2
from osgeo import gdal, osr
gdal.UseExceptions()
PKG = os.path.dirname(os.path.abspath(__file__))
EXT = ('.pdf', '.jpg', '.jpeg', '.png', '.tif', '.tiff', '.jp2')


def find_sources(specs, recursive):
    out = []
    for sp in specs:
        if os.path.isdir(sp):
            pat = os.path.join(sp, '**', '*') if recursive else os.path.join(sp, '*')
            out += [p for p in glob.glob(pat, recursive=recursive) if p.lower().endswith(EXT)]
        else:
            out += [p for p in glob.glob(sp, recursive=recursive) if p.lower().endswith(EXT)]
    seen = set(); res = []
    for p in sorted(os.path.abspath(p) for p in out):
        if p not in seen:
            seen.add(p); res.append(p)
    return res


def georef_of(path, ds, epsg):
    """2x3 affine (full-res px -> project CRS) if the source is georeferenced, else None."""
    try:
        gt = ds.GetGeoTransform(can_return_null=True)
        wkt = ds.GetProjection()
    except Exception:
        return None
    if not gt or gt == (0, 1, 0, 0, 0, 1) or not wkt:
        return None
    s = osr.SpatialReference(); s.ImportFromWkt(wkt); s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    t = osr.SpatialReference(); t.ImportFromEPSG(epsg); t.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    ct = osr.CoordinateTransformation(s, t)
    w, h = ds.RasterXSize, ds.RasterYSize
    P = np.array([[x, y] for x in np.linspace(0, w, 5) for y in np.linspace(0, h, 5)])
    G = np.c_[gt[0] + P[:, 0] * gt[1] + P[:, 1] * gt[2], gt[3] + P[:, 0] * gt[4] + P[:, 1] * gt[5]]
    X = np.array([ct.TransformPoint(float(a), float(b))[:2] for a, b in G])
    return np.linalg.lstsq(np.c_[P, np.ones(len(P))], X, rcond=None)[0].T


def write_vrts(proj, rec, A_thumb, src_path, k_full, pdf_dpi, wkt):
    vd = os.path.join(proj, 'manual', 'vrt'); os.makedirs(vd, exist_ok=True)
    pts = [(fx * rec['tw'], fy * rec['th']) for fy in np.linspace(0, 1, 3) for fx in np.linspace(0, 1, 3)]
    X = np.c_[np.array(pts), np.ones(len(pts))] @ np.asarray(A_thumb).T
    gdal.Translate(os.path.join(vd, rec['id'] + '_thumb.vrt'), os.path.join(proj, 'thumbs', rec['id'] + '.png'), format='VRT',
                   GCPs=[gdal.GCP(float(x), float(y), 0, float(u), float(v)) for (u, v), (x, y) in zip(pts, X)], outputSRS=wkt)
    src = gdal.OpenEx(src_path, gdal.OF_RASTER, open_options=['DPI=%g' % pdf_dpi]) if pdf_dpi else gdal.Open(src_path)
    vp = os.path.join(vd, rec['id'] + '_pdf.vrt')
    gdal.Translate(vp, src, format='VRT', GCPs=[gdal.GCP(float(x), float(y), 0, float(u * k_full), float(v * k_full))
                                               for (u, v), (x, y) in zip(pts, X)], outputSRS=wkt)
    src = None
    if pdf_dpi:
        txt = open(vp, encoding='utf8').read()
        if '<OpenOptions>' not in txt:
            txt = re.sub(r'(<SourceFilename[^>]*>[^<]*</SourceFilename>)', r'\1<OpenOptions><OOI key="DPI">%g</OOI></OpenOptions>' % pdf_dpi, txt)
            open(vp, 'w', encoding='utf8').write(txt)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('project'); ap.add_argument('--sources', action='append', required=True)
    ap.add_argument('--epsg', type=int, required=True); ap.add_argument('--name', default='')
    ap.add_argument('--port', type=int, default=8770)
    ap.add_argument('--boundaries', default=''); ap.add_argument('--label-field', default='name')
    ap.add_argument('--boundaries-title', default='Boundaries')
    ap.add_argument('--center', type=float, nargs=2, default=None); ap.add_argument('--zoom', type=float, default=12)
    ap.add_argument('--group-by', choices=['folder', 'none'], default='folder')
    ap.add_argument('--thumb-max', type=int, default=3000); ap.add_argument('--recursive', action='store_true')
    a = ap.parse_args()
    if not (32601 <= a.epsg <= 32660 or 32701 <= a.epsg <= 32760):
        sys.exit('--epsg must be a WGS84 UTM zone: 32601..32660 (north) or 32701..32760 (south)')
    P = os.path.abspath(a.project); os.makedirs(os.path.join(P, 'thumbs'), exist_ok=True)
    srs = osr.SpatialReference(); srs.ImportFromEPSG(a.epsg); wkt = srs.ExportToWkt()

    cfgp = os.path.join(P, 'project.json')
    cfg = json.load(open(cfgp)) if os.path.exists(cfgp) else {}
    cfg.setdefault('name', a.name or os.path.basename(P)); cfg['epsg'] = a.epsg
    cfg.setdefault('port', a.port); cfg.setdefault('sources_root', '.')
    cfg.setdefault('zoom', a.zoom); cfg.setdefault('groups', {})
    cfg.setdefault('render', dict(res=0.5, quality=75, block=2048, overviews=11, cog_name='', display_name='',
                                  cog_url_prefix='https://<your-bucket>/'))
    if a.boundaries:
        dst = os.path.join(P, 'boundaries.geojson')
        if os.path.abspath(a.boundaries) != dst:
            import shutil; shutil.copyfile(a.boundaries, dst)
        cfg['boundaries'] = dict(file='boundaries.geojson', label_field=a.label_field, title=a.boundaries_title)

    shp = os.path.join(P, 'sheets.json')
    sheets = json.load(open(shp)) if os.path.exists(shp) else []
    known = {os.path.normcase(os.path.normpath(os.path.join(P, s['rel']))) for s in sheets}
    nxt = max([int(s['id']) for s in sheets] + [-1]) + 1
    files = find_sources(a.sources, a.recursive)
    new = [f for f in files if os.path.normcase(os.path.normpath(f)) not in known]
    width = 4 if nxt + len(new) > 1000 else 3
    print('%d source files, %d new' % (len(files), len(new)), flush=True)
    placed = []
    for f in new:
        sid = str(nxt).zfill(width); nxt += 1
        tp = os.path.join(P, 'thumbs', sid + '.png')
        is_pdf = f.lower().endswith('.pdf')
        if is_pdf:
            d72 = gdal.OpenEx(f, gdal.OF_RASTER, open_options=['DPI=72']); ptw, pth = d72.RasterXSize, d72.RasterYSize
            A_full = georef_of(f, d72, a.epsg); d72 = None
            td = max(1, int(a.thumb_max * 72 / max(ptw, pth)))
            d = gdal.OpenEx(f, gdal.OF_RASTER, open_options=['DPI=%d' % td])
            arr = d.ReadAsArray(); d = None
            pdf_dpi = round(min(300.0, 14000.0 * 72.0 / max(ptw, pth)), 2)
            k_full = pdf_dpi / td; k_geo = 72.0 / td          # thumb px -> PDF px @72 (georef_of was read at 72 dpi)
            extra = dict(thumb_dpi=float(td), pt_w=ptw, pt_h=pth)
        else:
            d = gdal.Open(f); w, h = d.RasterXSize, d.RasterYSize; A_full = georef_of(f, d, a.epsg)
            s = min(1.0, a.thumb_max / max(w, h))
            arr = d.ReadAsArray(buf_xsize=max(1, int(round(w * s))), buf_ysize=max(1, int(round(h * s))), resample_alg=gdal.GRIORA_Average)
            d = None
            pdf_dpi = None; k_full = k_geo = 1.0 / s
            extra = dict(thumb_dpi=1.0, pt_w=w, pt_h=h, src_scale=1.0 / s)
        arr = np.asarray(arr)
        if arr.ndim == 2: arr = np.dstack([arr] * 3)
        else: arr = arr[:3].transpose(1, 2, 0)
        if arr.dtype != np.uint8:
            lo, hi = np.percentile(arr, (1, 99)); arr = np.clip((arr - lo) / max(hi - lo, 1e-9) * 255, 0, 255).astype(np.uint8)
        cv2.imwrite(tp, cv2.cvtColor(np.ascontiguousarray(arr), cv2.COLOR_RGB2BGR))
        th, tw = arr.shape[:2]
        rel = os.path.relpath(f, os.path.normpath(os.path.join(P, cfg['sources_root'])))
        grp = os.path.basename(os.path.dirname(f)) if a.group_by == 'folder' else ''
        rec = dict(id=sid, file=os.path.basename(f), rel=rel, zone=grp, ward=os.path.splitext(os.path.basename(f))[0],
                   tw=tw, th=th, pw=tw, ph=th, **extra)
        if A_full is not None:
            At = np.c_[A_full[:, :2] * k_geo, A_full[:, 2]]
            rec.update(A=At.tolist(), tier='accepted', source='georeference in the source file')
            write_vrts(P, rec, At, f, k_full, pdf_dpi, wkt); placed.append(sid)
        else:
            rec.update(A=None, tier='unplaced', source='not georeferenced')
        if grp and grp not in cfg['groups']:
            cfg['groups'][grp] = grp
        sheets.append(rec)
        print(sid, rec['file'], rec['tier'], flush=True)
    json.dump(sheets, open(shp, 'w'), indent=0)

    if 'center' not in cfg:
        if a.center:
            cfg['center'] = list(a.center)
        else:
            t = osr.SpatialReference(); t.ImportFromEPSG(4326); t.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
            ct = osr.CoordinateTransformation(srs, t)
            cs = [np.asarray(s['A']) @ [s['tw'] / 2, s['th'] / 2, 1] for s in sheets if s.get('A')]
            if cs:
                c = np.mean(cs, 0); cfg['center'] = [round(v, 5) for v in ct.TransformPoint(float(c[0]), float(c[1]))[:2]]
            elif a.boundaries:
                g = json.load(open(os.path.join(P, 'boundaries.geojson')))
                pts = np.array([q[:2] for f in g['features'] for q in _coords(f['geometry'])])
                cfg['center'] = [round(float(v), 5) for v in (pts.min(0) + pts.max(0)) / 2]
            else:     # centre of the UTM zone on the equator
                z = a.epsg % 100; cfg['center'] = [z * 6 - 183, 0]; cfg['zoom'] = 6
    json.dump(cfg, open(cfgp, 'w'), indent=2)

    if placed:
        sys.path.insert(0, PKG)
        import masks as MK
        MK.configure(P); MK.init(force=False, log=lambda *x: None); MK.rebuild()
    print('project ready: %s  (%d sheets, %d placed)' % (P, len(sheets), sum(1 for s in sheets if s.get('A'))))
    print('start the app:  start_app.bat "%s"' % P)


def _coords(g):
    t, c = g['type'], g['coordinates']
    if t == 'Point': return [c]
    if t in ('LineString', 'MultiPoint'): return c
    if t in ('Polygon', 'MultiLineString'): return [p for r in c for p in r]
    if t == 'MultiPolygon': return [p for poly in c for r in poly for p in r]
    return []


if __name__ == '__main__':
    main()
