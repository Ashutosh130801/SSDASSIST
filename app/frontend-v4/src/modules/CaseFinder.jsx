// Case finder — filter a month's cases by ANY field (built-in or a column from the upload files),
// and see per portfolio how many match, their ENR / STAB / NORM / TOS totals, and the case list.
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Filter, Plus, Trash2, Download, Search, X, ArrowUpDown } from 'lucide-react';
import { api } from '../lib/api.js';
import { inr, num, cx } from '../lib/format.js';
import { useToast } from '../components/ui.jsx';
import { Modal, Chips, Metric, useClassicUI } from './kit.jsx';

const MB = [['current', 'This month'], ['next', 'Next month'], ['last', 'Last month']];
const OPS = {
  num: [['lt', 'below (<)'], ['lte', 'up to (≤)'], ['gt', 'above (>)'], ['gte', 'at least (≥)'], ['between', 'between'], ['eq', 'equals'], ['neq', 'not equal'], ['blank', 'is blank'], ['notblank', 'is not blank']],
  text: [['eq', 'is'], ['neq', 'is not'], ['in', 'is one of'], ['contains', 'contains'], ['notcontains', "doesn't contain"], ['starts', 'starts with'], ['blank', 'is blank'], ['notblank', 'is not blank']],
  date: [['lt', 'before'], ['gt', 'after'], ['eq', 'on'], ['between', 'between'], ['blank', 'is blank'], ['notblank', 'is not blank']],
  bool: [['eq', 'is']],
};
const PRESETS = [
  ['ENR below', { field: 'enr', op: 'lt', value: '' }],
  ['STAB below', { field: 'stab_amount', op: 'lt', value: '' }],
  ['NORM below', { field: 'norm_amount', op: 'lt', value: '' }],
  ['TOS above', { field: 'total_outstanding', op: 'gt', value: '' }],
  ['No FOS allocated', { field: 'fos_assigned', op: 'eq', value: 'false' }],
  ['Unpaid', { field: 'paid_status', op: 'neq', value: 'PAID' }],
];
const blankRow = () => ({ field: 'enr', op: 'lt', value: '', value2: '', on: true });

export default function CaseFinder({ open, onClose, monthBucket = 'current', initialPortfolio }) {
  const toast = useToast();
  const ui = useClassicUI();
  const [mb, setMb] = useState(monthBucket || 'current');
  const [meta, setMeta] = useState(null);
  const [ports, setPorts] = useState(initialPortfolio ? [initialPortfolio] : []);
  const [rows, setRows] = useState([]);          // no filter by default → all cases
  const [match, setMatch] = useState('all');
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [sort, setSort] = useState('-enr');
  const [pick, setPick] = useState('');               // portfolio clicked in the summary → list only that
  const seq = useRef(0);

  useEffect(() => {
    if (!open) return;
    setMeta(null);
    api('/api/case-finder/fields?month_bucket=' + mb).then(setMeta).catch(e => setErr(e.message));
  }, [open, mb]);

  const fmap = useMemo(() => Object.fromEntries(((meta && meta.fields) || []).map(f => [f.key, f])), [meta]);
  const typeOf = (k) => (fmap[k] && fmap[k].type) || (k === 'fos_assigned' || k === 'caller_assigned' ? 'bool' : 'num');
  const ready = rows.filter(r => r.on !== false && r.field && r.op && (['blank', 'notblank'].includes(r.op) || String(r.value).trim() !== ''));
  const body = (extra = {}) => ({
    month_bucket: mb, match, sort,
    portfolios: pick ? [pick] : ports,
    filters: ready.map(r => ({ field: r.field, op: r.op, value: r.value, value2: r.value2 })),
    limit: 300, offset: 0, ...extra,
  });

  const run = async (extra) => {
    const my = ++seq.current; setBusy(true); setErr('');
    try { const d = await api('/api/case-finder', { method: 'POST', body: body(extra) }); if (my === seq.current) setRes(d); }
    catch (e) { if (my === seq.current) setErr(e.message); }
    finally { if (my === seq.current) setBusy(false); }
  };
  // re-run automatically (debounced) whenever the query changes
  const key = JSON.stringify(body());
  useEffect(() => { if (!open || !meta) return undefined; const t = setTimeout(() => run(), 450); return () => clearTimeout(t); }, [key, open, meta]); // eslint-disable-line react-hooks/exhaustive-deps

  const more = async () => {
    if (!res) return;
    try { const d = await api('/api/case-finder', { method: 'POST', body: body({ offset: res.rows.length }) }); setRes({ ...res, rows: [...res.rows, ...d.rows] }); }
    catch (e) { toast(e.message, 'err'); }
  };
  const exportXlsx = async () => {
    toast('Preparing Excel…');
    try {
      const r = await api('/api/case-finder/export', { method: 'POST', body: body(), raw: true });
      const blob = await r.blob(); const url = URL.createObjectURL(blob);
      const a = document.createElement('a'); a.href = url; a.download = `Case_finder_${(res && res.period) || mb}.xlsx`; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
    } catch (e) { toast(e.message, 'err'); }
  };

  const setRow = (i, patch) => setRows(rs => rs.map((r, j) => {
    if (j !== i) return r;
    const n = { ...r, ...patch };
    if (patch.field && typeOf(patch.field) !== typeOf(r.field)) {
      const t = typeOf(patch.field); n.op = OPS[t][0][0]; n.value = t === 'bool' ? 'true' : ''; n.value2 = '';
    }
    return n;
  }));
  const addPreset = (p) => setRows(rs => [...rs.filter(r => String(r.value).trim() !== '' || ['blank', 'notblank'].includes(r.op)), { value2: '', on: true, ...p }]);

  const groups = useMemo(() => {
    const fs = (meta && meta.fields) || [];
    return [
      ['Amounts', fs.filter(f => f.source === 'case' && f.type === 'num')],
      ['Case details', fs.filter(f => f.source === 'case' && f.type !== 'num')],
      ['From the upload files', fs.filter(f => f.source === 'file')],
    ].filter(([, l]) => l.length);
  }, [meta]);
  const sortBy = (k) => setSort(s => (s === '-' + k ? k : '-' + k));
  const T = res && res.total;
  const portLabel = (p) => p.replace('|', ' · ');

  return (
    <Modal open={open} onClose={onClose} width={1180} title="Case finder"
      sub="Count and list cases by any field from the portfolio files, per portfolio"
      footer={<>
        <span className="faint" style={{ fontSize: 12.5 }}>{res ? `${num(T.count)} case(s) · ${res.period}` : ''}</span>
        <span className="grow" />
        <button className="btn ghost" onClick={onClose}>Close</button>
        <button className="btn primary" disabled={!res || !T.count} onClick={exportXlsx}><Download />Excel (summary + all cases)</button>
      </>}>
      <div className="cf">
        <div className="row wrap" style={{ gap: 10 }}>
          <Chips value={mb} onChange={(v) => { setMb(v); setPorts([]); setPick(''); }} options={MB} />
          <div className="seg" title="How the filters combine">
            <button className={match === 'all' ? 'on' : ''} onClick={() => setMatch('all')}>Match ALL</button>
            <button className={match === 'any' ? 'on' : ''} onClick={() => setMatch('any')}>Match ANY</button>
          </div>
          <select className="select" style={{ minWidth: 240 }} value="" onChange={e => { const v = e.target.value; if (v && !ports.includes(v)) setPorts([...ports, v]); }}>
            <option value="">{ports.length ? '+ add portfolio' : 'All portfolios ▾'}</option>
            {((meta && meta.portfolios) || []).map(p => { const k = `${p.bank}|${p.product}`; return <option key={k} value={k} disabled={ports.includes(k)}>{p.bank} · {p.product} ({num(p.count)})</option>; })}
          </select>
          {ports.map(p => <span key={p} className="pill">{portLabel(p)}<button className="cf-x" onClick={() => setPorts(ports.filter(x => x !== p))} aria-label="Remove"><X size={12} /></button></span>)}
        </div>

        <div className="cf-presets row wrap">
          <span className="faint" style={{ fontSize: 12 }}>Quick add:</span>
          {PRESETS.map(([l, p]) => <button key={l} className="chip" onClick={() => addPreset(p)}>{l}</button>)}
        </div>

        <div className="cf-rows">
          {!rows.length && <div className="faint" style={{ fontSize: 13 }}>No filters — showing <b>all cases</b> of the month. Use <b>Add filter</b> or a quick-add button above.</div>}
          {rows.map((r, i) => {
            const f = fmap[r.field]; const t = typeOf(r.field);
            const first = rows.findIndex(x => x.on !== false) === i;
            return (
              <div key={i} className={cx('cf-row', r.on === false && 'off')}>
                <label className="cf-on" title={r.on === false ? 'Filter switched off — tick to use it' : 'Untick to switch this filter off without deleting it'}>
                  <input type="checkbox" checked={r.on !== false} onChange={e => setRow(i, { on: e.target.checked })} /></label>
                <span className="cf-n">{r.on === false ? 'off' : first ? 'Where' : match === 'all' ? 'and' : 'or'}</span>
                <select className="select cf-field" value={r.field} onChange={e => setRow(i, { field: e.target.value })}>
                  {groups.map(([g, list]) => <optgroup key={g} label={g}>{list.map(x => <option key={x.key} value={x.key}>{x.label}{x.dup ? ' (file)' : ''}</option>)}</optgroup>)}
                  {!meta && <option value={r.field}>{r.field}</option>}
                </select>
                <select className="select cf-op" value={r.op} onChange={e => setRow(i, { op: e.target.value })}>
                  {OPS[t].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
                {!['blank', 'notblank'].includes(r.op) && (t === 'bool'
                  ? <select className="select cf-val" value={String(r.value)} onChange={e => setRow(i, { value: e.target.value })}><option value="true">Yes</option><option value="false">No</option></select>
                  : t === 'date'
                    ? <input className="input cf-val" type="date" value={r.value} onChange={e => setRow(i, { value: e.target.value })} />
                    : <>
                      <input className="input cf-val" inputMode={t === 'num' ? 'decimal' : undefined} list={f && f.values ? 'cf-v-' + i : undefined}
                        placeholder={t === 'num' ? '₹ amount / number' : r.op === 'in' ? 'values, comma separated' : 'value'}
                        value={r.value} onChange={e => setRow(i, { value: e.target.value })} />
                      {f && f.values && <datalist id={'cf-v-' + i}>{f.values.map(v => <option key={v} value={v} />)}</datalist>}
                    </>)}
                {r.op === 'between' && <><span className="faint">and</span>
                  <input className="input cf-val" type={t === 'date' ? 'date' : 'text'} inputMode="decimal" placeholder="to" value={r.value2} onChange={e => setRow(i, { value2: e.target.value })} /></>}
                {t === 'num' && r.value !== '' && !isNaN(Number(String(r.value).replace(/[₹,\s]/g, ''))) && <span className="faint cf-hint">{inr(Number(String(r.value).replace(/[₹,\s]/g, '')))}</span>}
                <span className="grow" />
                <button className="icon-btn" title="Remove filter" onClick={() => setRows(rows.filter((_, j) => j !== i))}><Trash2 /></button>
              </div>
            );
          })}
          <div className="row" style={{ gap: 8 }}>
            <button className="btn sm" onClick={() => setRows([...rows, blankRow()])}><Plus />Add filter</button>
            {rows.length > 0 && <button className="btn sm ghost" onClick={() => setRows([])}><X />Clear all filters</button>}
          </div>
        </div>

        {err && <div className="card banner" style={{ color: 'var(--bad)' }}>{err}</div>}

        {res && <>
          <div className="metric-g">
            <Metric label="Matching cases" value={num(T.count)} tone="accent" />
            <Metric label="ENR" value={inr(T.enr)} />
            <Metric label="STAB" value={inr(T.stab_amount)} />
            <Metric label="NORM" value={inr(T.norm_amount)} />
            <Metric label="TOS" value={inr(T.total_outstanding)} />
            <Metric label="Pending" value={inr(T.pending_amount)} />
          </div>

          <div className="cf-h"><Filter size={14} /> By portfolio {pick && <button className="chip on" onClick={() => setPick('')}>{portLabel(pick)} ✕</button>}
            <span className="faint" style={{ fontWeight: 400 }}>— click a portfolio to list only its cases</span></div>
          <div className="table-wrap" style={{ maxHeight: 260 }}><table className="t">
            <thead><tr><th>Bank</th><th>Product</th><th className="num">Cases</th><th className="num">ENR</th><th className="num">STAB</th><th className="num">NORM</th><th className="num">TOS</th><th className="num">Pending</th></tr></thead>
            <tbody>{res.portfolios.map(g => { const k = `${g.bank}|${g.product}`; return (
              <tr key={k} className={cx('click', pick === k && 'on')} onClick={() => setPick(pick === k ? '' : k)}>
                <td><b>{g.bank}</b></td><td>{g.product}</td><td className="num"><b>{num(g.count)}</b></td>
                <td className="num">{inr(g.enr)}</td><td className="num">{inr(g.stab_amount)}</td><td className="num">{inr(g.norm_amount)}</td>
                <td className="num">{inr(g.total_outstanding)}</td><td className="num">{inr(g.pending_amount)}</td></tr>); })}
              {!res.portfolios.length && <tr><td colSpan={8} className="faint" style={{ padding: 16 }}>No cases match.</td></tr>}
            </tbody></table></div>

          <div className="cf-h"><Search size={14} /> Cases <span className="faint" style={{ fontWeight: 400 }}>{num(res.rows.length)} of {num(T.count)}{busy ? ' · updating…' : ''}</span></div>
          <div className="table-wrap" style={{ maxHeight: 420 }}><table className="t">
            <thead><tr>
              <th className="click" onClick={() => sortBy('customer')}>Customer <ArrowUpDown size={11} /></th><th>Account</th><th>Portfolio</th><th>Location</th><th>Bkt / Cyc</th>
              <th className="num click" onClick={() => sortBy('enr')}>ENR <ArrowUpDown size={11} /></th>
              <th className="num click" onClick={() => sortBy('stab')}>STAB <ArrowUpDown size={11} /></th>
              <th className="num click" onClick={() => sortBy('norm')}>NORM <ArrowUpDown size={11} /></th>
              <th className="num click" onClick={() => sortBy('tos')}>TOS <ArrowUpDown size={11} /></th>
              <th>Status</th><th>FOS</th><th>Caller</th></tr></thead>
            <tbody>{res.rows.map(c => (
              <tr key={c.id} className="click" onClick={() => ui.openCase(c.id)} title="Open case">
                <td><b>{c.customer || '—'}</b></td><td className="mono">{c.account || '—'}</td><td>{c.bank} · {c.product}</td><td>{c.branch || '—'}</td>
                <td>{[c.bucket, c.cycle].filter(Boolean).join(' / ') || '—'}</td>
                <td className="num">{inr(c.enr)}</td><td className="num">{inr(c.stab)}</td><td className="num">{inr(c.norm)}</td><td className="num">{inr(c.tos)}</td>
                <td>{c.paid_status || c.disposition || '—'}</td><td>{c.fos || '—'}</td><td>{c.caller || '—'}</td></tr>))}
            </tbody></table></div>
          {res.rows.length < T.count && <button className="btn sm" style={{ alignSelf: 'center' }} onClick={more}>Load more ({num(T.count - res.rows.length)} left)</button>}
        </>}
        {!res && !err && <div className="skel" style={{ height: 120 }} />}
      </div>
    </Modal>
  );
}
