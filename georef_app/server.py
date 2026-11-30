"""Georeference & Mosaic - local web app server (needs GDAL: run with OSGeo4W / QGIS Python).

    python server.py <project folder> [--port N]        ->  http://localhost:<port>

Georeference tab - place each sheet (move/scale/rotate, control points, 4 corners); saves, per sheet:
  manual/<id>.json            transform + control points (thumbnail px -> project CRS)
  manual/vrt/<id>_thumb.vrt   thumbnail with GCPs
  manual/vrt/<id>_pdf.vrt     the full-resolution source (PDF at a fixed DPI, or the image) with GCPs -> used to render
Masks tab - usable area per sheet (draw / erase / magic wand) and the jigsaw of cuts (masks/).
"""
import os, sys, json, time, math, re
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse

PKG = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(PKG, 'static')                       # the web page (shared by all projects)
_args = [a for a in sys.argv[1:]]
_port = None
if '--port' in _args:
    i = _args.index('--port'); _port = int(_args[i + 1]); del _args[i:i + 2]
W = os.path.abspath(_args[0] if _args else os.environ.get('GM_PROJECT', os.getcwd()))   # the project folder
if not os.path.exists(os.path.join(W, 'project.json')):
    sys.exit('No project.json in %s - create the project with new_project.py first' % W)
CFG = json.load(open(os.path.join(W, 'project.json')))
ROOT = os.path.normpath(os.path.join(W, CFG.get('sources_root', '.')))   # 'rel' paths in sheets.json are relative to this
TH = os.path.join(W, 'thumbs')
MAN = os.path.join(W, 'manual'); VRT = os.path.join(MAN, 'vrt')
os.makedirs(VRT, exist_ok=True)
EPSG = int(CFG.get('epsg', 32643))
PORT = _port or int(os.environ.get('GM_PORT', CFG.get('port', 8770)))

try:
    from osgeo import gdal, osr
    gdal.UseExceptions()
except Exception as ex:          # app still works; VRTs are written when GDAL is available
    gdal = None
    print('WARNING: GDAL not importable, VRT files will not be written:', ex)

import threading
sys.path.insert(0, PKG)
try:
    import masks as MK           # masks.py : sheet areas + jigsaw cuts
    MK.configure(W)
except Exception as ex:
    MK = None
    print('WARNING: masks.py not importable, the Masks tab is disabled:', ex)
MLOCK = threading.Lock()


def masks_payload():
    recs = MK.all_recs()
    AF = {k: v.tolist() for k, v in MK.affines().items()}
    for k, r in recs.items():
        r['A'] = AF.get(k)
        r.pop('area_auto', None)
    p = os.path.join(MK.MK, '_last_rebuild.json')
    last = json.load(open(p)) if os.path.exists(p) else {}
    return dict(ok=True, recs=recs, last=last)


def mask_update(body):
    """Save one sheet's mask edits. area: MultiPolygon in thumbnail px; cut: MultiPolygon in UTM."""
    sid = body['id']; r = MK.load_rec(sid)
    A = MK.affine(sid)
    area_changed = False
    if 'area' in body:
        r['area'] = MK.clean_mp(body['area']); r['area_edited'] = True; area_changed = True
    if body.get('reset_area'):
        r['area'] = r['area_auto']; r['area_edited'] = False; area_changed = True
    if 'cut' in body:
        r['cut'] = MK.clean_mp(body['cut']); r['cut_locked'] = True
        # a cut drawn past the usable area means the area was too tight: grow the area to include it
        # (instead of clipping the new cut away again)
        if 'area' not in body and r['cut']:
            from shapely.geometry import shape, mapping
            cut_px = MK.mp_map(r['cut'], lambda p: MK.inv(A, p))
            g = shape(dict(type='MultiPolygon', coordinates=r['area'])).buffer(0)
            c = shape(dict(type='MultiPolygon', coordinates=cut_px)).buffer(0)
            if c.difference(g).area > 1.0:
                u = mapping(g.union(c))
                coords = u['coordinates'] if u['type'] == 'MultiPolygon' else ([u['coordinates']] if u['type'] == 'Polygon' else [])
                r['area'] = MK.clean_mp([[list(map(list, ring)) for ring in poly] for poly in coords])
                r['area_edited'] = True; area_changed = True
    if body.get('unlock_cut'):
        r['cut_locked'] = False
        if r['status'] == 'confirmed':
            r['status'] = 'edited'
    if 'include' in body:
        r['include'] = bool(body['include'])
    if r['cut_locked'] and r['cut'] and ('cut' in body or area_changed):
        # a locked cut never reaches outside the sheet's usable area
        from shapely.geometry import shape, mapping
        a_utm = MK.mp_map(r['area'], lambda p: MK.fwd(A, p))
        g = shape(dict(type='MultiPolygon', coordinates=r['cut'])).buffer(0).intersection(
            shape(dict(type='MultiPolygon', coordinates=a_utm)).buffer(0))
        m = mapping(g)
        coords = m['coordinates'] if m['type'] == 'MultiPolygon' else ([m['coordinates']] if m['type'] == 'Polygon' else [])
        r['cut'] = MK.clean_mp([[list(map(list, ring)) for ring in poly] for poly in coords])
    if body.get('status'):
        r['status'] = body['status']
        if body['status'] == 'confirmed':
            r['cut_locked'] = True
    elif r['status'] == 'auto' and (area_changed or 'cut' in body or 'include' in body):
        r['status'] = 'edited'
    MK.save_rec(r)
    MK.rebuild(log=lambda *a: None)
    out = masks_payload()
    out['blocked_by'] = blockers(sid) if (area_changed or 'cut' in body) else []
    return out


def blockers(sid):
    """Locked cuts of OTHER sheets that cover part of this sheet's usable area (they win over it in the jigsaw)."""
    try:
        from shapely.geometry import shape
        R = MK.all_recs(); r = R[sid]; A = MK.affine(sid)
        a = shape(dict(type='MultiPolygon', coordinates=MK.mp_map(r['area'], lambda p: MK.fwd(A, p)))).buffer(0)
        mine = shape(dict(type='MultiPolygon', coordinates=r['cut'])).buffer(0) if r['cut'] else None
        out = []
        for k, o in R.items():
            if k == sid or not o['include'] or not o['cut_locked'] or not o['cut']:
                continue
            c = shape(dict(type='MultiPolygon', coordinates=o['cut'])).buffer(0)
            x = c.intersection(a)
            if mine is not None:
                x = x.difference(mine)
            if x.area > 2000:
                out.append(dict(id=k, file=o['file'], km2=round(x.area / 1e6, 3)))
        return sorted(out, key=lambda z: -z['km2'])
    except Exception as ex:
        return [dict(id='?', file='blocker check failed: %r' % ex, km2=0)]


def sheets():
    data = json.load(open(os.path.join(W, 'sheets.json')))
    recs = MK.all_recs() if MK is not None else {}
    for s in data:
        p = os.path.join(MAN, s['id'] + '.json')
        if os.path.exists(p):
            m = json.load(open(p))
            s.update(A=m['A'], H=m.get('H'), gcps=m.get('gcps', []), tier='manual',
                     source='manual (%s)' % m.get('method', ''), method=m.get('method', ''), saved=m.get('saved'))
        r = recs.get(s['id'])
        if r and not r['include'] and r.get('dup_of'):
            s['dup_of'] = r['dup_of']            # duplicate scan: hidden in the georeference tab
    return data


def apply(A, x, y):
    """thumbnail px -> UTM for a 2x3 affine or a 3x3 homography."""
    X = A[0][0] * x + A[0][1] * y + A[0][2]; Y = A[1][0] * x + A[1][1] * y + A[1][2]
    if len(A) == 3:
        w = A[2][0] * x + A[2][1] * y + A[2][2]; X /= w; Y /= w
    return X, Y


def is_projective(H):
    return H is not None and len(H) == 3 and (abs(H[2][0]) > 1e-12 or abs(H[2][1]) > 1e-12)


def affine_of(H, s):
    """best affine (2x3) for a homography - kept in manual/<id>.json for older tools."""
    import numpy as np
    P = np.array([[x, y] for x in np.linspace(0, s['tw'], 5) for y in np.linspace(0, s['th'], 5)])
    X = np.array([apply(H, x, y) for x, y in P])
    return np.linalg.lstsq(np.c_[P, np.ones(len(P))], X, rcond=None)[0].T.tolist()


def pdf_dpi(s):
    # full-resolution render DPI for the final mosaic: up to 300 dpi, capped at ~14000 px on the long side
    return round(min(300.0, 14000.0 * 72.0 / max(s['pt_w'], s['pt_h'])), 2)


def write_vrts(s, A, gcps, H=None):
    if gdal is None:
        return {}
    srs = osr.SpatialReference(); srs.ImportFromEPSG(EPSG); wkt = srs.ExportToWkt()
    pts = list(gcps)
    if is_projective(H):    # 4 corners / projective fit: a 6x6 grid of points that lie exactly on the homography
        pts = []
        for fy in (0, .2, .4, .6, .8, 1):
            for fx in (0, .2, .4, .6, .8, 1):
                x, y = fx * s['tw'], fy * s['th']
                X, Y = apply(H, x, y)
                pts.append(dict(px=x, py=y, X=X, Y=Y))
    elif len(pts) < 3:      # move/scale/rotate only: synthesise control points from the transform
        pts = []
        for fx, fy in ((0, 0), (1, 0), (1, 1), (0, 1), (.5, .5), (.5, 0), (1, .5), (.5, 1), (0, .5)):
            x, y = fx * s['tw'], fy * s['th']
            X, Y = apply(A, x, y)
            pts.append(dict(px=x, py=y, X=X, Y=Y))
    out = {}
    # 1) thumbnail
    tp = os.path.join(VRT, s['id'] + '_thumb.vrt')
    g = [gdal.GCP(p['X'], p['Y'], 0, p['px'], p['py']) for p in pts]
    gdal.Translate(tp, os.path.join(TH, s['id'] + '.png'), format='VRT', GCPs=g, outputSRS=wkt)
    out['thumb_vrt'] = tp
    # 2) original PDF at fixed DPI (thumbnail px * dpi/thumb_dpi = PDF px)
    pdf = os.path.join(ROOT, s['rel'])
    is_img = not pdf.lower().endswith('.pdf')
    if is_img:      # image source: full-resolution px per thumbnail px
        dpi = None; k = s.get('src_scale') or 1.0
    else:
        dpi = pdf_dpi(s); k = dpi / s['thumb_dpi']
    src = gdal.Open(pdf) if is_img else gdal.OpenEx(pdf, gdal.OF_RASTER, open_options=['DPI=%g' % dpi])
    gp = [gdal.GCP(p['X'], p['Y'], 0, p['px'] * k, p['py'] * k) for p in pts]
    pp = os.path.join(VRT, s['id'] + '_pdf.vrt')
    gdal.Translate(pp, src, format='VRT', GCPs=gp, outputSRS=wkt)
    src = None
    txt = open(pp, encoding='utf8').read()
    if not is_img and '<OpenOptions>' not in txt:       # make sure the VRT re-opens the PDF at the same DPI
        txt = re.sub(r'(<SourceFilename[^>]*>[^<]*</SourceFilename>)',
                     r'\1<OpenOptions><OOI key="DPI">%g</OOI></OpenOptions>' % dpi, txt)
        open(pp, 'w', encoding='utf8').write(txt)
    chk = gdal.Open(pp)
    out.update(pdf_vrt=pp, pdf_dpi=dpi, pdf_size=[chk.RasterXSize, chk.RasterYSize], n_gcps=len(pts))
    chk = None
    # QGIS georeferencer points file (thumbnail pixels; QGIS uses -y for pixel rows)
    with open(os.path.join(VRT, s['id'] + '_thumb.png.points'), 'w') as f:
        f.write('#CRS: EPSG:%d\nmapX,mapY,sourceX,sourceY,enable,dX,dY,residual\n' % EPSG)
        for p in pts:
            f.write('%.3f,%.3f,%.3f,%.3f,1,0,0,0\n' % (p['X'], p['Y'], p['px'], -p['py']))
    return out


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=APP, **k)

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path).path
        if u == '/api/sheets':
            return self._json(sheets())
        if u == '/api/config':
            return self._json(CFG)
        if u == '/boundaries.geojson':
            b = (CFG.get('boundaries') or {}).get('file')
            p = os.path.join(W, b) if b else None
            if not p or not os.path.exists(p):
                return self._json(dict(type='FeatureCollection', features=[]))
            data = open(p, 'rb').read()
            self.send_response(200); self.send_header('Content-Type', 'application/geo+json')
            self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)
            return
        if u == '/api/masks':
            if MK is None:
                return self._json(dict(ok=False, error='masks.py not available'), 500)
            with MLOCK:
                return self._json(masks_payload())
        m = re.match(r'^/thumbs/(\d{3,4})\.png$', u)
        if m:   # previews are the thumbnails in <project>/thumbs
            p = os.path.join(TH, m.group(1) + '.png')
            if not os.path.exists(p):
                return self._json(dict(error='not found'), 404)
            b = open(p, 'rb').read()
            self.send_response(200)
            self.send_header('Content-Type', 'image/png')
            self.send_header('Content-Length', str(len(b)))
            self.send_header('Cache-Control', 'max-age=86400')
            self.end_headers()
            self.wfile.write(b)
            return
        return super().do_GET()

    def do_POST(self):
        u = urlparse(self.path).path
        n = int(self.headers.get('Content-Length', 0))
        body = json.loads(self.rfile.read(n) or b'{}')
        try:
            if u == '/api/save':
                sid = body['id']
                s = next(x for x in sheets() if x['id'] == sid)
                Hn = body.get('H')
                if Hn is not None and not is_projective(Hn):
                    Hn = None
                A = affine_of(Hn, s) if Hn else body['A']
                rec = dict(id=sid, file=s['file'], A=A, H=Hn, gcps=body.get('gcps', []), method=body.get('method', ''),
                           rms_m=body.get('rms'), saved=time.strftime('%Y-%m-%d %H:%M:%S'))
                with MLOCK:
                    old = None
                    if MK is not None and os.path.exists(os.path.join(VRT, sid + '_thumb.vrt')):
                        try:
                            old = MK.affine(sid)
                        except Exception:
                            old = None
                    json.dump(rec, open(os.path.join(MAN, sid + '.json'), 'w'), indent=1)
                    info = write_vrts(s, rec['A'], rec['gcps'], Hn)
                    if MK is not None:
                        if not os.path.exists(MK.rec_path(sid)):   # first placement: create its mask record
                            MK.init(force=False, log=lambda *a: None)
                        r = MK.load_rec(sid)
                        if r and r['cut_locked'] and r['cut'] and old is not None:
                            # a hand-made cut moves with its sheet: map it through old^-1 then new
                            new = MK.affine(sid)
                            r['cut'] = MK.clean_mp(MK.mp_map(r['cut'], lambda p: MK.fwd(new, MK.inv(old, p))))
                            MK.save_rec(r)
                        MK.rebuild(log=lambda *a: None)
                return self._json(dict(ok=True, **info))
            if u == '/api/reset':
                p = os.path.join(MAN, body['id'] + '.json')
                if os.path.exists(p):
                    os.replace(p, p + '.bak')
                return self._json(dict(ok=True))
            if u == '/api/export_all':
                n = 0; skipped = []
                for s in sheets():
                    if s.get('A'):
                        write_vrts(s, s['A'], s.get('gcps') or [], s.get('H')); n += 1
                    else:
                        skipped.append(s['id'])
                return self._json(dict(ok=True, written=n, unplaced=skipped))
            if u == '/api/mask/save':
                with MLOCK:
                    return self._json(mask_update(body))
            if u == '/api/masks/rebuild':
                with MLOCK:
                    MK.rebuild(log=lambda *a: None)
                    return self._json(masks_payload())
        except Exception as ex:
            import traceback
            return self._json(dict(ok=False, error=repr(ex), tb=traceback.format_exc()[-800:]), 500)
        self._json(dict(ok=False, error='unknown endpoint'), 404)


if __name__ == '__main__':
    if MK is not None:          # pick up any mask changes made outside the app
        try:
            MK.rebuild(log=print)
        except Exception as ex:
            print('WARNING: jigsaw rebuild failed:', ex)
    print('%s - Georeference & Mosaic: http://localhost:%d  (project %s, EPSG:%d; Ctrl+C to stop)' % (CFG.get('name', ''), PORT, W, EPSG))
    ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
