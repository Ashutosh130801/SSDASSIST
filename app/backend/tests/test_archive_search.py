"""Monthly-archive case search: find any case in any month by name / card / account / phone /
uploaded column; portfolio + location filters; full detail with FOS / caller / team lead."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="arch-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal
from app.main import app
from app.security import create_access_token


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


class ArchiveSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True, emp_code="A1")
        tl = models.User(name="Tina Lead", email="t@x", role="teamlead", is_active=True, emp_code="TL01")
        db.add_all([a, tl]); db.commit()
        f = models.User(name="Ravi Fos", email="f@x", role="fos", is_active=True, emp_code="FO7", team_lead_id=tl.id)
        cl = models.User(name="Sita Caller", email="c@x", role="telecaller", is_active=True, emp_code="TC3")
        db.add_all([f, cl]); db.commit()
        db.add_all([
            models.Case(bank="ICICI", product="4 BKT", period="2026-09", customer_name="RAMESH KUMAR", card_no="4375 1234 5678 9012",
                        account_no="ACC9001", phone="98480 12345", branch="KADAPA", enr=40000, assigned_fos_id=f.id,
                        assigned_caller_id=cl.id, extra={"LOAN REF": "LRX-778899"}),
            models.Case(bank="AXIS", product="PL", period="2026-11", customer_name="RAMESH BABU", account_no="AX5555",
                        phone="9000011111", branch="VISAKHAPATNAM", team_lead="TL01"),
            models.Case(bank="AXIS", product="PL", period="2026-10", customer_name="OTHER", account_no="AX7777", removed=True),
        ])
        db.commit()
        cls.A, cls.F, cls.fid = tok(a.id, "admin"), tok(f.id, "fos"), f.id
        db.close()
        cls.c = TestClient(app)

    def s(self, **kw):
        r = self.c.get("/api/archive/search", params=kw, headers=self.A)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_name_across_months(self):
        d = self.s(q="ramesh")
        self.assertEqual(d["total"], 2)
        self.assertEqual({r["period"] for r in d["rows"]}, {"2026-09", "2026-11"})

    def test_card_phone_digits_extra(self):
        self.assertEqual(self.s(q="4375123456789012")["rows"][0]["customer"], "RAMESH KUMAR")
        self.assertEqual(self.s(q="9848012345")["rows"][0]["matched"], "Phone")
        self.assertEqual(self.s(q="LRX-778899")["rows"][0]["matched"], "LOAN REF")
        self.assertEqual(self.s(q="ax7777")["total"], 0)      # removed cases are never shown

    def test_filters(self):
        self.assertEqual(self.s(q="ramesh", portfolio="AXIS|PL")["total"], 1)
        self.assertEqual(self.s(q="ramesh", branch="kadapa")["total"], 1)
        self.assertEqual(self.s(q="ramesh", portfolio="AXIS|PL,ICICI|4 BKT")["total"], 2)
        o = self.c.get("/api/archive/search-options", headers=self.A).json()
        self.assertEqual(len(o["portfolios"]), 2)

    def test_full_detail_people(self):
        cid = self.s(q="ACC9001")["rows"][0]["id"]
        d = self.c.get(f"/api/archive/case/{cid}", headers=self.A).json()
        self.assertEqual(d["people"]["fos"]["label"], "Ravi Fos (FO7)")
        self.assertEqual(d["people"]["caller"]["emp_code"], "TC3")
        self.assertEqual(d["people"]["team_lead"]["name"], "Tina Lead")      # via the FOS's team lead
        self.assertEqual(d["extra"]["LOAN REF"], "LRX-778899")
        cid2 = self.s(q="AX5555")["rows"][0]["id"]
        d2 = self.c.get(f"/api/archive/case/{cid2}", headers=self.A).json()
        self.assertEqual(d2["people"]["team_lead"]["emp_code"], "TL01")       # via the file's TL code

    def test_admin_only(self):
        self.assertEqual(self.c.get("/api/archive/search", params={"q": "ramesh"}, headers=self.F).status_code, 403)


if __name__ == "__main__":
    unittest.main()
