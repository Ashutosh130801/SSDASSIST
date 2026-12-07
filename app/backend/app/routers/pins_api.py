"""📍 Better map pins: FOS picks the place in Google Maps and shares it to the app, the phone's own
geocoder improves weak pins daily, and team leads approve pin changes that replace a precise-looking
pin. Weak pins (area / pincode / city / none) are replaced straight away."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import audit, models, pins
from ..database import get_db
from ..deps import get_current_user

router = APIRouter(tags=["pins"])
APPROVER_ROLES = ("admin", "headoffice", "manager", "teamlead", "techsupport")
MAX_PHONE_JUMP_M = 25000          # a phone-geocoder hit further than this from the old pin is ignored


def _case_rw(db, user, case_id):
    from .cases import _case_for_read
    try:
        case, ro = _case_for_read(db, user, case_id)
    except HTTPException:
        c = db.query(models.Case).filter(models.Case.id == case_id, models.Case.removed.isnot(True)).first()
        if c and user.role == "fos" and c.joint_fos_id == user.id:
            return c
        raise
    if ro:
        raise HTTPException(403, "This case is read-only for you.")
    return case


def _leads_for_case(db, case) -> set[int]:
    ids = set()
    name = (case.team_lead or "").strip().lower()
    if name:
        for l in db.query(models.User).filter(models.User.is_active.is_(True), or_(
                models.User.role == "teamlead", models.User.also_team_lead.is_(True))).all():
            if name in {(l.name or "").strip().lower(), (l.emp_code or "").strip().lower(),
                        (getattr(l, "tl_emp_code", None) or "").strip().lower()}:
                ids.add(l.id)
    for fid in (case.assigned_fos_id, case.joint_fos_id):
        if fid:
            u = db.get(models.User, fid)
            if u and u.team_lead_id:
                ids.add(u.team_lead_id)
    return ids


def create_request(db, case, slot, lat, lng, source, user, visit_id=None, label=None) -> models.PinChangeRequest:
    """Queue a pin change for team-lead approval (one pending request per case+slot — newest wins)."""
    olat, olng, oprec = pins.slot_state(case, slot)
    dist = pins.haversine_m(olat, olng, lat, lng) if olat is not None and olng is not None else None
    for old in db.query(models.PinChangeRequest).filter_by(case_id=case.id, slot=str(slot), status="pending").all():
        old.status, old.note, old.decided_at = "rejected", "Replaced by a newer request", datetime.now(timezone.utc)
    r = models.PinChangeRequest(case_id=case.id, slot=str(slot), source=source, lat=lat, lng=lng, label=label,
                                old_lat=olat, old_lng=olng, old_precision=oprec, distance_m=dist,
                                visit_id=visit_id, requested_by=user.id)
    db.add(r)
    db.flush()
    from .notifications import push
    who = f"{user.name}" + (f" ({user.emp_code})" if user.emp_code else "")
    cust = case.customer_name or case.account_no or f"Case #{case.id}"
    body = (f"{who} says Address {slot} of {cust} is at a different place"
            + (f" ({int(dist)} m from the current pin)" if dist else "") + ". Approve or reject in 📍 Pin approvals.")
    for lid in _leads_for_case(db, case):
        if lid != user.id:
            push(db, lid, "📍 Pin change to approve", body, case_id=case.id, ntype="pin_request", by_name=user.name)
    audit.record(db, user, "pin_request", case, detail=f"Pin change requested for Address {slot} ({source})"
                 + (f", {int(dist)} m from current pin" if dist else ""), meta={"request_id": r.id})
    return r


# ── 1) FOS shares a place from Google Maps ─────────────────────────────────────────────────────────
@router.post("/api/pins/from-maps/{case_id}")
def pin_from_maps(case_id: int, body: dict = Body(...), db: Session = Depends(get_db),
                  user: models.User = Depends(get_current_user)):
    case = _case_rw(db, user, case_id)
    slot = str(body.get("slot") or "1")
    if slot not in ("1", "2", "3"):
        raise HTTPException(400, "Pick Address 1, 2 or 3")
    if body.get("lat") is not None and body.get("lng") is not None:
        lat, lng, label = float(body["lat"]), float(body["lng"]), (body.get("label") or None)
    else:
        got = pins.resolve_maps_text(body.get("text") or "")
        if not got:
            raise HTTPException(422, "Couldn't read a location from that share. In Google Maps, tap the exact "
                                     "spot (drop a pin), then Share → RecoverIQ again.")
        lat, lng, label = got
    if not (6 <= lat <= 37.5 and 68 <= lng <= 97.5):
        raise HTTPException(422, "That location isn't in India — please pick the place again.")
    olat, olng, oprec = pins.slot_state(case, slot)
    dist = pins.haversine_m(olat, olng, lat, lng) if olat is not None else None
    if oprec in ("field", "fos") or not pins.is_weak(oprec):
        r = create_request(db, case, slot, lat, lng, "maps", user, label=label)
        db.commit()
        return {"applied": False, "pending": True, "request_id": r.id, "lat": lat, "lng": lng, "label": label,
                "distance_m": dist, "message": "The current pin looked exact, so your team lead will approve the change."}
    pins.apply_pin(case, slot, lat, lng, "fos")
    audit.record(db, user, "pin_set", case, field=f"pin{slot}", old=f"{olat},{olng}" if olat is not None else None,
                 new=f"{lat:.6f},{lng:.6f}", detail=f"Address {slot} pinned from Google Maps by FOS"
                 + (f" (was {pins.LABEL.get(oprec, oprec)})" if oprec else "") + (f" — {label}" if label else ""))
    audit.stamp_case(case, user)
    db.commit()
    return {"applied": True, "pending": False, "lat": lat, "lng": lng, "label": label, "distance_m": dist,
            "message": "Pin updated — Navigate now goes to this place."}


# ── 2) On-phone geocoder: candidates + results ───────────────────────────────────────────────────
@router.get("/api/pins/candidates")
def pin_candidates(limit: int = 60, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """The FOS's own current cases whose pin is weak or missing (and not tried on a phone this week)."""
    if user.role != "fos":
        return {"items": []}
    from .cases import _scope
    since = datetime.now(timezone.utc) - timedelta(days=7)
    q = _scope(db.query(models.Case), user).filter(or_(models.Case.phone_geo_at.is_(None), models.Case.phone_geo_at < since))
    items = []
    for c in q.limit(400).all():
        for slot in ("1", "2", "3"):
            addr, pin = pins.slot_text(c, slot)
            if not (addr or pin):
                continue
            _, _, prec = pins.slot_state(c, slot)
            if pins.is_weak(prec):
                items.append({"case_id": c.id, "slot": slot, "address": addr, "pincode": pin, "precision": prec})
        if len(items) >= limit:
            break
    return {"items": items[:limit]}


@router.post("/api/pins/suggest")
def pin_suggest(body: dict = Body(...), db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Results of the phone's geocoder: [{case_id, slot, lat, lng, precision, postal}] (lat null = not
    found). A result replaces the pin only if it is MORE precise, in the same pincode, and plausible."""
    from .cases import _scope
    rows = body.get("items") or []
    ids = {int(r["case_id"]) for r in rows if r.get("case_id")}
    cases = {c.id: c for c in _scope(db.query(models.Case), user).filter(models.Case.id.in_(ids or [-1])).all()}
    now = datetime.now(timezone.utc)
    applied = 0
    for r in rows[:200]:
        c = cases.get(int(r.get("case_id") or 0))
        if not c:
            continue
        c.phone_geo_at = now
        slot = str(r.get("slot") or "1")
        if r.get("lat") is None or r.get("lng") is None:
            continue
        lat, lng = float(r["lat"]), float(r["lng"])
        prec = r.get("precision") if r.get("precision") in ("street", "locality", "pincode", "city") else "locality"
        olat, olng, oprec = pins.slot_state(c, slot)
        if not pins.is_weak(oprec) or pins.RANK.get(prec, 0) <= pins.RANK.get(oprec or "none", 0):
            continue
        _, want_pin = pins.slot_text(c, slot)
        if want_pin and r.get("postal") and str(r["postal"]).strip() != str(want_pin).strip():
            continue
        if olat is not None and pins.haversine_m(olat, olng, lat, lng) > MAX_PHONE_JUMP_M:
            continue
        pins.apply_pin(c, slot, lat, lng, "phone", prec)
        applied += 1
    db.commit()
    return {"applied": applied, "received": len(rows)}


# ── 3) Team-lead approval queue ──────────────────────────────────────────────────────────────────
def _visible(db, user, rows):
    if user.role in ("admin", "headoffice", "techsupport", "it_support_view"):
        return rows
    if user.role == "manager":
        return [r for r in rows if r[1].branch == user.branch]
    if user.role == "teamlead" or getattr(user, "also_team_lead", False):
        return [r for r in rows if user.id in _leads_for_case(db, r[1])]
    raise HTTPException(403, "Pin approvals are for team leads and managers")


@router.get("/api/pin-requests")
def list_requests(status: str = "pending", db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    q = db.query(models.PinChangeRequest, models.Case).join(models.Case, models.Case.id == models.PinChangeRequest.case_id)
    if status in ("pending", "approved", "rejected"):
        q = q.filter(models.PinChangeRequest.status == status)
    rows = _visible(db, user, q.order_by(models.PinChangeRequest.created_at.desc()).limit(500).all())
    ppl = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(
        {r.requested_by for r, _ in rows} | {r.decided_by for r, _ in rows if r.decided_by} or {-1})).all()}
    out = []
    for r, c in rows:
        addr, pin = pins.slot_text(c, r.slot)
        by = ppl.get(r.requested_by)
        out.append({"id": r.id, "case_id": c.id, "customer": c.customer_name, "account": c.account_no,
                    "bank": c.bank, "product": c.product, "slot": r.slot, "address": addr, "pincode": pin,
                    "source": r.source, "label": r.label, "lat": r.lat, "lng": r.lng,
                    "old_lat": r.old_lat, "old_lng": r.old_lng, "old_precision": r.old_precision,
                    "old_label": pins.LABEL.get(r.old_precision, r.old_precision),
                    "distance_m": round(r.distance_m) if r.distance_m is not None else None,
                    "by": by.name if by else "—", "by_code": by.emp_code if by else None,
                    "at": r.created_at.isoformat() if r.created_at else None, "status": r.status,
                    "decided_by": ppl[r.decided_by].name if r.decided_by in ppl else None, "note": r.note})
    return {"rows": out, "pending": sum(1 for x in out if x["status"] == "pending")}


@router.get("/api/pin-requests/count")
def count_requests(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    try:
        return {"pending": list_requests("pending", db, user)["pending"]}
    except HTTPException:
        return {"pending": 0}


@router.post("/api/pin-requests/{rid}/decide")
def decide(rid: int, body: dict = Body(...), db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    r = db.get(models.PinChangeRequest, rid)
    if not r:
        raise HTTPException(404, "Request not found")
    case = db.get(models.Case, r.case_id)
    if not _visible(db, user, [(r, case)]):
        raise HTTPException(403, "Not one of your team's cases")
    if r.status != "pending":
        raise HTTPException(409, f"Already {r.status}")
    approve = bool(body.get("approve"))
    r.status = "approved" if approve else "rejected"
    r.decided_by, r.decided_at = user.id, datetime.now(timezone.utc)
    r.note = (body.get("note") or "").strip()[:300] or None
    if approve:
        pins.apply_pin(case, r.slot, r.lat, r.lng, "field" if r.source == "visit" else "fos")
        audit.record(db, user, "pin_set", case, field=f"pin{r.slot}",
                     old=f"{r.old_lat},{r.old_lng}" if r.old_lat is not None else None, new=f"{r.lat:.6f},{r.lng:.6f}",
                     detail=f"Approved pin change for Address {r.slot} ({r.source})")
        audit.stamp_case(case, user)
    from .notifications import push
    push(db, r.requested_by, "📍 Pin change " + ("approved" if approve else "rejected"),
         f"Address {r.slot} of {case.customer_name or case.account_no}: " + ("Navigate now uses your location."
                                                                           if approve else (r.note or "kept the old pin.")),
         case_id=case.id, ntype="pin_request", by_name=user.name)
    db.commit()
    return {"ok": True, "status": r.status}
