"""📝 Case work log: FOS & caller record tracing work between calls/visits; traced phone/address
update the case + notify; entries appear in timeline + notes; scope & validation."""
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="worklog-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app import models, notes
from app.database import SessionLocal
from app.main import app
from app.routers.cases import _current_period
from app.security import create_access_token


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


class WorkLogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        f = models.User(name="Fos One", email="f@x", role="fos", is_active=True, emp_code="F1")
        f2 = models.User(name="Fos Two", email="f2@x", role="fos", is_active=True, emp_code="F2")
        t = models.User(name="Caller", email="t@x", role="telecaller", is_active=True, emp_code="T1")
        db.add_all([f, f2, t]); db.commit()
        c = models.Case(bank="ICICI", product="4 BKT", period=_current_period(), customer_name="Ravi",
                        account_no="AC1", phone="9876500000", enr=50000, assigned_fos_id=f.id, assigned_caller_id=t.id)
        db.add(c); db.commit()
        cls.cid, cls.fid, cls.tid = c.id, f.id, t.id
        cls.F, cls.F2, cls.T = tok(f.id, "fos"), tok(f2.id, "fos"), tok(t.id, "telecaller")
        db.close()
        cls.c = TestClient(app)

    def post(self, body, h):
        return self.c.post(f"/api/case-work/{self.cid}", json=body, headers=h)

    def test_1_trace_phone_updates_case_and_notifies(self):
        r = self.post({"kind": "trace_phone", "new_phone": "+91 98480 11111", "remark": "Got from neighbour"}, self.F)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["contact_updated"])
        db = SessionLocal()
        c = db.get(models.Case, self.cid)
        self.assertEqual(c.new_phone, "9848011111")
        self.assertEqual(c.new_contact_by, "Fos One")
        self.assertTrue(db.query(models.Notification).filter_by(user_id=self.tid, type="contact_update").count() >= 1)
        db.close()
        tl = self.c.get(f"/api/cases/{self.cid}/timeline", headers=self.T).json()
        work = [e for e in tl if e["type"] == "work"]
        self.assertEqual(len(work), 1)
        self.assertIn("9848011111", work[0]["detail"])
        # no duplicate "Edited new_phone" row for the same change
        self.assertFalse([e for e in tl if e.get("field") == "new_phone"])

    def test_2_caller_address_followup_and_notes(self):
        nd = (date.today() + timedelta(days=2)).isoformat()
        r = self.post({"kind": "trace_address", "new_address": "12-3, Gandhi Nagar, Vizag 530016",
                       "remark": "Shifted last month", "next_action": "call", "next_action_date": nd}, self.T)
        self.assertEqual(r.status_code, 200, r.text)
        db = SessionLocal()
        c = db.get(models.Case, self.cid)
        self.assertIn("Gandhi Nagar", c.new_address)
        self.assertEqual(c.follow_up_date.isoformat(), nd)
        ns = notes.case_notes(db, self.cid)
        self.assertTrue(any(n["source"] == "work" and "Gandhi Nagar" in n["text"] for n in ns))
        db.close()
        d = self.c.get(f"/api/case-work/{self.cid}", headers=self.F).json()
        self.assertGreaterEqual(len(d["entries"]), 1)
        self.assertEqual(d["last_touch"]["source"], "work")
        self.assertEqual(d["next_step"]["next_action_date"], nd)

    def test_3_validation_and_scope(self):
        self.assertEqual(self.post({"kind": "trace_phone", "remark": "x"}, self.F).status_code, 400)
        self.assertEqual(self.post({"kind": "bogus", "remark": "hello"}, self.F).status_code, 400)
        self.assertEqual(self.post({"kind": "other", "remark": ""}, self.F).status_code, 400)
        self.assertEqual(self.post({"kind": "followup", "remark": "later", "next_action_date": "2000-01-01"}, self.F).status_code, 400)
        self.assertEqual(self.post({"kind": "reference", "ref_name": "Brother Suresh", "ref_relation": "Brother",
                                    "ref_phone": "9000000001", "remark": "Will inform"}, self.F).status_code, 200)
        # another FOS cannot touch it
        self.assertEqual(self.post({"kind": "other", "remark": "hello there"}, self.F2).status_code, 404)
        self.assertEqual(self.c.get(f"/api/case-work/{self.cid}", headers=self.F2).status_code, 404)

    def test_4_kinds(self):
        k = self.c.get("/api/case-work/kinds", headers=self.F).json()
        self.assertTrue(any(x["key"] == "trace_phone" and x["needs"] == "phone" for x in k["kinds"]))


if __name__ == "__main__":
    unittest.main()
