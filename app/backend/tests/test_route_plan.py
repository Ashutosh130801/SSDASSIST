"""🗺️ Daily route plans: selection, PTP priority, order, add/remove, visits, off-plan, carry-over, TL views."""
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="rplan-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app import models, route_plan as rp
from app.database import SessionLocal
from app.main import app
from app.routers.cases import _current_period
from app.security import create_access_token


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


class RoutePlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        tl = models.User(name="Lead One", email="tl@x", role="teamlead", is_active=True, emp_code="TL1")
        tl2 = models.User(name="Lead Two", email="tl2@x", role="teamlead", is_active=True, emp_code="TL2")
        db.add_all([tl, tl2]); db.commit()
        f = models.User(name="Fos A", email="f@x", role="fos", is_active=True, emp_code="F1", team_lead_id=tl.id,
                        home_lat=17.70, home_lng=83.20)
        db.add(f); db.commit()
        per, today = _current_period(), rp.today()
        ids = []
        # 30 cases along a line east of home; #29 is far away but a PTP due today
        for i in range(30):
            c = models.Case(bank="ICICI", product="X", period=per, customer_name=f"C{i:02d}", account_no=f"A{i}",
                            address=f"Street {i}", pincode="530016", latitude=17.70, longitude=83.20 + 0.01 * (i + 1),
                            geo_precision="street", location_source="geocoded", assigned_fos_id=f.id,
                            pending_amount=10000, team_lead="Lead One")
            if i == 22:
                c.principal_outstanding = 500000          # high POS, a bit further away
            if i == 18:
                c.stab_amount = 90000                     # high STAB
            if i == 29:
                c.disposition, c.follow_up_date = "PTP", today
                c.longitude = 84.5
            db.add(c); db.flush(); ids.append(c.id)
        nop = models.Case(bank="ICICI", product="X", period=per, customer_name="NoPin", account_no="NP", address="Somewhere",
                          assigned_fos_id=f.id, team_lead="Lead One")
        db.add(nop); db.commit()
        cls.ids, cls.f, cls.tl, cls.nop = ids, f.id, tl.id, nop.id
        cls.F, cls.TL, cls.TL2 = tok(f.id, "fos"), tok(tl.id, "teamlead"), tok(tl2.id, "teamlead")
        db.close()
        cls.c = TestClient(app)

    def test_1_generate_and_ptp_priority(self):
        r = self.c.post("/api/route-plan/me/generate", json={}, headers=self.F)
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        active = [s for s in d["stops"] if s["status"] != "removed"]
        self.assertEqual(len(active), 10)
        self.assertEqual(active[0]["customer"], "C00")           # day starts at the stop nearest to home
        ptp = next(x for x in active if x["customer"] == "C29")     # far-away PTP is included and required…
        self.assertTrue(ptp["ptp"] and ptp["required"])
        self.assertEqual(active[-1]["customer"], "C29")           # …but routed efficiently (it's the farthest → last)
        hp = {x["customer"]: x["reason"] for x in active if x["high_value"]}
        self.assertEqual(hp, {"C22": "high_pos", "C18": "high_stab"})
        lons = [int(x["customer"][1:]) for x in active]          # a straight sweep east along the line
        self.assertEqual(lons, sorted(lons))
        self.assertEqual(d["no_location"][0]["customer"], "NoPin")

    def test_2_first_case_add_remove_visit_offplan(self):
        d = self.c.post("/api/route-plan/me/generate", json={"first_case_id": self.ids[20]}, headers=self.F).json()
        act = [s for s in d["stops"] if s["status"] != "removed"]
        self.assertEqual(act[0]["case_id"], self.ids[20])
        # add extra stops beyond 10 — unlimited
        for k in (25, 26):
            d = self.c.post("/api/route-plan/me/stops", json={"case_id": self.ids[k]}, headers=self.F).json()
        self.assertEqual(d["summary"]["planned"], 12)
        # required PTP stop needs a reason
        ptp = next(s for s in d["stops"] if s["ptp"])
        self.assertEqual(self.c.post(f"/api/route-plan/me/stops/{ptp['stop_id']}/remove", json={}, headers=self.F).status_code, 400)
        nearby = next(s for s in d["stops"] if s["reason"] == "nearby")
        d = self.c.post(f"/api/route-plan/me/stops/{nearby['stop_id']}/remove", json={"reason": "Address not found"}, headers=self.F).json()
        self.assertEqual(d["summary"]["removed"], 1)
        # visit a planned case and an unplanned one
        plan_case = act[0]["case_id"]
        for cid in (plan_case, self.ids[28]):
            r = self.c.post("/api/visits", data={"case_id": cid, "latitude": 17.70, "longitude": 83.4, "gps_accuracy": 10,
                                                 "disposition": "RTP"}, headers=self.F)
            self.assertEqual(r.status_code, 200, r.text)
        d = self.c.get("/api/route-plan/me", headers=self.F).json()
        self.assertEqual(d["summary"]["visited"], 1)
        self.assertEqual(d["summary"]["off_plan"], 1)
        self.assertEqual(d["stops"][0]["status"], "visited")
        # regenerate keeps visited + added stops
        d = self.c.post("/api/route-plan/me/generate", json={}, headers=self.F).json()
        cids = {s["case_id"] for s in d["stops"]}
        self.assertTrue({plan_case, self.ids[25], self.ids[26]} <= cids)

    def test_3_team_views_and_export(self):
        t = self.c.get("/api/route-plan/team", headers=self.TL).json()
        self.assertEqual([r["user_id"] for r in t["rows"]], [self.f])
        self.assertEqual(self.c.get("/api/route-plan/team", headers=self.TL2).json()["rows"], [])
        one = self.c.get(f"/api/route-plan/team/{self.f}", headers=self.TL).json()
        self.assertIn("actual_route", one)
        self.assertEqual(self.c.get(f"/api/route-plan/team/{self.f}", headers=self.TL2).status_code, 404)
        self.assertEqual(self.c.post(f"/api/route-plan/team/{self.f}/push", json={"case_id": self.ids[27]}, headers=self.TL).status_code, 200)
        one = self.c.get(f"/api/route-plan/team/{self.f}", headers=self.TL).json()
        pushed = next(s for s in one["stops"] if s["case_id"] == self.ids[27])
        self.assertEqual(pushed["reason"], "tl_push"); self.assertTrue(pushed["required"])
        self.assertEqual(self.c.post(f"/api/route-plan/team/{self.f}/review", json={"note": "Good"}, headers=self.TL).status_code, 200)
        r = self.c.get("/api/route-plan/team-export.xlsx", headers=self.TL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.c.put(f"/api/route-plan/team/{self.f}/size", json={"size": 12}, headers=self.TL).json()["size"], 12)

    def test_35_nearby(self):
        d = self.c.get("/api/route-plan/me", headers=self.F).json()
        st = next(x for x in d["stops"] if x["status"] == "pending" and x["lat"] is not None)
        self.assertIn("nearby_count", st)
        r = self.c.get(f"/api/route-plan/me/nearby?case_id={st['case_id']}&radius_km=5", headers=self.F).json()
        in_plan = {x["case_id"] for x in d["stops"] if x["status"] != "removed"}
        self.assertTrue(r["items"])
        self.assertFalse(any(x["case_id"] in in_plan for x in r["items"]))
        self.assertTrue(all(x["distance_km"] <= 5 for x in r["items"]))
        r2 = self.c.get("/api/route-plan/me/nearby?lat=17.70&lng=83.25&radius_km=1", headers=self.F).json()
        self.assertTrue(all(x["distance_km"] <= 1 for x in r2["items"]))

    def test_37_pinned_reorder(self):
        d = self.c.post("/api/route-plan/me/generate", json={"clear_first": True}, headers=self.F).json()
        opn = [x for x in d["stops"] if x["status"] == "pending"]
        far = opn[-1]                                  # farthest stop, moved by hand to 2nd place
        ids = [x["stop_id"] for x in opn]
        ids.remove(far["stop_id"]); ids.insert(1, far["stop_id"])
        d = self.c.post("/api/route-plan/me/reorder", json={"stop_ids": ids, "moved_stop_id": far["stop_id"]}, headers=self.F).json()
        opn = [x for x in d["stops"] if x["status"] == "pending"]
        self.assertEqual(opn[1]["stop_id"], far["stop_id"])
        self.assertTrue(opn[1]["pinned"])
        self.assertEqual(sum(1 for x in opn if x["pinned"]), 1)
        # after the far stop, the route sweeps back efficiently (no zig-zag): longitudes fall monotonically
        lons = [x["lng"] for x in opn[2:] if x["lng"] is not None]
        self.assertEqual(lons, sorted(lons, reverse=True))
        # re-optimise from here keeps the hand placement
        d = self.c.post("/api/route-plan/me/reorder", json={"optimize": True}, headers=self.F).json()
        opn = [x for x in d["stops"] if x["status"] == "pending"]
        self.assertEqual(opn[1]["stop_id"], far["stop_id"])
        # rebuild forgets it
        d = self.c.post("/api/route-plan/me/generate", json={}, headers=self.F).json()
        self.assertFalse(any(x["pinned"] for x in d["stops"]))

    def test_38_routing_and_heading(self):
        from app import routing
        from unittest import mock
        cid = self.ids[3]
        r = self.c.get(f"/api/route-plan/route?from_lat=17.70&from_lng=83.20&case_id={cid}", headers=self.F).json()
        self.assertEqual(r["source"], "straight")                      # no OSRM_URL → straight line fallback
        self.assertTrue(r["distance_m"] > 0 and len(r["coords"]) == 2)
        # OSRM response is turned into a route + spoken-style steps
        fake = {"code": "Ok", "routes": [{"distance": 4200.0, "duration": 600.0,
                "geometry": {"coordinates": [[83.20, 17.70], [83.22, 17.71], [83.24, 17.70]]},
                "legs": [{"steps": [
                    {"name": "MG Road", "distance": 300, "maneuver": {"type": "depart", "bearing_after": 90, "location": [83.2, 17.7]}},
                    {"name": "Beach Road", "distance": 900, "maneuver": {"type": "turn", "modifier": "left", "location": [83.22, 17.71]}},
                    {"name": "", "distance": 0, "maneuver": {"type": "arrive", "location": [83.24, 17.70]}}]}]}]}
        class R:
            status_code = 200
            def json(self): return fake
        with mock.patch.object(routing, "get_settings") as gs, mock.patch("httpx.get", return_value=R()):
            gs.return_value.osrm_url = "http://osrm:5000"
            out = routing.route(17.70, 83.20, 17.70, 83.24)
        self.assertEqual(out["source"], "osrm")
        self.assertEqual(out["coords"][1], [17.71, 83.22])
        self.assertEqual(out["steps"][1]["text"], "Turn left onto Beach Road")
        self.assertIn("arrived", out["steps"][-1]["text"])
        # heading → visible on the live map payload
        self.assertEqual(self.c.post("/api/route-plan/me/heading", json={"case_id": cid, "distance_m": 900, "duration_s": 180,
                                     "route": [[17.7, 83.2], [17.7, 83.23]]}, headers=self.F).status_code, 200)
        db = SessionLocal()
        db.add(models.LocationPing(officer_id=self.f, latitude=17.70, longitude=83.21)); db.commit(); db.close()
        admin = SessionLocal(); a = models.User(name="Adm", email="adm@x", role="admin", is_active=True); admin.add(a); admin.commit()
        A = tok(a.id, "admin"); admin.close()
        live = self.c.get("/api/tracking/live", headers=A).json()
        me = next(x for x in live if x["officer_id"] == self.f)
        self.assertEqual(me["going_to"]["case_id"], cid)
        self.assertIn("planned", me["plan"])
        self.c.post("/api/route-plan/me/heading", json={}, headers=self.F)
        live = self.c.get("/api/tracking/live", headers=A).json()
        self.assertIsNone(next(x for x in live if x["officer_id"] == self.f)["going_to"])

    def test_4_carry_over(self):
        db = SessionLocal()
        u = db.get(models.User, self.f)
        tomorrow = rp.today() + timedelta(days=1)
        today_plan = rp.get_plan(db, u.id, rp.today())
        missed = {s.case_id for s in db.query(models.RoutePlanStop).filter_by(plan_id=today_plan.id)
                  .filter(models.RoutePlanStop.visited_at.is_(None), models.RoutePlanStop.removed.isnot(True)).all()}
        p2 = rp.build(db, u, tomorrow)
        db.commit()
        stops = db.query(models.RoutePlanStop).filter_by(plan_id=p2.id).all()
        self.assertTrue(any(s.reason == "carry" for s in stops) or missed & {s.case_id for s in stops})
        db.close()


if __name__ == "__main__":
    unittest.main()
