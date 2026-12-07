"""Audit Log Branch filter finds multi-location summaries (DPR upload, bulk actions), old rows get
backfilled, and /filters returns bank → product → branch combos for cascading dropdowns."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="auditbr-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app import models, audit
from app.database import SessionLocal
from app.main import app, _backfill_audit_branches
from app.security import create_access_token


class AuditBranchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True, emp_code="A1")
        db.add(a); db.commit()
        c1 = models.Case(bank="ICICI", product="2 BKT", branch="TIRUPATI", customer_name="X1", period="2026-12")
        c2 = models.Case(bank="ICICI", product="2 BKT", branch="KADAPA", customer_name="X2", period="2026-12")
        c3 = models.Case(bank="AXIS", product="CC", branch="KADAPA", customer_name="X3", period="2026-12")
        db.add_all([c1, c2, c3]); db.commit()
        # a DPR-style summary covering two locations
        s = audit.record(db, a, "dpr_upload", None, entity_type="import", detail="DPR ICICI / 2 BKT",
                         meta={"dpr": True, "changes": [{"case_id": c1.id}, {"case_id": c2.id}]})
        s.bank, s.product = "ICICI", "2 BKT"
        s.branches = audit.branches_of_cases(db, [c1.id, c2.id])
        # an OLD summary saved before this change (no branches) → backfill must fill it
        old = models.AuditLog(actor_id=a.id, actor_name="Adm", actor_role="admin", action="dpr_upload", entity_type="import",
                              bank="AXIS", product="CC", meta={"dpr": True, "changes": [{"case_id": c3.id}]})
        db.add(old)
        audit.record(db, a, "edit", c3, field="remarks", old="", new="x")
        db.commit()
        cls.H = {"Authorization": "Bearer " + create_access_token(subject=a.id, role="admin", name="Adm", active_role="admin")}
        db.close()
        _backfill_audit_branches()
        cls.c = TestClient(app)

    def acts(self, **kw):
        r = self.c.get("/api/audit", params=kw, headers=self.H)
        self.assertEqual(r.status_code, 200, r.text)
        return [(i["action"], i.get("bank")) for i in r.json()["items"]]

    def test_dpr_shows_under_each_location(self):
        self.assertIn(("dpr_upload", "ICICI"), self.acts(branch="TIRUPATI"))
        self.assertIn(("dpr_upload", "ICICI"), self.acts(branch="KADAPA"))
        self.assertNotIn(("dpr_upload", "ICICI"), self.acts(branch="GUNTUR"))

    def test_old_rows_backfilled(self):
        self.assertIn(("dpr_upload", "AXIS"), self.acts(branch="KADAPA"))
        self.assertNotIn(("dpr_upload", "AXIS"), self.acts(branch="TIRUPATI"))

    def test_combos_for_cascade(self):
        f = self.c.get("/api/audit/filters", headers=self.H).json()
        combos = {(x["bank"], x["product"], x["branch"]) for x in f["combos"]}
        self.assertIn(("ICICI", "2 BKT", "TIRUPATI"), combos)
        self.assertIn(("ICICI", "2 BKT", "KADAPA"), combos)
        self.assertIn(("AXIS", "CC", "KADAPA"), combos)


if __name__ == "__main__":
    unittest.main()
