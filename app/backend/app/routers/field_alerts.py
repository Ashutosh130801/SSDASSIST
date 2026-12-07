"""⏰ Field discipline alerts for FOS.

  • 08:00 IST — not checked in yet            → alarm on the FOS phone + alert to their team lead(s)
  • 08:00–19:00 — no visit logged for 60 min  → same (counted from check-in or the last visit)

Skipped on Sundays, approved leave (incl. half-day), week-off / holiday attendance rows, and for
inactive users. The phone asks /my-status every few minutes (and at 08:00 via a local alarm) and
rings until the condition clears; the server sweeper (every ~3 min) records each alert once per
gap and notifies the team lead(s) — so leads are told even if the FOS phone is off."""
from __future__ import annotations

import io
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..deps import get_current_user

router = APIRouter(prefix="/api/field-alerts", tags=["field-alerts"])
IST = timezone(timedelta(hours=5, minutes=30))
SHIFT_START = time(8, 0)
SHIFT_END = time(19, 0)
IDLE_MIN = 60
REPEAT_MIN = 15
VIEW_ROLES = ("admin", "headoffice", "manager", "teamlead", "techsupport", "it_support_view")
KIND_LABEL = {"no_checkin": "Not checked in by 8:00", "idle": "No visit for 60+ min"}


def _now() -> datetime:
    return datetime.now(IST)


def _aware(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _day_start_utc(d: date) -> datetime:
    return datetime.combine(d, time(0, 0), tzinfo=IST).astimezone(timezone.utc)


def _hm(dt) -> str:
    return _aware(dt).astimezone(IST).strftime("%I:%M %p").lstrip("0") if dt else "—"


# ── bulk context for a day (few queries, no N+1) ─────────────────────────────────────────────────
def _context(db: Session, day: date, user_ids: list[int]):
    start = _day_start_utc(day)
    att = {a.user_id: a for a in db.query(models.Attendance).filter(
        models.Attendance.date == day, models.Attendance.user_id.in_(user_ids)).all()} if user_ids else {}
    leave = {l.user_id for l in db.query(models.Leave.user_id).filter(
        models.Leave.user_id.in_(user_ids), models.Leave.status == "approved",
        models.Leave.start_date <= day, models.Leave.end_date >= day).all()} if user_ids else set()
    last_visit = dict(db.query(models.Visit.officer_id, func.max(models.Visit.created_at)).filter(
        models.Visit.officer_id.in_(user_ids), models.Visit.created_at >= start)
        .group_by(models.Visit.officer_id).all()) if user_ids else {}
    return att, leave, last_visit


def _evaluate(u: models.User, now: datetime, att, leave: set, last_visit: dict) -> dict:
    """Status of one FOS right now (IST), plus the alarm the phone should ring (or None)."""
    day = now.date()
    a = att.get(u.id)
    skip = None
    if now.weekday() == 6:
        skip = "Sunday"
    elif u.id in leave:
        skip = "On approved leave"
    elif a is not None and (a.status or "") in ("leave", "weekoff", "holiday"):
        skip = {"leave": "On leave", "weekoff": "Week off", "holiday": "Holiday"}[a.status]
    checked_in_at = _aware(a.check_in_at) if a else None
    checked_out = bool(a and a.check_out_at)
    lv = _aware(last_visit.get(u.id))
    in_shift = SHIFT_START <= now.time() < SHIFT_END
    out = {"day": day.isoformat(), "now": now.isoformat(), "skip": skip, "in_shift": in_shift,
           "checked_in": bool(checked_in_at), "checked_in_at": checked_in_at.isoformat() if checked_in_at else None,
           "checked_out": checked_out, "last_visit_at": lv.isoformat() if lv else None,
           "idle_minutes": None, "alarm": None, "repeat_minutes": REPEAT_MIN,
           "shift_start": SHIFT_START.strftime("%H:%M"), "shift_end": SHIFT_END.strftime("%H:%M")}
    if skip or not in_shift or not u.is_active:
        return out
    if not checked_in_at:
        late = int((now - datetime.combine(day, SHIFT_START, tzinfo=IST)).total_seconds() // 60)
        out["alarm"] = {"kind": "no_checkin", "ref": day.isoformat(), "gap_start": None,
                        "title": "⏰ You haven't checked in",
                        "body": f"Your shift started at 8:00 AM ({late} min ago). Open RecoverIQ and check in now."}
        return out
    if checked_out:
        return out
    since = max([x for x in (checked_in_at, lv) if x])
    idle = int((now - since.astimezone(IST)).total_seconds() // 60)
    out["idle_minutes"] = idle
    if idle >= IDLE_MIN:
        out["alarm"] = {"kind": "idle", "ref": f"{day.isoformat()}|{since.astimezone(IST).strftime('%H:%M')}",
                        "gap_start": since.isoformat(), "idle_minutes": idle,
                        "title": "⏰ No visit in the last hour",
                        "body": f"No visit logged for {idle} min (since {_hm(since)}). Log your next visit."}
    return out


# ── team leads of a FOS (direct team_lead_id + leads named on their current cases) ──────────────
def _lead_index(db: Session):
    leads = db.query(models.User).filter(models.User.is_active.is_(True), or_(
        models.User.role == "teamlead", models.User.also_team_lead.is_(True))).all()
    idx = {}
    for l in leads:
        for key in (l.name, l.emp_code, getattr(l, "tl_emp_code", None)):
            if key and key.strip():
                idx.setdefault(key.strip().lower(), set()).add(l.id)
    return idx


def leads_of_many(db: Session, fos_ids: list[int]) -> dict[int, set[int]]:
    from .cases import _current_period
    out = {i: set() for i in fos_ids}
    if not fos_ids:
        return out
    for uid, tl in db.query(models.User.id, models.User.team_lead_id).filter(models.User.id.in_(fos_ids)).all():
        if tl:
            out[uid].add(tl)
    idx = _lead_index(db)
    rows = db.query(models.Case.assigned_fos_id, models.Case.joint_fos_id, func.lower(func.trim(models.Case.team_lead))).filter(
        or_(models.Case.assigned_fos_id.in_(fos_ids), models.Case.joint_fos_id.in_(fos_ids)),
        models.Case.removed.isnot(True), models.Case.team_lead.isnot(None),
        or_(models.Case.period.is_(None), models.Case.period == _current_period())).distinct().all()
    for a, j, name in rows:
        for fid in (a, j):
            if fid in out and name:
                out[fid] |= idx.get(name, set())
    return out


def _field_users(db: Session):
    return db.query(models.User).filter(models.User.role == "fos", models.User.is_active.is_(True)).all()


# ── sweeper (called every ~3 min from main) ───────────────────────────────────────────────────────
def sweep(db: Session, now: datetime | None = None) -> int:
    now = now or _now()
    day = now.date()
    users = _field_users(db)
    if not users:
        return 0
    ids = [u.id for u in users]
    att, leave, lv = _context(db, day, ids)
    open_rows = {}
    for fa in db.query(models.FieldAlert).filter(models.FieldAlert.day == day, models.FieldAlert.resolved_at.is_(None),
                                                 models.FieldAlert.user_id.in_(ids)).all():
        open_rows.setdefault(fa.user_id, []).append(fa)
    new_alerts = []
    for u in users:
        st = _evaluate(u, now, att, leave, lv)
        al = st["alarm"]
        for fa in open_rows.get(u.id, []):                       # condition cleared / moved on → resolve
            if not al or fa.ref != al["ref"]:
                fa.resolved_at = now.astimezone(timezone.utc)
        if not al:
            continue
        row = db.query(models.FieldAlert).filter_by(user_id=u.id, kind=al["kind"], ref=al["ref"]).first()
        if row:
            if row.resolved_at is None and al.get("idle_minutes"):
                row.idle_minutes = al["idle_minutes"]
            continue
        ping = db.query(models.LocationPing).filter(models.LocationPing.officer_id == u.id,
                                                    models.LocationPing.created_at >= _day_start_utc(day)) \
            .order_by(models.LocationPing.created_at.desc()).first()
        row = models.FieldAlert(user_id=u.id, day=day, kind=al["kind"], ref=al["ref"],
                                gap_start=datetime.fromisoformat(al["gap_start"]) if al.get("gap_start") else None,
                                idle_minutes=al.get("idle_minutes") or 0,
                                lat=ping.latitude if ping else None, lng=ping.longitude if ping else None)
        db.add(row)
        new_alerts.append((u, row, al))
    if new_alerts:
        db.flush()
        leads = leads_of_many(db, [u.id for u, _, _ in new_alerts])
        from .notifications import push
        for u, row, al in new_alerts:
            row.lead_ids = sorted(leads.get(u.id, set()))
            who = f"{u.name}" + (f" ({u.emp_code})" if u.emp_code else "")
            if al["kind"] == "no_checkin":
                t, b = f"⏰ {who} not checked in", f"{who} hasn't checked in — shift started at 8:00 AM."
            else:
                t, b = f"⏰ {who} — no visit for 1 hour", f"No visit logged since {_hm(row.gap_start)}."
            if row.lat:
                b += f" Last location: https://maps.google.com/?q={row.lat},{row.lng}"
            for lid in row.lead_ids:
                push(db, lid, t, b, ntype="field_alert", by_name="RecoverIQ")
            push(db, u.id, al["title"], al["body"], ntype="field_alarm", by_name="RecoverIQ")
    db.commit()
    return len(new_alerts)


# ── API ───────────────────────────────────────────────────────────────────────────────────────────
@router.get("/my-status")
def my_status(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """What the FOS phone polls: should it ring right now, and why."""
    if user.role != "fos":
        return {"applies": False, "alarm": None}
    now = _now()
    att, leave, lv = _context(db, now.date(), [user.id])
    out = {"applies": True, **_evaluate(user, now, att, leave, lv)}
    if out.get("alarm") and out["alarm"]["kind"] == "idle":      # 🗺️ name the next stop of today's plan
        try:
            from .. import route_plan as _rp
            nxt = _rp.plan_out(db, user, now.date())["next"]
            if nxt:
                out["alarm"]["body"] += f" Next: #{nxt['seq']} {nxt['customer'] or 'case'}" + \
                                        (f", {nxt['leg_km']} km" if nxt.get("leg_km") else "") + "."
        except Exception:
            pass
    return out


def _visible_fos(db: Session, user: models.User):
    """None = all FOS; else a set of FOS ids this viewer may see."""
    if user.role in ("admin", "headoffice", "techsupport", "it_support_view"):
        return None
    if user.role == "manager":
        return {u.id for u in db.query(models.User.id).filter(models.User.role == "fos", models.User.branch == user.branch).all()} | \
               {fid for (fid,) in db.query(models.Case.assigned_fos_id).filter(models.Case.branch == user.branch,
                                                                                models.Case.assigned_fos_id.isnot(None)).distinct().all()}
    if user.role == "teamlead" or getattr(user, "also_team_lead", False):
        fos = _field_users(db)
        lm = leads_of_many(db, [u.id for u in fos])
        return {fid for fid, ls in lm.items() if user.id in ls}
    raise HTTPException(403, "Field alerts are for team leads and managers")


def _rows(db, user, day_from: date, day_to: date, kind: str | None, status: str | None):
    vis = _visible_fos(db, user)
    q = db.query(models.FieldAlert).filter(models.FieldAlert.day >= day_from, models.FieldAlert.day <= day_to)
    if kind:
        q = q.filter(models.FieldAlert.kind == kind)
    if status == "open":
        q = q.filter(models.FieldAlert.resolved_at.is_(None))
    elif status == "resolved":
        q = q.filter(models.FieldAlert.resolved_at.isnot(None))
    rows = [r for r in q.order_by(models.FieldAlert.created_at.desc()).limit(5000).all()
            if vis is None or r.user_id in vis or (user.id in (r.lead_ids or []))]
    ppl = {u.id: u for u in db.query(models.User).filter(
        models.User.id.in_({r.user_id for r in rows} | {l for r in rows for l in (r.lead_ids or [])})).all()} if rows else {}
    now = datetime.now(timezone.utc)
    out = []
    for r in rows:
        u = ppl.get(r.user_id)
        end = _aware(r.resolved_at) or now
        mins = int((end - _aware(r.gap_start)).total_seconds() // 60) if r.gap_start else None
        out.append({"id": r.id, "day": r.day.isoformat(), "kind": r.kind, "label": KIND_LABEL.get(r.kind, r.kind),
                    "user_id": r.user_id, "name": u.name if u else "—", "emp_code": u.emp_code if u else None,
                    "branch": u.branch if u else None, "phone": getattr(u, "phone", None) if u else None,
                    "at": _aware(r.created_at).isoformat() if r.created_at else None,
                    "gap_start": _aware(r.gap_start).isoformat() if r.gap_start else None,
                    "idle_minutes": mins if r.kind == "idle" else None,
                    "resolved_at": _aware(r.resolved_at).isoformat() if r.resolved_at else None,
                    "open": r.resolved_at is None, "lat": r.lat, "lng": r.lng,
                    "leads": [ppl[l].name for l in (r.lead_ids or []) if l in ppl]})
    return out


def _range(day_from, day_to):
    today = _now().date()
    try:
        a = date.fromisoformat(day_from) if day_from else today
        b = date.fromisoformat(day_to) if day_to else a
    except ValueError:
        raise HTTPException(400, "Bad date")
    if b < a:
        a, b = b, a
    if (b - a).days > 62:
        raise HTTPException(400, "Pick at most 2 months")
    return a, b


@router.get("")
def list_alerts(day_from: str | None = None, day_to: str | None = None, kind: str | None = None,
                status: str | None = None, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    a, b = _range(day_from, day_to)
    rows = _rows(db, user, a, b, kind, status)
    return {"rows": rows, "day_from": a.isoformat(), "day_to": b.isoformat(),
            "summary": {"total": len(rows), "open": sum(r["open"] for r in rows),
                        "no_checkin": sum(r["kind"] == "no_checkin" for r in rows),
                        "idle": sum(r["kind"] == "idle" for r in rows),
                        "people": len({r["user_id"] for r in rows})}}


@router.get("/count")
def count(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    try:
        rows = _rows(db, user, _now().date(), _now().date(), None, "open")
    except HTTPException:
        return {"open": 0}
    return {"open": len(rows)}


@router.get("/export.xlsx")
def export(day_from: str | None = None, day_to: str | None = None, kind: str | None = None,
           db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    a, b = _range(day_from, day_to)
    rows = _rows(db, user, a, b, kind, None)
    wb = Workbook(); ws = wb.active; ws.title = "Field alerts"
    ws.append([f"Field discipline alerts · {a.strftime('%d %b %Y')}" + (f" – {b.strftime('%d %b %Y')}" if b != a else "")])
    ws["A1"].font = Font(bold=True, size=14, color="0F2A4A")
    ws.append([f"{len(rows)} alerts · {sum(r['kind']=='no_checkin' for r in rows)} not checked in · "
               f"{sum(r['kind']=='idle' for r in rows)} idle gaps · {len({r['user_id'] for r in rows})} people"])
    ws.append([])
    head = ["Date", "FOS", "Emp code", "Branch", "Alert", "Raised at", "Idle since", "Idle (min)", "Resolved at", "Team lead(s)", "Last location"]
    ws.append(head)
    fill = PatternFill("solid", fgColor="1D4ED8")
    for c in ws[4]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = fill; c.alignment = Alignment(horizontal="center")
    red = PatternFill("solid", fgColor="FDE2E2"); amber = PatternFill("solid", fgColor="FEF3C7")
    for r in rows:
        ws.append([r["day"], r["name"], r["emp_code"], r["branch"], r["label"], _hm(datetime.fromisoformat(r["at"])) if r["at"] else "",
                   _hm(datetime.fromisoformat(r["gap_start"])) if r["gap_start"] else "", r["idle_minutes"],
                   _hm(datetime.fromisoformat(r["resolved_at"])) if r["resolved_at"] else "Still open",
                   ", ".join(r["leads"]), f"https://maps.google.com/?q={r['lat']},{r['lng']}" if r["lat"] else ""])
        for c in ws[ws.max_row][:5]:
            c.fill = red if r["kind"] == "no_checkin" else amber
    for i, w in enumerate([12, 24, 12, 16, 24, 11, 11, 10, 12, 26, 40], 1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = "A5"
    # per-person summary
    s = wb.create_sheet("By person")
    s.append(["FOS", "Emp code", "Branch", "Not checked in (days)", "Idle gaps", "Total idle (min)"])
    for c in s[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = fill
    agg = {}
    for r in rows:
        g = agg.setdefault(r["user_id"], [r["name"], r["emp_code"], r["branch"], 0, 0, 0])
        if r["kind"] == "no_checkin":
            g[3] += 1
        else:
            g[4] += 1; g[5] += r["idle_minutes"] or 0
    for g in sorted(agg.values(), key=lambda x: (-x[3], -x[5])):
        s.append(g)
    for i, w in enumerate([24, 12, 16, 20, 12, 16], 1):
        s.column_dimensions[chr(64 + i)].width = w
    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    fn = f"Field_alerts_{a.isoformat()}" + (f"_to_{b.isoformat()}" if b != a else "") + ".xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{fn}"'})
