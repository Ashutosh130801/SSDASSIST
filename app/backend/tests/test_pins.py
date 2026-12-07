"""📍 Pin improvement: Maps-share pins, phone geocoder suggestions, visit re-pin of wrong pins, TL approvals."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="pins-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app import models, pins
from app.database import SessionLocal
from app.main import app
from app.routers.cases import _current_period
from app.security import create_access_token


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


class PinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        tl = models.User(name="Lead One", email="tl@x", role="teamlead", is_active=True, emp_code="TL1")
        db.add(tl); db.commit()
        f = models.User(name="Fos A", email="f@x", role="fos", is_active=True, emp_code="F1", team_lead_id=tl.id)
        db.add(f); db.commit()
        per = _current_period()
        # weak pin (area only) and a precise-looking pin (rooftop)
        weak = models.Case(bank="ICICI", product="X", period=per, customer_name="Weak", account_no="W1", address="Gandhi Nagar Vizag",
                           pincode="530016", latitude=17.70, longitude=83.30, geo_lat=17.70, geo_lng=83.30,
                           geo_precision="locality", location_source="geocoded", assigned_fos_id=f.id, team_lead="Lead One")
        strong = models.Case(bank="ICICI", product="X", period=per, customer_name="Strong", account_no="S1", address="12 MG Road Vizag",
                             pincode="530016", latitude=17.70, longitude=83.30, geo_lat=17.70, geo_lng=83.30,
                             geo_precision="rooftop", location_source="geocoded", assigned_fos_id=f.id, team_lead="Lead One")
        nopin = models.Case(bank="ICICI", product="X", period=per, customer_name="NoPin", account_no="N1", address="Rajiv Colony",
                            pincode="530017", assigned_fos_id=f.id, team_lead="Lead One")
        db.add_all([weak, strong, nopin]); db.commit()
        cls.ids = dict(tl=tl.id, f=f.id, weak=weak.id, strong=strong.id, nopin=nopin.id)
        cls.F, cls.TL = tok(f.id, "fos"), tok(tl.id, "teamlead")
        db.close()
        cls.c = TestClient(app)

    def test_coords_parsing(self):
        self.assertEqual(pins.coords_in("https://www.google.com/maps/place/X/@17.71,83.29,17z/data=!3d17.7123!4d83.2987"), (17.7123, 83.2987))
        self.assertEqual(pins.coords_in("https://maps.google.com/?q=17.7001,83.3002"), (17.7001, 83.3002))
        self.assertEqual(pins.coords_in("17.700100, 83.300200"), (17.7001, 83.3002))
        self.assertIsNone(pins.coords_in("Durga temple, Vizag"))
        self.assertEqual(pins.resolve_maps_text("Shop\nhttps://maps.google.com/?q=17.71,83.31")[:2], (17.71, 83.31))

    def test_maps_share_weak_applies_strong_needs_approval(self):
        r = self.c.post(f"/api/pins/from-maps/{self.ids['weak']}", json={"slot": "1", "lat": 17.712, "lng": 83.301, "label": "Ravi house"}, headers=self.F)
        self.assertEqual(r.status_code, 200, r.text); self.assertTrue(r.json()["applied"])
        db = SessionLocal(); c = db.get(models.Case, self.ids["weak"])
        self.assertEqual(c.location_source, "fos_maps"); self.assertAlmostEqual(c.latitude, 17.712)
        self.assertEqual(c.geo_precision, "locality")          # Google's guess kept for the accuracy report
        db.close()
        r = self.c.post(f"/api/pins/from-maps/{self.ids['strong']}", json={"slot": "1", "lat": 17.72, "lng": 83.31}, headers=self.F)
        self.assertTrue(r.json()["pending"])
        lst = self.c.get("/api/pin-requests", headers=self.TL).json()
        req = [x for x in lst["rows"] if x["case_id"] == self.ids["strong"]][0]
        self.assertEqual(self.c.post(f"/api/pin-requests/{req['id']}/decide", json={"approve": True}, headers=self.F).status_code, 403)
        self.assertEqual(self.c.post(f"/api/pin-requests/{req['id']}/decide", json={"approve": True}, headers=self.TL).status_code, 200)
        db = SessionLocal(); c = db.get(models.Case, self.ids["strong"])
        self.assertEqual(c.location_source, "fos_maps"); self.assertAlmostEqual(c.latitude, 17.72); db.close()
        # outside India rejected
        self.assertEqual(self.c.post(f"/api/pins/from-maps/{self.ids['weak']}", json={"slot": "1", "lat": 51.5, "lng": -0.1}, headers=self.F).status_code, 422)

    def test_phone_geocoder(self):
        items = self.c.get("/api/pins/candidates", headers=self.F).json()["items"]
        self.assertTrue(any(i["case_id"] == self.ids["nopin"] for i in items))
        self.assertFalse(any(i["case_id"] == self.ids["strong"] for i in items))
        r = self.c.post("/api/pins/suggest", json={"items": [
            {"case_id": self.ids["nopin"], "slot": "1", "lat": 17.73, "lng": 83.32, "precision": "street", "postal": "530017"},
        ]}, headers=self.F).json()
        self.assertEqual(r["applied"], 1)
        db = SessionLocal(); c = db.get(models.Case, self.ids["nopin"])
        self.assertEqual(c.location_source, "phone"); self.assertEqual(c.geo_precision, "street"); self.assertIsNotNone(c.phone_geo_at)
        db.close()
        # wrong pincode / not better → ignored
        r = self.c.post("/api/pins/suggest", json={"items": [
            {"case_id": self.ids["nopin"], "slot": "1", "lat": 17.9, "lng": 83.5, "precision": "street", "postal": "999999"}]}, headers=self.F).json()
        self.assertEqual(r["applied"], 0)

    def test_visit_far_from_weak_pin_repins(self):
        db = SessionLocal()
        c = models.Case(bank="ICICI", product="X", period=_current_period(), customer_name="FarWeak", account_no="FW1",
                        address="Some colony", pincode="530016", latitude=17.70, longitude=83.30, geo_lat=17.70, geo_lng=83.30,
                        geo_precision="pincode", location_source="geocoded", assigned_fos_id=self.ids["f"], team_lead="Lead One")
        db.add(c); db.commit(); cid = c.id; db.close()
        # 8 km away from a pincode-centre pin, good GPS, location correct
        r = self.c.post("/api/visits", data={"case_id": cid, "latitude": 17.77, "longitude": 83.33, "gps_accuracy": 12,
                                             "location_correct": "true", "address_slot": "1", "disposition": "RTP"}, headers=self.F)
        self.assertEqual(r.status_code, 200, r.text)
        db = SessionLocal(); c = db.get(models.Case, cid)
        self.assertEqual(c.location_source, "field"); self.assertAlmostEqual(c.latitude, 17.77); db.close()


if __name__ == "__main__":
    unittest.main()
