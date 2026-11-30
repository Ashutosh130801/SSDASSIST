"""Payment sanity check: duplicate amount + amount that looks like the ENR / TOS (read-only warnings)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="paycheck-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal
from app.main import app
from app.security import create_access_token


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


class PaymentCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        f = models.User(name="Fos A", email="fa@x", role="fos", is_active=True, emp_code="FO1")
        c = models.User(name="Caller A", email="ca@x", role="telecaller", is_active=True, emp_code="TC1")
        o = models.User(name="Fos B", email="fb@x", role="fos", is_active=True, emp_code="FO2")
        db.add_all([f, c, o]); db.flush()
        case = models.Case(customer_name="Cust", account_no="A1", bank="AXIS", product="CC", assigned_fos_id=f.id,
                           assigned_caller_id=c.id, enr=50000, total_outstanding=62000, funding_amount=50000,
                           pending_amount=50000, paid_status="UNPAID")
        db.add(case); db.commit()
        cls.ids = dict(f=f.id, c=c.id, o=o.id, case=case.id)
        db.close()
        cls.c = TestClient(app)

    def chk(self, amt, who="c", role="telecaller"):
        r = self.c.get(f"/api/cases/{self.ids['case']}/payment-check?amount={amt}", headers=tok(self.ids[who], role))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["warnings"]

    def test_1_clean_amount(self):
        self.assertEqual(self.chk(5000), [])

    def test_2_enr_and_tos(self):
        w = self.chk(50000)
        self.assertEqual(len(w), 1); self.assertEqual(w[0]["kind"], "balance"); self.assertIn("ENR", w[0]["text"])
        self.assertIn("exactly", w[0]["text"])
        w = self.chk(61800)                                    # within 0.5 % of TOS 62,000
        self.assertEqual(w[0]["kind"], "balance"); self.assertIn("almost", w[0]["text"]); self.assertIn("TOS", w[0]["text"])

    def test_3_duplicate_after_payment(self):
        H = tok(self.ids["c"], "telecaller")
        r = self.c.post(f"/api/cases/{self.ids['case']}/payment", json={"amount": 7000, "mode": "UPI"}, headers=H)
        self.assertEqual(r.status_code, 200, r.text)
        w = self.chk(7000)
        self.assertEqual(w[0]["kind"], "duplicate"); self.assertIn("Caller A", w[0]["text"]); self.assertIn("LAST", w[0]["text"])
        self.assertEqual(self.chk(7001), [])
        # visit payment by the FOS counts too
        r = self.c.post("/api/visits", data={"case_id": self.ids["case"], "paid": "true", "amount_collected": "3000",
                                             "disposition": "PAID"}, headers=tok(self.ids["f"], "fos"))
        self.assertIn(r.status_code, (200, 201), r.text)
        w = self.chk(3000, "f", "fos")
        self.assertEqual(w[0]["kind"], "duplicate"); self.assertIn("field visit", w[0]["text"])

    def test_4_scope(self):
        r = self.c.get(f"/api/cases/{self.ids['case']}/payment-check?amount=1", headers=tok(self.ids["o"], "fos"))
        self.assertEqual(r.status_code, 404)


if __name__ == "__main__":
    unittest.main()
