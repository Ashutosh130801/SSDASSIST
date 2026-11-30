"""Case finder: count + list per portfolio for ENR/STAB thresholds, upload-file (extra) columns,
AND/ANY, scoping, and the Excel export."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="finder-")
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


class FinderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True, emp_code="A1")
        f = models.User(name="Fos", email="f@x", role="fos", is_active=True, emp_code="F1")
        db.add_all([a, f]); db.commit()
        per = _current_period()
        rows = [
            ("ICICI", "4 BKT", 20000, 3000, {"DPD": "95", "CITY": "Vizag"}),
            ("ICICI", "4 BKT", 80000, 9000, {"DPD": "40", "CITY": "Vizag"}),
            ("ICICI", "4 BKT", 45000, 0, {"DPD": "120", "CITY": "Kadapa"}),
            ("AXIS", "PL", 10000, 1500, {"DPD": "60", "CITY": "Vizag"}),
            ("AXIS", "PL", 150000, 25000, {"DPD": "10", "CITY": "Guntur"}),
        ]
        for i, (b, p, enr, stab, ex) in enumerate(rows):
            db.add(models.Case(bank=b, product=p, period=per, customer_name=f"C{i}", account_no=f"AC{i}",
                               enr=enr, stab_amount=stab, branch="VISAKHAPATNAM", extra=ex,
                               assigned_fos_id=f.id if i == 0 else None))
        db.commit()
        cls.A, cls.F = tok(a.id, "admin"), tok(f.id, "fos")
        db.close()
        cls.c = TestClient(app)

    def q(self, body, h=None):
        r = self.c.post("/api/case-finder", json=body, headers=h or self.A)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_enr_below_per_portfolio(self):
        d = self.q({"filters": [{"field": "enr", "op": "lt", "value": 50000}]})
        self.assertEqual(d["total"]["count"], 3)
        g = {(x["bank"], x["product"]): x["count"] for x in d["portfolios"]}
        self.assertEqual(g, {("ICICI", "4 BKT"): 2, ("AXIS", "PL"): 1})
        self.assertEqual(d["total"]["enr"], 75000)
        self.assertEqual(len(d["rows"]), 3)

    def test_stab_between_and_extra_column(self):
        d = self.q({"filters": [{"field": "stab_amount", "op": "between", "value": 1000, "value2": 10000},
                                {"field": "x:CITY", "op": "eq", "value": "vizag"}]})
        self.assertEqual(sorted(r["customer"] for r in d["rows"]), ["C0", "C1", "C3"])
        d = self.q({"filters": [{"field": "x:DPD", "op": "gt", "value": 90}]})
        self.assertEqual(sorted(r["customer"] for r in d["rows"]), ["C0", "C2"])

    def test_any_mode(self):
        d = self.q({"match": "any", "filters": [{"field": "enr", "op": "gt", "value": 100000},
                                                {"field": "x:CITY", "op": "eq", "value": "kadapa"}]})
        self.assertEqual(sorted(r["customer"] for r in d["rows"]), ["C2", "C4"])

    def test_fields_lists_upload_columns(self):
        d = self.c.get("/api/case-finder/fields", headers=self.A).json()
        keys = {f["key"]: f for f in d["fields"]}
        self.assertEqual(keys["x:DPD"]["type"], "num")
        self.assertIn("Vizag", keys["x:CITY"]["values"])
        self.assertEqual(len(d["portfolios"]), 2)

    def test_scope_fos_sees_only_own(self):
        d = self.q({"filters": []}, self.F)
        self.assertEqual(d["total"]["count"], 1)

    def test_export(self):
        r = self.c.post("/api/case-finder/export", json={"filters": [{"field": "enr", "op": "lt", "value": 50000}]}, headers=self.A)
        self.assertEqual(r.status_code, 200, r.text[:300])
        from openpyxl import load_workbook
        import io
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb.sheetnames[0], "Finder summary")

    def test_bad_number(self):
        r = self.c.post("/api/case-finder", json={"filters": [{"field": "enr", "op": "lt", "value": "abc"}]}, headers=self.A)
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
