// ============================================================================ UI shell: icons, resizable panels,
// layout, theme, basemaps, shortcuts help, status bar. Loaded last; works on top of index.html / masks.js / wand.js.
(function(){
  const $ = id => document.getElementById(id);
  const store = { get(k, d){ try{ const v = localStorage.getItem('gm.'+k); return v===null ? d : JSON.parse(v); }catch(e){ return d; } },
                  set(k, v){ try{ localStorage.setItem('gm.'+k, JSON.stringify(v)); }catch(e){} } };

  // ---------------------------------------------------------------- icons (stroke icons, 24x24, Lucide-style)
  const P = {
    map:'<path d="M14.1 5.6a2 2 0 0 0 1.8 0l3.6-1.8A1 1 0 0 1 21 4.6v12.8a1 1 0 0 1-.6.9l-4.5 2.3a2 2 0 0 1-1.8 0l-4.2-2.1a2 2 0 0 0-1.8 0l-3.6 1.8A1 1 0 0 1 3 19.4V6.6a1 1 0 0 1 .6-.9l4.5-2.3a2 2 0 0 1 1.8 0z"/><path d="M15 5.8v15M9 3.2v15"/>',
    sidebar:'<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/>',
    crosshair:'<circle cx="12" cy="12" r="9"/><path d="M22 12h-4M6 12H2M12 6V2M12 22v-4"/>',
    target:'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    scissors:'<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.1 15.9M14.5 14.5 20 20M8.1 8.1 12 12"/>',
    layers:'<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>',
    columns:'<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M12 3v18"/>',
    rows:'<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 12h18"/>',
    moon:'<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z"/>',
    sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M6.3 17.7l-1.4 1.4M19.1 4.9l-1.4 1.4"/>',
    help:'<circle cx="12" cy="12" r="10"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
    search:'<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    image:'<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.1-3.1a2 2 0 0 0-2.8 0L6 21"/>',
    globe:'<circle cx="12" cy="12" r="10"/><path d="M2 12h20"/><path d="M12 2a15 15 0 0 1 4 10 15 15 0 0 1-4 10 15 15 0 0 1-4-10 15 15 0 0 1 4-10z"/>',
    move:'<path d="m5 9-3 3 3 3M9 5l3-3 3 3M15 19l-3 3-3-3M19 9l3 3-3 3M2 12h20M12 2v20"/>',
    corners:'<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><rect x="8" y="8" width="8" height="8" rx="1"/>',
    rotl:'<path d="M3 12a9 9 0 1 0 9-9 9.8 9.8 0 0 0-6.7 2.7L3 8"/><path d="M3 3v5h5"/>',
    rotr:'<path d="M21 12a9 9 0 1 1-9-9c2.5 0 4.9 1 6.7 2.7L21 8"/><path d="M21 3v5h-5"/>',
    zoomin:'<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3M11 8v6M8 11h6"/>',
    zoomout:'<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3M8 11h6"/>',
    eye:'<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    focus:'<circle cx="12" cy="12" r="3"/><path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/>',
    reset:'<path d="M3 12a9 9 0 1 0 9-9 9.8 9.8 0 0 0-6.7 2.7L3 8"/><path d="M3 3v5h5"/>',
    download:'<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5M12 15V3"/>',
    save:'<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><path d="M17 21v-8H7v8M7 3v5h8"/>',
    trash:'<path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    pointer:'<path d="m4 4 7.1 17 2.5-7.4L21 11.1z"/>',
    plus:'<path d="M12 5v14M5 12h14"/>',
    eraser:'<path d="m7 21-4.3-4.3a2.4 2.4 0 0 1 0-3.4l9.6-9.6a2.4 2.4 0 0 1 3.4 0l5.6 5.6a2.4 2.4 0 0 1 0 3.4L13 21"/><path d="M22 21H7M5 11l9 9"/>',
    pen:'<path d="M17 3a2.8 2.8 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5z"/>',
    nodes:'<circle cx="5" cy="19" r="2"/><circle cx="19" cy="5" r="2"/><path d="M5 17A12 12 0 0 1 17 5"/>',
    wand:'<path d="m21.6 3.6-1.2-1.2a1.2 1.2 0 0 0-1.7 0L2.4 18.6a1.2 1.2 0 0 0 0 1.7l1.2 1.3a1.2 1.2 0 0 0 1.8 0L21.6 5.4a1.2 1.2 0 0 0 0-1.8z"/><path d="m14 7 3 3M5 6v4M19 14v4M10 2v2M7 8H3M21 16h-4M11 3H9"/>',
    undo:'<path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/>',
    unlock:'<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 9.9-1"/>',
    maximize:'<path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M16 21h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/>',
    x:'<path d="M18 6 6 18M6 6l12 12"/>',
    refresh:'<path d="M21 12a9 9 0 0 0-9-9 9.8 9.8 0 0 0-6.7 2.7L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.8 9.8 0 0 0 6.7-2.7L21 16"/><path d="M16 16h5v5"/>',
    check:'<path d="M20 6 9 17l-5-5"/>',
    next:'<path d="M5 12h14M12 5l7 7-7 7"/>',
  };
  function icons(root){ (root||document).querySelectorAll('i[data-i]').forEach(el=>{ if(el.firstChild) return;
    const p = P[el.dataset.i]; if(p) el.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true">'+p+'</svg>'; }); }
  // wrap the text of icon buttons so the toolbar can collapse to icons only when space is short
  document.querySelectorAll('#bar button').forEach(b=>{ [...b.childNodes].forEach(n=>{ if(n.nodeType===3 && n.textContent.trim()){
    const s=document.createElement('span'); s.className='lbl'; s.textContent=n.textContent; b.replaceChild(s,n); } }); });
  icons();

  // ---------------------------------------------------------------- maps follow their containers
  const maps = [L1, R1];
  let raf = 0;
  const refit = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(()=>{ maps.forEach(m=>m.invalidateSize({pan:false})); compact(); }); };
  if(window.ResizeObserver) ['left','right'].forEach(id=>{ const el=$(id); if(el) new ResizeObserver(refit).observe(el); });
  window.addEventListener('resize', refit);

  // ---------------------------------------------------------------- splitters
  const root = document.documentElement, panes = $('panes');
  const SIDE0 = 300, LP0 = 50;
  function setSide(px){ px = Math.max(200, Math.min(px, Math.round(innerWidth*0.45))); root.style.setProperty('--side', px+'px'); store.set('side', px); }
  function setLp(p){ p = Math.max(12, Math.min(88, p)); root.style.setProperty('--lpct', p+'%'); store.set('lp', p); }
  setSide(store.get('side', SIDE0)); setLp(store.get('lp', LP0));
  function drag(el, onMove){
    el.addEventListener('pointerdown', e=>{ e.preventDefault(); el.setPointerCapture(e.pointerId); el.classList.add('drag'); document.body.classList.add('resizing');
      const mv = ev => { onMove(ev); refit(); };
      const up = () => { el.removeEventListener('pointermove', mv); el.removeEventListener('pointerup', up); el.classList.remove('drag'); document.body.classList.remove('resizing'); refit(); };
      el.addEventListener('pointermove', mv); el.addEventListener('pointerup', up); });
  }
  drag($('splitSide'), e => setSide(e.clientX));
  $('splitSide').ondblclick = () => { setSide(SIDE0); refit(); };
  drag($('splitPanes'), e => { const r = panes.getBoundingClientRect(), pad = 8;
    setLp(panes.classList.contains('rows') ? (e.clientY - r.top - pad) / (r.height - 2*pad) * 100 : (e.clientX - r.left - pad) / (r.width - 2*pad) * 100); });
  $('splitPanes').ondblclick = () => { setLp(LP0); refit(); };

  // ---------------------------------------------------------------- layout: side by side / stacked, sidebar on/off
  function setLayout(k){ panes.classList.toggle('cols', k==='cols'); panes.classList.toggle('rows', k==='rows');
    $('uiCols').classList.toggle('on', k==='cols'); $('uiRows').classList.toggle('on', k==='rows'); store.set('layout', k); refit(); }
  setLayout(store.get('layout', 'cols'));
  $('uiCols').onclick = () => setLayout('cols'); $('uiRows').onclick = () => setLayout('rows');
  function setSideOn(on){ document.body.classList.toggle('noside', !on); document.body.classList.toggle('showside', on); $('uiSide').classList.toggle('on', on); store.set('sideOn', on); refit(); }
  setSideOn(store.get('sideOn', true));
  $('uiSide').onclick = () => setSideOn(document.body.classList.contains('noside'));

  // ---------------------------------------------------------------- theme
  function setTheme(t){ root.dataset.theme = t; store.set('theme', t); try{ localStorage.setItem('gm.theme', t); }catch(e){}
    const i = $('uiTheme').querySelector('i'); i.dataset.i = t==='dark' ? 'sun' : 'moon'; i.innerHTML=''; icons($('uiTheme')); }
  setTheme(root.dataset.theme || store.get('theme', matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
  $('uiTheme').onclick = () => setTheme(root.dataset.theme==='dark' ? 'light' : 'dark');

  // ---------------------------------------------------------------- basemaps
  const BASES = {
    osm:   ['OpenStreetMap', 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxNativeZoom:19, attribution:'© OpenStreetMap contributors'}],
    light: ['Light (CARTO)', 'https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png', {maxNativeZoom:20, subdomains:'abcd', attribution:'© OpenStreetMap contributors © CARTO'}],
    dark:  ['Dark (CARTO)', 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {maxNativeZoom:20, subdomains:'abcd', attribution:'© OpenStreetMap contributors © CARTO'}],
    sat:   ['Satellite (Esri)', 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {maxNativeZoom:19, attribution:'Tiles © Esri, Maxar, Earthstar Geographics'}],
    none:  ['None', null, {}],
  };
  let base = null;
  R1.eachLayer(l=>{ if(l instanceof L.TileLayer && !base) base = l; });
  const sel = $('uiBase');
  Object.entries(BASES).forEach(([k,v])=>{ const o=document.createElement('option'); o.value=k; o.textContent=v[0]; sel.appendChild(o); });
  function setBase(k){ if(!BASES[k]) k='osm'; if(base){ R1.removeLayer(base); base=null; }
    const [, url, opt] = BASES[k]; if(url){ base = L.tileLayer(url, Object.assign({maxZoom:21}, opt)).addTo(R1); base.bringToBack(); }
    sel.value = k; store.set('base', k); }
  setBase(store.get("base", "osm")); sel.onchange = () => setBase(sel.value);

  // ---------------------------------------------------------------- status bar: busy / error / flash
  const msgEl = $('msg'), st = $('status');
  new MutationObserver(()=>{ const t = msgEl.textContent || '';
    st.classList.toggle('busy', /…$|\.\.\.$|^(Working|Saving|Exporting|Loading|Rebuilding)/.test(t));
    st.classList.toggle('err', /fail|error|could not/i.test(t));
    msgEl.classList.remove('flash'); void msgEl.offsetWidth; msgEl.classList.add('flash'); msgEl.title = t; })
    .observe(msgEl, {childList:true, characterData:true, subtree:true});
  // pane labels can be long: mirror them as tooltips
  ['lLabel','rLabel','curTitle'].forEach(id=>{ const el=$(id); if(el) new MutationObserver(()=>{ el.title = el.textContent; }).observe(el,{childList:true,characterData:true,subtree:true}); });

  // ---------------------------------------------------------------- compact toolbar when it would wrap a lot
  const bar = $('bar');
  function compact(){ bar.classList.remove('compact'); if(bar.scrollHeight > 96) bar.classList.add('compact'); }
  setTimeout(compact, 300);
  ['tabGeo','tabMask'].forEach(id=>$(id).addEventListener('click', ()=>setTimeout(()=>{ compact(); refit(); }, 50)));

  // ---------------------------------------------------------------- help + keys
  const dlg = $('helpDlg');
  const showHelp = on => { dlg.hidden = !on; };
  $('uiHelp').onclick = () => showHelp(true);
  dlg.addEventListener('click', e => { if(e.target===dlg || e.target.closest('[data-close]')) showHelp(false); });
  document.addEventListener('keydown', e=>{
    if(e.target.tagName==='INPUT' || e.target.tagName==='SELECT' || e.ctrlKey || e.metaKey || e.altKey) return;
    if(e.key==='?'){ e.preventDefault(); showHelp(dlg.hidden); }
    else if(e.key==='Escape' && !dlg.hidden){ showHelp(false); }
    else if(e.key==='['){ e.preventDefault(); $('uiSide').click(); }
  });
  // first visit: a gentle pointer to the help
  if(!store.get('seenHelp', false)){ store.set('seenHelp', true); setTimeout(()=>{ if(msgEl.textContent==='Ready') msgEl.textContent='Tip: press ? for keyboard shortcuts · drag the bars between panels to resize them'; }, 1500); }
  refit();
})();
