"""READ-ONLY report: how well does geocoding place customers from the ADDRESS TEXT?

Ground truth = where the FOS actually stood at the door: visits with a good GPS fix (≤ 50 m, not
fake GPS) where the FOS ticked "Location correct" or collected money. For each such address we
measure the distance between Google's pin (from the text) and the real doorstep GPS.

Nothing is written to the database. Output: geocode_accuracy_<date>.xlsx next to this file, plus a
summary printed to the console.

Run on the server (same folder as manage.py, venv active):
    python geocode_accuracy_report.py              # current month's cases
    python geocode_accuracy_report.py --all        # every month
    python geocode_accuracy_report.py --loose      # also count visits without "location correct"/paid
"""
from __future__ import annotations

import argparse
import math
import os
import statistics
import sys
from collections import defaultdict
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import models  # noqa: E402
from app.database import SessionLocal  # noqa: E402

BANDS = [100, 250, 500, 1000, 2000, 5000]
ORDER = ["rooftop", "street", "locality", "pincode", "city", "none", "?"]
LABEL = {"rooftop": "Building", "street": "Street", "locality": "Area only", "pincode": "Pincode centre",
         "city": "City only", "none": "Not found", "?": "Unknown"}


def hav(a, b, c, d):
    r = 6371000.0
    p1, p2 = math.radians(a), math.radians(c)
    dp, dl = math.radians(c - a), math.radians(d - b)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    f, c = math.floor(k), math.ceil(k)
    return xs[f] if f == c else xs[f] + (xs[c] - xs[f]) * (k - f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="all months (default: current month)")
    ap.add_argument("--loose", action="store_true", help="use every good-GPS visit, not only confirmed ones")
    a = ap.parse_args()

    db = SessionLocal()
    from app.routers.cases import _current_period
    cq = db.query(models.Case).filter(models.Case.removed.isnot(True))
    if not a.all:
        cq = cq.filter(models.Case.period == _current_period())
    cases = {c.id: c for c in cq.all()}
    print(f"Cases in scope: {len(cases)} ({'all months' if a.all else _current_period()})")

    # 1) Precision mix — how exactly Google could place each address line from its text
    mix = defaultdict(lambda: defaultdict(int))
    for c in cases.values():
        for slot, addr, pin, prec, lat in (
                (1, c.address, c.pincode, c.geo_precision, c.geo_lat if c.geo_lat is not None else c.latitude),
                (2, c.address2, c.pincode2, c.geo_precision2, c.latitude2),
                (3, c.address3, c.pincode3, c.geo_precision3, c.latitude3)):
            if not (addr or pin):
                continue
            if prec == "field" and slot != 1:
                k = "field (re-pinned)"
            elif lat is None:
                k = "not tried" if c.geo_attempted_at is None else "none"
            else:
                k = prec or "?"
            mix[slot][k] += 1

    # 2) Real error vs doorstep GPS
    vq = db.query(models.Visit).filter(models.Visit.case_id.in_(list(cases) or [-1]),
                                      models.Visit.latitude.isnot(None), models.Visit.longitude.isnot(None))
    per = defaultdict(list)           # (case_id, slot) -> [(lat,lng)]
    for v in vq.all():
        if getattr(v, "gps_mock", False):
            continue
        acc = getattr(v, "gps_accuracy", None)
        if acc is None or acc > 50:
            continue
        strong = bool(v.location_correct) or bool(v.paid)
        if not strong and not a.loose:
            continue
        slot = str(getattr(v, "address_slot", None) or "1")
        if slot not in ("1", "2", "3"):
            continue
        per[(v.case_id, int(slot))].append((v.latitude, v.longitude))

    rows = []
    for (cid, slot), pts in per.items():
        c = cases[cid]
        if slot == 1:
            glat, glng, prec = c.geo_lat, c.geo_lng, c.geo_precision      # geocoder's guess is kept separately
            addr, pin = c.address, c.pincode
        else:
            prec = getattr(c, f"geo_precision{slot}")
            if prec == "field":
                continue                                                  # geocode guess overwritten — can't compare
            glat, glng = getattr(c, f"latitude{slot}"), getattr(c, f"longitude{slot}")
            addr, pin = getattr(c, f"address{slot}"), getattr(c, f"pincode{slot}")
        if glat is None or glng is None:
            continue
        lat = statistics.median(p[0] for p in pts)
        lng = statistics.median(p[1] for p in pts)
        d = hav(glat, glng, lat, lng)
        rows.append({"case_id": cid, "account": c.account_no, "customer": c.customer_name, "bank": c.bank,
                     "product": c.product, "slot": slot, "precision": prec or "?", "address": addr, "pincode": pin,
                     "visits": len(pts), "error_m": round(d), "pin": f"{glat:.6f},{glng:.6f}",
                     "door": f"{lat:.6f},{lng:.6f}"})

    def summarize(rs):
        xs = [r["error_m"] for r in rs]
        out = {"n": len(xs), "median": pct(xs, .5), "p75": pct(xs, .75), "p90": pct(xs, .9)}
        for b in BANDS:
            out[f"≤{b}m"] = (sum(x <= b for x in xs) / len(xs) * 100) if xs else None
        return out

    by = defaultdict(list)
    for r in rows:
        by[r["precision"]].append(r)
    summ = [("ALL", summarize(rows))] + [(LABEL.get(k, k), summarize(by[k])) for k in ORDER if by.get(k)]

    # console
    print("\nPrecision mix (address 1):", dict(mix[1]))
    print(f"\nCompared against doorstep GPS: {len(rows)} addresses"
          f" ({'all good-GPS visits' if a.loose else 'confirmed: location-correct or paid'})")
    print(f"{'Precision':16}{'n':>6}{'median':>9}{'p75':>8}{'p90':>8}{'≤250m':>8}{'≤500m':>8}{'≤1km':>8}{'≤2km':>8}")
    for name, s in summ:
        f = lambda v: "—" if v is None else f"{v:.0f}"
        print(f"{name:16}{s['n']:>6}{f(s['median']):>9}{f(s['p75']):>8}{f(s['p90']):>8}"
              f"{f(s['≤250m']):>7}%{f(s['≤500m']):>7}%{f(s['≤1000m']):>7}%{f(s['≤2000m']):>7}%")

    # Excel
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active; ws.title = "Summary"
    ws.append(["Geocoding accuracy vs FOS doorstep GPS", "", f"{'All months' if a.all else _current_period()}"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(["Error = distance from the pin made from the address text to where the FOS confirmed the door."])
    ws.append([])
    head = ["Pin precision", "Addresses", "Median error (m)", "75% within (m)", "90% within (m)"] + [f"% ≤ {b} m" for b in BANDS]
    ws.append(head)
    for c in ws[4]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1D4ED8")
    for name, s in summ:
        ws.append([name, s["n"], s["median"] and round(s["median"]), s["p75"] and round(s["p75"]),
                   s["p90"] and round(s["p90"])] + [s[f"≤{b}m"] and round(s[f"≤{b}m"], 1) for b in BANDS])
    ws.append([]); ws.append(["Precision mix (how exactly each address line could be placed from its text)"])
    ws[ws.max_row][0].font = Font(bold=True)
    keys = sorted({k for m in mix.values() for k in m})
    ws.append(["Address line"] + keys)
    for slot in (1, 2, 3):
        ws.append([f"Address {slot}"] + [mix[slot].get(k, 0) for k in keys])
    for i, w in enumerate([22, 12, 16, 15, 15] + [11] * len(BANDS), 1):
        ws.column_dimensions[chr(64 + i)].width = w

    d = wb.create_sheet("Worst pins")
    cols = ["case_id", "account", "customer", "bank", "product", "slot", "precision", "error_m", "visits",
            "address", "pincode", "pin", "door"]
    d.append(cols + ["Open pin", "Open door"])
    for c in d[1]:
        c.font = Font(bold=True)
    for r in sorted(rows, key=lambda x: -x["error_m"]):
        d.append([r[k] for k in cols] + [f"https://maps.google.com/?q={r['pin']}", f"https://maps.google.com/?q={r['door']}"])
    d.freeze_panes = "A2"

    fn = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"geocode_accuracy_{date.today().isoformat()}.xlsx")
    wb.save(fn)
    print(f"\nSaved: {fn}")
    db.close()


if __name__ == "__main__":
    main()
