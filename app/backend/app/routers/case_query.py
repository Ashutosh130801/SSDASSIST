"""Case finder — filter a month's cases by ANY field from the portfolio upload files and see, per
portfolio (bank · product), how many cases match, their totals, and the matching case list.

Examples: "ENR below ₹50,000", "STAB between 5,000 and 20,000", "Bucket = 3 and city = Vizag",
"DPD > 90" (a column that only exists in the upload file → read from the case's extra data).

Read-only. Scoped exactly like the case list (_scope), so nobody sees cases they otherwise couldn't.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import audit, models
from ..database import get_db
from ..deps import get_current_user
from .cases import _scope, _current_period, _next_period, _last_period, _bucket_for_period

router = APIRouter(prefix="/api/case-finder", tags=["case-finder"])

C = models.Case
# Built-in case fields that make sense to filter on: key -> (label, type)
NATIVE: dict[str, tuple[str, str]] = {
    "enr": ("ENR", "num"), "stab_amount": ("STAB", "num"), "norm_amount": ("NORM", "num"),
    "total_outstanding": ("TOS", "num"), "principal_outstanding": ("POS", "num"),
    "min_amount_due": ("Min amount due", "num"), "pending_amount": ("Pending amount", "num"),
    "received_amount": ("Received amount", "num"), "funding_amount": ("Funding amount", "num"),
    "rollback_amount": ("Rollback amount", "num"),
    "bucket": ("Bucket", "text"), "cycle": ("Cycle", "text"), "branch": ("Location / branch", "text"),
    "segment": ("Segment", "text"), "team": ("Area / team", "text"), "team_lead": ("Team lead", "text"),
    "cat": ("Category", "text"), "norm_stab": ("NORM / STAB tag", "text"), "status": ("Status", "text"),
    "paid_status": ("Paid status", "text"), "disposition": ("Disposition", "text"),
    "final_status": ("Final status", "text"), "caller_name": ("Caller (file)", "text"),
    "fos_name": ("FOS (file)", "text"), "pincode": ("Pincode", "text"), "vehicle_type": ("Vehicle type", "text"),
    "brand": ("Brand", "text"), "old_new": ("Old / New", "text"), "closing_type": ("Closing type", "text"),
    "customer_name": ("Customer name", "text"), "account_no": ("Account no", "text"), "address": ("Address", "text"),
    "auto_debit": ("Auto-debit", "bool"), "visited": ("Visited", "bool"), "escalated": ("Escalated", "bool"),
    "close_date": ("Close date", "date"), "follow_up_date": ("Follow-up date", "date"),
    "fos_assigned": ("FOS allocated", "bool"), "caller_assigned": ("Caller allocated", "bool"),
}
NUM_OPS = {"lt", "lte", "gt", "gte", "eq", "neq", "between", "blank", "notblank"}
TEXT_OPS = {"eq", "neq", "contains", "notcontains", "in", "starts", "blank", "notblank"}
SUMS = ("enr", "stab_amount", "norm_amount", "total_outstanding", "pending_amount", "received_amount")


class Cond(BaseModel):
    field: str
    op: str
    value: str | float | int | bool | None = None
    value2: str | float | int | None = None


class Query(BaseModel):
    month_bucket: str | None = "current"
    period: str | None = None
    branch: str | None = None          # CSV
    bank: str | None = None
    product: str | None = None
    portfolios: list[str] | None = None   # ["BANK|PRODUCT", ...]
    filters: list[Cond] = []
    match: str = "all"                 # all | any
    limit: int = 500
    offset: int = 0
    sort: str | None = None            # field key, prefix "-" for descending


def _period(q: Query) -> str:
    if q.period and re.fullmatch(r"\d{4}-\d{2}", q.period):
        return q.period
    per = {"current": _current_period(), "next": _next_period(), "last": _last_period()}.get(q.month_bucket or "current")
    if not per:
        raise HTTPException(status_code=400, detail="Pick a month")
    return per


def _num(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float, Decimal)):
        return float(v)
    s = re.sub(r"[₹,\s]", "", str(v))
    try:
        return float(s)
    except ValueError:
        return None


def _base(db, user, q: Query):
    per = _period(q)
    qry = _scope(db.query(C), user, bucket=_bucket_for_period(per)).filter(C.removed.isnot(True), C.period == per)
    if q.branch:
        br = [x.strip().lower() for x in q.branch.split(",") if x.strip()]
        if br:
            qry = qry.filter(func.lower(func.trim(C.branch)).in_(br))
    if q.bank:
        qry = qry.filter(C.bank == q.bank)
    if q.product:
        qry = qry.filter(C.product == q.product)
    if q.portfolios:
        pairs = [p.split("|", 1) for p in q.portfolios if "|" in p]
        if pairs:
            qry = qry.filter(or_(*[(C.bank == b) & (C.product == p) for b, p in pairs]))
    return qry, per


def _native_cond(cnd: Cond):
    """SQL condition for a built-in field, or None when it can't be expressed (→ Python)."""
    f, op = cnd.field, cnd.op
    if f == "fos_assigned":
        return C.assigned_fos_id.isnot(None) if str(cnd.value).lower() in ("1", "true", "yes") else C.assigned_fos_id.is_(None)
    if f == "caller_assigned":
        return C.assigned_caller_id.isnot(None) if str(cnd.value).lower() in ("1", "true", "yes") else C.assigned_caller_id.is_(None)
    col = getattr(C, f)
    typ = NATIVE[f][1]
    if op == "blank":
        return or_(col.is_(None), func.trim(col) == "") if typ == "text" else col.is_(None)
    if op == "notblank":
        return (col.isnot(None) & (func.trim(col) != "")) if typ == "text" else col.isnot(None)
    if typ == "num":
        a, b = _num(cnd.value), _num(cnd.value2)
        if a is None and op != "between":
            raise HTTPException(status_code=400, detail=f"Enter a number for {NATIVE[f][0]}")
        val = func.coalesce(col, 0)
        return {"lt": val < a, "lte": val <= a, "gt": val > a, "gte": val >= a, "eq": val == a, "neq": val != a,
                "between": val.between(min(a or 0, b or 0), max(a or 0, b or 0))}.get(op)
    if typ == "bool":
        want = str(cnd.value).lower() in ("1", "true", "yes")
        return col.is_(True) if want else or_(col.is_(False), col.is_(None))
    if typ == "date":
        try:
            a = date.fromisoformat(str(cnd.value)) if cnd.value else None
            b = date.fromisoformat(str(cnd.value2)) if cnd.value2 else None
        except ValueError:
            raise HTTPException(status_code=400, detail="Dates must be YYYY-MM-DD")
        return {"lt": col < a, "lte": col <= a, "gt": col > a, "gte": col >= a, "eq": col == a,
                "between": col.between(a, b) if a and b else None}.get(op)
    # text
    v = str(cnd.value or "").strip().lower()
    low = func.lower(func.trim(func.coalesce(col, "")))
    if op == "eq":
        return low == v
    if op == "neq":
        return low != v
    if op == "contains":
        return low.contains(v)
    if op == "notcontains":
        return ~low.contains(v)
    if op == "starts":
        return low.startswith(v)
    if op == "in":
        vals = [x.strip().lower() for x in re.split(r"[,\n]", str(cnd.value or "")) if x.strip()]
        return low.in_(vals) if vals else None
    return None


def _extra_val(c, key):
    ex = c.extra if isinstance(c.extra, dict) else {}
    if key in ex:
        return ex[key]
    kl = key.lower()
    for k, v in ex.items():
        if str(k).strip().lower() == kl:
            return v
    return None


def _py_match(c, cnd: Cond) -> bool:
    """Condition on an upload-file column stored in case.extra."""
    raw = _extra_val(c, cnd.field[2:])
    op = cnd.op
    s = "" if raw is None else str(raw).strip()
    if op == "blank":
        return s == ""
    if op == "notblank":
        return s != ""
    if op in ("lt", "lte", "gt", "gte", "between") or (op in ("eq", "neq") and _num(cnd.value) is not None and _num(s) is not None):
        x, a, b = _num(s), _num(cnd.value), _num(cnd.value2)
        if x is None or a is None and op != "between":
            return False
        if op == "lt": return x < a
        if op == "lte": return x <= a
        if op == "gt": return x > a
        if op == "gte": return x >= a
        if op == "eq": return x == a
        if op == "neq": return x != a
        lo, hi = sorted([a or 0, b or 0])
        return lo <= x <= hi
    v = str(cnd.value or "").strip().lower()
    sl = s.lower()
    if op == "eq": return sl == v
    if op == "neq": return sl != v
    if op == "contains": return v in sl
    if op == "notcontains": return v not in sl
    if op == "starts": return sl.startswith(v)
    if op == "in":
        return sl in {x.strip().lower() for x in re.split(r"[,\n]", str(cnd.value or "")) if x.strip()}
    return True


def _run(db, user, q: Query):
    qry, per = _base(db, user, q)
    native = [f for f in q.filters if f.field in NATIVE]
    extra = [f for f in q.filters if f.field.startswith("x:")]
    bad = [f.field for f in q.filters if f.field not in NATIVE and not f.field.startswith("x:")]
    if bad:
        raise HTTPException(status_code=400, detail=f"Unknown field: {bad[0]}")
    for f in q.filters:
        ok_ops = NUM_OPS if (f.field in NATIVE and NATIVE[f.field][1] in ("num", "date")) else TEXT_OPS | NUM_OPS
        if f.op not in ok_ops and not (f.field in NATIVE and NATIVE[f.field][1] == "bool"):
            raise HTTPException(status_code=400, detail=f"Operator '{f.op}' doesn't fit {f.field}")
    conds = [c for c in (_native_cond(f) for f in native) if c is not None]
    any_mode = (q.match or "all") == "any"
    if conds and not (any_mode and extra):
        qry = qry.filter(or_(*conds) if any_mode else _and(conds))
    cases = qry.order_by(C.bank, C.product, C.id).all()
    if extra:
        if any_mode:
            # ANY: matches a native condition (re-check in Python via ids) OR an extra one
            nat_ids = {i for (i,) in _base(db, user, q)[0].filter(or_(*conds)).with_entities(C.id).all()} if conds else set()
            cases = [c for c in cases if c.id in nat_ids or any(_py_match(c, f) for f in extra)]
        else:
            cases = [c for c in cases if all(_py_match(c, f) for f in extra)]
    return cases, per


def _and(conds):
    from sqlalchemy import and_
    return and_(*conds)


def _f(v):
    return float(v or 0)


def _row(c, users):
    return {
        "id": c.id, "customer": c.customer_name, "account": c.account_no or c.card_no, "bank": c.bank,
        "product": c.product, "branch": c.branch, "bucket": c.bucket, "cycle": c.cycle,
        "enr": _f(c.enr), "stab": _f(c.stab_amount), "norm": _f(c.norm_amount), "tos": _f(c.total_outstanding),
        "pending": _f(c.pending_amount), "received": _f(c.received_amount), "paid_status": c.paid_status,
        "disposition": c.disposition, "phone": c.phone,
        "fos": users.get(c.assigned_fos_id) or c.fos_name, "caller": users.get(c.assigned_caller_id) or c.caller_name,
    }


def _summary(cases):
    groups: dict[tuple, dict] = {}
    tot = {"count": 0, **{k: 0.0 for k in SUMS}}
    for c in cases:
        g = groups.setdefault((c.bank or "—", c.product or "—"), {"bank": c.bank or "—", "product": c.product or "—", "count": 0, **{k: 0.0 for k in SUMS}})
        g["count"] += 1; tot["count"] += 1
        for k in SUMS:
            v = _f(getattr(c, k)); g[k] += v; tot[k] += v
    out = sorted(groups.values(), key=lambda g: (-g["count"], g["bank"], g["product"]))
    for g in out + [tot]:
        for k in SUMS:
            g[k] = round(g[k], 2)
    return out, tot


def _user_names(db, cases):
    ids = {i for c in cases for i in (c.assigned_fos_id, c.assigned_caller_id) if i}
    if not ids:
        return {}
    return {u.id: f"{u.name}{' (' + u.emp_code + ')' if u.emp_code else ''}"
            for u in db.query(models.User).filter(models.User.id.in_(ids)).all()}


@router.post("")
def find(q: Query, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    cases, per = _run(db, user, q)
    groups, tot = _summary(cases)
    if q.sort:
        key = q.sort.lstrip("-")
        m = {"enr": "enr", "stab": "stab_amount", "norm": "norm_amount", "tos": "total_outstanding",
             "pending": "pending_amount", "customer": "customer_name"}
        attr = m.get(key)
        if attr:
            cases = sorted(cases, key=lambda c: (getattr(c, attr) is None, getattr(c, attr) or 0) if attr != "customer_name"
                           else (c.customer_name or ""), reverse=q.sort.startswith("-"))
    lim = max(1, min(int(q.limit or 500), 2000))
    page = cases[q.offset: q.offset + lim]
    names = _user_names(db, page)
    return {"period": per, "total": tot, "portfolios": groups,
            "rows": [_row(c, names) for c in page], "offset": q.offset, "limit": lim}


@router.post("/export")
def export(q: Query, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Excel: a summary sheet (per portfolio count + totals, with the filters used) and the full
    case details of every matching case (same columns as the portfolio export)."""
    from .. import portfolio_export as _pe
    cases, per = _run(db, user, q)
    if not cases:
        raise HTTPException(status_code=404, detail="No cases match these filters")
    desc = describe(q.filters, q.match)
    now = datetime.now().strftime("%d-%b-%Y %H:%M")
    data = _pe.build(db, cases, f"Case finder · {per}",
                     f"{len(cases)} cases   ·   {desc or 'no filters'}   ·   generated {now} by {user.name}")
    # prepend a per-portfolio summary sheet
    try:
        from openpyxl import load_workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        wb = load_workbook(io.BytesIO(data))
        ws = wb.create_sheet("Finder summary", 0)
        ws.append([f"Case finder — {per}"]); ws["A1"].font = Font(bold=True, size=14)
        ws.append([f"Filters: {desc or 'none'}"]); ws.append([])
        hdr = ["Bank", "Product", "Cases", "ENR", "STAB", "NORM", "TOS", "Pending", "Received"]
        ws.append(hdr)
        for cell in ws[4]:
            cell.font = Font(bold=True, color="FFFFFF"); cell.fill = PatternFill("solid", fgColor="1F4E79")
            cell.alignment = Alignment(horizontal="center")
        groups, tot = _summary(cases)
        for g in groups:
            ws.append([g["bank"], g["product"], g["count"], g["enr"], g["stab_amount"], g["norm_amount"],
                       g["total_outstanding"], g["pending_amount"], g["received_amount"]])
        ws.append(["TOTAL", "", tot["count"], tot["enr"], tot["stab_amount"], tot["norm_amount"],
                   tot["total_outstanding"], tot["pending_amount"], tot["received_amount"]])
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True)
        for row in ws.iter_rows(min_row=5, min_col=4, max_col=9):
            for cell in row:
                cell.number_format = '#,##,##0'
        for col, w in zip("ABCDEFGHI", (22, 26, 9, 16, 16, 16, 16, 16, 16)):
            ws.column_dimensions[col].width = w
        out = io.BytesIO(); wb.save(out); data = out.getvalue()
    except Exception:
        pass
    audit.record(db, user, "download", None, entity_type="download",
                 detail=f"Case finder Excel {per} ({len(cases)} cases) — {desc}"[:480])
    db.commit()
    return StreamingResponse(io.BytesIO(data), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="Case_finder_{per}.xlsx"'})


OP_TXT = {"lt": "<", "lte": "≤", "gt": ">", "gte": "≥", "eq": "=", "neq": "≠", "between": "between",
          "contains": "contains", "notcontains": "doesn't contain", "in": "is one of", "starts": "starts with",
          "blank": "is blank", "notblank": "is not blank"}


def describe(filters, match="all"):
    parts = []
    for f in filters:
        label = NATIVE[f.field][0] if f.field in NATIVE else f.field[2:]
        if f.op in ("blank", "notblank"):
            parts.append(f"{label} {OP_TXT[f.op]}")
        elif f.op == "between":
            parts.append(f"{label} between {f.value} and {f.value2}")
        elif f.field in NATIVE and NATIVE[f.field][1] == "bool":
            parts.append(f"{label} = {'yes' if str(f.value).lower() in ('1', 'true', 'yes') else 'no'}")
        else:
            parts.append(f"{label} {OP_TXT.get(f.op, f.op)} {f.value}")
    return (" OR " if match == "any" else " AND ").join(parts)


@router.get("/fields")
def fields(month_bucket: str | None = "current", period: str | None = None, branch: str | None = None,
           db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Every field you can filter on for this month: the built-in ones, plus every extra column found
    in the uploaded portfolio files (with its type guessed from the data and, for short lists, the
    values present). Also the portfolios (bank · product) in view."""
    q = Query(month_bucket=month_bucket, period=period, branch=branch)
    qry, per = _base(db, user, q)
    ports = qry.with_entities(C.bank, C.product, func.count(C.id)).group_by(C.bank, C.product).all()
    # distinct values for short text fields
    out = []
    for key, (label, typ) in NATIVE.items():
        item = {"key": key, "label": label, "type": typ, "source": "case"}
        if typ == "text" and key not in ("customer_name", "account_no", "address"):
            col = getattr(C, key)
            vals = qry.with_entities(col, func.count(C.id)).filter(col.isnot(None), func.trim(col) != "") \
                .group_by(col).order_by(func.count(C.id).desc()).limit(61).all()
            if 0 < len(vals) <= 60:
                item["values"] = [str(v) for v, _ in vals]
        out.append(item)
    # extra columns from the upload files (sample up to 3000 rows)
    stats: dict[str, dict] = {}
    for (ex,) in qry.with_entities(C.extra).limit(3000).all():
        if not isinstance(ex, dict):
            continue
        for k, v in ex.items():
            k = str(k).strip()
            if not k or k.startswith("_"):
                continue
            st = stats.setdefault(k, {"n": 0, "num": 0, "vals": {}})
            s = "" if v is None else str(v).strip()
            if not s:
                continue
            st["n"] += 1
            if _num(s) is not None:
                st["num"] += 1
            if len(st["vals"]) <= 60:
                st["vals"][s] = st["vals"].get(s, 0) + 1
    native_labels = {l.lower() for l, _ in NATIVE.values()}
    for k, st in sorted(stats.items(), key=lambda kv: kv[0].lower()):
        if st["n"] == 0:
            continue
        typ = "num" if st["num"] >= 0.8 * st["n"] else "text"
        item = {"key": "x:" + k, "label": k, "type": typ, "source": "file",
                "dup": k.lower() in native_labels}
        if typ == "text" and len(st["vals"]) <= 60:
            item["values"] = sorted(st["vals"], key=lambda x: -st["vals"][x])
        out.append(item)
    return {"period": per, "fields": out,
            "portfolios": [{"bank": b or "—", "product": p or "—", "count": n} for b, p, n in sorted(ports, key=lambda r: (r[0] or "", r[1] or ""))]}
