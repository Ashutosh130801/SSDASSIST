"""📝 Case work log — the continuous trail of what a caller / FOS did on a case between calls and
visits (tracing, enquiries, messages, situation, next step). Traced contacts update the case
everywhere and alert the people on the case; every entry lands in the case History."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import audit, models
from ..database import get_db
from ..deps import get_current_user

router = APIRouter(prefix="/api/case-work", tags=["case-work"])
IST = timezone(timedelta(hours=5, minutes=30))

# key → (label, emoji, needs)   needs: phone / address / ref / None
KINDS = {
    "trace_phone":   ("New number traced", "📞", "phone"),
    "trace_address": ("New address traced", "📍", "address"),
    "reference":     ("Reference / relative contacted", "👥", "ref"),
    "neighbour":     ("Neighbour / locality enquiry", "🏘️", None),
    "employer":      ("Employer / office enquiry", "🏢", None),
    "trace_fail":    ("Trace attempt — not found", "🔎", None),
    "customer_info": ("Customer situation update", "ℹ️", None),
    "message":       ("WhatsApp / SMS / e-mail sent", "💬", None),
    "followup":      ("Follow-up planned", "📅", None),
    "needs_help":    ("Needs TL / legal help", "🆘", None),
    "other":         ("Other work", "📝", None),
}
NEXT_ACTIONS = {"call": "Call", "visit": "Visit", "message": "Message", "legal": "Legal / notice", "none": "No action"}
WRITE_ROLES = {"admin", "headoffice", "manager", "backend", "telecaller", "fos", "teamlead", "techsupport"}


def kind_label(k: str | None) -> str:
    v = KINDS.get(k or "")
    return f"{v[1]} {v[0]}" if v else (k or "Work update")


def _phone(raw: str | None) -> str | None:
    if not raw:
        return None
    d = re.sub(r"\D", "", raw)
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    if not re.fullmatch(r"\d{10}", d) and not re.fullmatch(r"\d{6,12}", d):
        raise HTTPException(400, f"'{raw}' doesn't look like a phone number")
    return d


def _case_for(db: Session, user: models.User, case_id: int, write: bool) -> models.Case:
    from .cases import _case_for_read
    from .. import tl_scope
    case = None
    ro = False
    try:
        case, ro = _case_for_read(db, user, case_id)
    except HTTPException:
        # A joint FOS (secondary officer sent to a new address) works the case too.
        c = db.query(models.Case).filter(models.Case.id == case_id, models.Case.removed.isnot(True)).first()
        if c and user.role == "fos" and c.joint_fos_id == user.id:
            case = c
    if not case:
        raise HTTPException(404, "Case not found")
    if write:
        if ro or user.role not in WRITE_ROLES:
            raise HTTPException(403, "This case is read-only for you.")
        tl_scope.guard_write(None, user, case)
        if user.role in ("fos", "telecaller") and case.escalated:
            raise HTTPException(403, "This case has been escalated and is locked for you.")
    return case


def entry_out(w: models.CaseWorkLog) -> dict:
    return {
        "id": w.id, "case_id": w.case_id, "kind": w.kind, "label": kind_label(w.kind),
        "remark": w.remark, "new_phone": w.new_phone, "new_address": w.new_address,
        "ref_name": w.ref_name, "ref_phone": w.ref_phone, "ref_relation": w.ref_relation,
        "next_action": w.next_action, "next_action_label": NEXT_ACTIONS.get(w.next_action or "", None),
        "next_action_date": w.next_action_date.isoformat() if w.next_action_date else None,
        "by": w.user_name, "role": w.user_role, "user_id": w.user_id,
        "lat": w.latitude, "lng": w.longitude,
        "at": w.created_at.isoformat() if w.created_at else None,
    }


def entry_text(w: models.CaseWorkLog) -> str:
    """One-line text used by History / notes / live sheet / feedback remarks."""
    bits = []
    if w.new_phone:
        bits.append(f"New no. {w.new_phone}")
    if w.new_address:
        bits.append(f"New addr: {w.new_address}")
    if w.ref_name or w.ref_phone:
        r = " ".join(x for x in [w.ref_name, f"({w.ref_relation})" if w.ref_relation else None, w.ref_phone] if x)
        bits.append(f"Ref: {r}")
    if w.remark:
        bits.append(w.remark.strip())
    if w.next_action and w.next_action != "none":
        nxt = NEXT_ACTIONS.get(w.next_action, w.next_action)
        bits.append(f"Next: {nxt}" + (f" on {w.next_action_date.strftime('%d-%b')}" if w.next_action_date else ""))
    elif w.next_action_date:
        bits.append(f"Next on {w.next_action_date.strftime('%d-%b')}")
    return " · ".join(bits)


def _aware(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def last_touch(db: Session, case_id: int) -> dict | None:
    """Most recent piece of work on the case (call, visit or work-log entry)."""
    cands = []
    v = db.query(func.max(models.Visit.created_at)).filter(models.Visit.case_id == case_id).scalar()
    if v: cands.append((_aware(v), "visit"))
    c = db.query(func.max(models.CallLog.created_at)).filter(
        models.CallLog.case_id == case_id, models.CallLog.disposition != "PAYMENT").scalar()
    if c: cands.append((_aware(c), "call"))
    w = db.query(func.max(models.CaseWorkLog.created_at)).filter(models.CaseWorkLog.case_id == case_id).scalar()
    if w: cands.append((_aware(w), "work"))
    if not cands:
        return None
    at, src = max(cands, key=lambda x: x[0])
    days = (datetime.now(IST).date() - at.astimezone(IST).date()).days
    return {"at": at.isoformat(), "source": src, "days": days}


@router.get("/kinds")
def kinds(user: models.User = Depends(get_current_user)):
    return {"kinds": [{"key": k, "label": v[0], "emoji": v[1], "needs": v[2]} for k, v in KINDS.items()],
            "next_actions": [{"key": k, "label": v} for k, v in NEXT_ACTIONS.items()]}


@router.get("/{case_id}")
def list_work(case_id: int, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _case_for(db, user, case_id, write=False)
    rows = (db.query(models.CaseWorkLog).filter(models.CaseWorkLog.case_id == case_id)
            .order_by(models.CaseWorkLog.created_at.desc()).all())
    pending = next((r for r in rows if r.next_action_date and r.next_action_date >= datetime.now(IST).date()), None)
    return {"entries": [entry_out(r) for r in rows], "last_touch": last_touch(db, case_id),
            "next_step": entry_out(pending) if pending else None}


@router.post("/{case_id}")
def add_work(case_id: int, body: dict = Body(...), db: Session = Depends(get_db),
             user: models.User = Depends(get_current_user)):
    case = _case_for(db, user, case_id, write=True)
    kind = (body.get("kind") or "").strip()
    if kind not in KINDS:
        raise HTTPException(400, "Choose what you did on this case.")
    remark = (body.get("remark") or "").strip()
    new_phone = _phone((body.get("new_phone") or "").strip())
    new_address = (body.get("new_address") or "").strip() or None
    ref_name = (body.get("ref_name") or "").strip()[:120] or None
    ref_phone = _phone((body.get("ref_phone") or "").strip())
    ref_relation = (body.get("ref_relation") or "").strip()[:60] or None
    next_action = (body.get("next_action") or "").strip() or None
    if next_action and next_action not in NEXT_ACTIONS:
        raise HTTPException(400, "Unknown next step")
    nad = None
    if body.get("next_action_date"):
        try:
            nad = date.fromisoformat(str(body["next_action_date"])[:10])
        except ValueError:
            raise HTTPException(400, "Next-step date is not a valid date")
        if nad < datetime.now(IST).date():
            raise HTTPException(400, "Next-step date can't be in the past")
    needs = KINDS[kind][2]
    if needs == "phone" and not new_phone:
        raise HTTPException(400, "Enter the new number you traced.")
    if needs == "address" and not new_address:
        raise HTTPException(400, "Enter the new address you traced.")
    if needs == "ref" and not (ref_name or ref_phone):
        raise HTTPException(400, "Enter the reference's name or number.")
    if len(remark) < 3 and not (new_phone or new_address or ref_name or ref_phone):
        raise HTTPException(400, "Write a short remark about what you did.")
    if new_address and len(new_address) < 8:
        raise HTTPException(400, "The address is too short — write it fully (house, street, area, city).")

    def _f(x):
        try:
            return float(x) if x not in (None, "") else None
        except (TypeError, ValueError):
            return None

    w = models.CaseWorkLog(case_id=case.id, user_id=user.id, user_name=user.name, user_role=user.role,
                           kind=kind, remark=remark or None, new_phone=new_phone, new_address=new_address,
                           ref_name=ref_name, ref_phone=ref_phone, ref_relation=ref_relation,
                           next_action=next_action, next_action_date=nad,
                           latitude=_f(body.get("lat")), longitude=_f(body.get("lng")))
    db.add(w)

    # Traced contact → written onto the case, so it shows everywhere (case card, FOS app, sheet,
    # exports) and everyone on the case is alerted — same path as "Update customer contact".
    known = {re.sub(r"\D", "", str(x or ""))[-10:] for x in (case.phone, getattr(case, "alt_phone", None), case.new_phone)}
    changed = []
    if new_phone and new_phone[-10:] not in known:
        audit.record(db, user, "edit", case, field="new_phone", old=case.new_phone, new=new_phone,
                     detail="New number traced (work log)", meta={"via": "work_log"})
        case.new_phone = new_phone
        changed.append(f"📞 New phone {new_phone}")
    if new_address and new_address.strip().lower() != (case.new_address or "").strip().lower():
        audit.record(db, user, "edit", case, field="new_address", old=case.new_address, new=new_address,
                     detail="New address traced (work log)", meta={"via": "work_log"})
        case.new_address = new_address
        changed.append(f"📍 New address {new_address}")
    if changed:
        case.new_contact_by = user.name
        case.new_contact_at = datetime.now(timezone.utc)
    # Planned next step → the case comes due in the caller's queue that day.
    if nad and next_action in (None, "call", "message"):
        case.follow_up_date = nad

    audit.record(db, user, "work_log", case, detail=f"{kind_label(kind)} — {entry_text(w)}"[:500],
                 meta={"via": "work_log", "kind": kind})
    audit.stamp_case(case, user)

    from .notifications import notify_case_change
    if changed:
        notify_case_change(db, case, user, " · ".join(changed) + (f"\n{remark}" if remark else ""), ntype="contact_update")
    elif kind == "needs_help":
        notify_case_change(db, case, user, f"🆘 Needs help: {remark}", ntype="case_update")
    try:
        from .. import presence
        presence.touch(db, user.id)
    except Exception:
        pass
    db.commit()
    db.refresh(w)
    try:
        from .realtime import notify_data_changed
        notify_data_changed(case.bank, case.product)
    except Exception:
        pass
    return {"ok": True, "entry": entry_out(w), "contact_updated": bool(changed),
            "case": {"new_phone": case.new_phone, "new_address": case.new_address,
                     "new_contact_by": case.new_contact_by,
                     "new_contact_at": case.new_contact_at.isoformat() if case.new_contact_at else None,
                     "follow_up_date": case.follow_up_date.isoformat() if case.follow_up_date else None}}
