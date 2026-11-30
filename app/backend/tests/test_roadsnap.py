"""Road snapping (Mapbox Map Matching, mocked): snapped segments drawn, each chunk sent once (cache),
monthly free-tier cap respected, no token / Mapbox down → raw GPS, activity stored from the phone."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="roadsnap-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.environ["MAPBOX_TOKEN"] = ""
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app import models, roadsnap, services as svc
from app.database import SessionLocal
from app.main import app
from app.security import create_access_token

IST = timezone(timedelta(hours=5, minutes=30))
CALLS = []


class FakeResp:
    status_code = 200

    def __init__(self, coords):
        self._c = coords

    def json(self):
        pts = [[float(x.split(",")[0]) + 0.00001, float(x.split(",")[1])] for x in self._c.split(";")]
        return {"code": "Ok", "matchings": [{"confidence": 0.9, "distance": 1234.0, "geometry": {"coordinates": pts}}]}


def fake_get(url, timeout=None, params=None):
    CALLS.append(url)
    return FakeResp(url.rsplit("/", 1)[1])


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class RoadSnapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        f = models.User(name="Fos", email="f@x", role="fos", is_active=True, emp_code="FO1")
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True, emp_code="AD1")
        db.add_all([f, a]); db.commit()
        cls.fid, cls.aid = f.id, a.id
        db.close()
        cls.c = TestClient(app)
        # yesterday's route: 250 moving points every 10 s, ~22 m apart → 3 chunks of ≤100
        base = datetime.now(IST).replace(hour=11, minute=0, second=0, microsecond=0) - timedelta(days=1)
        cls.day = base.strftime("%Y-%m-%d")
        pings = [{"latitude": 17.70 + i * 0.0002, "longitude": 83.20, "accuracy": 8, "speed": 6,
                  "activity": "vehicle", "recorded_at": iso(base + timedelta(seconds=10 * i))} for i in range(250)]
        r = cls.c.post("/api/tracking/ping/batch", json={"pings": pings}, headers=tok(cls.fid, "fos"))
        assert r.json()["stored"] == 250, r.text

    def get(self):
        return self.c.get(f"/api/tracking/officer/{self.fid}/route-snapped?date={self.day}", headers=tok(self.aid, "admin")).json()

    def test_1_no_token_raw(self):
        d = self.get()
        self.assertFalse(d["snapped"]); self.assertIn("token", d["reason"]); self.assertGreater(d["raw_km"], 4)

    def test_2_snaps_and_caches(self):
        db = SessionLocal()
        svc.save(db, "field", None, {"snap_to_roads": True, "mapbox_monthly_cap": 90000}, {"mapbox_token": "pk.test"}, None); db.commit()
        db.close()
        CALLS.clear()
        with mock.patch.object(roadsnap.httpx, "get", side_effect=fake_get):
            d = self.get()
            self.assertTrue(d["snapped"]); self.assertEqual(len(CALLS), 3)
            self.assertTrue(all(s["snapped"] for s in d["segments"]))
            self.assertIn("/mapbox/driving/", CALLS[0])                 # vehicle activity → driving profile
            self.assertEqual(d["usage"]["used"], 3)
            d2 = self.get()                                               # cached → no new Mapbox calls
            self.assertEqual(len(CALLS), 3); self.assertEqual(d2["segments"], d["segments"])
        db = SessionLocal()
        self.assertEqual(db.query(models.LocationPing).filter(models.LocationPing.activity == "vehicle").count(), 250)
        db.close()

    def test_3_cap_reached_falls_back(self):
        db = SessionLocal()
        db.query(models.RouteSnapCache).delete(); db.commit()
        svc.save(db, "field", None, {"mapbox_monthly_cap": 4}, None, None); db.commit()   # 3 already used → only 1 more allowed
        db.close()
        CALLS.clear()
        with mock.patch.object(roadsnap.httpx, "get", side_effect=fake_get):
            d = self.get()
        self.assertEqual(len(CALLS), 1)
        self.assertIn("limit reached", d["reason"])
        self.assertEqual(sum(1 for s in d["segments"] if s["snapped"]), 1)
        self.assertEqual(sum(1 for s in d["segments"] if not s["snapped"]), 2)

    def test_4_mapbox_down_raw(self):
        db = SessionLocal()
        db.query(models.RouteSnapCache).delete(); db.commit()
        svc.save(db, "field", None, {"mapbox_monthly_cap": 90000}, None, None); db.commit()
        db.close()
        with mock.patch.object(roadsnap.httpx, "get", side_effect=OSError("network down")):
            d = self.get()
        self.assertFalse(d["snapped"]); self.assertIn("unavailable", d["reason"])


if __name__ == "__main__":
    unittest.main()
