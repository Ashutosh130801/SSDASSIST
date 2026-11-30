"""Snap an officer's recorded GPS route onto real roads with Mapbox Map Matching — the way delivery /
ride apps draw routes. Raw GPS stays the record; this only changes how the route is DRAWN.

Free-tier safe:
  • a monthly request cap (⚙️ Services → Field visits & GPS tracking → monthly limit, default 90,000 of
    Mapbox's 100,000 free) — once reached, routes are drawn from raw GPS until next month;
  • every chunk of up to 100 points is sent to Mapbox ONCE and cached (route_snap_cache);
  • points are thinned first (stationary drift removed, ~one point per 15 m), so a full day is usually
    10–40 requests;
  • the still-growing last chunk of TODAY's route is re-snapped at most every 5 minutes.
Anything Mapbox can't match confidently (no road, open ground, poor map data) stays as raw GPS — we never
draw a road the officer didn't take.
"""
import json
import math
from datetime import datetime, timedelta, timezone

import httpx

from . import models
from . import services as svc

SVC = "field"
MAX_PER_REQ = 100           # Mapbox limit per request
GAP_S = 150                 # a longer gap = phone was off / offline → don't join across it
MIN_STEP_M = 15             # thinning: keep about one point per 15 m of movement
MIN_CONFIDENCE = 0.2        # below this Mapbox isn't sure → keep raw
TAIL_REFRESH = timedelta(minutes=5)
API = "https://api.mapbox.com/matching/v5/mapbox/{profile}/{coords}"


def _hav_m(a, b):
    r = 6371000.0
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dphi, dl = math.radians(b[0] - a[0]), math.radians(b[1] - a[1])
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _utc(t):
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def _path_m(pts):
    return sum(_hav_m(pts[i - 1], pts[i]) for i in range(1, len(pts)))


# ---------- quota ----------
def _month():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def usage(db):
    row = db.get(models.AppSetting, "mapbox_usage")
    try:
        d = json.loads(row.value) if row and row.value else {}
    except ValueError:
        d = {}
    return d.get("used", 0) if d.get("month") == _month() else 0


def _bump(db, n=1):
    row = db.get(models.AppSetting, "mapbox_usage")
    used = usage(db) + n
    val = json.dumps({"month": _month(), "used": used})
    if row:
        row.value = val
    else:
        db.add(models.AppSetting(key="mapbox_usage", value=val))
    db.flush()
    return used


def config(db):
    st = svc.settings_of(db, SVC) or {}
    token = svc.secret(db, SVC, "mapbox_token")
    try:
        cap = int(float(st.get("mapbox_monthly_cap") or 90000))
    except (TypeError, ValueError):
        cap = 90000
    return {"on": bool(st.get("snap_to_roads", True)) and bool(token), "token": token, "cap": max(0, min(cap, 100000)),
            "profile": st.get("snap_profile") or "auto", "has_token": bool(token)}


# ---------- route preparation ----------
def _segments(pings):
    """Split at long time gaps, drop stationary drift, keep ~1 point / 15 m."""
    segs, cur, last = [], [], None
    for p in pings:
        if last is not None and p.created_at and last.created_at and \
                (_utc(p.created_at) - _utc(last.created_at)).total_seconds() > GAP_S:
            if len(cur) >= 2:
                segs.append(cur)
            cur = []
        if not cur or _hav_m((cur[-1].latitude, cur[-1].longitude), (p.latitude, p.longitude)) >= MIN_STEP_M:
            cur.append(p)
        last = p
    if len(cur) >= 2:
        segs.append(cur)
    return segs


def _chunks(seg):
    out, i = [], 0
    while i < len(seg) - 1:
        c = seg[i:i + MAX_PER_REQ]
        out.append(c)
        i += MAX_PER_REQ - 1            # one-point overlap so the snapped pieces join up
    return out


def _profile(chunk, setting):
    if setting in ("driving", "walking", "cycling"):
        return setting
    acts = [p.activity for p in chunk if getattr(p, "activity", None)]
    if acts:
        veh = sum(a in ("vehicle", "cycling") for a in acts)
        foot = sum(a in ("walking", "running") for a in acts)
        if foot > veh:
            return "walking"
        if veh:
            return "driving"
    sp = sorted(p.speed for p in chunk if p.speed is not None and p.speed >= 0)
    if sp and sp[len(sp) // 2] < 2.2:        # median < ~8 km/h → on foot
        return "walking"
    return "driving"


def _call(token, chunk, profile):
    coords = ";".join(f"{p.longitude:.6f},{p.latitude:.6f}" for p in chunk)
    radiuses = ";".join(str(int(min(50, max(10, (p.accuracy or 25) * 1.5)))) for p in chunk)
    stamps = ";".join(str(int(_utc(p.created_at).timestamp())) for p in chunk)
    r = httpx.get(API.format(profile=profile, coords=coords), timeout=12.0, params={
        "access_token": token, "geometries": "geojson", "overview": "full", "tidy": "true",
        "radiuses": radiuses, "timestamps": stamps})
    if r.status_code != 200:
        return None, f"HTTP {r.status_code}"
    d = r.json()
    if d.get("code") != "Ok":
        return [], d.get("code") or "NoMatch"
    geo, dist = [], 0.0
    for m in d.get("matchings") or []:
        if (m.get("confidence") or 0) < MIN_CONFIDENCE:
            continue
        pts = [[c[1], c[0]] for c in (m.get("geometry") or {}).get("coordinates") or []]
        if len(pts) >= 2:
            geo.append(pts)
            dist += float(m.get("distance") or 0)
    return (geo, dist), None


def snap_route(db, officer_id, pings, is_today=False):
    """→ {"snapped": bool, "reason": str|None, "segments": [{"snapped": bool, "coords": [[lat,lng]…]}],
          "raw_km", "snapped_km", "usage": {"used", "cap"}}"""
    cfg = config(db)
    pings = [p for p in pings if p.latitude is not None and p.longitude is not None and p.created_at]
    raw_pts = [(p.latitude, p.longitude) for p in pings]
    out = {"snapped": False, "reason": None, "segments": [], "raw_km": round(_path_m(raw_pts) / 1000, 2),
           "snapped_km": None, "usage": {"used": usage(db), "cap": cfg["cap"]}, "has_token": cfg["has_token"]}
    if not cfg["on"]:
        out["reason"] = "Road snapping is off or no Mapbox token is set (⚙️ Services → Field visits & GPS tracking)."
        return out
    total_m, any_snap, capped = 0.0, False, False
    now = datetime.now(timezone.utc)
    segs = _segments(pings)
    for si, seg in enumerate(segs):
        chunks = _chunks(seg)
        for ci, ch in enumerate(chunks):
            key = f"o{officer_id}:{ch[0].id}:{ch[-1].id}:{len(ch)}"
            # the still-growing end of TODAY's route: re-snap at most every 5 minutes
            tail = is_today and si == len(segs) - 1 and ci == len(chunks) - 1 and len(ch) < MAX_PER_REQ
            row = None
            if tail:
                tkey = f"t{officer_id}:{ch[0].id}"
                row = db.query(models.RouteSnapCache).filter(models.RouteSnapCache.key == tkey).first()
                if row and row.created_at and now - _utc(row.created_at) < TAIL_REFRESH:
                    geo = json.loads(row.geometry) if row.geometry else []
                    if geo:
                        out["segments"] += [{"snapped": True, "coords": g} for g in geo]
                        total_m += row.distance_m or 0; any_snap = True
                        # newer raw points that arrived after this tail was snapped
                        last_pt = geo[-1][-1]
                        newer = [[p.latitude, p.longitude] for p in seg if p.created_at and row.created_at and _utc(p.created_at) > _utc(row.created_at)]
                        if newer:
                            out["segments"].append({"snapped": False, "coords": [last_pt] + newer})
                            total_m += _path_m([tuple(last_pt)] + [tuple(x) for x in newer])
                    else:
                        out["segments"].append({"snapped": False, "coords": [[p.latitude, p.longitude] for p in ch]})
                        total_m += _path_m([(p.latitude, p.longitude) for p in ch])
                    continue
                key = tkey
            else:
                row = db.query(models.RouteSnapCache).filter(models.RouteSnapCache.key == key).first()
            if row and not tail:
                geo = json.loads(row.geometry) if row.geometry else []
                dist = row.distance_m or 0
            else:
                if usage(db) >= cfg["cap"]:
                    capped = True
                    geo, dist = [], 0
                else:
                    try:
                        res, err = _call(cfg["token"], ch, _profile(ch, cfg["profile"]))
                    except Exception as e:          # network error → raw for now, retry next time
                        res, err = None, str(e)
                    if res is None:
                        out["reason"] = f"Mapbox unavailable ({err}) — showing raw GPS."
                        geo, dist = [], 0
                    else:
                        _bump(db)
                        geo, dist = (res if isinstance(res, tuple) else ([], 0))
                        if row is None:
                            row = models.RouteSnapCache(key=key, officer_id=officer_id)
                            db.add(row)
                        row.geometry = json.dumps(geo) if geo else ""
                        row.distance_m = dist
                        row.created_at = now
                        db.commit()
            if geo:
                any_snap = True
                out["segments"] += [{"snapped": True, "coords": g} for g in geo]
                total_m += dist
            else:
                out["segments"].append({"snapped": False, "coords": [[p.latitude, p.longitude] for p in ch]})
                total_m += _path_m([(p.latitude, p.longitude) for p in ch])
    out["snapped"] = any_snap
    out["snapped_km"] = round(total_m / 1000, 2) if any_snap else None
    out["usage"] = {"used": usage(db), "cap": cfg["cap"]}
    if capped:
        out["reason"] = f"Monthly free road-snapping limit reached ({cfg['cap']:,}) — newer parts show raw GPS until next month."
    return out
