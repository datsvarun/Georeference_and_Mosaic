"""Jigsaw masks for a Georeference & Mosaic project.

  area  - the usable part of each sheet (in THUMBNAIL px, so it follows the sheet when it is re-georeferenced)
  cut   - the piece of the jigsaw the sheet supplies (project CRS). Where usable areas overlap, the seam runs down
          the middle (each point goes to the sheet it lies deepest inside); a hand-drawn area beats an automatic one;
          an inset (detail sheet inside a bigger one) beats the sheet under it; locked cuts are kept as drawn.

Project files: masks/<id>.json, masks/cutlines/<id>.geojson, masks/jigsaw.geojson. Call configure(project_dir) first.
"""
import os, re, json, glob, time
import numpy as np
import cv2

W = APP = TH = VRT = MK = CUT = None
EPSG = 32643


def configure(project_dir):
    """Point this module at a project folder (the one with project.json)."""
    global W, APP, TH, VRT, MK, CUT, EPSG
    W = APP = os.path.abspath(project_dir)                    # sheets.json lives in the project folder
    TH = os.path.join(W, 'thumbs'); VRT = os.path.join(W, 'manual', 'vrt')
    MK = os.path.join(W, 'masks'); CUT = os.path.join(MK, 'cutlines')
    os.makedirs(CUT, exist_ok=True)
    cfg = os.path.join(W, 'project.json')
    if os.path.exists(cfg):
        EPSG = int(json.load(open(cfg)).get('epsg', EPSG))


if os.environ.get('GM_PROJECT'):
    configure(os.environ['GM_PROJECT'])
RES = 10.0               # jigsaw raster resolution, metres
MIN_PIECE_PX = 30        # drop jigsaw crumbs smaller than this (x RES^2 m2)


# ------------------------------------------------------------------ sheets and transforms
def sheets():
    return {s['id']: s for s in json.load(open(os.path.join(APP, 'sheets.json')))}


def fit_h(src, dst):
    """Least-squares homography src -> dst (exact for 4 points; equals the affine when the points are affine).
    Points are normalised first: UTM coordinates are far too large for a raw DLT."""
    src = np.asarray(src, float); dst = np.asarray(dst, float)

    def nrm(p):
        c = p.mean(0); s = np.sqrt(2) / max(np.sqrt(((p - c) ** 2).sum(1)).mean(), 1e-9)
        return np.array([[s, 0, -s * c[0]], [0, s, -s * c[1]], [0, 0, 1]])
    Ts, Td = nrm(src), nrm(dst)
    s = (np.c_[src, np.ones(len(src))] @ Ts.T)[:, :2]; d = (np.c_[dst, np.ones(len(dst))] @ Td.T)[:, :2]
    M = []
    for (x, y), (u, v) in zip(s, d):
        M.append([-x, -y, -1, 0, 0, 0, u * x, u * y, u]); M.append([0, 0, 0, -x, -y, -1, v * x, v * y, v])
    H = np.linalg.svd(np.asarray(M))[2][-1].reshape(3, 3)
    H = np.linalg.inv(Td) @ H @ Ts
    return H / H[2, 2]


def gcps_of(sid):
    """GCPs of manual/vrt/<id>_thumb.vrt as (pixel, map) arrays - read from the XML, no GDAL needed."""
    import re
    txt = open(os.path.join(VRT, sid + '_thumb.vrt'), encoding='utf8').read()
    g = re.findall(r'<GCP\b([^>]*)/?>', txt)
    num = lambda a, k: float(re.search(r'\b%s="([^"]+)"' % k, a).group(1))
    P = np.array([[num(a, 'Pixel'), num(a, 'Line')] for a in g]); X = np.array([[num(a, 'X'), num(a, 'Y')] for a in g])
    return P, X


def affine(sid):
    """thumbnail px -> UTM as a 3x3 homography, fitted to the GCPs in manual/vrt/<id>_thumb.vrt (what the render
    uses). For affine georeferences the last row is [0, 0, 1]; '4 corners' georeferences are projective."""
    P, X = gcps_of(sid)
    A = np.linalg.lstsq(np.c_[P, np.ones(len(P))], X, rcond=None)[0].T
    if len(P) >= 9 and np.abs(np.c_[P, np.ones(len(P))] @ A.T - X).max() > 0.05:
        # the app writes a 6x6 grid of points for '4 corners' (projective) georeferences; only use a homography
        # when the points really lie on one - a few hand-placed control points are always fitted as an affine,
        # exactly like the renderer does
        Hm = fit_h(P, X)
        if np.abs(fwd(Hm, P) - X).max() < 0.05:
            return Hm
    return np.vstack([A, [0, 0, 1]])


def affines():
    return {sid: affine(sid) for sid in sheets() if os.path.exists(os.path.join(VRT, sid + '_thumb.vrt'))}


def _h3(A):
    A = np.asarray(A, float)
    return A if A.shape == (3, 3) else np.vstack([A, [0, 0, 1]])


def fwd(A, pts):
    p = np.asarray(pts, float); H = _h3(A)
    q = np.c_[p, np.ones(len(p))] @ H.T
    return q[:, :2] / q[:, 2:3]


def inv(A, pts):
    return fwd(np.linalg.inv(_h3(A)), pts)


def mp_map(mp, f):
    return [[f(np.asarray(r, float)).tolist() for r in poly] for poly in mp]


# ------------------------------------------------------------------ automatic sheet area
def detect_area(sid):
    """Usable part of the scan: flood the white padding / black scan border in from the image edge."""
    im = cv2.imread(os.path.join(TH, sid + '.png'), cv2.IMREAD_COLOR)
    h, w = im.shape[:2]
    mn, mx = im.min(2), im.max(2)
    # only FLAT padding counts as background: clean white paper still has scan texture, padding has none
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32)
    mu = cv2.blur(g, (7, 7)); sd = np.sqrt(np.maximum(cv2.blur(g * g, (7, 7)) - mu * mu, 0))
    bg = (((mn >= 247) & (sd < 2.5)) | ((mx <= 70) & (sd < 10))).astype(np.uint8)
    bg = cv2.morphologyEx(bg, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, lab = cv2.connectedComponents(bg, connectivity=4)
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    outside = np.isin(lab, edge[edge > 0])
    content = (~outside).astype(np.uint8)
    k = max(5, int(round(min(h, w) / 200)))
    content = cv2.morphologyEx(content, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(content, connectivity=4)
    if n < 2:
        return [[[[0, 0], [w, 0], [w, h], [0, h]]]]
    big = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    m = (lab == big).astype(np.uint8)
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)     # outer only = holes filled
    c = max(cs, key=cv2.contourArea)
    m = np.zeros_like(m); cv2.drawContours(m, [c], -1, 1, -1)
    m = cv2.erode(m, np.ones((3, 3), np.uint8), iterations=2)                 # trim the fringe
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea)
    c = cv2.approxPolyDP(c, 1.5, True)[:, 0, :]
    if cv2.contourArea(c.astype(np.float32)) < 0.25 * w * h:                  # detection failed -> whole image
        return [[[[0, 0], [w, 0], [w, h], [0, h]]]]
    return [[c.astype(float).tolist()]]


# ------------------------------------------------------------------ records
def rec_path(sid):
    return os.path.join(MK, sid + '.json')


def load_rec(sid):
    p = rec_path(sid)
    return json.load(open(p)) if os.path.exists(p) else None


def save_rec(r):
    r['modified'] = time.strftime('%Y-%m-%d %H:%M:%S')
    json.dump(r, open(rec_path(r['id']), 'w'))


def all_recs():
    return {os.path.basename(p)[:-5]: json.load(open(p)) for p in [p for p in glob.glob(os.path.join(MK, '*.json')) if re.match(r'^\d{3,4}\.json$', os.path.basename(p))]}


# ------------------------------------------------------------------ rasterising helpers
class Grid:
    def __init__(self, x0, y0, x1, y1, res=RES):
        self.x0, self.y1, self.res = x0, y1, res
        self.w = int(np.ceil((x1 - x0) / res)); self.h = int(np.ceil((y1 - y0) / res))

    def topx(self, pts):
        p = np.asarray(pts, float)
        return np.stack([(p[:, 0] - self.x0) / self.res, (self.y1 - p[:, 1]) / self.res], 1)

    def togeo(self, px):
        p = np.asarray(px, float)
        return np.stack([self.x0 + p[:, 0] * self.res, self.y1 - p[:, 1] * self.res], 1)

    def bbox(self, mp_utm, pad=2):
        pts = np.concatenate([np.asarray(r, float) for poly in mp_utm for r in poly])
        q = self.topx(pts)
        c0, r0 = np.floor(q.min(0)).astype(int) - pad; c1, r1 = np.ceil(q.max(0)).astype(int) + pad
        return max(c0, 0), max(r0, 0), min(c1, self.w), min(r1, self.h)

    def fill(self, mp_utm, box):
        c0, r0, c1, r1 = box
        m = np.zeros((r1 - r0, c1 - c0), np.uint8)
        for poly in mp_utm:
            rings = [np.round((self.topx(r) - [c0, r0]) * 8).astype(np.int32) for r in poly if len(r) >= 3]
            if not rings:
                continue
            o = np.zeros_like(m); cv2.fillPoly(o, rings[:1], 1, shift=3)
            for hole in rings[1:]:
                cv2.fillPoly(o, [hole], 0, shift=3)
            m |= o
        return m

    def vectorise(self, m, box, eps=0.6):
        c0, r0, _, _ = box
        cs, hier = cv2.findContours(m.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        out = []
        if hier is None:
            return out
        hier = hier[0]
        for i, c in enumerate(cs):
            if hier[i][3] != -1 or cv2.contourArea(c) < MIN_PIECE_PX:
                continue
            rings = [c]
            j = hier[i][2]
            while j != -1:
                if cv2.contourArea(cs[j]) >= 4:
                    rings.append(cs[j])
                j = hier[j][0]
            poly = []
            for r in rings:
                a = cv2.approxPolyDP(r, eps, True)[:, 0, :].astype(float) + [c0 + 0.5, r0 + 0.5]
                if len(a) >= 3:
                    poly.append(np.round(self.togeo(a), 2).tolist())
            if poly:
                out.append(poly)
        return out


def mp_area(mp):
    def ra(r):
        r = np.asarray(r, float); x, y = r[:, 0], r[:, 1]
        return abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2
    return sum(ra(p[0]) - sum(ra(h) for h in p[1:]) for p in mp)


# ------------------------------------------------------------------ initial setup
def res_m(s, A):
    """metres per full-resolution render pixel (smaller = sharper)."""
    H = _h3(A)
    if s.get('src_scale'):          # image source: full-resolution px per thumbnail px
        return float(np.sqrt(abs(np.linalg.det(H[:2, :2] / H[2, 2])))) / s['src_scale']
    dpi = min(300.0, 14000.0 * 72.0 / max(s['pt_w'], s['pt_h']))
    return float(np.sqrt(abs(np.linalg.det(H[:2, :2] / H[2, 2])))) * s['thumb_dpi'] / dpi


def init(force=False, log=print):
    """Create a record for every sheet: detected area, duplicate exclusion, inset levels. Keeps existing
    records unless force=True."""
    S = sheets(); AF = affines(); R = all_recs()
    TIER = {'manual': 0, 'accepted': 1, 'zoom': 2, 'grid+match': 3, 'probable': 4, 'grid': 5, 'approximate': 6, 'weak': 7}
    for sid in sorted(AF):
        if sid in R and not force:
            continue
        a = detect_area(sid)
        R[sid] = dict(id=sid, file=S[sid]['file'], area=a, area_auto=a, area_edited=False, include=True,
                      include_auto=True, level=0, cut=[], cut_locked=False, status='auto', dup_of=None, note='')
    # areas in UTM on a common grid
    U = {sid: mp_map(R[sid]['area'], lambda p, A=AF[sid]: fwd(A, p)) for sid in R if sid in AF}
    allp = np.concatenate([np.asarray(r) for mp in U.values() for poly in mp for r in poly])
    G = Grid(*(allp.min(0) - 200), *(allp.max(0) + 200))
    box = {k: G.bbox(v) for k, v in U.items()}; msk = {k: G.fill(v, box[k]) for k, v in U.items()}
    area = {k: int(m.sum()) for k, m in msk.items()}

    def inter(a, b):
        A_, B_ = box[a], box[b]
        c0, r0, c1, r1 = max(A_[0], B_[0]), max(A_[1], B_[1]), min(A_[2], B_[2]), min(A_[3], B_[3])
        if c0 >= c1 or r0 >= r1:
            return 0
        ma = msk[a][r0 - A_[1]:r1 - A_[1], c0 - A_[0]:c1 - A_[0]]; mb = msk[b][r0 - B_[1]:r1 - B_[1], c0 - B_[0]:c1 - B_[0]]
        return int((ma & mb).sum())
    ks = sorted(U); dup = []; inset = []
    for i, a in enumerate(ks):
        for b in ks[i + 1:]:
            I = inter(a, b)
            if not I:
                continue
            iou = I / (area[a] + area[b] - I)
            if iou > 0.7:
                dup.append((a, b))
            else:
                for small, big in ((a, b), (b, a)):
                    if I / area[small] > 0.8 and area[small] < 0.5 * area[big]:
                        inset.append((small, big))
    if force or not any(R[k].get('_init') for k in R):
        # duplicate groups: keep the sharpest scan (then the better georeference tier)
        parent = {k: k for k in ks}

        def f(x):
            while parent[x] != x:
                x = parent[x]
            return x
        for a, b in dup:
            parent[f(a)] = f(b)
        groups = {}
        for k in ks:
            groups.setdefault(f(k), []).append(k)
        for g in groups.values():
            if len(g) < 2:
                continue
            g.sort(key=lambda k: (round(res_m(S[k], AF[k]), 2), TIER.get(S[k].get('tier'), 9), k))
            for k in g[1:]:
                R[k].update(include=False, include_auto=False, dup_of=g[0],
                            note='duplicate scan of %s (kept the sharper one)' % g[0])
            log('duplicates %s -> keep %s' % (g, g[0]))
        lev = {k: 0 for k in ks}
        for _ in range(4):
            for small, big in inset:
                if R[big]['include']:
                    lev[small] = max(lev[small], lev[big] + 1)
        for k in ks:
            R[k]['level'] = lev[k]; R[k]['_init'] = True
        log('insets %s' % [(s, b) for s, b in inset])
    for r in R.values():
        save_rec(r)
    return R


# ------------------------------------------------------------------ jigsaw
def rebuild(log=print):
    """Recompute every unlocked cut from the areas; locked cuts are kept. Writes cutlines + jigsaw.geojson."""
    t = time.time()
    AF = affines(); R = all_recs()
    inc = [k for k in sorted(R) if R[k]['include'] and k in AF]
    U = {k: mp_map(R[k]['area'], lambda p, A=AF[k]: fwd(A, p)) for k in inc}
    allp = np.concatenate([np.asarray(r) for mp in U.values() for poly in mp for r in poly])
    G = Grid(*(allp.min(0) - 300), *(allp.max(0) + 300))
    owner = np.full((G.h, G.w), -1, np.int16); best = np.full((G.h, G.w), -1.0, np.float32)
    locked = np.zeros((G.h, G.w), bool); cover = np.zeros((G.h, G.w), bool)
    idx = {k: i for i, k in enumerate(inc)}
    for k in inc:                                     # locked cuts claim their ground first
        if R[k]['cut_locked'] and R[k]['cut']:
            b = G.bbox(R[k]['cut']); m = G.fill(R[k]['cut'], b).astype(bool)
            v = owner[b[1]:b[3], b[0]:b[2]]; v[m] = idx[k]; locked[b[1]:b[3], b[0]:b[2]] |= m
    best_all = np.full((G.h, G.w), -1.0, np.float32); owner_all = np.full((G.h, G.w), -1, np.int16)
    for k in inc:
        b = G.bbox(U[k], pad=3); m = G.fill(U[k], b)
        cover[b[1]:b[3], b[0]:b[2]] |= m.astype(bool)
        d = cv2.distanceTransform(m, cv2.DIST_L2, 5) * RES
        # priority: inset level, then a hand-drawn area (the user said 'this is the usable map') over an automatic
        # one, then depth inside the area
        pri = R[k].get('level', 0) * 1e5 + (5e4 if R[k].get('area_edited') else 0)
        sc = np.where(m > 0, pri + d, -1).astype(np.float32)
        sl = (slice(b[1], b[3]), slice(b[0], b[2]))
        ua = (sc > best_all[sl]) & (m > 0)                    # who would own it if nothing were locked
        best_all[sl][ua] = sc[ua]; owner_all[sl][ua] = idx[k]
        if R[k]['cut_locked'] and R[k]['cut']:
            continue
        upd = (sc > best[sl]) & ~locked[sl] & (m > 0)
        best[sl][upd] = sc[upd]; owner[sl][upd] = idx[k]
    # Nothing but duplicates is ever dropped: ground that some sheet shows but no cut uses (e.g. land outside a
    # locked ward-boundary cut) goes to the sheet it lies deepest inside, and is added to that sheet's cut.
    gap0 = cover & (owner < 0)
    owner[gap0] = owner_all[gap0]
    if gap0.any():
        from shapely.geometry import shape, mapping
        for k in inc:
            r = R[k]
            if not (r['cut_locked'] and r['cut']):
                continue
            b = G.bbox(U[k], pad=3); sl = (slice(b[1], b[3]), slice(b[0], b[2]))
            extra = (gap0[sl] & (owner[sl] == idx[k])).astype(np.uint8)
            if extra.sum() < 1:
                continue
            extra = cv2.dilate(extra, np.ones((3, 3), np.uint8)) & G.fill(U[k], b)
            add = G.vectorise(extra, b, eps=0.6)
            if not add:
                continue
            g = shape(dict(type='MultiPolygon', coordinates=[[q + [q[0]] for q in p] for p in r['cut']])).buffer(0).union(
                shape(dict(type='MultiPolygon', coordinates=[[q + [q[0]] for q in p] for p in add])).buffer(0))
            m_ = mapping(g)
            coords = m_['coordinates'] if m_['type'] == 'MultiPolygon' else [m_['coordinates']]
            r['cut'] = clean_mp([[list(map(list, q)) for q in p] for p in coords])
            save_rec(r)
            log('%s: added %.3f km2 of uncovered ground to its locked cut' % (k, mp_area(add) / 1e6))
    feats = []
    for k in inc:
        r = R[k]
        if not (r['cut_locked'] and r['cut']):
            b = G.bbox(U[k], pad=3)
            sl = (slice(b[1], b[3]), slice(b[0], b[2]))
            own = (owner[sl] == idx[k]).astype(np.uint8)
            own = cv2.dilate(own, np.ones((3, 3), np.uint8)) & G.fill(U[k], b)    # 1 px overlap, never a gap
            r['cut'] = G.vectorise(own, b)
            save_rec(r)
        write_cutline(k, r['cut'])
        feats.append(dict(type='Feature', properties=dict(id=k, file=r['file'], status=r['status'],
                     locked=r['cut_locked'], area_m2=round(mp_area(r['cut']))),
                     geometry=dict(type='MultiPolygon', coordinates=r['cut'])))
    for k in R:
        if k not in inc:
            if R[k]['cut']:
                R[k]['cut'] = []; save_rec(R[k])
            p = os.path.join(CUT, k + '.geojson')
            if os.path.exists(p):
                os.replace(p, p + '.excluded')
    # gaps: covered by some sheet's area but by no cut (only possible next to locked cuts)
    gap = (cover & (owner < 0)).astype(np.uint8)
    gaps = G.vectorise(gap, (0, 0, G.w, G.h), eps=0.8) if gap.sum() >= MIN_PIECE_PX else []
    json.dump(dict(type='FeatureCollection', crs=dict(type='name', properties=dict(name='urn:ogc:def:crs:EPSG::%d' % EPSG)),
                   features=feats), open(os.path.join(MK, 'jigsaw.geojson'), 'w'))
    info = dict(n=len(inc), gaps=gaps, gap_m2=round(mp_area(gaps)), secs=round(time.time() - t, 1))
    json.dump(info, open(os.path.join(MK, '_last_rebuild.json'), 'w'))
    log('jigsaw: %d sheets, gaps %d m2, %.1fs' % (len(inc), info['gap_m2'], info['secs']))
    return info


def write_cutline(sid, cut):
    # GDAL wants closed, valid rings
    cut = clean_mp([[r + [r[0]] if r[0] != r[-1] else r for r in poly] for poly in cut])
    cut = [[r if r[0] == r[-1] else r + [r[0]] for r in poly] for poly in cut]
    json.dump(dict(type='FeatureCollection', crs=dict(type='name', properties=dict(name='urn:ogc:def:crs:EPSG::%d' % EPSG)),
                   features=[dict(type='Feature', properties=dict(id=sid),
                                  geometry=dict(type='MultiPolygon', coordinates=cut))]),
              open(os.path.join(CUT, sid + '.geojson'), 'w'))


def clean_mp(mp):
    """Make a user-drawn multipolygon valid (self-intersections from freehand strokes)."""
    try:
        from shapely.geometry import shape, mapping, MultiPolygon, Polygon
        from shapely.validation import make_valid
        g = make_valid(shape(dict(type='MultiPolygon', coordinates=mp)))
        polys = [p for p in (g.geoms if hasattr(g, 'geoms') else [g]) if isinstance(p, (Polygon, MultiPolygon))]
        out = []
        for p in polys:
            for q in (p.geoms if isinstance(p, MultiPolygon) else [p]):
                if q.area > 0:
                    out.append([list(map(list, q.exterior.coords))] + [list(map(list, i.coords)) for i in q.interiors])
        return out
    except ImportError:
        return mp


if __name__ == '__main__':
    init(); rebuild()
