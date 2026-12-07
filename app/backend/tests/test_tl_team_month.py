"""A team lead's team view lists only the people on that lead's cases in the chosen month."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="tlmonth-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal
from app.main import app
from app.routers.cases import _current_period, _last_period
from app.security import create_access_token


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


class TlTeamMonthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True, emp_code="A1")
        tl = models.User(name="Tina Lead", email="t@x", role="teamlead", is_active=True, emp_code="TL01")
        f1 = models.User(name="Stays", email="f1@x", role="fos", is_active=True, emp_code="F1")
        f2 = models.User(name="Moved Away", email="f2@x", role="fos", is_active=True, emp_code="F2")
        db.add_all([a, tl, f1, f2]); db.commit()
        cur, last = _current_period(), _last_period()
        db.add_all([
            models.Case(bank="B", product="P", period=cur, team_lead="Tina Lead", assigned_fos_id=f1.id, customer_name="c1"),
            models.Case(bank="B", product="P", period=last, team_lead="Tina Lead", assigned_fos_id=f1.id, customer_name="c2"),
            models.Case(bank="B", product="P", period=last, team_lead="Tina Lead", assigned_fos_id=f2.id, customer_name="c3"),
        ])
        db.commit()
        cls.A, cls.T, cls.tl = tok(a.id, "admin"), tok(tl.id, "teamlead"), tl.id
        db.close()
        cls.c = TestClient(app)

    def names(self, mb):
        r = self.c.get(f"/api/team/lead/{self.tl}/overview", params={"month_bucket": mb}, headers=self.A)
        self.assertEqual(r.status_code, 200, r.text)
        return sorted(m["name"] for m in r.json()["members"])

    def test_by_month(self):
        self.assertEqual(self.names("current"), ["Stays"])
        self.assertEqual(self.names("last"), ["Moved Away", "Stays"])

    def test_my_team_current(self):
        r = self.c.get("/api/team/my-team", headers=self.T).json()
        self.assertEqual([m["name"] for m in r], ["Stays"])


if __name__ == "__main__":
    unittest.main()
