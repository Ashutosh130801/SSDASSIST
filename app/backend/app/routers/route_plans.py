"""🗺️ Daily route plan API — FOS (own plan) and team leads / managers / HO / admin (review + report)."""
from __future__ import annotations

import io
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from .. import audit, models, route_plan as rp
from ..database import get_db
from ..deps import get_current_user

router = APIRouter(prefix="/api/route-plan", tags=["route-plan"])


def _day(s: str | None) -> date:
    if not s:
        return rp.today()
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        raise HTTPException(400, "Bad date")


def _fos(user):
    if user.role != "fos":
        raise HTTPException(403, "Route plans are for field officers")
    return user


def _here(body):
    try:
        if body.get("lat") is not None and body.get("lng") is not None:
            return float(body["lat"]), float(body["lng"])
    except (TypeError, ValueError):
        pass
    return None


def _own_case(db, user, case_id):
    ids = {c.id for c in rp.candidates(db, user)}
    if int(case_id) not in ids:
        raise HTTPException(404, "That case isn't one of your open cases")
    return int(case_id)


def _mine(db, user, d, plan=None):
    out = rp.plan_out(db, user, d, plan, nearby_counts=True)
    out["no_location"] = rp.no_location(db, user)
    return out


# ── FOS ─────────────────────────────────────────────────────────────────────────────────────────
@router.get("/me")
def my_plan(day: str | None = None, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _fos(user)
    return _mine(db, user, _day(day))


@router.get("/route")
def road_route(from_lat: float, from_lng: float, case_id: int | None = None, to_lat: float | None = None,
               to_lng: float | None = None, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """🧭 Road route + spoken-style turn steps from here to a case pin (self-hosted OSRM, or a straight
    line when OSRM isn't set up)."""
    from .. import routing
    if case_id:
        c = db.get(models.Case, case_id)
        if not c or c.latitude is None:
            raise HTTPException(404, "That case has no map pin")
        if user.role == "fos" and case_id not in {x.id for x in rp.candidates(db, user)} and c.assigned_fos_id != user.id:
            raise HTTPException(404, "Not one of your cases")
        to_lat, to_lng = c.latitude, c.longitude
    if to_lat is None or to_lng is None:
        raise HTTPException(400, "Destination needed")
    return routing.route(from_lat, from_lng, to_lat, to_lng, db=db)


@router.get("/osrm-check")
def osrm_check(url: str | None = None, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Admin: test the road-routing server (the URL typed in Services, or the saved one)."""
    if user.role not in ("admin", "techsupport") and not __import__("app.perms", fromlist=["x"]).has_perm(user, "services"):
        raise HTTPException(403, "Admin only")
    from .. import routing
    return {**routing.check(url if url is not None else routing.osrm_url(db)), "url": url if url is not None else routing.osrm_url(db)}


@router.post("/me/heading")
def heading(body: dict = Body(...), db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """The FOS started (or updated / stopped) in-app navigation to a case — shown live to supervisors."""
    _fos(user)
    from .. import routing
    cid = body.get("case_id")
    if not cid:
        user.heading_case_id, user.heading_at, user.heading_info = None, None, None
        db.commit()
        return {"ok": True}
    user.heading_case_id = int(cid)
    user.heading_at = datetime.now(timezone.utc)
    user.heading_info = {"distance_m": body.get("distance_m"), "duration_s": body.get("duration_s"),
                         "route": routing.simplify(body.get("route") or [], 120), "source": body.get("source")}
    db.commit()
    return {"ok": True}


@router.get("/me/nearby")
def my_nearby(lat: float | None = None, lng: float | None = None, case_id: int | None = None, radius_km: float = rp.NEARBY_KM,
              db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Other open cases near a stop (case_id) or near where I am (lat/lng) that aren't in today's plan."""
    _fos(user)
    if case_id:
        c = db.get(models.Case, case_id)
        if not c or c.latitude is None:
            raise HTTPException(404, "That case has no map pin")
        lat, lng = c.latitude, c.longitude
    if lat is None or lng is None:
        raise HTTPException(400, "Location needed")
    r = max(0.3, min(float(radius_km), 5.0))
    return {"items": rp.nearby(db, user, lat, lng, radius_km=r), "radius_km": r}


@router.post("/me/start")
def set_start(body: dict = Body(...), db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _fos(user)
    lat, lng = body.get("lat"), body.get("lng")
    if body.get("text"):
        from .. import pins
        got = pins.resolve_maps_text(body["text"])
        if not got:
            raise HTTPException(422, "Couldn't read a location from that. Share the place from Google Maps again.")
        lat, lng = got[0], got[1]
        body.setdefault("label", got[2])
    if lat is None or lng is None:
        raise HTTPException(400, "Location needed")
    lat, lng = float(lat), float(lng)
    if not (6 <= lat <= 37.5 and 68 <= lng <= 97.5):
        raise HTTPException(422, "That location isn't in India")
    user.home_lat, user.home_lng = lat, lng
    user.home_label = (body.get("label") or "Home / start")[:120]
    plan = rp.get_plan(db, user.id, rp.today())
    if plan and not any(s.visited_at for s in db.query(models.RoutePlanStop).filter_by(plan_id=plan.id).all()):
        plan.start_lat, plan.start_lng, plan.start_label = lat, lng, user.home_label
        rp.reorder(db, plan)
    db.commit()
    return {"ok": True, "home": {"lat": lat, "lng": lng, "label": user.home_label}}


@router.post("/me/generate")
def generate(body: dict = Body(default={}), db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Make / rebuild the plan for a day (today or tomorrow). Keeps visited, added and TL-pushed stops."""
    _fos(user)
    d = _day(body.get("day"))
    if d < rp.today() or d > rp.today() + timedelta(days=1):
        raise HTTPException(400, "You can plan today or tomorrow")
    first = body.get("first_case_id")
    if first:
        _own_case(db, user, first)
    existing = rp.get_plan(db, user.id, d)
    if existing:                                           # rebuilding = fresh order, forget hand placements
        for s in db.query(models.RoutePlanStop).filter_by(plan_id=existing.id).all():
            s.pinned_pos = None
    plan = rp.build(db, user, d, first_case_id=int(first) if first else (0 if body.get("clear_first") else None),
                    size=body.get("size"), here=_here(body) if d == rp.today() else None)
    db.commit()
    return _mine(db, user, d, plan)


@router.post("/me/stops")
def add(body: dict = Body(...), db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Add any of my cases to the plan — no limit on how many."""
    _fos(user)
    d = _day(body.get("day"))
    cid = _own_case(db, user, body.get("case_id"))
    plan = rp.get_plan(db, user.id, d) or rp.build(db, user, d)
    rp.add_stop(db, plan, cid, user, "added", here=_here(body))
    db.commit()
    return _mine(db, user, d, plan)


@router.post("/me/stops/{stop_id}/remove")
def remove(stop_id: int, body: dict = Body(default={}), db: Session = Depends(get_db),
           user: models.User = Depends(get_current_user)):
    _fos(user)
    s = db.get(models.RoutePlanStop, stop_id)
    plan = db.get(models.RoutePlan, s.plan_id) if s else None
    if not s or not plan or plan.user_id != user.id:
        raise HTTPException(404, "Stop not found")
    if s.visited_at:
        raise HTTPException(400, "Already visited")
    reason = (body.get("reason") or "").strip()
    if s.required and not reason:
        raise HTTPException(400, "This stop is required (PTP / high POS-STAB-NORM / long-unvisited / team lead) — give a reason to remove it.")
    s.removed, s.remove_reason = True, reason[:200] or None
    rp.reorder(db, plan)
    db.commit()
    return _mine(db, user, plan.day, plan)


@router.post("/me/reorder")
def reorder(body: dict = Body(...), db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """{stop_ids: [...top→bottom], moved_stop_id} — the moved stop is PINNED at its new place and the rest
    of the route is re-optimised around it (and around stops moved earlier).
    {optimize: true, lat, lng} — re-optimise the rest from where I am (hand-placed stops stay put);
    add clear_pins: true to forget all hand placements."""
    _fos(user)
    d = _day(body.get("day"))
    plan = rp.get_plan(db, user.id, d)
    if not plan:
        raise HTTPException(404, "No plan for that day")
    stops = {s.id: s for s in db.query(models.RoutePlanStop).filter_by(plan_id=plan.id).all()}
    if body.get("clear_pins"):
        for s in stops.values():
            s.pinned_pos = None
    if body.get("optimize"):
        rp.reorder(db, plan, _here(body))
    else:
        ids = [int(x) for x in body.get("stop_ids") or []]
        moved = int(body.get("moved_stop_id") or 0) or None
        done = [s for s in stops.values() if s.visited_at]
        if moved and moved in stops and moved in ids:
            # position counted over all live stops: visited ones first, then the open ones in the given order
            stops[moved].pinned_pos = len(done) + ids.index(moved) + 1
            # a neighbour it was swapped with keeps its own pin only if it had one
        elif ids:
            for pos, sid in enumerate(ids, start=len(done) + 1):     # whole list sent → keep exactly that order
                if sid in stops and not stops[sid].visited_at:
                    stops[sid].pinned_pos = pos
        rp.reorder(db, plan)
    db.commit()
    return _mine(db, user, d, plan)


# ── Team lead / manager / HO / admin ───────────────────────────────────────────────────────────
def _visible_fos(db, user):
    from .field_alerts import _visible_fos as vf, _field_users
    vis = vf(db, user)
    users = _field_users(db)
    return [u for u in users if vis is None or u.id in vis]


def _one(db, user, uid) -> models.User:
    u = next((x for x in _visible_fos(db, user) if x.id == uid), None)
    if not u:
        raise HTTPException(404, "Not one of your field officers")
    return u


@router.get("/team")
def team(day: str | None = None, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    d = _day(day)
    rows = []
    for u in sorted(_visible_fos(db, user), key=lambda x: x.name or ""):
        o = rp.plan_out(db, u, d)
        s = o["summary"]
        status = "no_plan" if not o["has_plan"] else ("good" if (s["done_pct"] or 0) >= 70 and s["ptp_done"] >= s["ptp_total"] else "review")
        if not o["has_plan"] and s["off_plan"] == 0 and d < rp.today():
            status = "no_plan"
        rows.append({"user_id": u.id, "name": u.name, "emp_code": u.emp_code, "branch": u.branch,
                     "has_plan": o["has_plan"], "auto": o["auto"], **s, "status": status,
                     "reviewed": bool(o["review"] and o["review"]["at"]), "size": o["size"]})
    agg = {"fos": len(rows), "planned": sum(r["planned"] for r in rows), "visited": sum(r["visited"] for r in rows),
           "ptp_total": sum(r["ptp_total"] for r in rows), "ptp_done": sum(r["ptp_done"] for r in rows),
           "off_plan": sum(r["off_plan"] for r in rows), "no_plan": sum(1 for r in rows if not r["has_plan"])}
    agg["done_pct"] = round(agg["visited"] / agg["planned"] * 100) if agg["planned"] else None
    return {"day": d.isoformat(), "rows": rows, "summary": agg}


@router.get("/team/{uid}")
def team_one(uid: int, day: str | None = None, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    u = _one(db, user, uid)
    out = rp.plan_out(db, u, _day(day), with_route=True)
    out["fos"] = {"id": u.id, "name": u.name, "emp_code": u.emp_code, "phone": getattr(u, "phone", None)}
    if out["review"] and out["review"]["by"]:
        r = db.get(models.User, out["review"]["by"])
        out["review"]["by_name"] = r.name if r else None
    return out


@router.post("/team/{uid}/review")
def review(uid: int, body: dict = Body(default={}), day: str | None = None, db: Session = Depends(get_db),
           user: models.User = Depends(get_current_user)):
    u = _one(db, user, uid)
    plan = rp.get_plan(db, u.id, _day(day))
    if not plan:
        raise HTTPException(404, "No plan that day")
    plan.reviewed_by, plan.reviewed_at = user.id, datetime.now(timezone.utc)
    plan.review_note = (body.get("note") or "").strip()[:500] or None
    if plan.review_note:
        from .notifications import push
        push(db, u.id, "🗺️ Your route plan was reviewed", f"{plan.day.strftime('%d %b')}: {plan.review_note}",
             ntype="route_plan", by_name=user.name)
    db.commit()
    return {"ok": True}


@router.post("/team/{uid}/push")
def push_case(uid: int, body: dict = Body(...), db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Team lead puts a case into a FOS's plan (today or tomorrow) — required stop."""
    u = _one(db, user, uid)
    d = _day(body.get("day"))
    cid = _own_case(db, u, body.get("case_id"))
    plan = rp.get_plan(db, u.id, d) or rp.build(db, u, d)
    rp.add_stop(db, plan, cid, user, "tl_push")
    c = db.get(models.Case, cid)
    from .notifications import push
    push(db, u.id, "🗺️ Case added to your plan", f"{user.name} added {c.customer_name or c.account_no} to your "
         f"{'today' if d == rp.today() else d.strftime('%d %b')} plan.", case_id=cid, ntype="route_plan", by_name=user.name)
    audit.record(db, user, "plan_push", c, detail=f"Added to {u.name}'s route plan for {d.isoformat()}")
    db.commit()
    return {"ok": True}


@router.put("/team/{uid}/size")
def set_size(uid: int, body: dict = Body(...), db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    u = _one(db, user, uid)
    n = int(body.get("size") or rp.DEFAULT_SIZE)
    if not 3 <= n <= 40:
        raise HTTPException(400, "Between 3 and 40 stops")
    u.plan_size = n
    db.commit()
    return {"ok": True, "size": n}


@router.get("/team/{uid}/cases")
def fos_cases(uid: int, q: str = "", db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """The FOS's open cases — for the team lead's 'add to plan' picker."""
    u = _one(db, user, uid)
    ql = q.strip().lower()
    out = []
    for c in rp.candidates(db, u):
        hay = f"{c.customer_name or ''} {c.account_no or ''} {c.address or ''}".lower()
        if ql and ql not in hay:
            continue
        out.append({"case_id": c.id, "customer": c.customer_name, "account": c.account_no, "bank": c.bank,
                    "pending": float(c.pending_amount or 0), "located": c.latitude is not None,
                    "ptp": rp.is_ptp_due(c, rp.today())})
        if len(out) >= 50:
            break
    return {"items": out}


@router.get("/team-export.xlsx")
def export(day_from: str | None = None, day_to: str | None = None, uid: int | None = None,
           db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    a, b = _day(day_from), _day(day_to or day_from)
    if b < a:
        a, b = b, a
    if (b - a).days > 31:
        raise HTTPException(400, "Pick at most 31 days")
    people = _visible_fos(db, user)
    if uid:
        people = [p for p in people if p.id == uid]
    wb = Workbook()
    ws = wb.active; ws.title = "Summary"
    head = ["Date", "FOS", "Emp code", "Branch", "Plan made", "Planned", "Visited", "Done %", "Missed", "Removed",
            "PTP due", "PTP visited", "Off-plan visits", "Total visits", "Planned km", "Actual km", "Reviewed", "Review note"]
    ws.append(head)
    fill = PatternFill("solid", fgColor="1D4ED8")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = fill
    st = wb.create_sheet("Stops")
    st.append(["Date", "FOS", "#", "Customer", "Account", "Bank", "Pending", "POS", "STAB", "NORM", "Why in plan", "PTP", "Status",
               "Visited at", "Removed reason", "Pin", "Map"])
    for c in st[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = fill
    off = wb.create_sheet("Off-plan visits")
    off.append(["Date", "FOS", "Customer", "Account", "Bank", "Disposition", "Paid", "Amount", "Time"])
    for c in off[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = fill
    WHY = {"first": "Chosen first", "ptp": "PTP due", "high_pos": "High POS", "high_stab": "High STAB", "high_norm": "High NORM", "overdue": "Not visited 7+ days", "carry": "Missed yesterday",
           "nearby": "Nearby", "added": "Added by FOS", "tl_push": "Added by team lead"}
    d = a
    while d <= b:
        for u in sorted(people, key=lambda x: x.name or ""):
            o = rp.plan_out(db, u, d, with_route=True)
            s = o["summary"]
            if not o["has_plan"] and not s["off_plan"]:
                continue
            ws.append([d.isoformat(), u.name, u.emp_code, u.branch, "Auto" if o["auto"] else ("Yes" if o["has_plan"] else "No"),
                       s["planned"], s["visited"], s["done_pct"], s["missed"], s["removed"], s["ptp_total"], s["ptp_done"],
                       s["off_plan"], s["total_visits"], s["plan_km"], s.get("actual_km"),
                       "Yes" if o["review"] and o["review"]["at"] else "", (o["review"] or {}).get("note")])
            for x in o["stops"]:
                st.append([d.isoformat(), u.name, x["seq"], x["customer"], x["account"], x["bank"], x["pending"], x["pos"], x["stab"], x["norm"],
                           WHY.get(x["reason"], x["reason"]), "Yes" if x["ptp"] else "", x["status"],
                           (datetime.fromisoformat(x["visited_at"]).astimezone(rp.IST).strftime("%H:%M") if x["visited_at"] else ""),
                           x["remove_reason"] or "", x["pin_label"],
                           f"https://maps.google.com/?q={x['lat']},{x['lng']}" if x["lat"] is not None else ""])
            for v in o["off_plan"]:
                off.append([d.isoformat(), u.name, v["customer"], v["account"], v["bank"], v["disposition"],
                            "Yes" if v["paid"] else "", v["amount"],
                            datetime.fromisoformat(v["at"]).astimezone(rp.IST).strftime("%H:%M")])
        d += timedelta(days=1)
    for sh, widths in ((ws, [11, 22, 10, 14, 9, 8, 8, 8, 8, 8, 8, 10, 12, 10, 10, 10, 9, 30]),
                       (st, [11, 22, 4, 24, 16, 10, 10, 12, 10, 10, 18, 5, 9, 9, 24, 16, 40]),
                       (off, [11, 22, 24, 16, 10, 14, 6, 10, 7])):
        for i, w in enumerate(widths, 1):
            sh.column_dimensions[sh.cell(row=1, column=i).column_letter].width = w
        sh.freeze_panes = "A2"
    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    fn = f"Route_plans_{a.isoformat()}" + (f"_to_{b.isoformat()}" if b != a else "") + ".xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{fn}"'})
