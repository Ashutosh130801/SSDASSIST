from decimal import Decimal
from datetime import datetime, timezone, timedelta, time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import get_current_user, require_roles
from .. import audit

router = APIRouter(prefix="/api/calls", tags=["calls"])

IST = timezone(timedelta(hours=5, minutes=30))


def _ist_today():
    return datetime.now(IST).date()


def _contacted_today(case) -> bool:
    if not case.last_contacted_at:
        return False
    lc = case.last_contacted_at
    if lc.tzinfo is None:
        lc = lc.replace(tzinfo=timezone.utc)
    return lc.astimezone(IST).date() == _ist_today()


@router.post("", response_model=schemas.CallOut)
def log_call(body: schemas.CallCreate, db: Session = Depends(get_db),
             user: models.User = Depends(require_roles("telecaller", "admin", "fos"))):
    case = db.query(models.Case).filter(models.Case.id == body.case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    if user.role == "telecaller" and case.assigned_caller_id != user.id:
        raise HTTPException(status_code=403, detail="This case is not in your queue")
    # Field officers may log a PHONE call outcome (e.g. a PTP they got before visiting), but only on
    # their own cases, only non-payment dispositions — collections are booked via a field visit, not
    # a call. This keeps money attribution clean (call payments → caller, visit collection → FOS).
    disp_in = (body.disposition or "").upper()
    if user.role == "fos":
        if case.assigned_fos_id != user.id:
            raise HTTPException(status_code=403, detail="This case is not assigned to you")
        if getattr(case, "escalated", False):
            raise HTTPException(status_code=403, detail="This case is escalated — handled by your lead")
        if disp_in == "PAID":
            raise HTTPException(status_code=403,
                                detail="Field officers can't book a payment on a call — log a field visit to record a collection.")
    from .cases import _ensure_open
    _ensure_open(case, user)

    ptp_dt = datetime.combine(body.ptp_date, time.min).replace(tzinfo=timezone.utc) if body.ptp_date else None
    call = models.CallLog(
        case_id=body.case_id, caller_id=user.id, disposition=body.disposition,
        ptp_amount=body.ptp_amount, ptp_date=ptp_dt, note=body.note,
    )
    db.add(call)

    disp = (body.disposition or "").upper()
    case.disposition = body.disposition
    case.last_contacted_at = datetime.now(timezone.utc)   # -> moves to "Contacted today"
    if case.flagged:                                       # acted on → clear the review caution
        case.flagged = False
        case.flag_reason = None

    if disp == "PAID":
        from .. import paymath
        amt = Decimal(str(body.paid_amount or 0))
        if amt < 0:
            amt = Decimal(0)
        n = Decimal(case.norm_amount or 0)
        s = Decimal(case.stab_amount or 0)
        is_settle = (n > 0 or s > 0)
        if amt == 0:
            # A ₹0 PAID is only valid as an auto-debit / e-NACH settlement (the amount debits
            # straight from the customer's account). Cash stays 0; the case still settles as PAID.
            case.auto_debit = True
        else:
            case.received_amount = (Decimal(case.received_amount or 0) + amt)
            # Settlement (NORM/STAB) cases: the caller does NOT choose the tag — paymath.recompute
            # auto-tags from the running total and forces PARTIAL below the lower settlement.
            # No-NORM/STAB cases have no "partial", so the caller MAY freely tag NORM/STAB/PAID.
            if not is_settle and body.norm_stab:
                case.norm_stab = body.norm_stab
        # Single source of truth: sets paid_status (PAID/PARTIAL/UNPAID), pending, status + auto-tag.
        new_status = paymath.recompute(case)
        # The call log IS the dated money event — store the ACTUAL collected amount on it so the
        # collection shows in FTD/MTD/LMTD, the trend, the caller's collected KPI and the leaderboard.
        call.ptp_amount = amt
        call.disposition = "PAID" if new_status == "PAID" else "PAYMENT"
        if new_status != "PAID":                          # partial payment → keep it in the queue
            case.status = "callback"
            case.follow_up_date = body.follow_up_date or body.ptp_date
    elif disp == "PTP":                                    # RTP = Refuse to Pay is NOT a promise
        case.status = "ptp"
        case.follow_up_date = body.ptp_date or body.follow_up_date   # re-queues on the promised date
    else:
        case.status = "callback"
        case.follow_up_date = body.follow_up_date          # None => due again next day

    audit.record(db, user, "call", case, new=body.disposition,
                 detail=f"Call logged — {body.disposition or 'no disposition'}"
                        + (f", PTP ₹{body.ptp_amount}" if (disp == 'PTP' and body.ptp_amount) else ""))
    audit.stamp_case(case, user)
    # Notify everyone associated (assigned FOS/caller, team lead, manager, HO) of the update.
    from .notifications import notify_case_change
    _summ = f"Call logged — {body.disposition or 'no disposition'}"
    if disp == "PTP" and body.ptp_amount:
        _summ += f" · PTP ₹{body.ptp_amount}" + (f" by {body.ptp_date}" if body.ptp_date else "")
    if disp == "PAID" and body.paid_amount:
        _summ += f" · Paid ₹{body.paid_amount}"
    if (body.note or "").strip():
        _summ += f" · Note: {body.note.strip()}"
    notify_case_change(db, case, user, _summ, ntype="call")
    from .. import presence as _presence
    _presence.touch(db, user.id, active=True)   # logging a call = active (so calls aren't idle)
    from . import compliance as _compliance
    _compliance.flag(db, user, case, "call")
    from .. import webhooks_out
    webhooks_out.emit(db, "ptp.created" if disp == "PTP" else "call.logged",
                      {"case_id": case.id, "account_no": case.account_no, "bank": case.bank, "disposition": disp,
                       "ptp_amount": float(body.ptp_amount or 0), "ptp_date": str(body.ptp_date) if body.ptp_date else None,
                       "agent": user.name})
    db.commit()
    db.refresh(call)
    from .realtime import notify_data_changed
    notify_data_changed(case.bank, case.product)
    return call


@router.get("/queue")
def queue(bank: str | None = None, product: str | None = None, db: Session = Depends(get_db),
          user: models.User = Depends(require_roles("telecaller", "admin"))):
    """Telecaller work queue split into three clear sections so nothing is called
    twice or missed: due now, already contacted today, and scheduled for later."""
    today = _ist_today()
    from sqlalchemy import or_ as _or
    from .cases import _current_period, _next_period
    cp, np = _current_period(), _next_period()
    q = db.query(models.Case).filter(models.Case.removed.isnot(True))
    if user.role == "telecaller":
        q = q.filter(models.Case.assigned_caller_id == user.id)
        # Current month's book + next-month data uploaded early (own 'Next month' tab).
        q = q.filter(_or(models.Case.period.is_(None), models.Case.period.in_([cp, np])))
    q = q.filter(models.Case.status.notin_(["paid", "closed"]))
    if bank:
        q = q.filter(models.Case.bank == bank)
    if product:
        q = q.filter(models.Case.product == product)
    cases = q.all()

    from .cases import propensity
    due, contacted, upcoming, closed_list, next_list = [], [], [], [], []
    for c in cases:
        if c.period == np:                # next-month data — its own tab, not mixed in
            next_list.append(c)
        elif c.closed:                    # cycle/month closed → visible but locked
            closed_list.append(c)
        elif _contacted_today(c):
            contacted.append(c)
        elif c.follow_up_date and c.follow_up_date > today:
            upcoming.append(c)
        else:
            due.append(c)

    # Untouched work first, highest recovery-propensity & biggest balance on top.
    due.sort(key=lambda c: (propensity(c), float(c.pending_amount or 0)), reverse=True)
    upcoming.sort(key=lambda c: (c.follow_up_date or today))
    contacted.sort(key=lambda c: c.last_contacted_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)

    # Paid-today cases (kept out of the working queue) — shown green so wins are visible.
    pq = db.query(models.Case).filter(models.Case.paid_status == "PAID", models.Case.removed.isnot(True))
    if user.role == "telecaller":
        pq = pq.filter(models.Case.assigned_caller_id == user.id)
    if bank:
        pq = pq.filter(models.Case.bank == bank)
    if product:
        pq = pq.filter(models.Case.product == product)
    paid_today = [c for c in pq.all() if _contacted_today(c)]
    paid_today.sort(key=lambda c: c.last_contacted_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)

    def ser(lst):
        return [schemas.CaseOut.model_validate(x) for x in lst]

    closed_list.sort(key=lambda c: (c.close_date or today), reverse=True)
    next_list.sort(key=lambda c: (propensity(c), float(c.pending_amount or 0)), reverse=True)

    return {
        "due": ser(due), "contacted_today": ser(contacted), "upcoming": ser(upcoming),
        "paid_today": ser(paid_today), "closed": ser(closed_list), "next": ser(next_list),
        "counts": {"due": len(due), "contacted_today": len(contacted),
                   "upcoming": len(upcoming), "paid_today": len(paid_today),
                   "closed": len(closed_list), "next": len(next_list)},
    }


@router.get("/ptp-tracker")
def ptp_tracker(bank: str | None = None, product: str | None = None,
                date_from: str | None = None, date_to: str | None = None,
                caller_id: int | None = None, fos_id: int | None = None,
                db: Session = Depends(get_db),
                user: models.User = Depends(require_roles("telecaller", "admin", "manager",
                                                          "teamlead", "headoffice", "backend"))):
    """All active promise-to-pay cases with promised amount + date, split into
    overdue / due today / upcoming so broken promises are chased first. (RTP = Refuse to Pay
    is a negative outcome and is NOT included here.)"""
    today = _ist_today()
    # Match any promise-to-pay disposition (PTP / BPTP / lower-case variants) but NOT RTP
    # (Refuse to Pay) — "RTP" doesn't contain "PTP", so the ILIKE naturally excludes it.
    q = db.query(models.Case).filter(
        models.Case.disposition.ilike("%PTP%"),
        or_(models.Case.status.is_(None), models.Case.status.notin_(["paid", "closed"])),
        models.Case.removed.isnot(True),
    )
    # Head office / admin / back-office see EVERY branch's promises (no scoping). Only the
    # front-line roles are narrowed to their own book.
    if user.role == "telecaller":
        q = q.filter(models.Case.assigned_caller_id == user.id)
    elif user.role == "teamlead":
        from .cases import teamlead_case_filter
        q = q.filter(teamlead_case_filter(user))
    elif user.role == "manager":
        from sqlalchemy import select
        ids = select(models.User.id).where(models.User.branch == user.branch)
        q = q.filter(or_(models.Case.branch == user.branch,
                         models.Case.assigned_caller_id.in_(ids), models.Case.assigned_fos_id.in_(ids)))
    if bank:
        q = q.filter(models.Case.bank == bank)
    if product:
        q = q.filter(models.Case.product == product)
    # Optional promised-date range (calendar filter) — inclusive YYYY-MM-DD.
    from datetime import date as _date
    def _parse(d):
        try:
            y, m, dd = (int(x) for x in d.split("-")); return _date(y, m, dd)
        except Exception:
            return None
    d_from = _parse(date_from) if date_from else None
    d_to = _parse(date_to) if date_to else None
    if d_from:
        q = q.filter(models.Case.follow_up_date >= d_from)
    if d_to:
        q = q.filter(models.Case.follow_up_date <= d_to)
    cases = q.all()

    # Filter options: every caller / FOS with a PTP case in the current scope (built BEFORE the
    # per-person filter so the dropdowns stay complete). Then narrow to the picked caller/FOS.
    caller_ids = {c.assigned_caller_id for c in cases if c.assigned_caller_id}
    fos_ids = {c.assigned_fos_id for c in cases if c.assigned_fos_id}
    umap = {}
    if caller_ids | fos_ids:
        for uid, nm, code in db.query(models.User.id, models.User.name, models.User.emp_code)\
                .filter(models.User.id.in_(list(caller_ids | fos_ids))).all():
            umap[uid] = {"id": uid, "name": nm, "emp_code": code}
    caller_opts = sorted((umap[i] for i in caller_ids if i in umap), key=lambda x: (x["name"] or ""))
    fos_opts = sorted((umap[i] for i in fos_ids if i in umap), key=lambda x: (x["name"] or ""))
    if caller_id:
        cases = [c for c in cases if c.assigned_caller_id == caller_id]
    if fos_id:
        cases = [c for c in cases if c.assigned_fos_id == fos_id]

    # Resolve both the assigned caller AND FOS name/code onto each case (two columns in the UI).
    from .cases import _attach_assignees
    _attach_assignees(db, cases)

    # Last-5 merged notes (calls + visits) per case, in two queries.
    from ..notes import case_notes_map
    notes_by_case = case_notes_map(db, [c.id for c in cases], limit=5)

    rows = []
    for c in cases:
        last_ptp = (
            db.query(models.CallLog)
            .filter(models.CallLog.case_id == c.id, models.CallLog.disposition == "PTP")
            .order_by(models.CallLog.created_at.desc()).first()
        )
        promised = c.follow_up_date
        bucket = "overdue" if (promised and promised < today) else ("today" if promised == today else "upcoming")
        rows.append({
            "case": schemas.CaseOut.model_validate(c),
            "ptp_amount": float(last_ptp.ptp_amount) if last_ptp and last_ptp.ptp_amount else None,
            "promised_date": promised.isoformat() if promised else None,
            "bucket": bucket,
            "notes": notes_by_case.get(c.id, []),
        })
    order = {"overdue": 0, "today": 1, "upcoming": 2}
    rows.sort(key=lambda r: (order[r["bucket"]], r["promised_date"] or "9999-12-31"))
    counts = {"overdue": 0, "today": 0, "upcoming": 0}
    for r in rows:
        counts[r["bucket"]] += 1
    return {"rows": rows, "counts": counts, "callers": caller_opts, "fos": fos_opts}


@router.get("/ptp-tracker/export.xlsx")
def ptp_tracker_export(bank: str | None = None, product: str | None = None,
                       date_from: str | None = None, date_to: str | None = None,
                       caller_id: int | None = None, fos_id: int | None = None,
                       segment: str | None = None, q: str | None = None,
                       cycle: str | None = None, dpd_bucket: str | None = None,
                       db: Session = Depends(get_db),
                       user: models.User = Depends(require_roles("telecaller", "admin", "manager",
                                                                 "teamlead", "headoffice", "backend"))):
    """Excel of the PTP tracker with EVERY on-screen filter applied (same scope as the screen):
    bank, product, promise-date range, caller, FOS, segment (overdue/today/upcoming), search text,
    cycle and DPD bucket. Sheets: PTP list + Summary (by segment, by caller, by FOS)."""
    import io
    from fastapi.responses import StreamingResponse
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    data = ptp_tracker(bank=bank, product=product, date_from=date_from, date_to=date_to,
                       caller_id=caller_id, fos_id=fos_id, db=db, user=user)
    rows = data["rows"]
    if segment in ("overdue", "today", "upcoming"):
        rows = [r for r in rows if r["bucket"] == segment]
    if cycle:
        rows = [r for r in rows if str(r["case"].cycle or "") == str(cycle)]
    if dpd_bucket:
        rows = [r for r in rows if str(r["case"].bucket or "") == str(dpd_bucket)]
    if q and q.strip():
        ql = q.strip().lower(); digits = "".join(ch for ch in ql if ch.isdigit())
        def _m(c):
            f = [c.customer_name, c.account_no, c.card_no, c.phone, c.alt_phone, c.pincode]
            return any(v and ql in str(v).lower() for v in f) or \
                (digits and any(v and digits in "".join(ch for ch in str(v) if ch.isdigit()) for v in f))
        rows = [r for r in rows if _m(r["case"])]

    def who(name, code, fallback):
        return f"{name} ({code})" if name and code else (name or fallback or "")
    seg_lbl = {"overdue": "Overdue", "today": "Due today", "upcoming": "Upcoming"}
    wb = Workbook(); ws = wb.active; ws.title = "PTP list"
    hdr = ["Status", "Customer", "Phone", "Bank", "Product", "Month", "Bucket", "Cycle", "Card / A/C",
           "Outstanding", "Collected", "Promised (PTP)", "Promise date", "Days overdue", "Pending",
           "Disposition", "Caller", "FOS", "Branch", "Recent notes"]
    ws.append(hdr)
    today = _ist_today()
    summ_seg, summ_caller, summ_fos = {}, {}, {}
    for r in rows:
        c = r["case"]
        pd = r["promised_date"]
        over = (today - datetime.strptime(pd, "%Y-%m-%d").date()).days if pd and r["bucket"] == "overdue" else 0
        caller = who(c.assigned_caller_name, c.assigned_caller_code, c.caller_name)
        fos = who(c.assigned_fos_name, c.assigned_fos_code, c.fos_name)
        notes = " | ".join(f"{(n.get('disposition') + ': ') if n.get('disposition') else ''}{n.get('text') or ''}"
                           f" — {n.get('by') or ''}{(', ' + n['when']) if n.get('when') else ''}"
                           for n in (r.get("notes") or [])[:5])
        os_amt = float(c.enr or c.total_outstanding or c.funding_amount or 0)
        ptp = r["ptp_amount"] or 0
        ws.append([seg_lbl[r["bucket"]], c.customer_name, c.phone, c.bank, c.product, c.period, c.bucket, c.cycle,
                   c.card_no or c.account_no, os_amt, float(c.received_amount or 0), r["ptp_amount"],
                   pd, over or None, float(c.pending_amount or 0), c.disposition, caller, fos, c.branch, notes])
        for d, k in ((summ_seg, seg_lbl[r["bucket"]]), (summ_caller, caller or "Unassigned"), (summ_fos, fos or "Unassigned")):
            e = d.setdefault(k, [0, 0.0, 0.0]); e[0] += 1; e[1] += ptp; e[2] += float(c.pending_amount or 0)
    head_fill = PatternFill("solid", fgColor="1F4E79")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF"); cell.fill = head_fill; cell.alignment = Alignment(wrap_text=True)
    widths = [11, 26, 14, 10, 14, 9, 10, 7, 20, 13, 12, 14, 12, 9, 12, 14, 24, 24, 14, 70]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    for row in ws.iter_rows(min_row=2):
        for idx in (9, 10, 11, 14):
            row[idx].number_format = "#,##0"
        if row[0].value == "Overdue":
            row[0].font = Font(bold=True, color="C00000")
    ws.freeze_panes = "C2"; ws.auto_filter.ref = ws.dimensions

    s2 = wb.create_sheet("Summary")
    filt = [("Bank", bank), ("Product", product), ("Promise from", date_from), ("Promise to", date_to),
            ("Segment", seg_lbl.get(segment or "", "")), ("Cycle", cycle), ("Bucket", dpd_bucket), ("Search", q)]
    s2.append(["PTP tracker export", f"generated {datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime('%d-%m-%Y %H:%M')} IST by {user.name}"])
    s2.append(["Filters", ", ".join(f"{k}: {v}" for k, v in filt if v) or "none (all promises in your scope)"])
    s2.append([])
    for title, d in (("By status", summ_seg), ("By caller", summ_caller), ("By FOS", summ_fos)):
        s2.append([title, "Cases", "Promised (PTP) ₹", "Pending ₹"])
        for cell in s2[s2.max_row]:
            cell.font = Font(bold=True)
        for k, (n, p, pe) in sorted(d.items(), key=lambda kv: -kv[1][0]):
            s2.append([k, n, round(p), round(pe)])
        s2.append(["Total", sum(v[0] for v in d.values()), round(sum(v[1] for v in d.values())),
                   round(sum(v[2] for v in d.values()))])
        s2[s2.max_row][0].font = Font(bold=True)
        s2.append([])
    s2.column_dimensions["A"].width = 34
    for col in "BCD":
        s2.column_dimensions[col].width = 18

    out = io.BytesIO(); wb.save(out)
    audit.record(db, user, "download", None, entity_type="download",
                 detail=f"Downloaded PTP tracker ({len(rows)} rows)")
    db.commit()
    fname = "PTP_Tracker_" + "_".join(x for x in (bank, product, segment) if x).replace(" ", "_") + \
            ("_" if (bank or product or segment) else "") + today.isoformat() + ".xlsx"
    return StreamingResponse(io.BytesIO(out.getvalue()),
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename={fname}"})


@router.get("/case/{case_id}", response_model=list[schemas.CallOut])
def calls_for_case(case_id: int, db: Session = Depends(get_db),
                   user: models.User = Depends(get_current_user)):
    return (
        db.query(models.CallLog)
        .filter(models.CallLog.case_id == case_id)
        .order_by(models.CallLog.created_at.desc())
        .all()
    )
