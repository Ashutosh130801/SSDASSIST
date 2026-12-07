"""🧭 Road routing for in-app navigation — self-hosted OSRM (free, OpenStreetMap roads).

The server URL is set by the Admin in ⚙️ Services → Field visits & GPS tracking → "Road-routing server
(OSRM) URL" (default http://localhost:5000); the OSRM_URL env value is only a fallback.
Without it every route falls back to a straight line with an estimated distance/time, so the app
keeps working. Turn instructions are turned into plain English sentences the phone can speak."""
from __future__ import annotations

import httpx

from .config import get_settings
from .pins import haversine_m

ROAD_FACTOR = 1.3
SPEED_MS = 18 / 3.6          # fallback average city speed


def osrm_url(db=None) -> str:
    """Services setting (Admin can change it in the app) → OSRM_URL env → ''. Blank or in-app navigation
    switched off = no road routing (straight-line fallback)."""
    try:
        from . import services as _svc
        from .database import SessionLocal
        own = db is None
        db = db or SessionLocal()
        try:
            st = _svc.settings_of(db, "field")
        finally:
            if own:
                db.close()
        if st.get("in_app_nav") is False:
            return ""
        v = (st.get("osrm_url") or "").strip()
        if v:
            return v
    except Exception:
        pass
    return (get_settings().osrm_url or "").strip()


def enabled(db=None) -> bool:
    return bool(osrm_url(db))


def _ordinal(n: int) -> str:
    return {1: "1st", 2: "2nd", 3: "3rd"}.get(n, f"{n}th")


def instruction(step: dict) -> str:
    m = step.get("maneuver") or {}
    typ, mod = m.get("type", ""), (m.get("modifier") or "").replace("sharp ", "sharp ").strip()
    road = step.get("name") or step.get("ref") or ""
    onto = f" onto {road}" if road else ""
    if typ == "depart":
        return f"Head {m.get('bearing_after') and _compass(m['bearing_after']) or 'out'}{(' on ' + road) if road else ''}"
    if typ == "arrive":
        return "You have arrived at the customer's location"
    if typ in ("roundabout", "rotary"):
        ex = m.get("exit")
        return f"At the roundabout take the {_ordinal(ex)} exit{onto}" if ex else f"Enter the roundabout{onto}"
    if typ == "continue" or (typ == "new name") or mod == "straight":
        return f"Continue straight{onto}"
    if typ in ("turn", "end of road", "fork", "merge", "on ramp", "off ramp"):
        verb = {"fork": "Keep", "merge": "Merge", "on ramp": "Take the ramp", "off ramp": "Take the exit"}.get(typ, "Turn")
        if mod.startswith("slight"):
            verb = "Keep"
        if mod == "uturn":
            return f"Make a U-turn{onto}"
        side = mod.replace("slight ", "").replace("sharp ", "sharp ")
        return f"{verb} {side}{onto}".replace("  ", " ")
    return f"{typ.capitalize()} {mod}{onto}".strip()


def _compass(b: float) -> str:
    return ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"][int(((b % 360) + 22.5) // 45) % 8]


def route(from_lat: float, from_lng: float, to_lat: float, to_lng: float, db=None, url: str | None = None) -> dict:
    """→ {source: 'osrm'|'straight', distance_m, duration_s, coords: [[lat,lng],...], steps: [...]}"""
    url = (url if url is not None else osrm_url(db)).rstrip("/")
    if url:
        try:
            r = httpx.get(f"{url}/route/v1/driving/{from_lng},{from_lat};{to_lng},{to_lat}",
                          params={"overview": "full", "geometries": "geojson", "steps": "true", "alternatives": "false"},
                          timeout=8)
            if r.status_code == 200:
                data = r.json()
                if data.get("code") == "Ok" and data.get("routes"):
                    rt = data["routes"][0]
                    coords = [[c[1], c[0]] for c in rt["geometry"]["coordinates"]]
                    steps = []
                    for leg in rt.get("legs", []):
                        for st in leg.get("steps", []):
                            loc = (st.get("maneuver") or {}).get("location") or [None, None]
                            steps.append({"text": instruction(st), "distance_m": round(st.get("distance", 0)),
                                          "lat": loc[1], "lng": loc[0],
                                          "type": (st.get("maneuver") or {}).get("type"),
                                          "modifier": (st.get("maneuver") or {}).get("modifier")})
                    return {"source": "osrm", "distance_m": round(rt["distance"]), "duration_s": round(rt["duration"]),
                            "coords": coords, "steps": steps}
        except Exception:
            pass
    d = haversine_m(from_lat, from_lng, to_lat, to_lng)
    return {"source": "straight", "distance_m": round(d * ROAD_FACTOR), "duration_s": round(d * ROAD_FACTOR / SPEED_MS),
            "coords": [[from_lat, from_lng], [to_lat, to_lng]],
            "steps": [{"text": "Head towards the customer's pin", "distance_m": round(d), "lat": from_lat, "lng": from_lng,
                       "type": "depart", "modifier": None},
                      {"text": "You have arrived at the customer's location", "distance_m": 0, "lat": to_lat, "lng": to_lng,
                       "type": "arrive", "modifier": None}]}


def simplify(coords: list, max_points: int = 120) -> list:
    if len(coords) <= max_points:
        return coords
    step = len(coords) / max_points
    out = [coords[int(i * step)] for i in range(max_points)]
    out.append(coords[-1])
    return out


def check(url: str) -> dict:
    """Admin 'Test' — ask the OSRM server for a short route in Visakhapatnam."""
    url = (url or "").strip().rstrip("/")
    if not url:
        return {"ok": False, "message": "No URL set — FOS get a straight line to the pin."}
    try:
        r = httpx.get(f"{url}/route/v1/driving/83.2185,17.6868;83.3013,17.7231", params={"overview": "false"}, timeout=6)
        d = r.json() if r.status_code == 200 else {}
        if d.get("code") == "Ok":
            return {"ok": True, "message": f"Working ✓ — test route {round(d['routes'][0]['distance'] / 1000, 1)} km"}
        if d.get("code") == "NoRoute" or d.get("code") == "NoSegment":
            return {"ok": False, "message": "Server answers, but this area isn't in its map data — build it with the India map."}
        return {"ok": False, "message": f"Server answered HTTP {r.status_code}"}
    except Exception as e:
        return {"ok": False, "message": f"Can't reach {url} — is the OSRM container running? ({type(e).__name__})"}
