"""⏰ Field discipline alerts: 08:00 no-check-in, 60-min idle, skips, TL notification, scope."""
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="fieldalert-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal
from app.main import app
from app.routers import field_alerts as fa
from app.routers.cases import _current_period
from app.security import create_access_token

IST = timezone(timedelta(hours=5, minutes=30))
# A Monday
DAY = date(2026, 12, 7)


def at(h, m=0):
    return datetime(DAY.year, DAY.month, DAY.day, h, m, tzinfo=IST)


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


class FieldAlertTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        tl = models.User(name="Lead One", email="tl@x", role="teamlead", is_active=True, emp_code="TL1")
        tl2 = models.User(name="Lead Two", email="tl2@x", role="teamlead", is_active=True, emp_code="TL2")
        db.add_all([tl, tl2]); db.commit()
        a = models.User(name="Fos A", email="a@x", role="fos", is_active=True, emp_code="F1", team_lead_id=tl.id)
        b = models.User(name="Fos B", email="b@x", role="fos", is_active=True, emp_code="F2")
        c = models.User(name="Fos C", email="c@x", role="fos", is_active=True, emp_code="F3")
        db.add_all([a, b, c]); db.commit()
        # B is linked to Lead One through a case's team_lead name; C is on approved leave
        db.add(models.Case(bank="ICICI", product="X", period=_current_period(), customer_name="Z", account_no="Z1",
                           assigned_fos_id=b.id, team_lead="lead one"))
        db.add(models.Leave(user_id=c.id, leave_type="Casual", start_date=DAY, end_date=DAY, status="approved"))
        db.commit()
        cls.ids = dict(tl=tl.id, tl2=tl2.id, a=a.id, b=b.id, c=c.id)
        cls.TL, cls.TL2, cls.A = tok(tl.id, "teamlead"), tok(tl2.id, "teamlead"), tok(a.id, "fos")
        db.close()
        cls.c = TestClient(app)

    def test_flow(self):
        db = SessionLocal()
        # 07:59 → nothing
        self.assertEqual(fa.sweep(db, at(7, 59)), 0)
        # 08:03 → A and B not checked in (C on leave)
        self.assertEqual(fa.sweep(db, at(8, 3)), 2)
        self.assertEqual(fa.sweep(db, at(8, 6)), 0)             # once per day, not repeated
        n = db.query(models.Notification).filter_by(user_id=self.ids["tl"], type="field_alert").count()
        self.assertEqual(n, 2)                                     # lead hears about A (direct) and B (case)
        self.assertEqual(db.query(models.Notification).filter_by(user_id=self.ids["tl2"]).count(), 0)
        # A checks in at 08:20 → no_checkin resolves; B still open
        db.add(models.Attendance(user_id=self.ids["a"], date=DAY, check_in_at=at(8, 20).astimezone(timezone.utc)))
        db.commit()
        fa.sweep(db, at(8, 25))
        open_a = db.query(models.FieldAlert).filter_by(user_id=self.ids["a"], resolved_at=None).count()
        self.assertEqual(open_a, 0)
        # 09:19 → A idle 59 min: nothing; 09:21 → idle alert
        self.assertEqual(fa.sweep(db, at(9, 19)), 0)
        self.assertEqual(fa.sweep(db, at(9, 21)), 1)
        # A logs a visit at 09:30 → idle resolves; next idle only at 10:30
        cs = db.query(models.Case).first()
        db.add(models.Visit(case_id=cs.id, officer_id=self.ids["a"], latitude=17.7, longitude=83.3,
                            created_at=at(9, 30).astimezone(timezone.utc)))
        db.commit()
        fa.sweep(db, at(9, 35))
        self.assertEqual(db.query(models.FieldAlert).filter_by(user_id=self.ids["a"], kind="idle", resolved_at=None).count(), 0)
        self.assertEqual(fa.sweep(db, at(10, 29)), 0)
        self.assertEqual(fa.sweep(db, at(10, 31)), 1)
        # after 19:00 nothing new
        self.assertEqual(fa.sweep(db, at(19, 30)), 0)
        db.close()

    def test_status_and_views(self):
        st = self.c.get("/api/field-alerts/my-status", headers=self.A).json()
        self.assertTrue(st["applies"])
        self.assertIn("repeat_minutes", st)
        d = self.c.get(f"/api/field-alerts?day_from={DAY.isoformat()}", headers=self.TL).json()
        self.assertTrue(all(r["user_id"] in (self.ids["a"], self.ids["b"]) for r in d["rows"]))
        d2 = self.c.get(f"/api/field-alerts?day_from={DAY.isoformat()}", headers=self.TL2).json()
        self.assertEqual(d2["rows"], [])
        r = self.c.get(f"/api/field-alerts/export.xlsx?day_from={DAY.isoformat()}", headers=self.TL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.c.get("/api/field-alerts", headers=self.A).status_code, 403)

    def test_sunday_skip(self):
        db = SessionLocal()
        u = db.get(models.User, self.ids["b"])
        sun = datetime(2026, 12, 13, 9, 0, tzinfo=IST)
        st = fa._evaluate(u, sun, {}, set(), {})
        self.assertEqual(st["skip"], "Sunday"); self.assertIsNone(st["alarm"])
        db.close()


if __name__ == "__main__":
    unittest.main()
