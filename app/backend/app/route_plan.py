"""🗺️ Daily route plans for field officers.

A plan = ~10 of the FOS's own cases for one day, in an efficient order from their start point:
  1. the case the FOS chose to visit first — or else the stop nearest to the start point,
  2. PTPs due today / overdue and high POS / STAB / NORM cases — always INCLUDED, but placed wherever
     they fit the most efficient route (the FOS can move them up by hand),
  3. up to 3 long-unvisited cases (7+ days / never) — required, removal needs a reason,
  4. stops the FOS or team lead added, and yesterday's missed stops (boosted),
  5. filled with the nearest worthwhile cases around the start / first case.
Order = nearest-neighbour + 2-opt on straight-line distance (free, works well inside a city).
The FOS can add any number of extra stops, remove (with a reason), reorder, re-optimise from where
they are; visits outside the plan are allowed and reported as "off-plan".
"""
from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, or_

from . import models, pins

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_SIZE = 10
OVERDUE_DAYS = 7
MAX_OVERDUE_REQUIRED = 3
HIGH_POS_SHARE = 0.20           # top 20% of the FOS's open book by POS / STAB / NORM = "high value"
MAX_HIGH_POS_REQUIRED = 4       # up to 4 high-value cases (nearest to the route) forced in right after PTPs
HIGH_KINDS = (("high_pos", "POS"), ("high_stab", "STAB"), ("high_norm", "NORM"))
NEARBY_KM = 1.0                 # "other cases near this stop" radius
RECENT_SKIP_DAYS = 2            # visited in the last 2 days → not suggested (unless PTP / carried)
ROAD_FACTOR = 1.3               # straight line → rough road distance
SPEED_KMH = 18                  # city two-wheeler average incl. stops at signals
MIN_PER_STOP = 20
REMOVE_REASONS = ["Customer not available / door locked", "Address not found", "Customer shifted",
                  "Ran out of time", "Already paid", "Team lead asked", "Other"]


def today() -> date:
    return datetime.now(IST).date()


def km(a_lat, a_lng, b_lat, b_lng) -> float:
    return pins.haversine_m(a_lat, a_lng, b_lat, b_lng) / 1000.0


def _aware(dt):
    return None if dt is None else (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc))


def _day_start(d: date) -> datetime:
    return datetime.combine(d, time(0, 0), tzinfo=IST).astimezone(timezone.utc)


def pos_of(c) -> float:
    """Principal outstanding (POS); falls back to total outstanding / ENR when the file has no POS."""
    for v in (c.principal_outstanding, c.total_outstanding, c.enr, c.pending_amount):
        if v:
            return float(v)
    return 0.0


def stab_of(c) -> float:
    return float(c.stab_amount or 0)


def norm_of(c) -> float:
    return float(c.norm_amount or 0)


VALUE_OF = {"high_pos": pos_of, "high_stab": stab_of, "high_norm": norm_of}


def high_pos_cut(cases, fn=None) -> float:
    """POS at/above which a case counts as 'high POS' (top 20%). Always above the smallest POS, so a
    book where every case has the same POS has no 'high' cases."""
    fn = fn or pos_of
    vals = sorted((fn(c) for c in cases if fn(c) > 0), reverse=True)
    if not vals:
        return float("inf")
    n_all = len(cases)
    cut = vals[max(0, int(n_all * HIGH_POS_SHARE) - 1)] if len(vals) > int(n_all * HIGH_POS_SHARE) else vals[-1]
    if cut <= vals[-1] and len(vals) > n_all * HIGH_POS_SHARE:
        higher = [v for v in vals if v > vals[-1]]
        return min(higher) if higher else float("inf")
    return cut


def is_ptp_due(c, day: date) -> bool:
    return "PTP" in (c.disposition or "").upper() and c.follow_up_date is not None and c.follow_up_date <= day


# ── who / what can be planned ───────────────────────────────────────────────────────────────────
def candidates(db, user) -> list:
    """The FOS's open, unpaid, unlocked cases this month (own + joint)."""
    from .routers.cases import _scope, _case_closed, _current_period
    own = _scope(db.query(models.Case), user).all()
    joint = db.query(models.Case).filter(models.Case.joint_fos_id == user.id, models.Case.removed.isnot(True),
                                         or_(models.Case.period.is_(None), models.Case.period == _current_period())).all()
    seen, out = set(), []
    for c in own + joint:
        if c.id in seen:
            continue
        seen.add(c.id)
        if (c.paid_status or "").upper() == "PAID" or c.escalated or _case_closed(c):
            continue
        out.append(c)
    return out


def _last_visits(db, case_ids) -> dict:
    if not case_ids:
        return {}
    return {cid: _aware(at) for cid, at in db.query(models.Visit.case_id, func.max(models.Visit.created_at))
            .filter(models.Visit.case_id.in_(case_ids)).group_by(models.Visit.case_id).all()}


def start_point(db, user, day: date):
    """Home / start location → today's check-in → latest GPS ping today → None."""
    if user.home_lat is not None and user.home_lng is not None:
        return user.home_lat, user.home_lng, user.home_label or "Home / start"
    a = db.query(models.Attendance).filter_by(user_id=user.id, date=day).first()
    if a and a.check_in_lat is not None:
        return a.check_in_lat, a.check_in_lng, "Check-in location"
    p = (db.query(models.LocationPing).filter(models.LocationPing.officer_id == user.id,
                                             models.LocationPing.created_at >= _day_start(day))
         .order_by(models.LocationPing.created_at.desc()).first())
    if p:
        return p.latitude, p.longitude, "Current location"
    return None, None, None


# ── ordering ────────────────────────────────────────────────────────────────────────────────────
def _nn(start, items):
    """Nearest-neighbour order of items [(key, lat, lng)] from start (lat, lng) or None."""
    rest, out, cur = list(items), [], start
    while rest:
        if cur is None:
            nxt = rest[0]
        else:
            nxt = min(rest, key=lambda it: km(cur[0], cur[1], it[1], it[2]))
        rest.remove(nxt)
        out.append(nxt)
        cur = (nxt[1], nxt[2])
    return out


def _path_len(start, seq):
    pts = ([start] if start else []) + [(it[1], it[2]) for it in seq]
    return sum(km(*pts[i - 1], *pts[i]) for i in range(1, len(pts)))


def _two_opt(start, seq):
    """Improve an open path (start → seq...) by reversing segments while it gets shorter."""
    best = list(seq)
    n = len(best)
    if n < 3:
        return best
    best_len = _path_len(start, best)
    improved, loops = True, 0
    while improved and loops < 30:
        improved, loops = False, loops + 1
        for i in range(0, n - 1):
            for j in range(i + 1, n):
                cand = best[:i] + best[i:j + 1][::-1] + best[j + 1:]
                L = _path_len(start, cand)
                if L + 1e-9 < best_len:
                    best, best_len, improved = cand, L, True
    return best


def order_stops(start, first, priority_groups, rest):
    """first → each priority group in turn (PTPs, then high POS; efficient inside a group) → the rest
    (efficient). Each item is (key, lat, lng)."""
    out, cur = [], start
    if first:
        out.append(first)
        cur = (first[1], first[2])
    for grp in priority_groups:
        g = _nn(cur, grp)
        out += g
        if g:
            cur = (g[-1][1], g[-1][2])
    return out + _two_opt(cur, _nn(cur, rest))


def _path_len_to(start, seq, end):
    return _path_len(start, seq) + (km(seq[-1][1], seq[-1][2], end[0], end[1]) if seq and end else
                                    (km(start[0], start[1], end[0], end[1]) if start and end and not seq else 0))


def _two_opt_to(start, seq, end):
    """2-opt for a path whose start AND end are fixed (the hand-placed stops on either side)."""
    best = list(seq)
    n = len(best)
    if n < 2 or end is None:
        return _two_opt(start, best)
    best_len = _path_len_to(start, best, end)
    improved, loops = True, 0
    while improved and loops < 30:
        improved, loops = False, loops + 1
        for i in range(0, n - 1):
            for j in range(i + 1, n):
                cand = best[:i] + best[i:j + 1][::-1] + best[j + 1:]
                L = _path_len_to(start, cand, end)
                if L + 1e-9 < best_len:
                    best, best_len, improved = cand, L, True
    return best


def order_with_pins(start, slots, fixed, free):
    """Fill `slots` (ordered positions) where `fixed` = {slot: item} are hand-placed stops that must stay
    exactly there; the `free` items fill the gaps so each stretch between fixed stops is as short as
    possible. Items are (key, lat, lng)."""
    free = list(free)
    out, cur, i = [], start, 0
    while i < len(slots):
        if slots[i] in fixed:
            it = fixed[slots[i]]
            out.append(it)
            cur = (it[1], it[2])
            i += 1
            continue
        j = i
        while j < len(slots) and slots[j] not in fixed:
            j += 1
        m = j - i                                   # free slots in this stretch
        end_it = fixed.get(slots[j]) if j < len(slots) else None
        end = (end_it[1], end_it[2]) if end_it else None
        seg, c = [], cur
        for _ in range(min(m, len(free))):
            pick = min(free, key=lambda it: (km(c[0], c[1], it[1], it[2]) if c else 0)
                       + (0.6 * km(it[1], it[2], end[0], end[1]) if end else 0))
            free.remove(pick)
            seg.append(pick)
            c = (pick[1], pick[2])
        seg = _two_opt_to(cur, seg, end) if cur else seg
        out += seg
        if seg:
            cur = (seg[-1][1], seg[-1][2])
        i = j
    return out + free


# ── build / rebuild ─────────────────────────────────────────────────────────────────────────────
def get_plan(db, user_id, day):
    return db.query(models.RoutePlan).filter_by(user_id=user_id, day=day).first()


def build(db, user, day: date | None = None, first_case_id: int | None = None, size: int | None = None,
          auto: bool = False, here: tuple | None = None) -> models.RoutePlan:
    day = day or today()
    size = max(3, min(int(size or user.plan_size or DEFAULT_SIZE), 40))
    plan = get_plan(db, user.id, day)
    if plan is None:
        plan = models.RoutePlan(user_id=user.id, day=day, auto=auto)
        db.add(plan)
        db.flush()
    slat, slng, slabel = (here[0], here[1], "Current location") if here else start_point(db, user, day)
    plan.start_lat, plan.start_lng, plan.start_label = slat, slng, slabel
    if first_case_id is not None:
        plan.first_case_id = first_case_id or None

    cands = candidates(db, user)
    by_id = {c.id: c for c in cands}
    stops = db.query(models.RoutePlanStop).filter_by(plan_id=plan.id).all()
    keep = {s.case_id: s for s in stops if s.visited_at or s.removed or s.reason in ("added", "tl_push")}
    for s in stops:                                        # drop the auto-picked ones; rebuilt below
        if s.case_id not in keep:
            db.delete(s)
    db.flush()

    last = _last_visits(db, list(by_id))
    now = datetime.now(timezone.utc)
    yday = get_plan(db, user.id, day - timedelta(days=1))
    carried = set()
    if yday:
        carried = {s.case_id for s in db.query(models.RoutePlanStop).filter_by(plan_id=yday.id)
                   .filter(models.RoutePlanStop.visited_at.is_(None), models.RoutePlanStop.removed.isnot(True)).all()}

    pinned = [c for c in cands if c.latitude is not None and c.longitude is not None]
    chosen: dict[int, str] = {cid: s.reason for cid, s in keep.items()}
    first = by_id.get(plan.first_case_id) if plan.first_case_id else None
    if first and first.latitude is not None:
        chosen.setdefault(first.id, "first")
    for c in pinned:
        if is_ptp_due(c, day):
            chosen.setdefault(c.id, "ptp")

    def days_since(c):
        lv = last.get(c.id)
        return 999 if lv is None else (now - lv).days

    def recent(c):
        return days_since(c) < RECENT_SKIP_DAYS

    anchor = (first.latitude, first.longitude) if first and first.latitude is not None else \
             ((slat, slng) if slat is not None else None)
    # High value: top 20% of this FOS's open book by POS, by STAB amount or by NORM amount — up to 4,
    # nearest to the route, placed right after the PTPs.
    cuts = {k: high_pos_cut(cands, VALUE_OF[k]) for k, _ in HIGH_KINDS}
    hp = []
    for c in pinned:
        if c.id in chosen or recent(c):
            continue
        kinds = [k for k, _ in HIGH_KINDS if VALUE_OF[k](c) >= cuts[k]]
        if kinds:
            best = max(kinds, key=lambda k: VALUE_OF[k](c) / (cuts[k] or 1))
            hp.append((c, best))
    hp.sort(key=lambda t: (km(anchor[0], anchor[1], t[0].latitude, t[0].longitude) if anchor else 0)
            - max(pos_of(t[0]), stab_of(t[0]), norm_of(t[0])) / 100000.0)
    for c, k in hp[:MAX_HIGH_POS_REQUIRED]:
        chosen[c.id] = k

    overdue = sorted([c for c in pinned if c.id not in chosen and days_since(c) >= OVERDUE_DAYS],
                     key=lambda c: -float(c.pending_amount or 0))
    if anchor:
        overdue.sort(key=lambda c: km(anchor[0], anchor[1], c.latitude, c.longitude) - min(float(c.pending_amount or 0) / 50000, 2))
    for c in overdue[:MAX_OVERDUE_REQUIRED]:
        chosen[c.id] = "overdue"

    # fill: greedy nearest to the growing cluster, nudged by value / staleness / carry-over
    def bonus(c):
        b = min(float(c.pending_amount or 0) / 50000.0, 1.5) + min(days_since(c) / 7.0, 1.5) \
            + min(pos_of(c) / 100000.0, 2.0) + min(max(stab_of(c), norm_of(c)) / 100000.0, 1.5)
        if c.id in carried:
            b += 1.5
        if c.follow_up_date == day:
            b += 1.0
        return b

    pool = [c for c in pinned if c.id not in chosen and not recent(c)]
    pts = [(by_id[cid].latitude, by_id[cid].longitude) for cid in chosen if cid in by_id and by_id[cid].latitude is not None]
    if anchor:
        pts.append(anchor)
    active = [cid for cid, s in chosen.items() if not (keep.get(cid) and keep[cid].removed)]
    while len(active) < size and pool:
        if pts:
            best = min(pool, key=lambda c: min(km(p[0], p[1], c.latitude, c.longitude) for p in pts) - bonus(c))
        else:
            best = max(pool, key=bonus)
        pool.remove(best)
        chosen[best.id] = "carry" if best.id in carried else "nearby"
        pts.append((best.latitude, best.longitude))
        active.append(best.id)

    # create rows for newly chosen
    for cid, reason in chosen.items():
        if cid not in keep:
            db.add(models.RoutePlanStop(plan_id=plan.id, case_id=cid, reason=reason,
                                        required=reason in ("ptp", "high_pos", "high_stab", "high_norm", "overdue", "tl_push")))
    db.flush()
    reorder(db, plan)
    return plan


def reorder(db, plan, here: tuple | None = None):
    """Visited stops first (in visit order), then the open ones re-optimised from `here` (or the start)."""
    stops = db.query(models.RoutePlanStop).filter_by(plan_id=plan.id).all()
    cases = {c.id: c for c in db.query(models.Case).filter(models.Case.id.in_([s.case_id for s in stops] or [-1])).all()}
    done = sorted([s for s in stops if s.visited_at], key=lambda s: _aware(s.visited_at))
    open_ = [s for s in stops if not s.visited_at and not s.removed]
    gone = [s for s in stops if s.removed and not s.visited_at]
    start = here
    if start is None and done:
        c = cases.get(done[-1].case_id)
        start = (c.latitude, c.longitude) if c and c.latitude is not None else None
    if start is None and plan.start_lat is not None:
        start = (plan.start_lat, plan.start_lng)

    def item(s):
        c = cases.get(s.case_id)
        return (s.id, c.latitude if c else None, c.longitude if c else None)

    located = [s for s in open_ if cases.get(s.case_id) and cases[s.case_id].latitude is not None]
    unloc = [s for s in open_ if s not in located]
    # The day starts at the case the FOS chose to visit first — or, if none chosen, the stop NEAREST to
    # the start point (whatever its type).
    first = next((s for s in located if s.case_id == plan.first_case_id and not done), None)
    if first is None and not done and located and start is not None:
        first = min(located, key=lambda s: km(start[0], start[1], cases[s.case_id].latitude, cases[s.case_id].longitude))
    # PTPs / high-value cases are guaranteed a place in the plan, but they are routed like every other
    # stop — the order is simply the most efficient path. The FOS can still move any stop up by hand.
    # Stops the FOS moved by hand keep their position; everything else is re-optimised around them.
    pinned = [s for s in located if s.pinned_pos]
    if pinned:
        lo, hi = len(done) + 1, len(done) + len(located)
        slots = list(range(lo, hi + 1))
        fixed, taken = {}, set()
        for s in sorted(pinned, key=lambda s: s.pinned_pos):
            pos = min(max(s.pinned_pos, lo), hi)
            while pos in taken and pos < hi:
                pos += 1
            while pos in taken and pos > lo:
                pos -= 1
            taken.add(pos)
            fixed[pos] = item(s)
        if first is not None and first not in pinned and lo not in fixed:
            fixed[lo] = item(first)
        fixed_keys = {it[0] for it in fixed.values()}
        free = [item(s) for s in located if s.id not in fixed_keys]
        ordered = order_with_pins(start, slots, fixed, free)
    else:
        rest = [s for s in located if s is not first]
        ordered = order_stops(start, item(first) if first else None, [], [item(s) for s in rest])
    by_sid = {s.id: s for s in stops}
    seq = 1
    for s in done:
        s.seq = seq; seq += 1
    for it in ordered:
        by_sid[it[0]].seq = seq; seq += 1
    for s in unloc + gone:
        s.seq = seq; seq += 1
    # planned distance: start → every non-removed stop in order
    pts = ([(plan.start_lat, plan.start_lng)] if plan.start_lat is not None else [])
    for s in sorted([s for s in stops if not s.removed or s.visited_at], key=lambda s: s.seq):
        c = cases.get(s.case_id)
        if c and c.latitude is not None:
            pts.append((c.latitude, c.longitude))
    plan.total_km = round(sum(km(*pts[i - 1], *pts[i]) for i in range(1, len(pts))) * ROAD_FACTOR, 1) if len(pts) > 1 else 0
    db.flush()


def add_stop(db, plan, case_id, by_user, reason="added", here=None):
    s = db.query(models.RoutePlanStop).filter_by(plan_id=plan.id, case_id=case_id).first()
    if s:
        s.removed, s.remove_reason = False, None
        if reason == "tl_push":
            s.reason, s.required = "tl_push", True
    else:
        s = models.RoutePlanStop(plan_id=plan.id, case_id=case_id, reason=reason, added_by=by_user.id,
                                 required=(reason == "tl_push"))
        db.add(s)
    db.flush()
    reorder(db, plan, here)
    return s


def mark_visit(db, user, case, visit):
    """Hook from visits: tick the stop in today's plan (if it is there) and end 'heading to' for it."""
    if getattr(user, "heading_case_id", None) == case.id:
        user.heading_case_id, user.heading_at, user.heading_info = None, None, None
    plan = get_plan(db, user.id, today())
    if not plan:
        return
    s = db.query(models.RoutePlanStop).filter_by(plan_id=plan.id, case_id=case.id).first()
    if s and not s.visited_at:
        s.visited_at = datetime.now(timezone.utc)
        s.visit_id = getattr(visit, "id", None)
        s.removed = False


# ── read models ─────────────────────────────────────────────────────────────────────────────────
def actual_route(db, user_id, day):
    from .routers.tracking import clean_route
    pings = (db.query(models.LocationPing).filter(models.LocationPing.officer_id == user_id,
                                                 models.LocationPing.created_at >= _day_start(day),
                                                 models.LocationPing.created_at < _day_start(day + timedelta(days=1)))
             .order_by(models.LocationPing.created_at.asc()).all())
    try:
        pings = clean_route(pings)
    except Exception:
        pass
    coords = [(p.latitude, p.longitude) for p in pings]
    dist = sum(km(*coords[i - 1], *coords[i]) for i in range(1, len(coords)))
    return coords, round(dist, 1)


def plan_out(db, user, day, plan=None, with_route=False, nearby_counts=False) -> dict:
    plan = plan if plan is not None else get_plan(db, user.id, day)
    start = day_start = _day_start(day)
    visits = db.query(models.Visit).filter(models.Visit.officer_id == user.id, models.Visit.created_at >= day_start,
                                           models.Visit.created_at < day_start + timedelta(days=1)).all()
    stops = db.query(models.RoutePlanStop).filter_by(plan_id=plan.id).order_by(models.RoutePlanStop.seq).all() if plan else []
    in_plan = {s.case_id for s in stops}
    ids = in_plan | {v.case_id for v in visits}
    cases = {c.id: c for c in db.query(models.Case).filter(models.Case.id.in_(ids or {-1})).all()}
    past = day < today()
    out_stops, prev = [], ((plan.start_lat, plan.start_lng) if plan and plan.start_lat is not None else None)
    for s in stops:
        c = cases.get(s.case_id)
        if not c:
            continue
        lat, lng, prec = pins.slot_state(c, "1")
        status = "visited" if s.visited_at else "removed" if s.removed else ("missed" if past else "pending")
        leg = round(km(prev[0], prev[1], lat, lng) * ROAD_FACTOR, 1) if prev and lat is not None and status in ("pending", "visited") else None
        if lat is not None and status in ("pending", "visited"):
            prev = (lat, lng)
        out_stops.append({
            "stop_id": s.id, "seq": s.seq, "case_id": c.id, "customer": c.customer_name, "account": c.account_no,
            "bank": c.bank, "product": c.product, "pending": float(c.pending_amount or 0), "phone": c.phone,
            "address": c.address, "pincode": c.pincode, "lat": lat, "lng": lng, "precision": prec,
            "pin_label": pins.LABEL.get(prec, prec), "rough": pins.is_weak(prec),
            "pos": pos_of(c), "stab": stab_of(c), "norm": norm_of(c),
            "high_value": s.reason in ("high_pos", "high_stab", "high_norm"),
            "ptp": is_ptp_due(c, day), "ptp_date": c.follow_up_date.isoformat() if c.follow_up_date else None,
            "reason": s.reason, "required": bool(s.required), "status": status, "pinned": bool(s.pinned_pos), "remove_reason": s.remove_reason,
            "visited_at": _aware(s.visited_at).isoformat() if s.visited_at else None, "leg_km": leg,
        })
    off = []
    for v in sorted(visits, key=lambda v: _aware(v.created_at)):
        if v.case_id in in_plan:
            continue
        c = cases.get(v.case_id)
        off.append({"visit_id": v.id, "case_id": v.case_id, "customer": c.customer_name if c else None,
                    "account": c.account_no if c else None, "bank": c.bank if c else None,
                    "disposition": v.disposition, "paid": bool(v.paid), "amount": float(v.amount_collected or 0),
                    "at": _aware(v.created_at).isoformat(), "lat": v.latitude, "lng": v.longitude})
    if nearby_counts and out_stops:
        cands = [c for c in candidates(db, user) if c.latitude is not None]
        excl = {x["case_id"] for x in out_stops if x["status"] != "removed"}
        for x in out_stops:
            if x["lat"] is None or x["status"] in ("removed", "visited"):
                x["nearby_count"] = 0
                continue
            x["nearby_count"] = sum(1 for c in cands if c.id not in excl
                                    and km(x["lat"], x["lng"], c.latitude, c.longitude) <= NEARBY_KM)
    active = [x for x in out_stops if x["status"] != "removed"]
    visited = [x for x in active if x["status"] == "visited"]
    nxt = next((x for x in active if x["status"] == "pending"), None)
    open_km = None
    if nxt:
        rem = [x for x in active if x["status"] == "pending" and x["lat"] is not None]
        open_km = round(sum(km(rem[i - 1]["lat"], rem[i - 1]["lng"], rem[i]["lat"], rem[i]["lng"]) for i in range(1, len(rem))) * ROAD_FACTOR, 1)
    est_min = None
    if plan and plan.total_km is not None:
        est_min = int(plan.total_km / SPEED_KMH * 60 + len(active) * MIN_PER_STOP)
    res = {
        "day": day.isoformat(), "plan_id": plan.id if plan else None, "has_plan": plan is not None,
        "auto": bool(plan.auto) if plan else False,
        "start": {"lat": plan.start_lat, "lng": plan.start_lng, "label": plan.start_label} if plan else None,
        "home": {"lat": user.home_lat, "lng": user.home_lng, "label": user.home_label},
        "size": user.plan_size or DEFAULT_SIZE, "first_case_id": plan.first_case_id if plan else None,
        "stops": out_stops, "off_plan": off, "next": nxt,
        "summary": {"planned": len(active), "visited": len(visited),
                    "pending": sum(1 for x in active if x["status"] == "pending"),
                    "missed": sum(1 for x in active if x["status"] == "missed"),
                    "removed": sum(1 for x in out_stops if x["status"] == "removed"),
                    "ptp_total": sum(1 for x in active if x["ptp"]),
                    "ptp_done": sum(1 for x in visited if x["ptp"]),
                    "off_plan": len(off), "total_visits": len(visited) + len(off),
                    "plan_km": plan.total_km if plan else None, "open_km": open_km, "est_minutes": est_min,
                    "done_pct": round(len(visited) / len(active) * 100) if active else None},
        "review": {"by": plan.reviewed_by, "at": _aware(plan.reviewed_at).isoformat() if plan and plan.reviewed_at else None,
                   "note": plan.review_note} if plan else None,
        "remove_reasons": REMOVE_REASONS,
    }
    if with_route:
        coords, dist = actual_route(db, user.id, day)
        res["actual_route"] = [[a, b] for a, b in coords[:: max(1, len(coords) // 400)]]
        res["summary"]["actual_km"] = dist
    return res


def nearby(db, user, lat, lng, day=None, radius_km=NEARBY_KM, limit=15, cands=None, exclude=None) -> list:
    """Open cases of this FOS near a point that are NOT already in the day's plan — so they can add them."""
    day = day or today()
    if exclude is None:
        plan = get_plan(db, user.id, day)
        exclude = {s.case_id for s in db.query(models.RoutePlanStop).filter_by(plan_id=plan.id).all()
                   if not s.removed} if plan else set()
    cands = cands if cands is not None else candidates(db, user)
    cut = {k: high_pos_cut(cands, VALUE_OF[k]) for k, _ in HIGH_KINDS}
    out = []
    for c in cands:
        if c.id in exclude or c.latitude is None:
            continue
        d = km(lat, lng, c.latitude, c.longitude)
        if d > radius_km:
            continue
        hv = next((lbl for k, lbl in HIGH_KINDS if VALUE_OF[k](c) >= cut[k]), None)
        out.append({"case_id": c.id, "customer": c.customer_name, "account": c.account_no, "bank": c.bank,
                    "address": c.address, "pending": float(c.pending_amount or 0), "pos": pos_of(c),
                    "distance_km": round(d, 2), "ptp": is_ptp_due(c, day), "high_value": hv,
                    "rough": pins.is_weak(pins.slot_state(c, "1")[2])})
    out.sort(key=lambda x: (not x["ptp"], x["distance_km"] - (0.3 if x["high_value"] else 0)))
    return out[:limit]


def no_location(db, user, limit=40) -> list:
    out = []
    for c in candidates(db, user):
        if c.latitude is None:
            out.append({"case_id": c.id, "customer": c.customer_name, "account": c.account_no, "bank": c.bank,
                        "address": c.address, "pincode": c.pincode, "pending": float(c.pending_amount or 0),
                        "ptp": is_ptp_due(c, today())})
    out.sort(key=lambda x: (not x["ptp"], -x["pending"]))
    return out[:limit]


def auto_plan_all(db, now: datetime | None = None) -> int:
    """08:00+ : make a plan for every working FOS who has none yet today (skips Sundays / leave)."""
    now = now or datetime.now(IST)
    if now.time() < time(8, 0) or now.time() > time(18, 0):
        return 0
    day = now.date()
    from .routers import field_alerts as fa
    users = fa._field_users(db)
    have = {uid for (uid,) in db.query(models.RoutePlan.user_id).filter(models.RoutePlan.day == day).all()}
    todo = [u for u in users if u.id not in have]
    if not todo:
        return 0
    att, leave, lv = fa._context(db, day, [u.id for u in todo])
    n = 0
    for u in todo:
        if fa._evaluate(u, now, att, leave, lv)["skip"]:
            continue
        try:
            build(db, u, day, auto=True)
            n += 1
        except Exception:
            db.rollback()
    db.commit()
    return n
