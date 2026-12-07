import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Search, Satellite, Map as MapIcon, Crosshair, RefreshCw, X, Phone, MessageCircle, Play, Pause, Route as RouteIcon,
  Footprints, Clock, Navigation, SlidersHorizontal, Users, Radio, MoonStar, CalendarDays, Camera, IndianRupee, Layers,
  PanelLeftClose, PanelLeftOpen, Minimize2, Maximize2, ShieldCheck, AlertTriangle, ExternalLink,
} from 'lucide-react';
import { api, qs } from '../lib/api.js';
import { istToday, num, inr, fmtTime } from '../lib/format.js';
import { L, baseLayer, INDIA, statusOf, STATUS, ago, agentIcon, dotIcon, pinIcon, gradientRoute, hhmm, pointPopup, routeBreaks, drawGaps, ROUTE } from '../lib/map.js';
import { Modal } from '../modules/kit.jsx';
import { useClassic } from '../lib/classic.jsx';
import { CountUp } from '../components/fx.jsx';
import { FieldToolButtons, dayVisitsExcel } from './FieldTools.jsx';

const cssVar = (n) => (getComputedStyle(document.documentElement).getPropertyValue(n) || '').trim();
const FILTERS = [['all', 'All'], ['live', 'Live'], ['idle', 'Idle'], ['offline', 'Offline']];

/** Field Tracking — live map of the field force (admin / manager / head office). Read-only over existing APIs. */
export default function FieldMap() {
  const box = useRef(null);
  const map = useRef(null);
  const layers = useRef({});
  const [tile, setTile] = useState('map');
  const [date, setDate] = useState(istToday());
  const [roster, setRoster] = useState(null);
  const [live, setLive] = useState([]);
  const [q, setQ] = useState('');
  const [flt, setFlt] = useState('all');
  const [branch, setBranch] = useState('');
  const [sel, setSel] = useState(null);
  const [busy, setBusy] = useState(false);
  const [panelOpen, setPanelOpen] = useState(() => { try { return localStorage.getItem('riq_fm_panel') !== '0'; } catch { return true; } });
  useEffect(() => { try { localStorage.setItem('riq_fm_panel', panelOpen ? '1' : '0'); } catch { /* ignore */ } }, [panelOpen]);
  const isToday = date === istToday();
  const mode = document.documentElement.dataset.mode;

  /* ── map setup ── */
  useEffect(() => {
    const m = L.map(box.current, { zoomControl: false, attributionControl: true, preferCanvas: false }).setView(INDIA, 12);
    L.control.zoom({ position: 'bottomright' }).addTo(m);
    layers.current = { agents: L.layerGroup().addTo(m), route: L.layerGroup().addTo(m), visits: L.layerGroup().addTo(m), play: L.layerGroup().addTo(m) };
    map.current = m;
    const ro = new ResizeObserver(() => m.invalidateSize()); ro.observe(box.current);
    return () => { ro.disconnect(); m.remove(); };
  }, []);
  useEffect(() => {
    const m = map.current; if (!m) return undefined;
    const lyr = baseLayer(tile === 'satellite' ? 'satellite' : 'street').addTo(m);
    return () => { m.removeLayer(lyr); };
  }, [tile, mode]);

  /* ── data ── */
  const load = useCallback(async () => {
    setBusy(true);
    try {
      const [r, l] = await Promise.all([
        api('/api/tracking/roster' + qs({ date })).catch(() => null),
        isToday ? api('/api/tracking/live?minutes=720').catch(() => []) : Promise.resolve([]),
      ]);
      setRoster(r); setLive(Array.isArray(l) ? l : []);
    } finally { setBusy(false); }
  }, [date, isToday]);
  useEffect(() => { load(); if (!isToday) return undefined; const t = setInterval(load, 5000); return () => clearInterval(t); }, [load, isToday]);   // near real-time (phones send a fix every 2–10 s)

  const agents = useMemo(() => {
    const pos = new Map(live.map(x => [x.officer_id, x]));
    const all = [...((roster && roster.active) || []), ...((roster && roster.inactive) || [])];
    return all.map(a => {
      const p = pos.get(a.id);
      const st = isToday ? (p ? statusOf(p.last_seen) : 'offline') : (a.active ? 'idle' : 'offline');
      return { ...a, pos: p ? [p.latitude, p.longitude] : null, seen: (p && p.last_seen) || a.last_seen, status: st, checked_in: p ? p.checked_in : undefined, heading: p ? p.heading : null, moving: !!(p && p.moving), going_to: p ? p.going_to : null, plan: p ? p.plan : null };
    });
  }, [roster, live, isToday]);
  const branches = useMemo(() => [...new Set(agents.map(a => a.branch).filter(Boolean))].sort(), [agents]);
  const shown = agents.filter(a => (flt === 'all' || a.status === flt) && (!branch || a.branch === branch)
    && (!q || `${a.name} ${a.emp_code || ''} ${a.branch || ''}`.toLowerCase().includes(q.toLowerCase())))
    .sort((a, b) => ['live', 'idle', 'offline'].indexOf(a.status) - ['live', 'idle', 'offline'].indexOf(b.status) || (b.distance_km || 0) - (a.distance_km || 0));
  const counts = agents.reduce((c, a) => ({ ...c, [a.status]: (c[a.status] || 0) + 1 }), {});
  const totalKm = agents.reduce((s, a) => s + (a.distance_km || 0), 0);

  /* ── markers ── */
  const fitted = useRef(false);
  useEffect(() => {
    const g = layers.current.agents; if (!g) return;
    g.clearLayers();
    const pts = [];
    shown.forEach(a => {
      if (!a.pos) return;
      pts.push(a.pos);
      L.marker(a.pos, { icon: agentIcon(a.name, a.status, sel === a.id, a.heading, a.moving), riseOnHover: true, zIndexOffset: sel === a.id ? 1000 : (a.status === 'live' ? 500 : 0) })
        .on('click', () => setSel(a.id))
        .bindTooltip(`<b>${a.name}</b><br>${STATUS[a.status].label} · ${ago(a.seen)}`, { direction: 'top', offset: [0, -44], className: 'fm-tt' })
        .addTo(g);
    });
    if (!fitted.current && pts.length) { map.current.fitBounds(pts, { paddingTopLeft: [panelOpen ? 380 : 40, 80], paddingBottomRight: [60, 60], maxZoom: 15 }); fitted.current = true; }
  }, [shown, sel]); // eslint-disable-line react-hooks/exhaustive-deps

  const fitAll = () => { const pts = shown.filter(a => a.pos).map(a => a.pos); if (pts.length) map.current.flyToBounds(pts, { paddingTopLeft: [panelOpen ? 380 : 40, 80], paddingBottomRight: [60, 60], maxZoom: 15, duration: .8 }); };
  const selected = agents.find(a => a.id === sel) || null;

  return (
    <div className={'fm-wrap rise' + (panelOpen ? '' : ' fm-nopanel')}>
      <div ref={box} className="fm-map" />

      {/* Roster panel */}
      {!panelOpen && <button className="fm-reopen" onClick={() => setPanelOpen(true)} title="Show field force list"><PanelLeftOpen size={16} /><b>Field force</b><span className="fm-st live">{counts.live || 0} live</span></button>}
      <aside className={'fm-panel' + (panelOpen ? '' : ' fm-hide')}>
        <div className="fm-head">
          <div className="row" style={{ gap: 8 }}><Radio size={16} className="fm-live-ic" /><b>Field force</b>
            <span className="grow" />
            <button className="icon-btn" title="Refresh" onClick={load}><RefreshCw className={busy ? 'spin' : ''} /></button>
            <button className="icon-btn" title="Hide list (see the full map)" onClick={() => setPanelOpen(false)}><PanelLeftClose /></button></div>
          <div className="fm-kpis">
            <div className="fm-k live"><b><CountUp value={counts.live || 0} /></b><span>Live</span></div>
            <div className="fm-k idle"><b><CountUp value={counts.idle || 0} /></b><span>Idle</span></div>
            <div className="fm-k off"><b><CountUp value={counts.offline || 0} /></b><span>Offline</span></div>
            <div className="fm-k km"><b><CountUp value={totalKm} format={(x) => x.toFixed(1)} /></b><span>km today</span></div>
          </div>
          <div className="input-icon"><Search /><input className="input" placeholder="Search agent, ID, branch…" value={q} onChange={e => setQ(e.target.value)} /></div>
          <div className="row" style={{ gap: 6, marginTop: 8 }}>
            <div className="seg fm-seg">{FILTERS.map(([v, l]) => <button key={v} className={flt === v ? 'on' : ''} onClick={() => setFlt(v)}>{l}</button>)}</div>
          </div>
          <div className="row" style={{ gap: 6, marginTop: 8 }}>
            <select className="select grow" value={branch} onChange={e => setBranch(e.target.value)}><option value="">All branches</option>{branches.map(b => <option key={b}>{b}</option>)}</select>
            <label className="fm-date"><CalendarDays size={14} /><input type="date" value={date} max={istToday()} onChange={e => { setDate(e.target.value); fitted.current = false; }} /></label>
          </div>
        </div>
        <div className="fm-list">
          {!roster && [0, 1, 2, 3, 4].map(i => <div key={i} className="skel" style={{ height: 52, margin: '8px 0' }} />)}
          {roster && !shown.length && <div className="faint" style={{ padding: 16, fontSize: 13 }}>No field agents match. Agents appear here once their app shares a location.</div>}
          {shown.map((a, i) => (
            <button key={a.id} className={'fm-row' + (sel === a.id ? ' on' : '')} style={{ '--i': i }}
              onClick={() => { setSel(a.id); if (a.pos) map.current.flyTo(a.pos, Math.max(map.current.getZoom(), 15), { duration: .7 }); }}>
              <span className={'fm-av-sm ' + a.status}>{String(a.name || '?').split(' ').map(w => w[0]).slice(0, 2).join('')}</span>
              <span className="grow" style={{ minWidth: 0 }}>
                <span className="fm-n">{a.name}</span>
                <span className="fm-s">{[a.emp_code, a.branch].filter(Boolean).join(' · ') || '—'}</span>
              </span>
              <span className="fm-r">
                <span className={'fm-st ' + a.status}>{STATUS[a.status].label}</span>
                <span className="fm-s">{a.distance_km ? a.distance_km.toFixed(1) + ' km' : ago(a.seen)}</span>
              </span>
            </button>
          ))}
        </div>
      </aside>

      {/* Map tools */}
      <div className="fm-tools">
        <div className="seg fm-seg">
          <button className={tile === 'map' ? 'on' : ''} onClick={() => setTile('map')}><MapIcon size={14} /> Map</button>
          <button className={tile === 'satellite' ? 'on' : ''} onClick={() => setTile('satellite')}><Satellite size={14} /> Satellite</button>
        </div>
        <button className="btn sm" onClick={fitAll}><Crosshair />Fit all</button>
        <FieldToolButtons branch={branch} />
      </div>
      <div className="fm-legend">
        {Object.entries(STATUS).map(([k, s]) => <span key={k}><i style={{ background: s.color }} />{s.label}</span>)}
        <span className="fm-lg-route"><i />Route</span><span className="fm-lg-gap"><i />GPS gap</span><span className="fm-lg-stop"><i>P</i>Stop</span>
        <span className="faint">{isToday ? 'auto-refresh 5 s' : 'history · ' + date}</span>
      </div>

      {selected && <AgentDetail key={selected.id + date} a={selected} date={date} map={map} layers={layers} panelOpen={panelOpen} onClose={() => setSel(null)} />}
    </div>
  );
}

function AgentDetail({ a, date, map, layers, panelOpen, onClose }) {
  const classic = useClassic();
  const [tab, setTab] = useState('route');
  const [route, setRoute] = useState(null);
  const [visits, setVisits] = useState(null);
  const [days, setDays] = useState([]);
  const [day, setDay] = useState(date);
  const [idx, setIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [snap, setSnap] = useState(null);          // road-snapped route (Mapbox Map Matching)
  const [full, setFull] = useState({});            // full visit report fields by visit id
  const [rep, setRep] = useState(null);            // visit whose full report is open
  const [mini, setMini] = useState(false);         // detail card minimised to a pill
  const [onRoads, setOnRoads] = useState(() => { try { return localStorage.getItem('riq_fm_roads') !== '0'; } catch { return true; } });
  useEffect(() => { try { localStorage.setItem('riq_fm_roads', onRoads ? '1' : '0'); } catch { /* ignore */ } }, [onRoads]);

  useEffect(() => { api(`/api/tracking/officer/${a.id}/history-dates?days=30`).then(d => setDays(Array.isArray(d) ? d.slice(0, 10) : [])).catch(() => {}); }, [a.id]);
  useEffect(() => {
    setRoute(null); setVisits(null); setIdx(0); setPlaying(false);
    api(`/api/tracking/officer/${a.id}/route` + qs({ date: day })).then(r => setRoute(Array.isArray(r) ? r : [])).catch(() => setRoute([]));
    setSnap(null);
    api(`/api/tracking/officer/${a.id}/route-snapped` + qs({ date: day })).then(setSnap).catch(() => setSnap(null));
    api(`/api/attendance/user/${a.id}/visits` + qs({ date: day })).then(v => setVisits((v && v.visits) || [])).catch(() => setVisits([]));
    setFull({});
    api(`/api/visits/officer/${a.id}/day` + qs({ date: day })).then(d => setFull(Object.fromEntries(((d && d.visits) || []).map(x => [x.id, x])))).catch(() => {});
  }, [a.id, day]);

  const pts = useMemo(() => (route || []).map(p => [p.latitude, p.longitude]), [route]);
  const brk = useMemo(() => routeBreaks(route || []), [route]);
  const openRep = (v) => setRep({ ...v, ...(full[v.id] || {}) });
  const km = useMemo(() => { let s = 0; for (let i = 1; i < pts.length; i++) { const [x1, y1] = pts[i - 1], [x2, y2] = pts[i]; const R = 6371, d = Math.PI / 180; const h = Math.sin((x2 - x1) * d / 2) ** 2 + Math.cos(x1 * d) * Math.cos(x2 * d) * Math.sin((y2 - y1) * d / 2) ** 2; s += 2 * R * Math.asin(Math.sqrt(h)); } return s; }, [pts]);

  /* draw route + visits */
  useEffect(() => {
    const { route: rl, visits: vl } = layers.current; rl.clearLayers(); vl.clearLayers();
    if (pts.length > 1) {
      const roads = onRoads && snap && snap.snapped;
      if (roads) {
        // Drawn on the actual roads; parts Mapbox couldn't match stay as thin dashed raw GPS.
        snap.segments.forEach(sg => {
          if (sg.snapped) gradientRoute(rl, sg.coords);
          else { L.polyline(sg.coords, { color: '#fff', weight: 8, opacity: .9, lineCap: 'round', interactive: false }).addTo(rl); L.polyline(sg.coords, { color: ROUTE.casing, weight: 4, opacity: .9, dashArray: '8 7', lineCap: 'round', interactive: false }).addTo(rl); }
        });
      } else gradientRoute(rl, pts, null, null, brk.breaks);
      drawGaps(rl, brk);
      // Click anywhere on the route → the nearest recorded point's time + coordinates.
      const hitLine = L.polyline(pts, { color: '#000', opacity: 0, weight: 18 }).addTo(rl);
      hitLine.on('click', (e) => {
        let best = 0, bd = Infinity;
        route.forEach((p, i) => { const dd = (p.latitude - e.latlng.lat) ** 2 + (p.longitude - e.latlng.lng) ** 2; if (dd < bd) { bd = dd; best = i; } });
        const p = route[best];
        L.popup({ className: 'fm-popup' }).setLatLng([p.latitude, p.longitude]).setContent(pointPopup(p)).openOn(map.current);
      });
      L.marker(pts[0], { icon: dotIcon('#10B981', 'S', 'start') }).bindTooltip('Start · ' + hhmm(route[0].created_at), { className: 'fm-tt' }).addTo(rl);
      L.marker(pts[pts.length - 1], { icon: dotIcon('#EF4444', 'E', 'end') }).bindTooltip('Last · ' + hhmm(route[route.length - 1].created_at), { className: 'fm-tt' }).addTo(rl);
      map.current.flyToBounds(pts, { paddingTopLeft: [panelOpen ? 380 : 40, 90], paddingBottomRight: [mini ? 40 : 400, 60], maxZoom: 16, duration: .8 });
    } else if (a.pos) map.current.flyTo(a.pos, 15, { duration: .6 });
    (visits || []).forEach(v => {
      if (v.lat == null) return;
      L.marker([v.lat, v.lng], { icon: pinIcon(v.paid ? '#10B981' : '#2563EB', v.paid ? '₹' : '•'), riseOnHover: true })
        .bindTooltip(`<b>${(v.case_label || 'Visit').split(' · ')[0]}</b><br>${hhmm(v.at)} · ${v.disposition || '—'}<br><span style="opacity:.7">click for full report</span>`, { className: 'fm-tt', direction: 'top', offset: [0, -34] })
        .on('click', () => openRep(v))
        .addTo(vl);
    });
    return () => { rl.clearLayers(); vl.clearLayers(); layers.current.play.clearLayers(); };
  }, [pts, visits, snap, onRoads, full, brk]); // eslint-disable-line react-hooks/exhaustive-deps

  /* playback */
  useEffect(() => {
    const pl = layers.current.play; pl.clearLayers();
    if (pts.length > 1 && idx > 0) L.marker(pts[Math.min(idx, pts.length - 1)], { icon: dotIcon(cssVar('--accent') || '#2563EB', '', 'play') }).addTo(pl);
  }, [idx, pts]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!playing) return undefined;
    const t = setInterval(() => setIdx(i => { if (i >= pts.length - 1) { setPlaying(false); return i; } return i + Math.max(1, Math.round(pts.length / 240)); }), 40);
    return () => clearInterval(t);
  }, [playing, pts.length]);

  const tel = a.phone ? String(a.phone).replace(/[^0-9+]/g, '') : '';
  const report = rep && <VisitReport v={rep} officer={a.name} onClose={() => setRep(null)} classic={classic}
    onLocate={() => { if (rep.lat != null) map.current.flyTo([rep.lat, rep.lng], 17, { duration: .6 }); setRep(null); }} />;
  if (mini) return (<>
    <button className="fm-mini" onClick={() => setMini(false)} title="Expand details">
      <span className={'fm-av-sm ' + a.status}>{String(a.name || '?').split(' ').map(w => w[0]).slice(0, 2).join('')}</span>
      <span style={{ textAlign: 'left', minWidth: 0 }}><b>{a.name}</b><span className="fm-s">{(onRoads && snap && snap.snapped_km != null ? snap.snapped_km : km).toFixed(1)} km · {visits ? visits.length : 0} visits{brk.gaps.length ? ` · ${brk.gaps.length} gap${brk.gaps.length > 1 ? 's' : ''}` : ''}</span></span>
      <Maximize2 size={15} />
      <span className="fm-mini-x" role="button" title="Close" onClick={(e) => { e.stopPropagation(); onClose(); }}><X size={14} /></span>
    </button>{report}</>);
  return (<>
    <aside className="fm-detail">
      <div className="row" style={{ gap: 12, alignItems: 'flex-start' }}>
        <span className={'fm-av-lg ' + a.status}>{String(a.name || '?').split(' ').map(w => w[0]).slice(0, 2).join('')}</span>
        <div className="grow" style={{ minWidth: 0 }}>
          <div className="fm-title">{a.name}</div>
          <div className="faint" style={{ fontSize: 12.5 }}>{[a.emp_code, a.branch, a.location].filter(Boolean).join(' · ')}</div>
          <div className="row" style={{ gap: 6, marginTop: 6 }}>
            <span className={'fm-st ' + a.status}>{STATUS[a.status].label}</span>
            <span className="faint" style={{ fontSize: 12 }}><Clock size={12} style={{ verticalAlign: -2 }} /> {ago(a.seen)}</span>
            {a.checked_in === false && <span className="pill warn">Not checked in</span>}
          </div>
          {a.going_to && <div style={{ fontSize: 12.5, marginTop: 6, color: 'var(--warn, #b45309)', fontWeight: 600 }}>
            🧭 Heading to {a.going_to.customer || 'case'}{a.going_to.distance_m ? ` · ${a.going_to.distance_m >= 1000 ? (a.going_to.distance_m / 1000).toFixed(1) + ' km' : Math.round(a.going_to.distance_m) + ' m'} left` : ''}{a.going_to.eta_s ? ` · ~${Math.max(1, Math.round(a.going_to.eta_s / 60))} min` : ''}</div>}
          {a.plan && <div className="faint" style={{ fontSize: 12, marginTop: 2 }}>🗺️ Plan {a.plan.visited}/{a.plan.planned} visited{a.plan.next && !a.going_to ? ` · next #${a.plan.next.seq} ${a.plan.next.customer || ''}` : ''}</div>}
        </div>
        <button className="icon-btn" onClick={() => setMini(true)} title="Minimise (see the map)" aria-label="Minimise"><Minimize2 /></button>
        <button className="icon-btn" onClick={onClose} aria-label="Close"><X /></button>
      </div>

      <div className="fm-stats">
        <div title={snap && snap.snapped ? `Raw GPS ${km.toFixed(1)} km` : ''}><b>{onRoads && snap && snap.snapped && snap.snapped_km != null ? snap.snapped_km.toFixed(1) : km ? km.toFixed(1) : (a.distance_km || 0).toFixed(1)}</b><span>{onRoads && snap && snap.snapped ? 'km on roads' : 'km'}</span></div>
        <div><b>{num(visits ? visits.length : 0)}</b><span>visits</span></div>
        <div><b>{num(visits ? visits.filter(v => v.paid).length : 0)}</b><span>paid</span></div>
        <div><b>{route && route.length ? hhmm(route[0].created_at) : '—'}</b><span>first ping</span></div>
      </div>

      <div className="row" style={{ gap: 6 }}>
        {tel && <a className="btn sm" href={'tel:' + tel}><Phone />Call</a>}
        {tel && <a className="btn sm" target="_blank" rel="noreferrer" href={'https://wa.me/' + (tel.length === 10 ? '91' + tel : tel.replace('+', ''))}><MessageCircle />WhatsApp</a>}
        {a.pos && <a className="btn sm" target="_blank" rel="noreferrer" href={`https://www.google.com/maps?q=${a.pos[0]},${a.pos[1]}`}><Navigation />Google Maps</a>}
      </div>

      {days.length > 0 && <div className="fm-days">{days.map(d => <button key={d.date} className={day === d.date ? 'on' : ''} onClick={() => setDay(d.date)}>
        <b>{d.date.slice(8)}/{d.date.slice(5, 7)}</b><span>{d.distance_km} km</span></button>)}</div>}

      <div className="seg fm-seg" style={{ alignSelf: 'flex-start' }}>
        <button className={tab === 'route' ? 'on' : ''} onClick={() => setTab('route')}><RouteIcon size={14} /> Route</button>
        <button className={tab === 'visits' ? 'on' : ''} onClick={() => setTab('visits')}><Footprints size={14} /> Visits {visits ? `(${visits.length})` : ''}</button>
      </div>

      {tab === 'route' && <div className="fm-sec">
        {route === null ? <div className="skel" style={{ height: 70 }} /> : pts.length < 2 ? <div className="faint" style={{ fontSize: 13 }}>No route recorded for this day.</div> : <>
          <div className="row wrap" style={{ gap: 6, alignItems: 'center' }}>
            <div className="seg" title="Route drawn on the actual roads (Mapbox) or the raw GPS points">
              <button className={onRoads ? 'on' : ''} onClick={() => setOnRoads(true)}>On roads</button>
              <button className={!onRoads ? 'on' : ''} onClick={() => setOnRoads(false)}>Raw GPS</button>
            </div>
            {onRoads && snap && !snap.snapped && <span className="faint" style={{ fontSize: 11.5 }}>{snap.reason || 'No road match for this route — showing raw GPS.'}</span>}
            {onRoads && snap && snap.snapped && snap.reason && <span className="faint" style={{ fontSize: 11.5 }}>{snap.reason}</span>}
          </div>
          <div className="row" style={{ gap: 10 }}>
            <button className="btn primary sm" onClick={() => { if (idx >= pts.length - 1) setIdx(0); setPlaying(p => !p); }}>{playing ? <Pause /> : <Play />}{playing ? 'Pause' : 'Replay day'}</button>
            <span className="faint" style={{ fontSize: 12 }}>{route[Math.min(idx, route.length - 1)] ? hhmm(route[Math.min(idx, route.length - 1)].created_at) : ''} · {num(pts.length)} points</span>
          </div>
          {(brk.gaps.length > 0 || brk.stops.some(x => x.mins >= 10)) && <div className="fm-gaps">
            {brk.gaps.map((g, k) => <button key={'g' + k} className="fm-gap-row" onClick={() => map.current.flyToBounds([g.a, g.b], { padding: [80, 80], maxZoom: 17, duration: .6 })}>
              <AlertTriangle size={13} /><b>GPS gap</b><span>{hhmm(g.from)} → {hhmm(g.to)} · {g.mins} min · {g.m >= 1000 ? (g.m / 1000).toFixed(1) + ' km' : g.m + ' m'}</span></button>)}
            {brk.stops.filter(x => x.mins >= 10).map((g, k) => <button key={'s' + k} className="fm-gap-row stop" onClick={() => map.current.flyTo(g.a, 17, { duration: .6 })}>
              <i>P</i><b>Stopped</b><span>{hhmm(g.from)} → {hhmm(g.to)} · {g.mins} min</span></button>)}
          </div>}
          <input className="fm-range" type="range" min={0} max={pts.length - 1} value={idx} onChange={e => { setPlaying(false); setIdx(Number(e.target.value)); }} />
        </>}
      </div>}

      {tab === 'visits' && <div className="fm-sec fm-visits">
        {visits && visits.length > 0 && <button className="btn sm" style={{ alignSelf: 'flex-start' }} onClick={() => { const X = classic.api && classic.api.getXLSX && classic.api.getXLSX(); if (!dayVisitsExcel(X, a.name || 'officer', day, visits)) alert('Excel export is still loading — try again in a moment.'); }}>Day visits → Excel</button>}
        {visits === null && <div className="skel" style={{ height: 70 }} />}
        {visits && !visits.length && <div className="faint" style={{ fontSize: 13 }}>No visits logged this day.</div>}
        {(visits || []).map(v => (
          <button key={v.id} className="fm-visit" onClick={() => { if (v.lat != null) map.current.flyTo([v.lat, v.lng], 17, { duration: .6 }); openRep(v); }}>
            {v.photo ? <img src={v.photo} alt="" /> : <span className="fm-noimg"><Camera size={16} /></span>}
            <span className="grow" style={{ minWidth: 0, textAlign: 'left' }}>
              <span className="fm-n">{v.case_label || 'Visit'}</span>
              <span className="fm-s">{hhmm(v.at)} · {v.disposition || '—'}{v.distance_m != null ? ` · ${v.distance_m} m from address` : ''}</span>
            </span>
            {v.paid && <span className="pill good"><IndianRupee size={11} />{num(v.amount)}</span>}
            {v.case_id && classic.api && <span className="fm-open" onClick={(e) => { e.stopPropagation(); classic.api.openCase(v.case_id); }}>Open</span>}
          </button>
        ))}
      </div>}
    </aside>{report}</>
  );
}

const TRUST = { ok: ['Verified', 'good'], check: ['Check', 'warn'], suspicious: ['Suspicious', 'bad'] };
const SLOT = { 1: 'Address 1', 2: 'Address 2', 3: 'Address 3', '1': 'Address 1', '2': 'Address 2', '3': 'Address 3', new: 'New address' };

/** Full visit report — same details as the classic Field Tracking visit popup. */
function VisitReport({ v, officer, onClose, onLocate, classic }) {
  const Row = ({ k, children, tone }) => <div className="fm-rep-row"><span>{k}</span><b className={tone ? 'tone-' + tone : ''}>{children}</b></div>;
  const tr = v.trust && TRUST[v.trust];
  const reasons = (v.trust_reasons || []).filter(r => r && r.sev !== 'info');
  const amount = (x) => '₹' + (Number(x) || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 });
  const name = v.customer || (v.case_label || '').split(' · ')[0] || '—';
  return (
    <Modal open onClose={onClose} width={480} title={'Visit — ' + name} sub={[officer, v.time || hhmm(v.at)].filter(Boolean).join(' · ')}
      footer={<>
        {v.lat != null && <button className="btn ghost sm" onClick={onLocate}><Crosshair />Show on map</button>}
        {v.lat != null && <a className="btn ghost sm" target="_blank" rel="noreferrer" href={`https://www.google.com/maps?q=${v.lat},${v.lng}`}><ExternalLink />Google Maps</a>}
        <span className="grow" />
        {v.case_id && classic.api && <button className="btn primary sm" onClick={() => { classic.api.openCase(v.case_id); onClose(); }}>Open full case</button>}
      </>}>
      <div className="fm-rep">
        <Row k="Time">{v.time || hhmm(v.at)}</Row>
        <Row k="Account"><span className="mono">{v.account || '—'}</span></Row>
        <Row k="Bank / Product">{[v.bank, v.product].filter(Boolean).join(' · ') || '—'}</Row>
        {v.phone && <Row k="Phone"><span className="mono">{v.phone}</span></Row>}
        <Row k="Disposition">{v.disposition || '—'}</Row>
        {v.paid && <Row k="Payment" tone="good">{amount(v.amount)}{v.norm_stab ? ' · ' + v.norm_stab : ''}</Row>}
        {v.person_moved && <Row k="Flag" tone="warn">Person moved</Row>}
        {v.address_slot && <Row k="Visited">{SLOT[v.address_slot] || v.address_slot}</Row>}
        {v.distance_m != null && <Row k="Distance from address" tone={v.off_location ? 'bad' : ''}>{Math.round(v.distance_m)} m</Row>}
        {v.gps_accuracy != null && <Row k="GPS accuracy">±{Math.round(v.gps_accuracy)} m</Row>}
        {v.address && <div className="fm-rep-addr"><span>Case address</span>{v.address}</div>}
        {tr && <div className={'fm-rep-trust tone-' + tr[1]}>
          {tr[1] === 'good' ? <ShieldCheck size={15} /> : <AlertTriangle size={15} />}<b>{tr[0]}</b>
          {v.review_status && <span>· {v.review_status === 'fake' ? 'marked fake' : 'reviewed ✓'}</span>}
          {reasons.length > 0 && <ul>{reasons.map((r, i) => <li key={i}>{r.text}</li>)}</ul>}
        </div>}
        {v.note && <div className="fm-rep-note"><span>Log submitted</span>{v.note}</div>}
        {v.photo && <a href={v.photo} target="_blank" rel="noreferrer"><img className="fm-rep-img" src={v.photo} alt="Visit photo" /></a>}
        {v.payment_photo && <div className="fm-rep-note"><span>Payment screenshot</span>
          <a href={v.payment_photo} target="_blank" rel="noreferrer"><img className="fm-rep-img" src={v.payment_photo} alt="Payment screenshot" /></a></div>}
      </div>
    </Modal>
  );
}
