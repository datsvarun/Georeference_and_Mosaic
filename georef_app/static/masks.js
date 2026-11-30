// ============================================================================ Masks tab
// Left pane : the sheet, with its usable AREA (thumbnail px)          -> what part of the scan is real map
// Right pane: the jigsaw, every sheet clipped to its CUT (UTM 43N)    -> which sheet supplies each piece
// Tools work in whichever pane you draw in: left edits the area, right edits the cut.
const PC = window.polygonClipping;
const MS = { on:false, recs:{}, last:{}, id:null, tool:'pan', undo:[], dirty:{}, work:{area:[], cut:[]},
             bm:{}, cv:{}, big:null, ghost:null, loading:false, whole:false, prevPW:512 };
const $ = id => document.getElementById(id);

// ---------------------------------------------------------------- geometry helpers
const apA  = (A,p) => ap(A,p[0],p[1]);            // 2x3 affine or 3x3 homography (shared helpers in index.html)
const invA = A => inv3(as3(A));
const mpMap = (mp,f) => mp.map(poly=>poly.map(r=>r.map(f)));
const norm  = mp => (mp||[]).map(poly=>poly.map(r=>{ const q=r.slice(); if(q.length>1 && q[0][0]===q[q.length-1][0] && q[0][1]===q[q.length-1][1]) q.pop(); return q; }).filter(r=>r.length>=3)).filter(p=>p.length);
const clone = mp => JSON.parse(JSON.stringify(mp));
function mpArea(mp){ const ra=r=>{ let s=0; for(let i=0;i<r.length;i++){ const a=r[i], b=r[(i+1)%r.length]; s+=a[0]*b[1]-b[0]*a[1]; } return Math.abs(s)/2; };
  return mp.reduce((t,p)=>t+ra(p[0])-p.slice(1).reduce((u,h)=>u+ra(h),0),0); }
const toLLk   = k => k==='area' ? (p=>L.latLng(-p[1],p[0])) : (p=>LL(p[0],p[1]));
const fromLLk = k => k==='area' ? (ll=>[ll.lng,-ll.lat])    : (ll=>UT(ll));
const mapOf   = k => k==='area' ? L1 : R1;
const rec = () => MS.recs[MS.id];
const sheetOf = id => SHEETS.find(s=>s.id===id);

// ---------------------------------------------------------------- layers
const jigPane = R1.createPane('jig'); jigPane.style.zIndex=350;           // clipped sheet previews
const cutPane = R1.createPane('cuts'); cutPane.style.zIndex=420;
const LY = { outlines:L.layerGroup(), labels:L.layerGroup(), gaps:L.layerGroup(), curCut:L.layerGroup(), curArea:L.layerGroup(),
             areaL:L.layerGroup(), cutL:L.layerGroup(), handles:{area:L.layerGroup(), cut:L.layerGroup()}, tmp:{area:L.layerGroup(), cut:L.layerGroup()} };
const STC = {auto:'#e67e22', edited:'#2f6fd0', confirmed:'#1e8449', excluded:'#888'};
const stOf = r => !r.include ? 'excluded' : r.status;

function layersOn(on){
  const R=[LY.outlines,LY.labels,LY.gaps,LY.curCut,LY.curArea,LY.handles.cut,LY.tmp.cut], Lf=[LY.areaL,LY.cutL,LY.handles.area,LY.tmp.area];
  R.forEach(l=> on? l.addTo(R1) : R1.removeLayer(l)); Lf.forEach(l=> on? l.addTo(L1) : L1.removeLayer(l));
  if(!on){ if(MS.big) MS.big.style.display='none'; if(MS.ghost) MS.ghost.style.display='none'; }
}

// ---------------------------------------------------------------- jigsaw previews (small canvases, one per sheet)
function placeCanvas(c, A, tw, th){
  const P=[[0,0],[tw,0],[tw,th],[0,th]].map(q=>{ const p=R1.latLngToLayerPoint(LL(...apA(A,q))); return [p.x,p.y]; });
  c.style.transform=quadCSS(c.width,c.height,P);
}
// which view of the other sheets: the Masks tab always shows the jigsaw; the Georeference tab lets you choose
MS.view = () => MS.on ? 'cut' : (($('others')||{}).value || 'cut');
MS.selId = () => MS.on ? MS.id : (cur && cur.id);
function clipDraw(c, img, r, cut){
  const s=sheetOf(r.id), sx=c.width/s.tw, Ai=invA(r.A), ctx=c.getContext('2d');
  ctx.clearRect(0,0,c.width,c.height);
  if(cut==='whole'){ ctx.drawImage(img,0,0,c.width,c.height); return; }
  if(!cut || !cut.length) return;
  ctx.save(); ctx.beginPath();
  for(const poly of cut) for(const ring of poly){ ring.forEach((p,i)=>{ const q=apA(Ai,p); i? ctx.lineTo(q[0]*sx,q[1]*sx) : ctx.moveTo(q[0]*sx,q[1]*sx); }); ctx.closePath(); }
  ctx.clip('evenodd'); ctx.drawImage(img,0,0,c.width,c.height); ctx.restore();
}
function drawSmall(id){
  const r=MS.recs[id], bm=MS.bm[id];
  if(!bm || !r || !r.A) return;
  let c=MS.cv[id];
  if(!c){ c=document.createElement('canvas'); c.className='jig-cv'; c.width=bm.width; c.height=bm.height; jigPane.appendChild(c); MS.cv[id]=c; }
  const v=MS.view(), show = r.include && id!==MS.selId() && v!=='off';
  c.style.display = show ? '' : 'none';
  if(show){ clipDraw(c,bm,r, v==='whole' ? 'whole' : r.cut); const s=sheetOf(id); placeCanvas(c,r.A,s.tw,s.th); }
}
async function loadPreviews(){
  if(MS.loading) return; MS.loading=true;
  const ids=Object.keys(MS.recs).filter(k=>MS.recs[k].include && !MS.bm[k]);
  let i=0, done=0;
  const worker=async()=>{ while(i<ids.length){ const id=ids[i++];
    try{ const blob=await fetch('thumbs/'+id+'.png').then(r=>r.blob()); const s=sheetOf(id);
      MS.bm[id]=await createImageBitmap(blob,{resizeWidth:Math.min(MS.prevPW,s.tw), resizeQuality:'medium'}); drawSmall(id);
    }catch(e){ console.warn(id,e); }
    done++; if(MS.on) msg(`Loading jigsaw previews ${done}/${ids.length}…`); } };
  await Promise.all([worker(),worker(),worker(),worker(),worker()]);
  MS.loading=false; if(MS.on) status();
}
function placeAll(){
  for(const id in MS.cv) if(MS.cv[id].style.display!=='none'){ const s=sheetOf(id); placeCanvas(MS.cv[id],MS.recs[id].A,s.tw,s.th); }
  if(MS.on && MS.big && MS.id){ const s=sheetOf(MS.id); placeCanvas(MS.big,rec().A,s.tw,s.th); if(MS.ghost) placeCanvas(MS.ghost,rec().A,s.tw,s.th); }
  if(MS.on && MS.tool==='vertex') drawHandles();
}
R1.on('zoomend viewreset', placeAll);
L1.on('zoomend moveend', ()=>{ if(MS.on && MS.tool==='vertex') drawHandles('area'); });
R1.on('moveend', ()=>{ if(MS.on && MS.tool==='vertex') drawHandles('cut'); });

// selected sheet at full thumbnail resolution
function drawBig(){
  if(!MS.id || !MS.bigImg || !MS.bigImg.complete) return;
  const r=rec(), s=sheetOf(MS.id);
  if(!MS.big){ MS.big=document.createElement('canvas'); MS.big.className='jig-cv'; jigPane.appendChild(MS.big); }
  if(!MS.ghost){ MS.ghost=document.createElement('canvas'); MS.ghost.className='jig-cv'; MS.ghost.style.opacity=.35; jigPane.insertBefore(MS.ghost, jigPane.firstChild); }
  MS.big.width=s.tw; MS.big.height=s.th; MS.big.style.zIndex=2;
  clipDraw(MS.big, MS.bigImg, r, MS.work.cut);
  MS.ghost.style.display = MS.whole ? '' : 'none';
  if(MS.whole){ MS.ghost.width=s.tw; MS.ghost.height=s.th; MS.ghost.getContext('2d').drawImage(MS.bigImg,0,0); }
  MS.big.style.display = r.include ? '' : 'none';
  placeAll();
}

// ---------------------------------------------------------------- outlines
function drawOutlines(){
  LY.outlines.clearLayers(); LY.labels.clearLayers(); LY.gaps.clearLayers();
  for(const id in MS.recs){
    const r=MS.recs[id]; if(!r.include || !r.cut.length || id===MS.id) continue;
    const col=STC[stOf(r)];
    const pl=L.polygon(mpMap(r.cut,p=>LL(...p)),{pane:'cuts',color:col,weight:1.3,fill:true,fillOpacity:0,opacity:.9});
    pl.on('click',e=>{ if(MS.tool==='pan'){ L.DomEvent.stop(e); MS.select(id); } });
    pl.bindTooltip(`${id} · ${r.file}`,{sticky:true}); pl.addTo(LY.outlines);
    const big=r.cut.reduce((a,p)=> mpArea([p])>mpArea([a])?p:a, r.cut[0]);
    const c=big[0].reduce((s,p)=>[s[0]+p[0]/big[0].length,s[1]+p[1]/big[0].length],[0,0]);
    L.tooltip({permanent:true,direction:'center',className:'fp-lbl',pane:'cuts'}).setLatLng(LL(...c)).setContent(id).addTo(LY.labels);
  }
  for(const g of (MS.last.gaps||[])) L.polygon(g.map(r=>r.map(p=>LL(...p))),{pane:'cuts',color:'#e00',weight:1,fillColor:'#f00',fillOpacity:.55,interactive:false}).addTo(LY.gaps);
}
function drawCurrent(){
  LY.curCut.clearLayers(); LY.curArea.clearLayers(); LY.areaL.clearLayers(); LY.cutL.clearLayers();
  if(!MS.id) return;
  const r=rec(), A=r.A, Ai=invA(A);
  // right: the editable cut + the area outline (dashed)
  if(MS.work.cut.length) L.polygon(mpMap(MS.work.cut,p=>LL(...p)),{pane:'cuts',color:'#ffd400',weight:3,fill:false,interactive:false}).addTo(LY.curCut);
  if(MS.work.area.length) L.polygon(mpMap(MS.work.area,p=>LL(...apA(A,p))),{pane:'cuts',color:'#ff00d4',weight:1.5,dashArray:'5 4',fill:false,interactive:false}).addTo(LY.curArea);
  // left: the editable area + where the cut falls on this sheet (dashed)
  const lf=toLLk('area');
  if(MS.work.area.length) L.polygon(mpMap(MS.work.area,lf),{color:'#ff00d4',weight:2.5,fillColor:'#ff00d4',fillOpacity:.04,interactive:false}).addTo(LY.areaL);
  if(MS.work.cut.length) L.polygon(mpMap(MS.work.cut,p=>lf(apA(Ai,p))),{color:'#ffd400',weight:2,dashArray:'6 4',fill:false,interactive:false}).addTo(LY.cutL);
  if(MS.tool==='vertex') drawHandles();
  drawBig();
}

// ---------------------------------------------------------------- vertex editing
function drawHandles(only){
  for(const k of only?[only]:['area','cut']){
    const H=LY.handles[k]; H.clearLayers();
    if(!MS.id || MS.tool!=='vertex') continue;
    const map=mapOf(k), b=map.getBounds().pad(0.05), lf=toLLk(k), ff=fromLLk(k), geom=MS.work[k];
    let n=0; const items=[];
    geom.forEach((poly,pi)=>poly.forEach((ring,ri)=>ring.forEach((p,vi)=>{ const ll=lf(p); if(b.contains(ll)){ n++; items.push([pi,ri,vi,ll]); } })));
    if(n>1500){ msg(`${n} vertices in view on the ${k==='area'?'sheet':'map'} — zoom in to edit them`); continue; }
    for(const [pi,ri,vi,ll] of items){
      const m=L.marker(ll,{icon:L.divIcon({className:'vh '+k}),draggable:true,keyboard:false}).addTo(H);
      m.on('dragstart',()=>{ pushUndo(k); if(k==='cut') prepSnap(); });
      m.on('drag',e=>{ let q=e.target.getLatLng(); if(k==='cut') q=snapLL(q); MS.work[k][pi][ri][vi]=ff(q); redrawWork(k); });
      m.on('dragend',()=>{ MS.dirty[k]=true; drawCurrent(); status(); });
      m.on('contextmenu',e=>{ L.DomEvent.preventDefault(e); const ring=MS.work[k][pi][ri]; if(ring.length<=3) return; pushUndo(k); ring.splice(vi,1); MS.dirty[k]=true; drawCurrent(); status(); });
      // midpoint: click to insert a vertex
      const ring=geom[pi][ri], nx=ring[(vi+1)%ring.length], mid=lf([(ring[vi][0]+nx[0])/2,(ring[vi][1]+nx[1])/2]);
      const mm=L.marker(mid,{icon:L.divIcon({className:'vh mid'}),keyboard:false}).addTo(H);
      mm.on('click',e=>{ L.DomEvent.stop(e); pushUndo(k); MS.work[k][pi][ri].splice(vi+1,0,ff(mid)); MS.dirty[k]=true; drawCurrent(); status(); });
    }
  }
}
function redrawWork(k){   // fast redraw while dragging a vertex
  if(k==='cut'){ LY.curCut.clearLayers(); L.polygon(mpMap(MS.work.cut,p=>LL(...p)),{pane:'cuts',color:'#ffd400',weight:3,fill:false,interactive:false}).addTo(LY.curCut); }
  else { LY.areaL.clearLayers(); L.polygon(mpMap(MS.work.area,toLLk('area')),{color:'#ff00d4',weight:2.5,fill:false,interactive:false}).addTo(LY.areaL); }
}

// snapping to the neighbouring cuts (right pane) so pieces meet without slivers
let SNAP=[];
function prepSnap(){
  SNAP=[]; const b=R1.getBounds().pad(0.1);
  for(const id in MS.recs){ const r=MS.recs[id]; if(id===MS.id || !r.include) continue;
    for(const poly of r.cut) for(const ring of poly) for(const p of ring){ const ll=LL(...p); if(b.contains(ll)) SNAP.push(ll); } }
}
function snapLL(ll){
  if(!$('mSnap').checked) return ll;
  const q=R1.latLngToContainerPoint(ll); let best=null, bd=10;
  for(const s of SNAP){ const d=q.distanceTo(R1.latLngToContainerPoint(s)); if(d<bd){ bd=d; best=s; } }
  return best||ll;
}

// ---------------------------------------------------------------- freehand / click drawing
let DR=null;   // {k, pts:[ll], clicks, down, moved, line}
function drawTmp(){ const T=LY.tmp[DR.k]; T.clearLayers(); if(DR.pts.length) L.polyline(DR.pts.concat(DR.pts.length>2?[DR.pts[0]]:[]),{color: MS.tool==='erase'?'#e00':'#0a0',weight:2,dashArray:DR.down?null:'4 3',interactive:false, pane: DR.k==='cut'?'cuts':'overlayPane'}).addTo(T); }
function attachDraw(map,k){
  map.on('mousedown',e=>{
    if(!MS.on || !MS.id || !['add','erase','replace'].includes(MS.tool) || e.originalEvent.button!==0 || e.originalEvent.ctrlKey) return;
    if(DR && DR.k!==k) cancelDraw();
    map.dragging.disable();
    if(!DR){ DR={k,pts:[],clicks:0}; if(k==='cut') prepSnap(); }
    DR.down=true; DR.moved=false; DR.startLen=DR.pts.length;
    DR.pts.push(k==='cut'?snapLL(e.latlng):e.latlng); drawTmp();
  });
  map.on('mousemove',e=>{
    if(!DR || !DR.down || DR.k!==k) return;
    const last=DR.pts[DR.pts.length-1];
    if(map.latLngToContainerPoint(last).distanceTo(e.containerPoint)<4) return;
    DR.moved=true; DR.pts.push(k==='cut'?snapLL(e.latlng):e.latlng); drawTmp();
  });
  map.on('mouseup',e=>{
    if(!DR || !DR.down || DR.k!==k) return;
    DR.down=false; map.dragging.enable();
    if(DR.moved){ if(DR.clicks===0) finishDraw(); else drawTmp(); }
    else { DR.clicks++; drawTmp(); msg('Click more points, drag for freehand · double-click or Enter to close · Esc cancels'); }
  });
  map.on('dblclick',e=>{ if(DR && DR.k===k){ L.DomEvent.stop(e); finishDraw(); } });
}
attachDraw(L1,'area'); attachDraw(R1,'cut');
function cancelDraw(){ if(DR){ LY.tmp[DR.k].clearLayers(); mapOf(DR.k).dragging.enable(); } DR=null; }
function finishDraw(){
  if(!DR) return; const k=DR.k, ff=fromLLk(k);
  // drop duplicate points (a double-click adds two)
  const pts=DR.pts.map(ff).filter((p,i,a)=>!i || Math.hypot(p[0]-a[i-1][0],p[1]-a[i-1][1])>1e-6);
  cancelDraw();
  if(pts.length<3){ msg('Shape needs at least 3 points'); return; }
  const shape=[[pts]], cur=MS.work[k];
  let out;
  try{
    if(MS.tool==='add') out = cur.length ? PC.union(cur, shape) : PC.union(shape);
    else if(MS.tool==='erase') out = cur.length ? PC.difference(cur, shape) : [];
    else out = PC.union(shape);
  }catch(err){ msg('Shape could not be applied: '+err); return; }
  pushUndo(k); MS.work[k]=norm(out); MS.dirty[k]=true; drawCurrent(); status();
}

// ---------------------------------------------------------------- undo
function pushUndo(k){ MS.undo.push({k, g:clone(MS.work[k]), d:!!MS.dirty[k]}); if(MS.undo.length>60) MS.undo.shift(); }
function undo(){ const u=MS.undo.pop(); if(!u){ msg('Nothing to undo'); return; } MS.work[u.k]=u.g; MS.dirty[u.k]=u.d; drawCurrent(); status(); }

// ---------------------------------------------------------------- tools / bar
function setTool(t){
  MS.tool=t; cancelDraw();
  document.querySelectorAll('#mbar [data-tool]').forEach(b=>b.classList.toggle('on', b.dataset.tool===t));
  const drawing=['add','erase','replace'].includes(t);
  [L1,R1].forEach(m=>{ drawing? m.doubleClickZoom.disable() : m.doubleClickZoom.enable(); m.getContainer().style.cursor = drawing?'crosshair':''; });
  if(t!=='vertex'){ LY.handles.area.clearLayers(); LY.handles.cut.clearLayers(); } else drawHandles();
  const hint={pan:'Pan / click a piece to select it', wand:'Wand: click a colour region (e.g. white outside the plan) to cut it out · Shift+click adds · tol / keep> set the reach', add:'Add: drag a freehand shape, or click points (double-click closes) · Ctrl+drag pans',
    erase:'Erase: drag a freehand shape, or click points (double-click closes) · Ctrl+drag pans', replace:'Redraw: draw the whole shape anew',
    vertex:'Vertices: drag to move · right-click deletes · click a small dot to insert'}[t];
  $('lLabel').textContent = MS.id ? `Sheet ${MS.id} — usable AREA (magenta) · cut (yellow, dashed) · ${hint}` : 'Sheet';
  $('rLabel').textContent = `Jigsaw — CUT of the selected sheet (yellow) · ${hint}`;
}
function status(){
  if(!MS.on) return;
  const R=Object.values(MS.recs), inc=R.filter(r=>r.include), conf=inc.filter(r=>r.status==='confirmed').length;
  let t=`${conf}/${inc.length} confirmed · ${R.length-inc.length} excluded`;
  const gm=MS.last.gap_m2||0; t+= gm ? ` · ⚠ gaps ${Math.round(gm/1000)/1000} km² (red)` : ' · no gaps';
  if(MS.id){ const r=rec(); t=`${MS.id}: ${stOf(r)}${r.cut_locked?' · cut locked':''}${r.level?' · inset (wins over the sheet under it)':''}${r.dup_of?' · duplicate of '+r.dup_of:''}`
      + ` · cut ${(mpArea(MS.work.cut)/1e6).toFixed(2)} km²` + (MS.dirty.area||MS.dirty.cut ? ' · UNSAVED' : '') + '  |  ' + t; }
  msg(t); $('mInc').checked = MS.id ? rec().include : false;
}

// ---------------------------------------------------------------- server
async function post(url, body){
  msg('Working… (rebuilding the jigsaw)');
  const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})}).then(r=>r.json()).catch(e=>({ok:false,error:String(e)}));
  if(!r.ok){ alert('Failed: '+r.error+'\n'+(r.tb||'')); msg('Failed: '+r.error); return null; }
  return r;
}
function ingest(p){
  const old=MS.recs; MS.recs=p.recs; MS.last=p.last||{};
  for(const id in MS.recs){ const o=old[id], n=MS.recs[id];
    if(!o || JSON.stringify(o.cut)!==JSON.stringify(n.cut) || o.include!==n.include || JSON.stringify(o.A)!==JSON.stringify(n.A)) drawSmall(id); }
  loadPreviews(); drawOutlines();
}
async function saveMask(extra){
  if(!MS.id) return false;
  const body={id:MS.id, ...(extra||{})};
  if(MS.dirty.area) body.area=MS.work.area;
  if(MS.dirty.cut) body.cut=MS.work.cut;
  const p=await post('api/mask/save', body); if(!p) return false;
  MS.dirty={}; ingest(p); MS.select(MS.id, true); renderMaskList();
  const bl=(p.blocked_by||[]).filter(b=>b.id!=='?');
  if(bl.length){
    const me=MS.id, txt=bl.map(b=>`${b.id} · ${b.file} (${b.km2} km²)`).join('\n');
    if(confirm(`Saved, but part of ${me}'s area is held by LOCKED (confirmed/hand-edited) cuts of other sheets, so the yellow cut can't grow there:\n\n${txt}\n\nUnlock those cuts so the jigsaw can give that ground to ${me}? (They'll be recomputed from their areas; trim their areas too if they contain blank paper.)`)){
      for(const b of bl){ const q=await post('api/mask/save',{id:b.id, unlock_cut:true}); if(q) ingest(q); }
      MS.select(me, true); renderMaskList();
    }
  }
  return true;
}
MS.reload = async ()=>{ const p=await fetch('api/masks',{cache:'no-store'}).then(r=>r.json()); if(!p.ok){ msg('Masks unavailable: '+p.error); return; } ingest(p); };

// ---------------------------------------------------------------- list
function renderMaskList(){
  const q=$('filter').value.toLowerCase().trim(), el=$('list'); el.innerHTML='';
  const R=Object.values(MS.recs);
  const ord=(a,b)=>{ const s=sheetOf(a.id), t=sheetOf(b.id); return (zo[s.zone]-zo[t.zone])||(s.ward||'').localeCompare(t.ward||'')||a.id.localeCompare(b.id); };
  $('counts').textContent=`${R.filter(r=>r.include).length} sheets in the jigsaw · ${R.filter(r=>r.include&&r.status==='confirmed').length} confirmed`;
  const grp=(title,arr)=>{ const rows=arr.filter(r=>{ const s=sheetOf(r.id); return !q || `${r.id} ${r.file} ${s.ward} ${wardName(s)} ${stOf(r)}`.toLowerCase().includes(q); }).sort(ord);
    if(!rows.length) return; const h=document.createElement('div'); h.className='grp'; h.textContent=`${title} (${rows.length})`; el.appendChild(h);
    for(const r of rows){ const s=sheetOf(r.id), d=document.createElement('div'); d.className='item'+(MS.id===r.id?' sel':'');
      d.innerHTML=`<div class="t"><span class="f">${r.id} · ${r.file}</span><span class="tag m-${stOf(r)}">${stOf(r)}</span></div><div class="s">${where(s)}${r.note?'<br>'+r.note:''}</div>`;
      d.onclick=()=>MS.select(r.id); el.appendChild(d); } };
  grp('To check', R.filter(r=>r.include && r.status!=='confirmed'));
  grp('Confirmed', R.filter(r=>r.include && r.status==='confirmed'));
  grp('Excluded (duplicate scans / switched off)', R.filter(r=>!r.include));
}

// ---------------------------------------------------------------- select
MS.select = (id, keepView) => {
  if(!keepView && MS.id && MS.id!==id && (MS.dirty.area||MS.dirty.cut) && !confirm(`Unsaved mask edits on ${MS.id}. Discard them?`)) return;
  const prev=MS.id; MS.id=id; MS.dirty={}; MS.undo=[]; cancelDraw();
  const r=rec(); MS.work={area:norm(clone(r.area)), cut:norm(clone(r.cut))};
  if(prev && prev!==id) drawSmall(prev);
  drawSmall(id);
  cur=sheetOf(id);
  $('curTitle').textContent=`${id} · ${r.file} · ${where(cur)}`;
  if(!keepView || prev!==id){
    if(leftImg) L1.removeLayer(leftImg);
    const b=[[-cur.th,0],[0,cur.tw]]; leftImg=L.imageOverlay('thumbs/'+id+'.png', b).addTo(L1); L1.fitBounds(b);
    MS.bigImg=new Image(); MS.bigImg.onload=drawBig; MS.bigImg.src='thumbs/'+id+'.png';
    const ref = MS.work.cut.length ? MS.work.cut : mpMap(MS.work.area,p=>apA(r.A,p));
    const lls=[]; ref.forEach(poly=>poly[0].forEach(p=>lls.push(LL(...p))));
    if(lls.length) R1.fitBounds(L.latLngBounds(lls).pad(0.35));
  }
  drawOutlines(); drawCurrent(); setTool(MS.tool); renderMaskList(); status();
  const it=document.querySelector('#list .item.sel'); if(it && !keepView) it.scrollIntoView({block:'nearest'});
};
function nextToCheck(){
  const R=Object.values(MS.recs).filter(r=>r.include && r.status!=='confirmed').map(r=>r.id).sort();
  if(!R.length){ msg('All sheets in the jigsaw are confirmed.'); return; }
  MS.select(R.find(k=>k>(MS.id||''))||R[0]);
}

// ---------------------------------------------------------------- tab switching
MS.enter = async () => {
  if(dirty && !confirm('Unsaved georeference changes on '+cur.id+'. Discard them?')) return;
  dirty=false; APPMODE='masks'; MS.on=true; mode='mask';
  $('tabGeo').classList.remove('on'); $('tabMask').classList.add('on');
  $('gbar').style.display='none'; $('mbar').style.display=''; $('gcpbox').style.display='none';
  if(ovl){ ovl.remove(); ovl=null; } fpLayer.clearLayers(); lMarks.clearLayers(); rMarks.clearLayers();
  layersOn(true);
  if(!Object.keys(MS.recs).length) await MS.reload();
  setTool('pan');
  const first=(cur && MS.recs[cur.id] && cur.id) || MS.id || Object.keys(MS.recs).sort()[0];
  MS.redrawAll(); MS.select(first);
};
MS.leave = () => {
  if((MS.dirty.area||MS.dirty.cut) && !confirm('Unsaved mask edits. Discard them?')) return;
  MS.dirty={}; cancelDraw(); setTool('pan'); MS.on=false; APPMODE='geo';
  $('tabGeo').classList.add('on'); $('tabMask').classList.remove('on');
  $('gbar').style.display=''; $('mbar').style.display='none';
  layersOn(false); [L1,R1].forEach(m=>{ m.doubleClickZoom.enable(); m.getContainer().style.cursor=''; });
  MS.redrawAll();
  const id=MS.id || (cur&&cur.id); setMode('move'); if(id) select(id);
};
$('tabGeo').onclick=()=>{ if(MS.on) MS.leave(); };
$('tabMask').onclick=()=>{ if(!MS.on) MS.enter(); };

document.querySelectorAll('#mbar [data-tool]').forEach(b=>b.onclick=()=>setTool(b.dataset.tool));
$('mUndo').onclick=undo;
$('mSave').onclick=()=>saveMask();
$('mConfirm').onclick=async()=>{ if(await saveMask({status:'confirmed'})) nextToCheck(); };
$('mNext').onclick=nextToCheck;
$('mInc').onchange=e=>saveMask({include:e.target.checked});
$('mWhole').onchange=e=>{ MS.whole=e.target.checked; drawBig(); };
$('mResetArea').onclick=()=>{ if(confirm('Go back to the automatically detected area for '+MS.id+'?')) saveMask({reset_area:true}); };
$('mUnlock').onclick=()=>{ if(confirm('Unlock the cut of '+MS.id+'? It will be recomputed automatically from the areas (status goes back to edited).')){ MS.dirty.cut=false; saveMask({unlock_cut:true}); } };
$('mRebuild').onclick=async()=>{ const p=await post('api/masks/rebuild'); if(p){ ingest(p); if(MS.id) MS.select(MS.id,true); } };
$('mWholeArea').onclick=()=>{ if(!MS.id) return; const s=sheetOf(MS.id); pushUndo('area');
  MS.work.area=[[[[0,0],[s.tw,0],[s.tw,s.th],[0,s.th]]]];
  MS.dirty.area=true; drawCurrent(); status(); msg(`${MS.id}: area = the whole sheet (unsaved) — Save to apply`); };
$('mDiscard').onclick=()=>{ if(MS.id){ MS.dirty={}; MS.select(MS.id,true); } };

document.addEventListener('keydown', e=>{
  if(!MS.on || e.target.tagName==='INPUT' || e.target.tagName==='SELECT') return;
  const k=e.key.toLowerCase();
  if((e.ctrlKey||e.metaKey) && k==='z'){ e.preventDefault(); undo(); return; }
  if(e.ctrlKey||e.metaKey||e.altKey) return;
  if(k==='enter' && DR){ e.preventDefault(); finishDraw(); return; }
  if(k==='escape'){ if(DR) cancelDraw(); else setTool('pan'); return; }
  const map={a:'add',x:'erase',r:'replace',v:'vertex',p:'pan'};
  if(map[k]) { setTool(map[k]); e.preventDefault(); return; }
  if(k==='s'){ e.preventDefault(); saveMask(); }
  else if(k==='c'){ e.preventDefault(); $('mConfirm').click(); }
  else if(k==='n'){ e.preventDefault(); nextToCheck(); }
  else if(k==='w'){ $('mWhole').checked=!$('mWhole').checked; $('mWhole').onchange({target:$('mWhole')}); }
});
window.addEventListener('beforeunload', e=>{ if(MS.on && (MS.dirty.area||MS.dirty.cut)){ e.preventDefault(); e.returnValue=''; } });

// ---------------------------------------------------------------- Georeference tab: all sheets shown together
MS.geoSelected = (prev, id) => { if(prev && prev!==id) drawSmall(prev); if(id) drawSmall(id); };
MS.redrawAll = () => { for(const id in MS.recs) drawSmall(id); };
if($('others')) $('others').onchange = () => MS.redrawAll();
MS.reload();
