"""Live map: an officer moving east gets heading ~90° and moving=True; one standing still gets no arrow."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="liveheading-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app import models
from app.main import app
from app.security import create_access_token


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class LiveHeadingTests(unittest.TestCase):
    def test_heading_and_still(self):
        db = SessionLocal()
        f1 = models.User(name="Mover", email="m@x", role="fos", is_active=True, emp_code="M1")
        f2 = models.User(name="Still", email="s@x", role="fos", is_active=True, emp_code="S1")
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True, emp_code="A1")
        db.add_all([f1, f2, a]); db.commit()
        ids = (f1.id, f2.id, a.id); db.close()
        c = TestClient(app)
        now = datetime.now(timezone.utc)
        east = [{"latitude": 17.70, "longitude": 83.20 + i * 0.0005, "accuracy": 8, "activity": "vehicle",
                 "recorded_at": iso(now - timedelta(seconds=60 - 10 * i))} for i in range(5)]
        self.assertEqual(c.post("/api/tracking/ping/batch", json={"pings": east, "sent_at": iso(now)}, headers=tok(ids[0], "fos")).status_code, 200)
        still = [{"latitude": 17.71, "longitude": 83.21, "accuracy": 8, "activity": "still",
                  "recorded_at": iso(now - timedelta(seconds=40 - 10 * i))} for i in range(3)]
        c.post("/api/tracking/ping/batch", json={"pings": still, "sent_at": iso(now)}, headers=tok(ids[1], "fos"))
        live = {o["officer_id"]: o for o in c.get("/api/tracking/live", headers=tok(ids[2], "admin")).json()}
        m = live[ids[0]]
        self.assertTrue(m["moving"])
        self.assertAlmostEqual(m["heading"], 90, delta=5)
        s = live[ids[1]]
        self.assertFalse(s["moving"])


if __name__ == "__main__":
    unittest.main()
