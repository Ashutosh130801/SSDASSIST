"""🤝 Joint-allocation review: list a portfolio's joint cases and remove the joint FOS from selected ones."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="joint-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal
from app.main import app
from app.routers.cases import _current_period
from app.security import create_access_token


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


class JointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True)
        f1 = models.User(name="Fos1", email="f1@x", role="fos", is_active=True, emp_code="F1")
        f2 = models.User(name="Fos2", email="f2@x", role="fos", is_active=True, emp_code="F2")
        f3 = models.User(name="Fos3", email="f3@x", role="fos", is_active=True, emp_code="F3")
        db.add_all([a, f1, f2, f3]); db.commit()
        ids = []
        for i in range(4):
            c = models.Case(bank="ICICI", product="X", period=_current_period(), customer_name=f"C{i}", account_no=f"A{i}",
                            assigned_fos_id=f1.id)
            db.add(c); db.flush(); ids.append(c.id)
        o = models.Case(bank="AXIS", product="PL", period=_current_period(), customer_name="Other", account_no="O1", assigned_fos_id=f1.id)
        db.add(o); db.commit()
        cls.ids, cls.other, cls.f2, cls.f3 = ids, o.id, f2.id, f3.id
        cls.A = tok(a.id, "admin")
        db.close()
        cls.c = TestClient(app)

    def test_flow(self):
        self.c.post("/api/cases/joint-allocate", json={"case_ids": self.ids[:2] + [self.other], "fos_id": self.f2, "note": "new addr"}, headers=self.A)
        self.c.post("/api/cases/joint-allocate", json={"case_ids": self.ids[2:3], "fos_id": self.f3}, headers=self.A)
        r = self.c.get("/api/cases/joint-list?bank=ICICI&product=X&month_bucket=current", headers=self.A)
        d = r.json()
        self.assertEqual(d["total"], 3)                                  # AXIS case not in this portfolio
        self.assertEqual({p["name"]: p["count"] for p in d["people"]}, {"Fos2": 2, "Fos3": 1})
        self.assertEqual(d["rows"][0]["primary_fos"], "Fos1")
        # remove only Fos2 from the selected cases (the Fos3 case in the selection is left alone)
        r = self.c.post("/api/cases/joint-unallocate", json={"case_ids": self.ids[:3], "fos_id": self.f2}, headers=self.A).json()
        self.assertEqual(r["joint_unallocated"], 2)
        d = self.c.get("/api/cases/joint-list?bank=ICICI&product=X&month_bucket=current", headers=self.A).json()
        self.assertEqual([x["joint_fos"] for x in d["rows"]], ["Fos3"])
        self.assertEqual(self.c.get("/api/cases/joint-list", headers=tok(self.f2, "fos")).status_code, 403)


if __name__ == "__main__":
    unittest.main()
