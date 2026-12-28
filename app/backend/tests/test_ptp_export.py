"""PTP tracker Excel export honours every filter."""
import io
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="ptpx-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

import openpyxl
from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal
from app.main import app
from app.routers.cases import _current_period
from app.security import create_access_token


class PtpExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        a = models.User(name="Adm", email="a@x", role="headoffice", is_active=True)
        t1 = models.User(name="Tel One", email="t1@x", role="telecaller", is_active=True, emp_code="T1")
        db.add_all([a, t1]); db.commit()
        today = date.today()
        for i, (bank, d, cyc) in enumerate([("ICICI", today - timedelta(days=3), "5"), ("ICICI", today, "10"),
                                            ("AXIS", today + timedelta(days=4), "5"), ("ICICI", today + timedelta(days=2), "15")]):
            c = models.Case(bank=bank, product="CC", period=_current_period(), customer_name=f"Cust{i}",
                            account_no=f"99000{i}", disposition="PTP", follow_up_date=d, cycle=cyc,
                            assigned_caller_id=t1.id if i < 2 else None, pending_amount=1000 * (i + 1))
            db.add(c); db.flush()
            db.add(models.CallLog(case_id=c.id, caller_id=t1.id, disposition="PTP", ptp_amount=500 + i))
        db.add(models.Case(bank="ICICI", product="CC", customer_name="Refused", account_no="990099", disposition="RTP"))
        db.commit()
        cls.H = {"Authorization": "Bearer " + create_access_token(subject=a.id, role="headoffice", name="x", active_role="headoffice")}
        cls.t1 = t1.id; db.close(); cls.c = TestClient(app)

    def rows(self, qs=""):
        r = self.c.get("/api/calls/ptp-tracker/export.xlsx" + qs, headers=self.H)
        self.assertEqual(r.status_code, 200, r.text)
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        self.assertIn("Summary", wb.sheetnames)
        return [row for row in wb["PTP list"].iter_rows(min_row=2, values_only=True)]

    def test_filters(self):
        self.assertEqual(len(self.rows()), 4)                                # RTP excluded
        self.assertEqual(len(self.rows("?bank=ICICI")), 3)
        self.assertEqual([r[0] for r in self.rows("?segment=overdue")], ["Overdue"])
        self.assertEqual(len(self.rows(f"?caller_id={self.t1}")), 2)
        self.assertEqual(len(self.rows("?cycle=5")), 2)
        self.assertEqual([r[1] for r in self.rows("?q=cust3")], ["Cust3"])
        d = (date.today() + timedelta(days=1)).isoformat()
        self.assertEqual(len(self.rows(f"?date_from={d}")), 2)


if __name__ == "__main__":
    unittest.main()
