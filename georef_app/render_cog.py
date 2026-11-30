"""Render a project's jigsaw into one web-map COG (EPSG:3857, RGBA).

    python render_cog.py <project folder> [--res 0.5] [--quality 75] [--block 2048] [--overviews 11] [--workers 1] [--threads 6]

Defaults come from project.json "render" (res, quality, block, overviews, cog_name, display_name, cog_url_prefix).
Environment: COG_THREADS (threads for WebP compression, default ALL_CPUS - lower it if RAM is short),
GDAL_CACHEMAX (MB, default 2048).
1. every sheet in the jigsaw is warped from manual/vrt/<id>_pdf.vrt to EPSG:3857 on one aligned grid and cut with
   masks/cutlines/<id>.geojson -> render/sheets_3857/<id>.tif (lossless ZSTD + alpha); sheets that come out blank
   (a PDF that failed to render, e.g. out of memory) are re-warped once
2. render/mosaic_3857.vrt   3. render/<cog_name>  (COG: WebP, pixel interleave, tiles, overviews 2..2^n)
4. render/cities_entry.json  (name, cogUrl, center, zoom - e.g. for a cities.json of a web viewer)
"""
import os, re, sys, glob, json, math, time, argparse, subprocess
import numpy as np
from osgeo import gdal, osr
gdal.UseExceptions()
PKG = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PKG)
if len(sys.argv) < 2 or sys.argv[1].startswith('-'):
    sys.exit(__doc__)
W = os.path.abspath(sys.argv.pop(1))           # project folder
CFG = json.load(open(os.path.join(W, 'project.json'))); RC = CFG.get('render', {})
VRT = os.path.join(W, 'manual', 'vrt'); MK = os.path.join(W, 'masks'); CUT = os.path.join(MK, 'cutlines')
OUT = os.path.join(W, 'render'); SH = os.path.join(OUT, 'sheets_3857')
os.makedirs(SH, exist_ok=True)
LOG = os.path.join(OUT, 'render.log'); PROG = os.path.join(OUT, 'progress.json')
LAT = float(CFG.get('center', [0, 0])[1])     # Web Mercator scale factor 1/cos(lat): --res stays ground metres


def log(*a):
    s = time.strftime('%H:%M:%S ') + ' '.join(str(x) for x in a)
    print(s, flush=True); open(LOG, 'a', encoding='utf8').write(s + '\n')


def prog(**k):
    p = json.load(open(PROG)) if os.path.exists(PROG) else {}
    p.update(k); json.dump(p, open(PROG, 'w'))


def render_one(sid, res, threads):
    from masks import fit_h, fwd
    p = os.path.join(VRT, sid + '_pdf.vrt'); cut = os.path.join(CUT, sid + '.geojson')
    dst = os.path.join(SH, sid + '.tif'); tmp = dst + '.part.tif'
    ds = gdal.Open(p); g = ds.GetGCPs(); ds = None
    P = np.array([[c.GCPPixel, c.GCPLine] for c in g]); X = np.array([[c.GCPX, c.GCPY] for c in g])
    A = np.linalg.lstsq(np.c_[P, np.ones(len(P))], X, rcond=None)[0]
    affine_ok = np.abs(np.c_[P, np.ones(len(P))] @ A - X).max() < 0.5
    opts = dict(format='GTiff', dstSRS='EPSG:3857', xRes=res, yRes=res, targetAlignedPixels=True,
                cutlineDSName=cut, cropToCutline=True, dstAlpha=True, resampleAlg='cubic',
                multithread=True, warpMemoryLimit=1024, warpOptions=['NUM_THREADS=%d' % threads],
                creationOptions=['COMPRESS=ZSTD', 'PREDICTOR=2', 'ZSTD_LEVEL=1', 'TILED=YES', 'BLOCKXSIZE=512',
                                 'BLOCKYSIZE=512', 'BIGTIFF=IF_SAFER', 'NUM_THREADS=%d' % threads])
    how = 'affine'
    if not affine_ok and len(g) >= 9 and np.abs(fwd(fit_h(P, X), P) - X).max() < 0.5:
        opts['transformerOptions'] = ['METHOD=GCP_HOMOGRAPHY']; how = 'homography (4 corners)'
    elif not affine_ok and len(g) > 5:
        opts['transformerOptions'] = ['METHOD=GCP_TPS']; how = 'thin-plate spline'
    else:
        # name the method: with exactly 4 GCPs, GDAL >= 3.10 otherwise picks a homography by itself
        opts['transformerOptions'] = ['METHOD=GCP_POLYNOMIAL', 'MAX_GCP_ORDER=1']
    t = time.time()
    for attempt in (1, 2):
        gdal.Warp(tmp, p, **opts)
        # a PDF that fails to render (e.g. out of memory) comes out as plain white: check, and warp once more
        chk = gdal.Open(tmp); b = chk.ReadAsArray(buf_xsize=max(1, chk.RasterXSize // 32), buf_ysize=max(1, chk.RasterYSize // 32)); chk = None
        op = b[3] > 0
        blank = op.any() and bool(((b[0] >= 250) & (b[1] >= 250) & (b[2] >= 250))[op].all())
        if not blank:
            break
        log(sid, 'came out blank (white) - %s' % ('retrying' if attempt == 1 else 'kept; check the source / memory'))
    os.replace(tmp, dst)
    d = gdal.Open(dst)
    log(sid, '%s, %dx%d px, %.0fs' % (how, d.RasterXSize, d.RasterYSize, time.time() - t))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--res', type=float, default=RC.get('res', 0.5), help='ground metres per pixel')
    ap.add_argument('--quality', type=int, default=RC.get('quality', 75))
    ap.add_argument('--block', type=int, default=RC.get('block', 2048))
    ap.add_argument('--overviews', type=int, default=RC.get('overviews', 11), help='overview levels: 2,4,8 ... 2^n')
    ap.add_argument('--workers', type=int, default=1)
    ap.add_argument('--threads', type=int, default=12)
    ap.add_argument('--one', default='')
    ap.add_argument('--force', default='', help='comma-separated sheet ids to re-render even if up to date')
    ap.add_argument('--mres', type=float, default=0)
    a = ap.parse_args()
    gdal.SetConfigOption('GDAL_CACHEMAX', os.environ.get('GDAL_CACHEMAX', '2048'))
    mres = a.mres or round(a.res / math.cos(math.radians(LAT)), 4)
    if a.one:
        try:
            render_one(a.one, mres, a.threads)
        except Exception as ex:
            log(a.one, 'FAILED', repr(ex)); sys.exit(1)
        return
    recs = {os.path.basename(p)[:-5]: json.load(open(p)) for p in glob.glob(os.path.join(MK, '*.json')) if re.match(r'^\d{3,4}\.json$', os.path.basename(p))}
    use, todo = [], []   # (sheets already rendered and up to date are skipped)
    for sid, r in sorted(recs.items()):
        if not r['include'] or not r['cut']:
            continue
        dst = os.path.join(SH, sid + '.tif')
        src = [os.path.join(VRT, sid + '_pdf.vrt'), os.path.join(CUT, sid + '.geojson')]
        use.append((r.get('level', 0), sid, dst))
        fresh = os.path.exists(dst) and os.path.getmtime(dst) > max(os.path.getmtime(s) for s in src) \
            and abs(gdal.Open(dst).GetGeoTransform()[1] - mres) < 1e-6
        if not fresh or sid in a.force.split(','):
            todo.append(sid)
    out = os.path.join(OUT, RC.get('cog_name') or ('%s_COG_%gm_3857_webp.tif' % (re.sub(r'\W+', '_', CFG.get('name', 'mosaic')).strip('_'), a.res)))
    if os.path.exists(PROG):
        os.remove(PROG)
    log('=== viewer COG: %d pieces, %d to warp, %.2f m ground = %.4f m EPSG:3857' % (len(use), len(todo), a.res, mres))
    prog(stage='warp', total=len(todo), done=0, failed=[], out=out)
    run, q, done, failed = {}, list(todo), 0, []
    while q or run:
        while q and len(run) < a.workers:
            sid = q.pop(0)
            run[sid] = subprocess.Popen([sys.executable, os.path.abspath(__file__), W, '--one', sid, '--mres', str(mres),
                                         '--threads', str(a.threads)])
        time.sleep(2)
        for sid, pr in list(run.items()):
            if pr.poll() is not None:
                del run[sid]; done += 1
                if pr.returncode:
                    failed.append(sid)
                prog(done=done, failed=failed)
    if failed:                                    # retry failures once, alone (they are usually memory)
        log('retrying', failed)
        for sid in list(failed):
            if subprocess.call([sys.executable, os.path.abspath(__file__), W, '--one', sid, '--mres', str(mres),
                                '--threads', str(a.threads)]) == 0:
                failed.remove(sid)
        prog(failed=failed)
    if failed:
        log('STOPPED: sheets failed twice:', failed); prog(stage='failed'); sys.exit(1)
    use = [u for u in sorted(use) if os.path.exists(u[2])]
    mos = os.path.join(OUT, 'mosaic_3857.vrt')
    gdal.BuildVRT(mos, [d for _, _, d in use], resolution='user', xRes=mres, yRes=mres, targetAlignedPixels=True)
    log('mosaic_3857.vrt: %d pieces' % len(use))
    prog(stage='cog', pct=0)
    t = time.time(); tmp = out + '.part.tif'
    gdal.Translate(tmp, mos, format='COG', creationOptions=[
        # house rules: COMPRESS=WEBP, WEBP_LEVEL=75, 2048x2048 tiles, pixel interleave, pyramids 2..2048
        'COMPRESS=WEBP', 'QUALITY=%d' % a.quality, 'BLOCKSIZE=%d' % a.block, 'INTERLEAVE=PIXEL', 'BIGTIFF=YES',
        'SPARSE_OK=TRUE', 'OVERVIEWS=IGNORE_EXISTING', 'OVERVIEW_COUNT=%d' % a.overviews,
        'OVERVIEW_RESAMPLING=AVERAGE', 'NUM_THREADS=' + os.environ.get('COG_THREADS', 'ALL_CPUS')],
        callback=lambda pct, m, d: (prog(pct=round(pct * 100, 1)) or 1) if int(pct * 1000) % 5 == 0 else 1)
    if os.path.exists(out):
        os.remove(out)
    os.replace(tmp, out)
    d = gdal.Open(out); gt = d.GetGeoTransform()
    # snippet for master-plan-viewer cities.json
    s3857 = osr.SpatialReference(); s3857.ImportFromEPSG(3857)
    s4326 = osr.SpatialReference(); s4326.ImportFromEPSG(4326); s4326.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    ct = osr.CoordinateTransformation(s3857, s4326)
    cx = gt[0] + gt[1] * d.RasterXSize / 2; cy = gt[3] + gt[5] * d.RasterYSize / 2
    lon, lat = ct.TransformPoint(cx, cy)[:2]
    entry = dict(name=RC.get('display_name') or CFG.get('name', ''), cogUrl=RC.get('cog_url_prefix', 'https://<your-bucket>/') + os.path.basename(out),
                 center=[round(lon, 5), round(lat, 5)], zoom=CFG.get('zoom', 12))
    json.dump(entry, open(os.path.join(OUT, 'cities_entry.json'), 'w'), indent=2)
    gb = os.path.getsize(out) / 1e9
    log('COG done in %.0f min: %s  %dx%d px  %.2f GB' % ((time.time() - t) / 60, out, d.RasterXSize, d.RasterYSize, gb))
    prog(stage='done', pct=100, gb=round(gb, 3))


if __name__ == '__main__':
    main()
