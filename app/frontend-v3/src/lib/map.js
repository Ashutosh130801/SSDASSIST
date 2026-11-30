import L from 'leaflet';
import 'leaflet/dist/leaflet.css';

export { L };

/** Base layers: clean vector-style street maps (light/dark) + satellite imagery. */
export const TILES = {
  street: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png', '&copy; OpenStreetMap contributors'],
  satellite: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', 'Imagery &copy; Esri'],
};

/** Street map is restyled with CSS (soft in light mode, a proper night map in dark mode) — see .fm-tiles-*. */
export function baseLayer(kind) {
  const sat = kind === 'satellite';
  const [url, attribution] = sat ? TILES.satellite : TILES.street;
  return L.tileLayer(url, { attribution, maxZoom: 19, crossOrigin: true, className: sat ? 'fm-tiles-sat' : 'fm-tiles-street' });
}

/** Server timestamps may arrive without a timezone (stored UTC) — treat those as UTC. */
export function parseTs(t) {
  if (!t) return null;
  if (t instanceof Date) return t;
  const s = String(t);
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : s.replace(' ', 'T') + 'Z');
}
export const hhmm = (t) => { const d = parseTs(t); return d && !isNaN(d) ? d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' }) : '—'; };
/** Popup for one route point: IST time + date + coordinates (+ "uploaded later" when it was sent after the phone came back online). */
export const pointPopup = (p) => {
  const d = parseTs(p && p.created_at);
  const when = d && !isNaN(d)
    ? `<b>${d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit', timeZone: 'Asia/Kolkata' })}</b> · ${d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', timeZone: 'Asia/Kolkata' })}`
    : '<span style="opacity:.7">Time not recorded</span>';
  const late = p && (p.uploaded_late || p.offline) ? '<div style="opacity:.75;font-size:11px">recorded offline · uploaded later</div>' : '';
  const ACT = { still: 'Stopped', walking: 'Walking', running: 'Running', cycling: 'Cycling', vehicle: 'On vehicle' };
  const act = p && ACT[p.activity] ? `<div style="opacity:.75;font-size:11px">${ACT[p.activity]}</div>` : '';
  return `<div class="fm-pop">${when}${act}${late}<div style="font-size:11.5px;opacity:.8">${(+p.latitude).toFixed(6)}, ${(+p.longitude).toFixed(6)}</div></div>`;
};

export const INDIA = [17.69, 83.22];   // Visakhapatnam — default centre when nobody is on the map yet

/** Live status from last-seen time. */
export function statusOf(lastSeen) {
  if (!lastSeen) return 'offline';
  const mins = (Date.now() - parseTs(lastSeen).getTime()) / 60000;
  if (mins <= 5) return 'live';
  if (mins <= 30) return 'idle';
  return 'offline';
}

export const STATUS = {
  live: { label: 'Live', color: '#10B981' },
  idle: { label: 'Idle', color: '#F59E0B' },
  offline: { label: 'Offline', color: '#94A3B8' },
};

export function ago(t) {
  if (!t) return '—';
  const s = Math.max(0, (Date.now() - parseTs(t).getTime()) / 1000);
  if (s < 60) return 'just now';
  if (s < 3600) return Math.round(s / 60) + ' min ago';
  if (s < 86400) return Math.round(s / 3600) + ' h ago';
  return Math.round(s / 86400) + ' d ago';
}

const ini = (n) => String(n || '?').split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0]).join('').toUpperCase();

/** Avatar marker with a status ring, a pulse when live, and — while moving — a scooter badge
 *  plus an arrow rotated to the direction of travel (heading in degrees, 0 = north). */
export function agentIcon(name, status, selected, heading = null, moving = false) {
  const c = (STATUS[status] || STATUS.offline).color;
  const hd = Number(heading);
  const dir = moving && status === 'live' && Number.isFinite(hd);
  const west = dir && hd > 180 && hd < 360;
  return L.divIcon({
    className: 'fm-agent-wrap',
    iconSize: [44, 52], iconAnchor: [22, 48], popupAnchor: [0, -46],
    html: `<div class="fm-agent ${status} ${selected ? 'sel' : ''} ${dir ? 'moving' : ''}" style="--c:${c}">
      ${status === 'live' ? '<span class="fm-pulse"></span>' : ''}
      ${dir ? `<span class="fm-dir" style="transform:rotate(${Math.round(hd)}deg)"><i></i></span>` : ''}
      <span class="fm-av">${ini(name)}</span><span class="fm-tip"></span>
      ${dir ? `<span class="fm-ride${west ? ' w' : ''}" title="On the move">${RIDE}</span>` : ''}</div>`,
  });
}

const RIDE = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="5.5" cy="17" r="3"/><circle cx="18.5" cy="17" r="3"/><path d="M8.5 17h5l3-6h-4l-2-4H8"/><path d="M15 6h3l1.5 5"/></svg>';

export function dotIcon(color, label, cls = '') {
  return L.divIcon({
    className: 'fm-dot-wrap', iconSize: [26, 26], iconAnchor: [13, 13],
    html: `<div class="fm-dot ${cls}" style="--c:${color}">${label || ''}</div>`,
  });
}

export function pinIcon(color, glyph = '') {
  return L.divIcon({
    className: 'fm-pin-wrap', iconSize: [30, 40], iconAnchor: [15, 38], popupAnchor: [0, -34],
    html: `<div class="fm-pin" style="--c:${color}"><span>${glyph}</span></div>`,
  });
}

/** Draw a route as a gradient polyline (older = faint → newer = strong). */
export function gradientRoute(layer, pts, from, to) {
  if (!pts || pts.length < 2) return;
  const n = pts.length;
  const lerp = (a, b, t) => Math.round(a + (b - a) * t);
  const hx = (h) => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const A = hx(from), B = hx(to);
  const step = Math.max(1, Math.floor(n / 60));
  for (let i = 0; i < n - 1; i += step) {
    const j = Math.min(n - 1, i + step);
    const t = i / (n - 1);
    const col = `rgb(${lerp(A[0], B[0], t)},${lerp(A[1], B[1], t)},${lerp(A[2], B[2], t)})`;
    L.polyline([pts[i], pts[j]], { color: col, weight: 5, opacity: .35 + .6 * t, lineCap: 'round' }).addTo(layer);
  }
  L.polyline(pts, { color: '#fff', weight: 9, opacity: .35, lineCap: 'round' }).addTo(layer).bringToBack();
}

export function kmBetween(a, b) {
  const R = 6371, toR = (x) => x * Math.PI / 180;
  const dLat = toR(b[0] - a[0]), dLng = toR(b[1] - a[1]);
  const s = Math.sin(dLat / 2) ** 2 + Math.cos(toR(a[0])) * Math.cos(toR(b[0])) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(s));
}
