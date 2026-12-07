"""Audit Log Excel downloads (DPR change list, bulk case list) work even when the case data
holds control characters copied from bank files, and odd product names."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="auditxl-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import models, audit
from app.database import SessionLocal
from app.main import app
from app.security import create_access_token


class AuditExcelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True, emp_code="A1")
        db.add(a); db.commit()
        bad = "RAVI\x0bKUMAR\x00 ="
        d = audit.record(db, a, "dpr_upload", None, entity_type="import", detail="DPR",
                         meta={"dpr": True, "bank": "ICICI", "product": "2 BKT ₹/é", "changes":
                               [{"case_id": 1, "key": "AC\x0c1", "customer": bad, "action": "paid", "fields": {"remarks": "x\x1fy"}}],
                               "not_paid": [{"account": "Z\x01", "customer": bad}]})
        d.bank, d.product = "ICICI", "2 BKT ₹/é"
        b = audit.record(db, a, "bulk_reassign", None, entity_type="batch",
                         meta={"bulk": True, "kind": "reassign", "label": "Re-allocate", "cases": 1,
                               "items": [{"case_id": 1, "customer": bad, "old": "\x07", "new": "B"}]})
        db.commit()
        cls.d, cls.b = d.id, b.id
        cls.H = {"Authorization": "Bearer " + create_access_token(subject=a.id, role="admin", name="Adm", active_role="admin")}
        db.close()
        cls.c = TestClient(app)

    def test_dpr_excel(self):
        r = self.c.get(f"/api/audit/{self.d}/dpr.xlsx", headers=self.H)
        self.assertEqual(r.status_code, 200, r.text[:300])
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb["Changes"]["C2"].value.replace(" ", "")[:9], "RAVIKUMAR")

    def test_bulk_excel(self):
        r = self.c.get(f"/api/audit/{self.b}/items.xlsx", headers=self.H)
        self.assertEqual(r.status_code, 200, r.text[:300])
        load_workbook(io.BytesIO(r.content))


if __name__ == "__main__":
    unittest.main()
