"""Team-lead feedback alerts: FOS visits rank above caller logs, rules classify dispositions and
remarks, filters / review / unread badge work, and the Excel report is well-formed."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="tlalert-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import models
from app.database import SessionLocal
from app.main import app
from app.routers.cases import _current_period
from app.security import create_access_token


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


class TlAlertTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        tl = models.User(name="Tina Lead", email="t@x", role="teamlead", is_active=True, emp_code="TL01")
        other = models.User(name="Other Lead", email="o@x", role="teamlead", is_active=True, emp_code="TL02")
        f = models.User(name="Ravi Fos", email="f@x", role="fos", is_active=True, emp_code="FO7")
        c = models.User(name="Sita Caller", email="c@x", role="telecaller", is_active=True, emp_code="TC3")
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True, emp_code="A1")
        db.add_all([tl, other, f, c, a]); db.commit()
        per = _current_period()
        c1 = models.Case(bank="ICICI", product="2 BKT", branch="KADAPA", period=per, team_lead="Tina Lead", customer_name="RAMU")
        c2 = models.Case(bank="AXIS", product="CC", branch="TIRUPATI", period=per, team_lead="TL01", customer_name="SITA")
        c3 = models.Case(bank="AXIS", product="CC", branch="TIRUPATI", period=per, team_lead="Other Lead", customer_name="NOTMINE")
        db.add_all([c1, c2, c3]); db.commit()
        db.add_all([
            models.Visit(case_id=c1.id, officer_id=f.id, disposition="REFUSED", note="customer refused to pay"),
            models.Visit(case_id=c1.id, officer_id=f.id, disposition="NOT AVAILABLE", note="house shifted last month"),
            models.Visit(case_id=c2.id, officer_id=f.id, disposition="PTP", note="will pay friday"),        # not negative
            models.CallLog(case_id=c2.id, caller_id=c.id, disposition="RTP", note="abusive on call"),
            models.CallLog(case_id=c2.id, caller_id=c.id, disposition="SWITCHED OFF", note=""),
            models.CallLog(case_id=c2.id, caller_id=c.id, disposition="PAYMENT", ptp_amount=500, note="refused earlier"),
            models.CallLog(case_id=c3.id, caller_id=c.id, disposition="RTP", note="refused"),                # other lead
        ])
        db.commit()
        cls.T, cls.O, cls.A, cls.tl = tok(tl.id, "teamlead"), tok(other.id, "teamlead"), tok(a.id, "admin"), tl.id
        db.close()
        cls.c = TestClient(app)

    def get(self, h=None, **kw):
        r = self.c.get("/api/tl-alerts", params=kw, headers=h or self.T)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_classification_and_priority(self):
        d = self.get()
        self.assertEqual(d["counts"]["all"], 4)
        self.assertEqual(d["counts"]["fos"], 2)
        self.assertEqual(d["counts"]["tc"], 2)
        sev = {(a["source"], a["disposition"]): a["severity"] for a in d["items"]}
        self.assertEqual(sev[("FOS", "REFUSED")], "high")
        self.assertEqual(sev[("FOS", "NOT AVAILABLE")], "medium")
        self.assertEqual(sev[("TC", "RTP")], "medium")       # caller ranks below FOS
        self.assertEqual(sev[("TC", "SWITCHED OFF")], "low")
        self.assertEqual(d["items"][0]["source"], "FOS")      # priority order: FOS first
        self.assertNotIn("NOTMINE", [a["customer"] for a in d["items"]])

    def test_filters(self):
        self.assertEqual(self.get(source="tc")["total"], 2)
        self.assertEqual(self.get(bank="ICICI")["total"], 2)
        self.assertEqual(self.get(branch="tirupati")["total"], 2)
        self.assertEqual(self.get(severity="high")["total"], 1)
        self.assertEqual(self.get(q="shifted")["total"], 1)

    def test_review_and_badge(self):
        n = self.c.get("/api/tl-alerts/count", headers=self.T).json()
        self.assertEqual(n["unread"], 4)
        a = self.get(source="fos", severity="high")["items"][0]
        r = self.c.post(f"/api/tl-alerts/{a['kind']}/{a['id']}/review", json={"note": "spoke to FOS"}, headers=self.T)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.get(status="reviewed")["total"], 1)
        self.c.post("/api/tl-alerts/seen", headers=self.T)
        self.assertEqual(self.c.get("/api/tl-alerts/count", headers=self.T).json()["unread"], 0)
        # another lead can't review my alert
        r = self.c.post(f"/api/tl-alerts/{a['kind']}/{a['id']}/review", json={}, headers=self.O)
        self.assertEqual(r.status_code, 403)

    def test_refused_label_and_dispo_filter(self):
        d = self.get(source="fos")
        lab = {a["disposition"]: a["disposition_label"] for a in d["items"]}
        self.assertEqual(lab["REFUSED"], "REFUSED / RTP")            # FOS REFUSED reads REFUSED / RTP
        codes = {x["code"] for x in self.get()["dispos"]}
        self.assertIn("REFUSED / RTP", codes)
        g = self.get(dispo="REFUSED / RTP")                         # groups FOS REFUSED + caller RTP
        self.assertEqual(sorted((a["source"], a["disposition"]) for a in g["items"]), [("FOS", "REFUSED"), ("TC", "RTP")])
        self.assertEqual(self.get(dispo="SWITCHED OFF")["total"], 1)

    def test_admin_views_lead(self):
        self.assertEqual(self.get(self.A, lead_id=self.tl)["counts"]["all"], 4)
        self.assertEqual(self.c.get("/api/tl-alerts", headers=self.A).status_code, 403)

    def test_excel(self):
        r = self.c.get("/api/tl-alerts/export.xlsx", headers=self.T)
        self.assertEqual(r.status_code, 200, r.text[:300])
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ["Summary", "FOS visit alerts", "Caller (TC) alerts", "All alerts"])
        self.assertEqual(wb["FOS visit alerts"]["B3"].value, "HIGH")


if __name__ == "__main__":
    unittest.main()
