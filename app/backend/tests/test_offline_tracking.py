"""Offline GPS buffering: fixes taken without internet are uploaded later with their real time,
duplicates are skipped, a wrong phone clock is corrected, and the route returns every point with time."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="offtrack-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal
from app.main import app
from app.security import create_access_token

IST = timezone(timedelta(hours=5, minutes=30))


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class OfflineTrackingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        f = models.User(name="Fos", email="f@x", role="fos", is_active=True, emp_code="FO1")
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True, emp_code="AD1")
        db.add_all([f, a]); db.commit()
        cls.fid, cls.aid = f.id, a.id
        db.close()
        cls.c = TestClient(app)

    def test_batch_keeps_real_time_and_dedupes(self):
        F = tok(self.fid, "fos")
        now = datetime.now(timezone.utc)
        base = now - timedelta(minutes=40)
        pings = [{"latitude": 17.70 + i * 0.001, "longitude": 83.20, "accuracy": 8, "recorded_at": iso(base + timedelta(seconds=10 * i))}
                 for i in range(30)]
        r = self.c.post("/api/tracking/ping/batch", json={"pings": pings, "sent_at": iso(now)}, headers=F)
        self.assertEqual(r.json(), {"stored": 30, "skipped": 0})
        r = self.c.post("/api/tracking/ping/batch", json={"pings": pings, "sent_at": iso(now)}, headers=F)
        self.assertEqual(r.json(), {"stored": 0, "skipped": 30})       # re-upload is harmless
        day = now.astimezone(IST).strftime("%Y-%m-%d")
        route = self.c.get(f"/api/tracking/officer/{self.fid}/route?date={day}", headers=tok(self.aid, "admin")).json()
        self.assertGreaterEqual(len(route), 28)
        t0 = datetime.fromisoformat(route[0]["created_at"].replace("Z", "+00:00"))
        if t0.tzinfo is None:
            t0 = t0.replace(tzinfo=timezone.utc)
        self.assertLess(abs((t0 - base).total_seconds()), 2)             # the time the fix was TAKEN
        self.assertTrue(route[0]["uploaded_late"])

    def test_wrong_phone_clock_corrected(self):
        F = tok(self.fid, "fos")
        now = datetime.now(timezone.utc)
        phone_now = now - timedelta(hours=1)                            # phone clock 1 h behind
        taken = phone_now - timedelta(minutes=5)                        # really taken 5 min ago
        r = self.c.post("/api/tracking/ping/batch",
                        json={"pings": [{"latitude": 18.0, "longitude": 84.0, "recorded_at": iso(taken)}], "sent_at": iso(phone_now)}, headers=F)
        self.assertEqual(r.json()["stored"], 1)
        db = SessionLocal()
        p = db.query(models.LocationPing).filter(models.LocationPing.latitude == 18.0).one()
        t = p.created_at if p.created_at.tzinfo else p.created_at.replace(tzinfo=timezone.utc)
        self.assertLess(abs((t - (now - timedelta(minutes=5))).total_seconds()), 5)
        db.close()

    def test_live_ping_uses_fix_time(self):
        F = tok(self.fid, "fos")
        taken = datetime.now(timezone.utc) - timedelta(seconds=20)
        r = self.c.post("/api/tracking/ping", json={"latitude": 19.0, "longitude": 85.0, "accuracy": 5, "recorded_at": iso(taken)}, headers=F)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json().get("uploaded_late"))


if __name__ == "__main__":
    unittest.main()
