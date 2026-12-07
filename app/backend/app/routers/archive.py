"""Monthly archive — admin only.

Once a case passes its close date it disappears from every live view (FOS, caller,
manager, head office). This router lets an ADMIN look back at any month: which products
ran, the product-wise numbers, cycle-wise breakdown, and per-staff performance for that
period. The raw case rows for a month come from GET /api/cases?period=YYYY-MM, and the
audit trail from GET /api/audit?period=YYYY-MM."""
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..deps import require_roles, admin_or_perm

router = APIRouter(prefix="/api/archive", tags=["archive"])


def _d(x) -> float:
    return float(x or 0)


@router.get("/periods")
def periods(db: Session = Depends(get_db),
            admin: models.User = Depends(admin_or_perm("archive"))):
    """Every month that has cases, newest first, with open/closed counts."""
    today = date.today()
    rows = db.query(models.Case.period, models.Case.close_date).filter(
        models.Case.period.isnot(None), models.Case.removed.isnot(True)).all()
    agg = {}
    for period, cd in rows:
        a = agg.setdefault(period, {"period": period, "total": 0, "open": 0, "closed": 0})
        a["total"] += 1
        if cd is None or cd >= today:
            a["open"] += 1
        else:
            a["closed"] += 1
    return sorted(agg.values(), key=lambda x: x["period"], reverse=True)


@router.get("/summary")
def summary(period: str, product: str | None = None, bank: str | None = None,
            closing_type: str | None = None, cyc: int | None = None,
            db: Session = Depends(get_db),
            admin: models.User = Depends(admin_or_perm("archive"))):
    """Full detail for one month: product-wise numbers, cycle breakdown, and per-staff
    performance. Optional filters narrow to a bank / product / closing type / cycle day."""
    today = date.today()
    q = db.query(models.Case).filter(models.Case.period == period,
                                     models.Case.removed.isnot(True))
    if bank:
        q = q.filter(models.Case.bank == bank)
    if product:
        q = q.filter(models.Case.product == product)
    if closing_type:
        q = q.filter(models.Case.closing_type == closing_type)
    cases = q.all()
    if cyc:
        cases = [c for c in cases if c.close_date and c.close_date.day == cyc]

    users = {u.id: u.name for u in db.query(models.User.id, models.User.name).all()}

    prod, callers, foses = {}, {}, {}
    tot = {"cases": 0, "open": 0, "closed": 0, "paid": 0,
           "target": 0.0, "received": 0.0, "pending": 0.0}
    cyc_break = {}
    for c in cases:
        paid = (c.paid_status or "").upper() == "PAID"
        is_open = c.close_date is None or c.close_date >= today
        tot["cases"] += 1
        tot["open"] += int(is_open)
        tot["closed"] += int(not is_open)
        tot["paid"] += int(paid)
        tot["target"] += _d(c.funding_amount) or _d(c.enr)
        tot["received"] += _d(c.received_amount)
        tot["pending"] += _d(c.pending_amount)

        key = (c.bank or "—", c.product or "—")
        p = prod.setdefault(key, {"bank": key[0], "product": key[1],
                                  "closing_type": c.closing_type, "cases": 0, "paid": 0,
                                  "target": 0.0, "received": 0.0, "pending": 0.0,
                                  "close_days": set()})
        p["cases"] += 1
        p["paid"] += int(paid)
        p["target"] += _d(c.funding_amount) or _d(c.enr)
        p["received"] += _d(c.received_amount)
        p["pending"] += _d(c.pending_amount)
        if c.close_date:
            p["close_days"].add(c.close_date.isoformat())

        # cycle-wise breakdown (day of month it closed)
        label = (c.close_date.isoformat() if c.close_date else "—") + f" · {c.closing_type or '—'}"
        cb = cyc_break.setdefault(label, {"closes": label, "cases": 0, "received": 0.0})
        cb["cases"] += 1
        cb["received"] += _d(c.received_amount)

        if c.assigned_caller_id:
            cc = callers.setdefault(c.assigned_caller_id, {
                "id": c.assigned_caller_id, "name": users.get(c.assigned_caller_id, "—"),
                "cases": 0, "paid": 0, "received": 0.0})
            cc["cases"] += 1; cc["paid"] += int(paid); cc["received"] += _d(c.received_amount)
        if c.assigned_fos_id:
            fc = foses.setdefault(c.assigned_fos_id, {
                "id": c.assigned_fos_id, "name": users.get(c.assigned_fos_id, "—"),
                "cases": 0, "paid": 0, "received": 0.0})
            fc["cases"] += 1; fc["paid"] += int(paid); fc["received"] += _d(c.received_amount)

    products = []
    for p in prod.values():
        p["close_days"] = sorted(p.pop("close_days"))
        products.append(p)
    products.sort(key=lambda x: (x["bank"], x["product"]))

    return {
        "period": period,
        "totals": tot,
        "products": products,
        "by_close": sorted(cyc_break.values(), key=lambda x: x["closes"]),
        "performance": {
            "callers": sorted(callers.values(), key=lambda x: x["received"], reverse=True),
            "fos": sorted(foses.values(), key=lambda x: x["received"], reverse=True),
        },
    }


@router.get("/cycle-report")
def cycle_report(period: str, db: Session = Depends(get_db),
                 admin: models.User = Depends(admin_or_perm("archive"))):
    """Cycle-wise closing insight for a month: how many cases close on each cycle day,
    how much was recovered by then, and the split across closing types."""
    today = date.today()
    cases = db.query(models.Case).filter(models.Case.period == period,
                                         models.Case.removed.isnot(True)).all()
    days, by_type = {}, {}
    for c in cases:
        bt = by_type.setdefault(c.closing_type or "month_end",
                                {"closing_type": c.closing_type or "month_end",
                                 "cases": 0, "closed": 0, "received": 0.0})
        bt["cases"] += 1
        bt["closed"] += int(bool(c.close_date and c.close_date < today))
        bt["received"] += _d(c.received_amount)
        if (c.closing_type or "") == "cyc" and c.close_date:
            d = days.setdefault(c.close_date.day, {
                "day": c.close_date.day, "close_date": c.close_date.isoformat(),
                "cases": 0, "closed": 0, "open": 0, "received": 0.0, "target": 0.0, "products": set()})
            d["cases"] += 1
            is_closed = c.close_date < today
            d["closed"] += int(is_closed)
            d["open"] += int(not is_closed)
            d["received"] += _d(c.received_amount)
            d["target"] += _d(c.funding_amount) or _d(c.enr)
            if c.product:
                d["products"].add(c.product)
    day_rows = []
    for d in days.values():
        d["products"] = sorted(d.pop("products"))
        day_rows.append(d)
    day_rows.sort(key=lambda x: x["day"])
    return {
        "period": period,
        "cycle_days": day_rows,
        "by_type": sorted(by_type.values(), key=lambda x: x["closing_type"]),
    }


# ───────────────────────── 📦 one-month ZIP export ─────────────────────────
def _safe_name(s: str) -> str:
    import re as _re
    return _re.sub(r"[^A-Za-z0-9._-]+", "_", str(s or "NA")).strip("_")[:60] or "NA"


def _cellv(v):
    """Anything → a value Excel accepts (lists/sets joined, tz-aware times made local-naive)."""
    from datetime import date as _date, datetime as _dt, timedelta as _td, timezone as _tz
    from decimal import Decimal
    if v is None:
        return ""
    if isinstance(v, _dt):
        # stored timestamps are UTC (SQLite drops the zone) → show Indian time in the sheet
        return (v if v.tzinfo else v.replace(tzinfo=_tz.utc)).astimezone(_tz(_td(hours=5, minutes=30))).replace(tzinfo=None)
    if isinstance(v, (_date, int, float, Decimal, str, bool)):
        return v
    if isinstance(v, (list, tuple, set)):
        return ", ".join(str(x) for x in v)
    return str(v)


def _sheet_xlsx(sheets: list[tuple[str, list[str], list[list]]]) -> bytes:
    """Simple styled workbook: [(sheet title, headers, rows)]."""
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook(); wb.remove(wb.active)
    for title, headers, rows in sheets:
        ws = wb.create_sheet(title[:31])
        ws.append(headers)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1E3A8A")
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for r in rows:
            ws.append([_cellv(v) for v in r])
        for j, h in enumerate(headers, 1):
            w = max([len(str(h))] + [len(str(r[j - 1] or "")) for r in rows[:300]])
            ws.column_dimensions[get_column_letter(j)].width = max(9, min(45, w + 2))
        ws.freeze_panes = "A2"
        if rows:
            ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


def build_month_zip(db, period: str, fileobj, include_mis: bool = True) -> dict:
    """Write the whole month into `fileobj` as a ZIP. Returns counts for the audit line."""
    import zipfile
    from collections import defaultdict
    from datetime import datetime as _dt
    from .. import portfolio_export
    cases = (db.query(models.Case).filter(models.Case.period == period, models.Case.removed.isnot(True))
             .order_by(models.Case.bank, models.Case.product, models.Case.id).all())
    root = f"RecoverIQ_Archive_{period}/"
    users = {u.id: u for u in db.query(models.User).all()}
    uname = lambda i: (users[i].name + (f" ({users[i].emp_code})" if users[i].emp_code else "")) if i in users else ""
    ids = [c.id for c in cases]
    by_id = {c.id: c for c in cases}
    groups = defaultdict(list)
    for c in cases:
        groups[(c.bank or "NA", c.product or "NA")].append(c)
    problems = []
    with zipfile.ZipFile(fileobj, "w", zipfile.ZIP_DEFLATED) as z:
        # 1. summary (same numbers as the Archive screen)
        s = summary(period=period, db=db, admin=None)
        cyc = cycle_report(period=period, db=db, admin=None)
        t = s["totals"]
        sheets = [
            ("Totals", ["Metric", "Value"], [[k.replace("_", " ").title(), v] for k, v in t.items()]),
            ("Product-wise", ["Bank", "Product", "Closing type", "Closes on", "Cases", "Paid", "Target", "Recovered", "Pending", "Recovery %"],
             [[p["bank"], p["product"], p.get("closing_type"), ", ".join(p["close_days"]), p["cases"], p["paid"], round(p["target"], 2),
               round(p["received"], 2), round(p["pending"], 2),
               round(100 * p["received"] / p["target"], 1) if p["target"] else None] for p in s["products"]]),
            ("By close date", ["Closes", "Cases", "Recovered"], [[b["closes"], b["cases"], round(b["received"], 2)] for b in s["by_close"]]),
            ("Callers", ["Caller", "Cases", "Paid", "Recovered"], [[x["name"], x["cases"], x["paid"], round(x["received"], 2)] for x in s["performance"]["callers"]]),
            ("FOS", ["FOS", "Cases", "Paid", "Recovered"], [[x["name"], x["cases"], x["paid"], round(x["received"], 2)] for x in s["performance"]["fos"]]),
        ]
        if isinstance(cyc, dict):
            for key, val in cyc.items():
                if isinstance(val, list) and val and isinstance(val[0], dict):
                    hdr = list(val[0].keys())
                    sheets.append((("Cycle - " + key.replace("_", " ")).title()[:31], [h.replace("_", " ").title() for h in hdr], [[r.get(h) for h in hdr] for r in val]))
        z.writestr(root + "00_Month_Summary.xlsx", _sheet_xlsx(sheets))

        # 2. one full portfolio workbook (+ MIS pivot) per bank / product
        for (bank, prod), cs in sorted(groups.items()):
            name = f"{_safe_name(bank)}_{_safe_name(prod)}"
            try:
                z.writestr(f"{root}Portfolios/{name}.xlsx",
                           portfolio_export.build(db, cs, f"{bank} · {prod}", f"{period} · {len(cs)} cases · archive export"))
            except Exception as e:
                problems.append(f"Portfolio {bank}/{prod}: {e}")
            if include_mis:
                try:
                    from .. import mis_pivot
                    rows = mis_pivot.build_rows(db, cs)
                    z.writestr(f"{root}MIS/{name}_MIS_Pivot.xlsx",
                               mis_pivot.render_xlsx(rows, f"{bank} · {prod} · {period}", mis_pivot.targets_for(db, bank, prod, rows)))
                except Exception as e:
                    problems.append(f"MIS {bank}/{prod}: {e}")

        # 3. activity for these cases (calls, payments, visits, audit history)
        calls, visits, audits = [], [], []
        for i in range(0, len(ids), 800):
            chunk = ids[i:i + 800]
            calls += db.query(models.CallLog).filter(models.CallLog.case_id.in_(chunk)).all()
            visits += db.query(models.Visit).filter(models.Visit.case_id.in_(chunk)).all()
            audits += db.query(models.AuditLog).filter(models.AuditLog.case_id.in_(chunk)).all()
        cinfo = lambda cid: (by_id[cid].bank, by_id[cid].product, by_id[cid].account_no, by_id[cid].customer_name) if cid in by_id else ("", "", "", "")
        pay = [c for c in calls if (c.disposition or "").upper() in ("PAYMENT", "PAID")]
        oth = [c for c in calls if c not in pay]
        call_rows = lambda lst: [[c.created_at, *cinfo(c.case_id), c.case_id, uname(c.caller_id), c.disposition,
                                  float(c.ptp_amount or 0), c.ptp_date, c.note, c.recording_url] for c in sorted(lst, key=lambda x: x.created_at or _dt.min)]
        hdr = ["When", "Bank", "Product", "Account", "Customer", "Case id", "By", "Disposition", "Amount / PTP ₹", "PTP date", "Note", "Recording"]
        z.writestr(root + "Activity/Calls_and_PTPs.xlsx", _sheet_xlsx([("Calls", hdr, call_rows(oth))]))
        z.writestr(root + "Activity/Payments.xlsx", _sheet_xlsx([("Payments", hdr, call_rows(pay))]))
        z.writestr(root + "Activity/Field_visits.xlsx", _sheet_xlsx([("Visits",
            ["When", "Bank", "Product", "Account", "Customer", "Case id", "FOS", "Disposition", "Paid", "Collected ₹", "Address slot",
             "Distance from address (m)", "Trust", "Review", "GPS lat", "GPS lng", "Note", "Photo"],
            [[v.created_at, *cinfo(v.case_id), v.case_id, uname(v.officer_id), v.disposition, "Yes" if v.paid else "", float(v.amount_collected or 0),
              v.address_slot, round(v.distance_from_case_m) if v.distance_from_case_m is not None else None, v.trust_level, v.review_status,
              v.latitude, v.longitude, v.note, v.photo_path] for v in sorted(visits, key=lambda x: x.created_at or _dt.min)])]))
        z.writestr(root + "Activity/Case_history_audit.xlsx", _sheet_xlsx([("History",
            ["When", "Bank", "Product", "Account", "Customer", "Case id", "By", "Role", "Action", "Field", "Old", "New", "Detail"],
            [[a.at, *cinfo(a.case_id), a.case_id, a.actor_name, a.actor_role, a.action, a.field, a.old_value, a.new_value, a.detail]
             for a in sorted(audits, key=lambda x: x.at or _dt.min)])]))

        # 4. readme
        z.writestr(root + "README.txt", "\n".join([
            f"RecoverIQ monthly archive — {period}",
            f"Exported {_dt.now():%d-%b-%Y %H:%M}",
            f"Cases: {len(cases)} in {len(groups)} portfolio(s) · Calls: {len(oth)} · Payments: {len(pay)} · Visits: {len(visits)} · History rows: {len(audits)}",
            "",
            "00_Month_Summary.xlsx   totals, product-wise, by close date, caller & FOS performance, cycle report",
            "Portfolios/             full case data per bank / product (same as the portfolio Excel export)",
            "MIS/                    MIS pivot workbook per bank / product",
            "Activity/               every call, PTP, payment, field visit and case-history entry for the month's cases",
            "",
            "Contains customer personal data — store securely and share only with authorised people.",
            *([""] + ["Problems:"] + problems if problems else []),
        ]))
    return {"cases": len(cases), "portfolios": len(groups), "calls": len(oth), "payments": len(pay), "visits": len(visits), "problems": problems}


@router.get("/export.zip")
def export_month(period: str, include_mis: bool = True, db: Session = Depends(get_db),
                 admin: models.User = Depends(admin_or_perm("archive"))):
    """📦 Everything for one month in a single ZIP: summary, every portfolio, MIS pivots, calls,
    payments, visits and case history."""
    import re as _re
    import tempfile
    from fastapi import HTTPException
    from fastapi.responses import StreamingResponse
    from .. import audit
    if not _re.fullmatch(r"\d{4}-\d{2}", period or ""):
        raise HTTPException(400, "period must be YYYY-MM")
    if not db.query(models.Case.id).filter(models.Case.period == period).first():
        raise HTTPException(404, "No cases for that month")
    tmp = tempfile.SpooledTemporaryFile(max_size=50 * 1024 * 1024)
    info = build_month_zip(db, period, tmp, include_mis)
    size = tmp.tell(); tmp.seek(0)
    audit.record(db, admin, "download", None, entity_type="download",
                 detail=f"Monthly archive ZIP {period}: {info['cases']} cases, {info['portfolios']} portfolios, {size // 1024} KB")
    db.commit()

    def stream():
        try:
            while True:
                chunk = tmp.read(1024 * 256)
                if not chunk:
                    break
                yield chunk
        finally:
            tmp.close()
    return StreamingResponse(stream(), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="RecoverIQ_Archive_{period}.zip"',
                                      "Content-Length": str(size)})


# ---------------------------------------------------------------- case search (all months)
from fastapi import HTTPException                       # noqa: E402
from sqlalchemy import String as _Str, cast as _cast, func as _func, or_ as _or   # noqa: E402

_C = models.Case


def _digits(s: str) -> str:
    return "".join(ch for ch in str(s or "") if ch.isdigit())


def _uname(u):
    if not u:
        return None
    return {"id": u.id, "name": u.name, "emp_code": u.emp_code, "role": u.role, "phone": getattr(u, "phone", None),
            "label": f"{u.name}{' (' + u.emp_code + ')' if u.emp_code else ''}"}


@router.get("/search-options")
def search_options(db: Session = Depends(get_db), admin: models.User = Depends(admin_or_perm("archive"))):
    """Portfolios (bank · product) and portfolio locations present in ANY month — for the search filters."""
    rows = db.query(_C.bank, _C.product, _C.branch, _func.count(_C.id)).filter(_C.removed.isnot(True)) \
        .group_by(_C.bank, _C.product, _C.branch).all()
    ports, locs = {}, {}
    for b, p, br, n in rows:
        k = f"{b or '—'}|{p or '—'}"
        ports[k] = ports.get(k, 0) + n
        if br and str(br).strip():
            key = str(br).strip().upper()
            locs[key] = locs.get(key, 0) + n
    return {"portfolios": [{"key": k, "bank": k.split('|')[0], "product": k.split('|')[1], "count": n} for k, n in sorted(ports.items())],
            "locations": [{"name": k, "count": n} for k, n in sorted(locs.items())]}


@router.get("/search")
def search_cases(q: str, portfolio: str | None = None, branch: str | None = None, period: str | None = None,
                 limit: int = 100, db: Session = Depends(get_db), admin: models.User = Depends(admin_or_perm("archive"))):
    """Find any case ever uploaded — every month, closed or open — by customer name, card no, account no,
    phone (any of them), loan / reference numbers, pincode, address, vehicle no, or any value in the
    uploaded file's extra columns. Optional: one or more portfolios (BANK|PRODUCT, comma-separated),
    portfolio location(s), and a month."""
    term = (q or "").strip()
    if len(term) < 2:
        raise HTTPException(status_code=400, detail="Type at least 2 characters to search")
    low = term.lower()
    like = f"%{low}%"
    dg = _digits(term)
    lc = lambda col: _func.lower(_func.coalesce(col, ""))   # noqa: E731
    conds = [lc(c).like(like) for c in (_C.customer_name, _C.card_no, _C.account_no, _C.phone, _C.alt_phone, _C.new_phone,
                                        _C.address, _C.address2, _C.address3, _C.new_address, _C.pincode, _C.vehicle_num,
                                        _C.caller_name, _C.fos_name, _C.team_lead)]
    if len(dg) >= 5:          # phone / card typed with spaces or dashes — match on digits only
        strip = lambda col: _func.replace(_func.replace(_func.replace(_func.coalesce(col, ""), " ", ""), "-", ""), "+91", "")  # noqa: E731
        conds += [strip(c).like(f"%{dg}%") for c in (_C.phone, _C.alt_phone, _C.new_phone, _C.card_no, _C.account_no)]
    conds.append(_func.lower(_cast(_C.extra, _Str)).like(like))          # any uploaded column
    qry = db.query(_C).filter(_C.removed.isnot(True), _or(*conds))
    if portfolio:
        pairs = [p.split("|", 1) for p in portfolio.split(",") if "|" in p]
        if pairs:
            qry = qry.filter(_or(*[(_C.bank == b) & (_C.product == p) for b, p in pairs]))
    if branch:
        brs = [x.strip().lower() for x in branch.split(",") if x.strip()]
        if brs:
            qry = qry.filter(_func.lower(_func.trim(_C.branch)).in_(brs))
    if period:
        qry = qry.filter(_C.period == period)
    lim = max(1, min(int(limit or 100), 300))
    total = qry.count()
    cases = qry.order_by(_C.period.desc(), _C.customer_name).limit(lim).all()
    ids = {i for c in cases for i in (c.assigned_fos_id, c.assigned_caller_id) if i}
    users = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(ids)).all()} if ids else {}

    def where(c):
        for label, v in (("Name", c.customer_name), ("Card no", c.card_no), ("Account no", c.account_no),
                         ("Phone", c.phone), ("Alt phone", c.alt_phone), ("New phone", c.new_phone),
                         ("Pincode", c.pincode), ("Vehicle no", c.vehicle_num), ("Address", c.address)):
            s = str(v or "")
            if s and (low in s.lower() or (len(dg) >= 5 and dg in _digits(s))):
                return label
        if isinstance(c.extra, dict):
            for k, v in c.extra.items():
                if low in str(v or "").lower():
                    return str(k)
        return "Other field"

    out = []
    for c in cases:
        f, cl = users.get(c.assigned_fos_id), users.get(c.assigned_caller_id)
        out.append({"id": c.id, "period": c.period, "customer": c.customer_name, "card_no": c.card_no,
                    "account_no": c.account_no, "phone": c.phone, "bank": c.bank, "product": c.product,
                    "branch": c.branch, "enr": _d(c.enr), "stab": _d(c.stab_amount), "paid_status": c.paid_status,
                    "status": c.status, "closed": bool(c.close_date and c.close_date < date.today()),
                    "fos": (f and _uname(f)["label"]) or c.fos_name, "caller": (cl and _uname(cl)["label"]) or c.caller_name,
                    "team_lead": c.team_lead, "matched": where(c)})
    return {"total": total, "shown": len(out), "rows": out}


def _tl_user(db, c, caller, fos):
    """The team lead for a case: the file's TL (by employee code or name), else the caller's / FOS's TL."""
    t = (c.team_lead or "").strip()
    U = models.User
    if t:
        u = db.query(U).filter(_or(_func.lower(U.emp_code) == t.lower(), _func.lower(U.tl_emp_code) == t.lower(),
                                   _func.lower(_func.trim(U.name)) == t.lower())).first()
        if u:
            return u
    for p in (caller, fos):
        if p and p.team_lead_id:
            return db.get(U, p.team_lead_id)
    return None


@router.get("/case/{case_id}")
def case_full(case_id: int, db: Session = Depends(get_db), admin: models.User = Depends(admin_or_perm("archive"))):
    """Everything about one case (any month): all uploaded fields, amounts, status, the FOS / caller /
    team lead / joint FOS linked to it (name, ID, phone), and its call + visit history."""
    c = db.get(_C, case_id)
    if not c:
        raise HTTPException(status_code=404, detail="Case not found")
    U = models.User
    fos = db.get(U, c.assigned_fos_id) if c.assigned_fos_id else None
    caller = db.get(U, c.assigned_caller_id) if c.assigned_caller_id else None
    joint = db.get(U, c.joint_fos_id) if c.joint_fos_id else None
    tl = _tl_user(db, c, caller, fos)
    skip = {"extra", "latitude2", "longitude2", "latitude3", "longitude3", "geo_lat", "geo_lng", "address_clean"}
    fields = {}
    for col in _C.__table__.columns:
        if col.name in skip:
            continue
        v = getattr(c, col.name)
        if v is None or v == "":
            continue
        if hasattr(v, "isoformat"):
            v = v.isoformat()
        elif not isinstance(v, (int, float, bool, str)):
            v = float(v) if hasattr(v, "__float__") else str(v)
        fields[col.name] = v
    calls = db.query(models.CallLog).filter(models.CallLog.case_id == c.id).order_by(models.CallLog.created_at.desc()).limit(50).all()
    visits = db.query(models.Visit).filter(models.Visit.case_id == c.id).order_by(models.Visit.created_at.desc()).limit(50).all()
    who = {u.id: u for u in db.query(U).filter(U.id.in_({x.caller_id for x in calls} | {x.officer_id for x in visits} or {-1})).all()}
    return {
        "case": fields,
        "extra": c.extra if isinstance(c.extra, dict) else {},
        "people": {
            "fos": _uname(fos), "fos_in_file": c.fos_name, "caller": _uname(caller), "caller_in_file": c.caller_name,
            "team_lead": _uname(tl), "team_lead_in_file": c.team_lead, "joint_fos": _uname(joint),
            "previous_fos": _uname(db.get(U, c.esc_prev_fos_id)) if c.esc_prev_fos_id else None,
            "previous_caller": _uname(db.get(U, c.esc_prev_caller_id)) if c.esc_prev_caller_id else None,
        },
        "calls": [{"at": x.created_at.isoformat() if x.created_at else None, "by": who.get(x.caller_id) and who[x.caller_id].name,
                   "disposition": x.disposition, "ptp_amount": _d(x.ptp_amount),
                   "ptp_date": x.ptp_date.isoformat() if x.ptp_date else None, "note": x.note} for x in calls],
        "visits": [{"at": x.created_at.isoformat() if x.created_at else None, "by": who.get(x.officer_id) and who[x.officer_id].name,
                    "disposition": x.disposition, "paid": bool(x.paid), "amount": _d(x.amount_collected),
                    "person_moved": bool(x.person_moved), "note": x.note} for x in visits],
    }
