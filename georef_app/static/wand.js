// ============================================================================ Magic wand (Masks tab)
// Click a colour region on the sheet (left pane) or on the jigsaw (right pane): every CONNECTED pixel within the
// tolerance of the clicked colour is selected and cut out of the sheet's usable AREA (white sea / land outside
// the plan). Shift+click adds the region to the area instead. Small islands inside the region (labels, grid
// ticks, specks) are swallowed so the result is clean; anything bigger than "keep islands >" stays.
// Press M for the wand, Esc for pan; Ctrl+Z undoes; Save (S) applies it to the jigsaw.
(function(){
  const W = { cache:{}, busy:false };
  const WORK = 1800;                 // working resolution (long side, px)

  function imgData(id){
    if(W.cache[id]) return W.cache[id];
    const img = MS.bigImg; if(!img || !img.complete || !img.naturalWidth) return null;
    const s = sheetOf(id), f = Math.min(1, WORK / Math.max(s.tw, s.th));
    const w = Math.round(s.tw * f), h = Math.round(s.th * f);
    const c = document.createElement('canvas'); c.width = w; c.height = h;
    const ctx = c.getContext('2d', {willReadFrequently:true}); ctx.drawImage(img, 0, 0, w, h);
    const d = ctx.getImageData(0, 0, w, h).data;
    W.cache = {}; W.cache[id] = {w, h, f, d};
    return W.cache[id];
  }

  // flood fill: 4-connected, colour distance (max channel diff) to the SEED colour <= tol
  function flood(D, sx, sy, tol){
    const {w, h, d} = D, m = new Uint8Array(w*h);
    const i0 = sy*w + sx, r0 = d[i0*4], g0 = d[i0*4+1], b0 = d[i0*4+2];
    const ok = i => { const j=i*4; return Math.max(Math.abs(d[j]-r0), Math.abs(d[j+1]-g0), Math.abs(d[j+2]-b0)) <= tol; };
    const st = new Int32Array(w*h); let n = 0; st[n++] = i0; m[i0] = 1;
    while(n){ const i = st[--n], x = i % w, y = (i / w) | 0;
      if(x>0   && !m[i-1] && ok(i-1)){ m[i-1]=1; st[n++]=i-1; }
      if(x<w-1 && !m[i+1] && ok(i+1)){ m[i+1]=1; st[n++]=i+1; }
      if(y>0   && !m[i-w] && ok(i-w)){ m[i-w]=1; st[n++]=i-w; }
      if(y<h-1 && !m[i+w] && ok(i+w)){ m[i+w]=1; st[n++]=i+w; } }
    return m;
  }

  // fill holes (components of not-selected pixels that don't touch the image edge) smaller than maxHole px
  function fillHoles(m, w, h, maxHole){
    const lab = new Int32Array(w*h), st = new Int32Array(w*h); let L = 0;
    for(let i0=0;i0<w*h;i0++){ if(m[i0] || lab[i0]) continue;
      L++; let n=0, cnt=0, edge=false; st[n++]=i0; lab[i0]=L; const mem=[];
      while(n){ const i=st[--n], x=i%w, y=(i/w)|0; cnt++; mem.push(i);
        if(x===0||y===0||x===w-1||y===h-1) edge=true;
        if(x>0   && !m[i-1] && !lab[i-1]){ lab[i-1]=L; st[n++]=i-1; }
        if(x<w-1 && !m[i+1] && !lab[i+1]){ lab[i+1]=L; st[n++]=i+1; }
        if(y>0   && !m[i-w] && !lab[i-w]){ lab[i-w]=L; st[n++]=i-w; }
        if(y<h-1 && !m[i+w] && !lab[i+w]){ lab[i+w]=L; st[n++]=i+w; } }
      if(!edge && cnt <= maxHole) for(const i of mem) m[i]=1; }
  }

  function dilate(m, w, h){
    const o = m.slice();
    for(let y=0;y<h;y++) for(let x=0;x<w;x++){ const i=y*w+x; if(m[i]) continue;
      if((x>0&&m[i-1])||(x<w-1&&m[i+1])||(y>0&&m[i-w])||(y<h-1&&m[i+w])) o[i]=1; }
    return o;
  }

  // pixel-edge boundary tracing -> rings (outer + holes), in working px
  function trace(m, w, h){
    const E = new Map(); const key=(x,y)=>x+','+y; let ne=0;
    const add=(x0,y0,x1,y1)=>{ const k=key(x0,y0); let a=E.get(k); if(!a){ a=[]; E.set(k,a); } a.push([x1,y1]); ne++; };
    const at=(x,y)=> x>=0 && y>=0 && x<w && y<h && m[y*w+x];
    for(let y=0;y<h;y++) for(let x=0;x<w;x++){ if(!m[y*w+x]) continue;
      if(!at(x,y-1)) add(x,y,x+1,y); if(!at(x+1,y)) add(x+1,y,x+1,y+1);
      if(!at(x,y+1)) add(x+1,y+1,x,y+1); if(!at(x-1,y)) add(x,y+1,x,y); }
    const rings=[];
    for(const [k0,list] of E){ while(list.length){
      const [sx,sy]=k0.split(',').map(Number); let px=sx, py=sy; let [nx,ny]=list.pop(); const ring=[[px,py]];
      let guard=0;
      while(!(nx===sx && ny===sy) && guard++<4*ne){ ring.push([nx,ny]);
        const out=E.get(key(nx,ny)); if(!out||!out.length) break;
        let j=0;
        if(out.length>1){ // prefer a right turn (keeps 4-connected pieces apart at diagonal touches)
          const dx=nx-px, dy=ny-py, rdx=-dy, rdy=dx;
          j=out.findIndex(q=>q[0]-nx===rdx && q[1]-ny===rdy); if(j<0) j=0; }
        const q=out.splice(j,1)[0]; px=nx; py=ny; nx=q[0]; ny=q[1]; }
      if(ring.length>=4) rings.push(ring); } }
    return rings;
  }

  function simplify(r, eps){
    // drop collinear points, then Douglas-Peucker
    const c=[]; for(let i=0;i<r.length;i++){ const a=r[(i-1+r.length)%r.length], b=r[i], d=r[(i+1)%r.length];
      if((b[0]-a[0])*(d[1]-b[1])-(b[1]-a[1])*(d[0]-b[0])!==0) c.push(b); }
    if(c.length<4) return c;
    const dp=(pts)=>{ if(pts.length<3) return pts; const a=pts[0], b=pts[pts.length-1]; let md=-1, mi=0;
      const L=Math.hypot(b[0]-a[0],b[1]-a[1])||1e-9;
      for(let i=1;i<pts.length-1;i++){ const p=pts[i]; const dd=Math.abs((b[0]-a[0])*(a[1]-p[1])-(a[0]-p[0])*(b[1]-a[1]))/L; if(dd>md){ md=dd; mi=i; } }
      if(md<=eps) return [a,b]; const l=dp(pts.slice(0,mi+1)), r2=dp(pts.slice(mi)); return l.slice(0,-1).concat(r2); };
    // closed ring: split at the point farthest from the start, simplify both halves
    let k=1, kd=-1; for(let i=1;i<c.length;i++){ const dd=Math.hypot(c[i][0]-c[0][0], c[i][1]-c[0][1]); if(dd>kd){ kd=dd; k=i; } }
    const h1=dp(c.slice(0,k+1)), h2=dp(c.slice(k).concat([c[0]]));
    return h1.slice(0,-1).concat(h2.slice(0,-1));
  }
  const sarea = r => { let s=0; for(let i=0;i<r.length;i++){ const a=r[i], b=r[(i+1)%r.length]; s+=a[0]*b[1]-b[0]*a[1]; } return s/2; };
  function inside(p, r){ let c=false; for(let i=0,j=r.length-1;i<r.length;j=i++){ const a=r[i], b=r[j];
    if(((a[1]>p[1])!==(b[1]>p[1])) && (p[0] < (b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])) c=!c; } return c; }

  function toPolys(rings, f){
    const outer=[], holes=[];
    for(const r0 of rings){ const r=simplify(r0, 0.8); if(r.length<3) continue;
      const A=sarea(r); (A>0 ? outer : holes).push({r, A:Math.abs(A)}); }   // outer rings run clockwise in y-down = positive here
    const polys = outer.map(o=>({o, h:[]}));
    for(const hh of holes){ let best=null;
      for(const P of polys) if(P.o.A>hh.A && inside(hh.r[0], P.o.r) && (!best || P.o.A<best.o.A)) best=P;
      if(best) best.h.push(hh.r); }
    const sc = p => [p[0]/f, p[1]/f];
    return polys.map(P=>[P.o.r.map(sc)].concat(P.h.map(r=>r.map(sc))));
  }

  function wandAt(thumbPx, addMode){
    if(!MS.id){ msg('Select a sheet first'); return; }
    const D = imgData(MS.id); if(!D){ msg('Sheet image still loading — try again'); return; }
    const sx=Math.floor(thumbPx[0]*D.f), sy=Math.floor(thumbPx[1]*D.f);
    if(sx<0||sy<0||sx>=D.w||sy>=D.h){ msg('Clicked outside the sheet'); return; }
    const tol = +($('mTol').value||30), keep = +($('mKeep').value||400);
    const t0=performance.now();
    let m = flood(D, sx, sy, tol);
    const keepPx = Math.max(1, Math.round(keep * D.f * D.f));
    fillHoles(m, D.w, D.h, keepPx);
    m = dilate(m, D.w, D.h);
    const polys = toPolys(trace(m, D.w, D.h), D.f);
    if(!polys.length){ msg('Nothing selected'); return; }
    let out;
    try{
      const cur = MS.work.area;
      out = addMode ? (cur.length ? PC.union(cur, polys) : PC.union(polys)) : (cur.length ? PC.difference(cur, polys) : []);
    }catch(err){ msg('Wand could not be applied: '+err); return; }
    pushUndo('area'); MS.work.area = norm(out); MS.dirty.area = true; drawCurrent(); status();
    const sel = mpArea(polys);
    msg(`Wand: ${addMode?'added':'removed'} ${Math.round(sel)} px² of sheet (tolerance ${tol}) in ${Math.round(performance.now()-t0)} ms — Save (S) to apply, Ctrl+Z to undo`);
  }

  L1.on('click', e=>{ if(!MS.on || MS.tool!=='wand') return; wandAt(fromLLk('area')(e.latlng), e.originalEvent.shiftKey); });
  R1.on('click', e=>{ if(!MS.on || MS.tool!=='wand' || !MS.id) return;
    const p = apA(invA(rec().A), UT(e.latlng)); wandAt(p, e.originalEvent.shiftKey); });

  // cursor + key
  const st0 = window.setTool;
  window.setTool = function(t){ st0(t); if(t==='wand') [L1,R1].forEach(m=>m.getContainer().style.cursor='crosshair'); };
  document.addEventListener('keydown', e=>{
    if(!MS.on || e.target.tagName==='INPUT' || e.ctrlKey || e.metaKey || e.altKey) return;
    if(e.key.toLowerCase()==='m'){ e.preventDefault(); setTool('wand'); }
  });
  const btn=document.querySelector('#mbar [data-tool="wand"]'); if(btn) btn.onclick=()=>setTool('wand');
})();
