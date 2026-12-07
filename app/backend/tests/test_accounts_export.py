"""Accounts → Export Excel exports exactly the listed cases (month / portfolio / filters) and copes
with large lists and messy text."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="accxl-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import models
from app.database import SessionLocal
from app.main import app
from app.routers.cases import _current_period, _last_period
from app.security import create_access_token


class AccountsExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True, emp_code="A1")
        db.add(a); db.commit()
        cur, last = _current_period(), _last_period()
        for i in range(1500):
            db.add(models.Case(bank="ICICI" if i % 2 else "AXIS", product="2 BKT", period=cur, branch="KADAPA",
                               customer_name=f"C{i}\x0b", account_no=f"A{i}", enr=1000 + i, paid_status="PAID" if i % 3 == 0 else "UNPAID"))
        db.add(models.Case(bank="ICICI", product="2 BKT", period=last, customer_name="OLD", account_no="OLD1"))
        db.commit()
        cls.H = {"Authorization": "Bearer " + create_access_token(subject=a.id, role="admin", name="Adm", active_role="admin")}
        db.close()
        cls.c = TestClient(app)

    def rows(self, **kw):
        r = self.c.get("/api/import/export", params=kw, headers=self.H)
        self.assertEqual(r.status_code, 200, r.text[:300])
        wb = load_workbook(io.BytesIO(r.content), read_only=True)
        txt = " ".join(str(c) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for c in row if c is not None)
        return txt

    def test_month_and_bank_filters(self):
        t = self.rows(month_bucket="current", bank="ICICI")
        self.assertIn("A1 ", t + " "); self.assertNotIn("OLD1", t); self.assertNotIn("A2 ", t + " ")

    def test_paid_filter_and_all_months(self):
        t = self.rows(paid_status="PAID")
        self.assertIn("A3", t)

    def test_empty_gives_404(self):
        r = self.c.get("/api/import/export", params={"bank": "NOPE"}, headers=self.H)
        self.assertEqual(r.status_code, 404)


if __name__ == "__main__":
    unittest.main()
