// Monthly Archive → Case search: find any case ever uploaded (every month) by name, card no, account no,
// phone, address, pincode, vehicle no or any uploaded column. Optional portfolio / location / month filters.
// Clicking a result shows the full case: every field, the upload-file columns, FOS / caller / TL and history.
import React, { useEffect, useState } from 'react';
import { Search, X, User, Phone, Users2, Briefcase, MapPin, FileText, PhoneCall, Footprints, ExternalLink } from 'lucide-react';
import { api } from '../lib/api.js';
import { inr, num, cx, fmtDate, fmtTime } from '../lib/format.js';
import { Card, Empty, useToast } from '../components/ui.jsx';
import { Modal, MultiSelect, useClassicUI } from './kit.jsx';

const pretty = (p) => { if (!p) return '—'; const [y, m] = String(p).split('-'); return ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][Number(m) - 1] + ' ' + y; };
const LABELS = {
  customer_name: 'Customer name', card_no: 'Card no', account_no: 'Account no', phone: 'Phone', alt_phone: 'Alt phone', new_phone: 'New phone',
  bank: 'Bank', product: 'Product', segment: 'Segment', branch: 'Location', period: 'Month', bucket: 'Bucket', cycle: 'Cycle',
  enr: 'ENR', stab_amount: 'STAB', norm_amount: 'NORM', total_outstanding: 'TOS', principal_outstanding: 'POS', min_amount_due: 'Min amount due',
  received_amount: 'Received', pending_amount: 'Pending', funding_amount: 'Funding amount', rollback_amount: 'Rollback', norm_stab: 'NORM / STAB',
  status: 'Status', paid_status: 'Paid status', disposition: 'Disposition', final_status: 'Final status', remarks: 'Remarks',
  address: 'Address 1', address2: 'Address 2', address3: 'Address 3', new_address: 'New address', pincode: 'Pincode', pincode2: 'Pincode 2', pincode3: 'Pincode 3',
  vehicle_type: 'Vehicle type', brand: 'Brand', vehicle_num: 'Vehicle no', old_new: 'Old / New', team: 'Area / team', cat: 'Category',
  close_date: 'Close date', closing_type: 'Closing type', follow_up_date: 'Follow-up date', last_contacted_at: 'Last contacted',
  auto_debit: 'Auto-debit', escalated: 'Escalated', flagged: 'Flagged', flag_reason: 'Flag reason', visited: 'Visited',
};
const MONEY = new Set(['enr', 'stab_amount', 'norm_amount', 'total_outstanding', 'principal_outstanding', 'min_amount_due', 'received_amount', 'pending_amount', 'funding_amount', 'rollback_amount']);
const HIDE = new Set(['id', 'assigned_fos_id', 'assigned_caller_id', 'joint_fos_id', 'escalated_to', 'escalated_by', 'esc_prev_fos_id', 'esc_prev_caller_id',
  'removed', 'removed_by', 'updated_by', 'joint_assigned_by', 'branch_explicit', 'paid_locked', 'latitude', 'longitude', 'geo_precision', 'geo_precision2', 'geo_precision3',
  'location_source', 'geo_attempted_at', 'location_updated_at', 'digipin', 'caller_name', 'fos_name', 'team_lead']);
const fmtV = (k, v) => (MONEY.has(k) ? inr(v) : typeof v === 'boolean' ? (v ? 'Yes' : 'No') : /_(at|date)$/.test(k) && v ? `${fmtDate(v)}${/_at$/.test(k) ? ' ' + fmtTime(v) : ''}` : k === 'period' ? pretty(v) : String(v));

export default function ArchiveSearch({ periods }) {
  const toast = useToast();
  const [opts, setOpts] = useState(null);
  const [q, setQ] = useState('');
  const [ports, setPorts] = useState([]);
  const [locs, setLocs] = useState([]);
  const [month, setMonth] = useState('');
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(null);
  useEffect(() => { api('/api/archive/search-options').then(setOpts).catch(() => setOpts({ portfolios: [], locations: [] })); }, []);

  const run = async () => {
    if (q.trim().length < 2) { toast('Type at least 2 characters — a name, card no, account no or phone', 'err'); return; }
    setBusy(true);
    try {
      const p = new URLSearchParams({ q: q.trim(), limit: '200' });
      if (ports.length) p.set('portfolio', ports.join(','));
      if (locs.length) p.set('branch', locs.join(','));
      if (month) p.set('period', month);
      setRes(await api('/api/archive/search?' + p));
    } catch (e) { toast(e.message, 'err'); } finally { setBusy(false); }
  };

  return (
    <Card className="rise" style={{ marginBottom: 16 }} title="Case search — all months" sub="Find any case ever uploaded: name, card no, account no, phone, address, pincode, vehicle no or any column from the upload file">
      <div className="row wrap" style={{ gap: 8, marginBottom: 10 }}>
        <div className="input-icon grow" style={{ minWidth: 280 }}>
          <Search /><input className="input" autoFocus placeholder="Search name, card no, account no, phone…" value={q}
            onChange={e => setQ(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') run(); }} />
        </div>
        <MultiSelect label="Portfolio" icon={Briefcase} width={240} selected={ports} onChange={setPorts}
          options={((opts && opts.portfolios) || []).map(p => ({ value: p.key, label: `${p.bank} · ${p.product} (${num(p.count)})` }))} />
        <MultiSelect label="Location" icon={MapPin} width={220} selected={locs} onChange={setLocs}
          options={((opts && opts.locations) || []).map(l => ({ value: l.name, label: `${l.name} (${num(l.count)})` }))} />
        <select className="select" value={month} onChange={e => setMonth(e.target.value)}>
          <option value="">All months</option>{(periods || []).map(p => <option key={p.period} value={p.period}>{pretty(p.period)}</option>)}
        </select>
        <button className="btn primary" disabled={busy} onClick={run}><Search />{busy ? 'Searching…' : 'Search'}</button>
        {(res || ports.length || locs.length || month) && <button className="btn ghost sm" onClick={() => { setRes(null); setPorts([]); setLocs([]); setMonth(''); setQ(''); }}><X />Clear</button>}
      </div>
      {!ports.length && !locs.length && !month && <div className="faint" style={{ fontSize: 12, marginBottom: 6 }}>No portfolio / location / month picked — searching every case in every month.</div>}
      {res && (res.rows.length ? <>
        <div className="faint" style={{ fontSize: 12.5, margin: '4px 0 8px' }}>{num(res.total)} match{res.total === 1 ? '' : 'es'}{res.total > res.shown ? ` — showing first ${num(res.shown)}, narrow the search to see the rest` : ''}. Click a case for full details.</div>
        <div className="table-wrap" style={{ maxHeight: 420 }}><table className="t">
          <thead><tr><th>Month</th><th>Customer</th><th>Card / account</th><th>Phone</th><th>Portfolio</th><th>Location</th><th className="num">ENR</th><th>Status</th><th>FOS</th><th>Caller</th><th>TL</th><th>Matched on</th></tr></thead>
          <tbody>{res.rows.map(r => (
            <tr key={r.id} className="click" onClick={() => setOpen(r.id)}>
              <td>{pretty(r.period)}{r.closed && <span className="pill" style={{ marginLeft: 6 }}>closed</span>}</td>
              <td><b>{r.customer || '—'}</b></td><td className="mono">{r.card_no || r.account_no || '—'}</td><td className="mono">{r.phone || '—'}</td>
              <td>{r.bank} · {r.product}</td><td>{r.branch || '—'}</td><td className="num">{inr(r.enr)}</td>
              <td>{r.paid_status || r.status || '—'}</td><td>{r.fos || '—'}</td><td>{r.caller || '—'}</td><td>{r.team_lead || '—'}</td>
              <td><span className="pill">{r.matched}</span></td></tr>))}</tbody>
        </table></div></> : <Empty icon={Search} title="No case matches">Try fewer characters, another spelling, or remove the portfolio / location filter.</Empty>)}
      {open && <CaseFull id={open} onClose={() => setOpen(null)} />}
    </Card>
  );
}

function Person({ label, p, file, icon: I = User }) {
  if (!p && !file) return null;
  return (
    <div className="as-person">
      <span className="as-pi"><I size={15} /></span>
      <div style={{ minWidth: 0 }}>
        <div className="faint" style={{ fontSize: 11.5 }}>{label}</div>
        <b>{p ? p.label : file}</b>
        {p && p.phone && <a className="mono" style={{ display: 'block', fontSize: 12 }} href={'tel:' + p.phone}><Phone size={11} /> {p.phone}</a>}
        {p && file && file.trim().toLowerCase() !== (p.name || '').toLowerCase() && <div className="faint" style={{ fontSize: 11.5 }}>In upload file: {file}</div>}
        {!p && file && <div className="faint" style={{ fontSize: 11.5 }}>from the upload file (not linked to a login)</div>}
      </div>
    </div>
  );
}

function CaseFull({ id, onClose }) {
  const ui = useClassicUI();
  const [d, setD] = useState(null); const [err, setErr] = useState('');
  useEffect(() => { api('/api/archive/case/' + id).then(setD).catch(e => setErr(e.message)); }, [id]);
  const c = (d && d.case) || {}; const pe = (d && d.people) || {};
  const keys = Object.keys(c).filter(k => !HIDE.has(k));
  const order = Object.keys(LABELS);
  keys.sort((a, b) => (order.indexOf(a) < 0 ? 999 : order.indexOf(a)) - (order.indexOf(b) < 0 ? 999 : order.indexOf(b)));
  return (
    <Modal open onClose={onClose} width={980} title={d ? (c.customer_name || 'Case') + ' — ' + pretty(c.period) : 'Loading case…'}
      sub={d ? [c.bank, c.product, c.branch, c.card_no || c.account_no].filter(Boolean).join(' · ') : ''}
      footer={<><span className="grow" /><button className="btn ghost" onClick={onClose}>Close</button>
        {ui.ready && <button className="btn primary" onClick={() => { ui.openCase(id); onClose(); }}><ExternalLink />Open in case drawer</button>}</>}>
      {err ? <div style={{ color: 'var(--bad)' }}>{err}</div> : !d ? <div className="skel" style={{ height: 300 }} /> : <div className="as-full">
        <div className="as-h"><Users2 size={15} /> People on this case</div>
        <div className="as-people">
          <Person label="FOS (allocated)" p={pe.fos} file={pe.fos_in_file} />
          <Person label="Caller (allocated)" p={pe.caller} file={pe.caller_in_file} />
          <Person label="Team lead" p={pe.team_lead} file={pe.team_lead_in_file} />
          <Person label="Joint FOS" p={pe.joint_fos} />
          <Person label="Previous FOS (escalated from)" p={pe.previous_fos} />
          <Person label="Previous caller (escalated from)" p={pe.previous_caller} />
        </div>

        <div className="as-h"><FileText size={15} /> Case details</div>
        <div className="as-grid">{keys.map(k => <div key={k} className="as-f"><span>{LABELS[k] || k.replace(/_/g, ' ')}</span><b>{fmtV(k, c[k])}</b></div>)}</div>

        {Object.keys(d.extra || {}).length > 0 && <>
          <div className="as-h"><FileText size={15} /> Other columns from the upload file</div>
          <div className="as-grid">{Object.entries(d.extra).filter(([k, v]) => !String(k).startsWith('_') && v !== null && v !== '').map(([k, v]) =>
            <div key={k} className="as-f"><span>{k}</span><b>{typeof v === 'object' ? JSON.stringify(v) : String(v)}</b></div>)}</div>
        </>}

        <div className="as-h"><PhoneCall size={15} /> Calls ({d.calls.length})</div>
        {d.calls.length ? <div className="table-wrap" style={{ maxHeight: 240 }}><table className="t"><thead><tr><th>When</th><th>By</th><th>Disposition</th><th className="num">PTP</th><th>PTP date</th><th>Note</th></tr></thead>
          <tbody>{d.calls.map((x, i) => <tr key={i}><td>{fmtDate(x.at)} {fmtTime(x.at)}</td><td>{x.by || '—'}</td><td>{x.disposition || '—'}</td><td className="num">{x.ptp_amount ? inr(x.ptp_amount) : '—'}</td><td>{x.ptp_date ? fmtDate(x.ptp_date) : '—'}</td><td style={{ maxWidth: 320 }}>{x.note || '—'}</td></tr>)}</tbody></table></div>
          : <div className="faint" style={{ fontSize: 13 }}>No calls logged.</div>}

        <div className="as-h"><Footprints size={15} /> Visits ({d.visits.length})</div>
        {d.visits.length ? <div className="table-wrap" style={{ maxHeight: 240 }}><table className="t"><thead><tr><th>When</th><th>By</th><th>Disposition</th><th className="num">Collected</th><th>Note</th></tr></thead>
          <tbody>{d.visits.map((x, i) => <tr key={i}><td>{fmtDate(x.at)} {fmtTime(x.at)}</td><td>{x.by || '—'}</td><td>{x.disposition || '—'}{x.person_moved ? ' · person moved' : ''}</td><td className="num">{x.paid ? inr(x.amount) : '—'}</td><td style={{ maxWidth: 320 }}>{x.note || '—'}</td></tr>)}</tbody></table></div>
          : <div className="faint" style={{ fontSize: 13 }}>No visits logged.</div>}
      </div>}
    </Modal>
  );
}
