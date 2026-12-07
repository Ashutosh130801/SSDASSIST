"""📍 Map-pin improvement helpers shared by visits, the Maps-share flow, the phone geocoder and the
team-lead approval queue.

Pin trust, best → worst:  field (doorstep-confirmed on a visit) > fos (FOS picked it in Google Maps)
> rooftop > street > locality > pincode > city > none.  'Weak' pins (locality and below) may be
replaced straight away by better evidence; a precise-looking pin is only replaced after a team lead
approves (so nobody can quietly re-home a customer)."""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
RANK = {"none": 0, "city": 1, "pincode": 2, "locality": 3, "street": 4, "rooftop": 5, "fos": 6, "field": 7}
WEAK = {None, "none", "city", "pincode", "locality"}
LABEL = {"field": "doorstep-confirmed", "fos": "set by FOS in Maps", "rooftop": "building", "street": "street",
         "locality": "area only", "pincode": "pincode centre", "city": "city only", "none": "not found", None: "not on map"}


def haversine_m(a, b, c, d) -> float:
    r = 6371000.0
    p1, p2 = math.radians(a), math.radians(c)
    h = math.sin(math.radians(c - a) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def slot_state(case, slot: str):
    """→ (lat, lng, precision) of an address slot's current EFFECTIVE pin."""
    slot = str(slot)
    if slot == "1":
        src = (case.location_source or "")
        prec = "field" if src == "field" else "fos" if src == "fos_maps" else (case.geo_precision if case.latitude is not None else None)
        return case.latitude, case.longitude, prec
    if slot in ("2", "3"):
        lat = getattr(case, f"latitude{slot}", None)
        return lat, getattr(case, f"longitude{slot}", None), (getattr(case, f"geo_precision{slot}", None) if lat is not None else None)
    return None, None, None


def slot_text(case, slot: str):
    slot = str(slot)
    if slot == "1":
        return case.address, case.pincode
    return getattr(case, f"address{slot}", None), getattr(case, f"pincode{slot}", None)


def is_weak(prec) -> bool:
    return prec in WEAK


def apply_pin(case, slot: str, lat: float, lng: float, kind: str, precision: str | None = None) -> bool:
    """kind: 'field' (doorstep visit) · 'fos' (FOS chose in Maps / TL approved) · 'phone' (on-phone
    geocoder, a text-based guess like the server's)."""
    from . import digipin as _dp
    slot = str(slot)
    now = datetime.now(IST)
    if slot not in ("1", "2", "3"):
        return False
    if kind == "field":
        from .visit_trust import set_slot_pin
        return set_slot_pin(case, slot, lat, lng)
    if slot == "1":
        if kind == "phone":
            case.geo_lat, case.geo_lng = lat, lng                 # best text-based guess so far
            case.geo_precision = precision or "street"
            case.location_source = "phone"
        else:
            case.location_source = "fos_maps"
        case.latitude, case.longitude = lat, lng
        case.location_updated_at = now
        case.digipin = _dp.encode(lat, lng)
        return True
    setattr(case, f"latitude{slot}", lat)
    setattr(case, f"longitude{slot}", lng)
    setattr(case, f"geo_precision{slot}", "fos" if kind == "fos" else (precision or "street"))
    return True


# ── Google Maps share link → coordinates ──────────────────────────────────────────────────────────
_ALLOWED = ("maps.app.goo.gl", "goo.gl", "g.co", "maps.google.com", "www.google.com", "google.com",
            "www.google.co.in", "google.co.in", "maps.google.co.in")
_URL_RE = re.compile(r"https?://[^\s<>\"']+")
_NUM = r"(-?\d{1,3}\.\d{2,})"


def coords_in(text: str):
    """Pull coordinates out of a Maps URL / text. Prefers the PLACE marker (!3d..!4d..) over the
    map-view centre (@lat,lng)."""
    if not text:
        return None
    t = text.replace("%2C", ",").replace("%2c", ",")
    for pat in (rf"!3d{_NUM}!4d{_NUM}", rf"[?&](?:q|query|ll|destination|daddr|center)=(?:loc:)?{_NUM},\s*{_NUM}",
                rf"geo:{_NUM},{_NUM}", rf"/search/{_NUM},\+?{_NUM}", rf"/place/{_NUM},\+?{_NUM}", rf"@{_NUM},{_NUM}",
                rf"^\s*{_NUM}\s*,\s*{_NUM}\s*$"):
        m = re.search(pat, t, re.M)
        if m:
            lat, lng = float(m.group(1)), float(m.group(2))
            if -90 <= lat <= 90 and -180 <= lng <= 180 and (lat, lng) != (0.0, 0.0):
                return lat, lng
    return None


def _label_from(text: str, url: str | None) -> str | None:
    lines = [l.strip() for l in (text or "").splitlines() if l.strip() and not l.strip().startswith("http")]
    if lines:
        return lines[0][:300]
    m = re.search(r"/place/([^/@]+)", url or "")
    if m:
        from urllib.parse import unquote_plus
        return unquote_plus(m.group(1))[:300]
    return None


def resolve_maps_text(text: str, client=None):
    """Shared text from Google Maps ('Place name\\nhttps://maps.app.goo.gl/xyz') → (lat, lng, label)
    or None. Follows short-link redirects ONLY within Google hosts (no open proxy)."""
    import httpx
    from urllib.parse import urlparse
    direct = coords_in(text)
    urls = _URL_RE.findall(text or "")
    if direct and not urls:
        return direct[0], direct[1], _label_from(text, None)
    own = client is None
    client = client or httpx.Client(timeout=8, headers={"User-Agent": "Mozilla/5.0 (Linux; Android 13) RecoverIQ"})
    try:
        for url in urls[:2]:
            c = coords_in(url)
            if c:
                return c[0], c[1], _label_from(text, url)
            cur = url
            for _ in range(6):
                host = (urlparse(cur).hostname or "").lower()
                if host not in _ALLOWED:
                    break
                r = client.get(cur, follow_redirects=False)
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    nxt = r.headers["location"]
                    if nxt.startswith("/"):
                        nxt = f"{urlparse(cur).scheme}://{host}{nxt}"
                    c = coords_in(nxt)
                    if c:
                        return c[0], c[1], _label_from(text, nxt)
                    cur = nxt
                    continue
                if r.status_code == 200:
                    body = r.text[:400000]
                    c = coords_in(str(r.url)) or coords_in(body)
                    if not c:
                        m = re.search(r"\[null,null,(-?\d{1,3}\.\d{4,}),(-?\d{1,3}\.\d{4,})\]", body)
                        if m:
                            c = (float(m.group(1)), float(m.group(2)))
                    if c:
                        return c[0], c[1], _label_from(text, cur)
                break
        return (direct[0], direct[1], _label_from(text, None)) if direct else None
    except Exception:
        return (direct[0], direct[1], _label_from(text, None)) if direct else None
    finally:
        if own:
            client.close()
