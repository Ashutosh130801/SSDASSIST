"""DPR: rows the bank marks PAID must stay PAID even below the NORM/STAB target (no PARTIAL flip)."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="dprpaid-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

import openpyxl
from fastapi.testclient import TestClient

from app import models, paymath
from app.database import SessionLocal
from app.main import app
from app.routers.cases import _current_period
from app.security import create_access_token


def xl(hdr, rows):
    wb = openpyxl.Workbook(); ws = wb.active; ws.append(hdr)
    for r in rows:
        ws.append(r)
    b = io.BytesIO(); wb.save(b); return b.getvalue()


class DprPaidTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True); db.add(a); db.commit()
        cls.H = {"Authorization": "Bearer " + create_access_token(subject=a.id, role="admin", name="x", active_role="admin")}
        for acc, kw in [("1000000001", dict(received_amount=5000)), ("1000000002", dict(received_amount=0, auto_debit=True)),
                        ("1000000003", dict(received_amount=4000, paid_locked=True, norm_stab="STAB")),
                        ("1000000004", dict(received_amount=5000))]:
            c = models.Case(bank="ICICI", product="CC", period=_current_period(), customer_name=acc, account_no=acc,
                            norm_amount=10000, stab_amount=5000, **kw)
            db.add(c); db.flush(); paymath.recompute(c)
        db.commit(); db.close()
        cls.c = TestClient(app)

    def run_dpr(self, content):
        r = self.c.post("/api/dpr/commit", headers=self.H, files={"file": ("d.xlsx", content)},
                        data={"default_bank": "ICICI", "product": "CC"})
        self.assertEqual(r.status_code, 200, r.text)
        s = SessionLocal(); out = {c.account_no: c.paid_status for c in s.query(models.Case)}; s.close()
        return out

    def test_sequence(self):
        st = self.run_dpr(xl(["Account No", "Amount", "Status"],
                             [["1000000001", 5000, "PAID"], ["1000000002", 4000, "PAID"],
                              ["1000000003", 4000, "PAID"], ["1000000004", 4500, "PAID"]]))
        self.assertEqual(set(st.values()), {"PAID"})                        # was PARTIAL for 2/3/4
        st = self.run_dpr(xl(["Account No", "Amount", "Status"], [["1000000001", 3000, "STAB"]]))
        self.assertEqual(st["1000000001"], "PAID")                          # status column holds NORM/STAB
        st = self.run_dpr(xl(["Account No", "Amount"], [["1000000003", 4200]]))
        self.assertEqual(st["1000000003"], "PAID")                          # amount-only keeps bank confirmation
        st = self.run_dpr(xl(["Account No", "Amount", "Status"], [["1000000004", 2000, "FLOW"]]))
        self.assertEqual(st["1000000004"], "PARTIAL")                       # not paid → re-derived
        st = self.run_dpr(xl(["Account No", "Amount", "Status"], [["1000000002", 0, "UNPAID"]]))
        self.assertEqual(st["1000000002"], "UNPAID")


if __name__ == "__main__":
    unittest.main()
