"""Bank Feedback download honours the Dispo / FE / TC code filters (REFUSED visit → Refuse to Pay)."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="fbcodes-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import models
from app.database import SessionLocal
from app.main import app
from app.routers.cases import _current_period
from app.security import create_access_token


class FeedbackCodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True, emp_code="A1")
        f = models.User(name="F", email="f@x", role="fos", is_active=True, emp_code="F1")
        db.add_all([a, f]); db.commit()
        per = _current_period()
        c1 = models.Case(bank="ICICI", product="2 BKT", period=per, customer_name="REFUSER", account_no="A1")
        c2 = models.Case(bank="ICICI", product="2 BKT", period=per, customer_name="PROMISER", account_no="A2")
        db.add_all([c1, c2]); db.commit()
        db.add_all([models.Visit(case_id=c1.id, officer_id=f.id, disposition="REFUSED", note="refused"),
                    models.Visit(case_id=c2.id, officer_id=f.id, disposition="PTP", note="will pay")])
        db.commit()
        cls.H = {"Authorization": "Bearer " + create_access_token(subject=a.id, role="admin", name="Adm", active_role="admin")}
        db.close()
        cls.c = TestClient(app)

    def names(self, **kw):
        r = self.c.get("/api/feedback/download", params={"bank": "ICICI", "product": "2 BKT", "month_bucket": "current", **kw}, headers=self.H)
        self.assertEqual(r.status_code, 200, r.text[:300])
        ws = load_workbook(io.BytesIO(r.content)).active
        return " ".join(str(c) for row in ws.iter_rows(values_only=True) for c in row if c)

    def test_dispo_filter(self):
        self.c.get("/api/feedback", params={"bank": "ICICI", "product": "2 BKT", "month_bucket": "current"}, headers=self.H)
        allx = self.names()
        self.assertIn(" A1 ", f" {allx} "); self.assertIn(" A2 ", f" {allx} ")
        only = self.names(dispo_code="Refuse to Pay")
        self.assertIn(" A1 ", f" {only} "); self.assertNotIn(" A2 ", f" {only} ")
        self.assertNotIn(" A1 ", f" {self.names(fe_code='PTP')} ")


if __name__ == "__main__":
    unittest.main()
