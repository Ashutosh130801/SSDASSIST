"""🔑 Extra permissions: admin-only granting, server enforcement, revoke, and the
'Manage users' guard that never lets a granted user touch an admin account."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_t = tempfile.TemporaryDirectory(prefix="perms-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_t.name) / "t.db")
os.chdir(_t.name)

from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal
from app.main import app
from app.security import create_access_token


def tok(uid, role):
    return {"Authorization": "Bearer " + create_access_token(subject=uid, role=role, name="x", active_role=role)}


class PermTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        a = models.User(name="Adm", email="a@x", role="admin", is_active=True, emp_code="A1")
        h = models.User(name="Ho", email="h@x", role="headoffice", is_active=True, emp_code="H1")
        h2 = models.User(name="Ho2", email="h2@x", role="headoffice", is_active=True, emp_code="H2")
        f = models.User(name="Fos", email="f@x", role="fos", is_active=True, emp_code="F1")
        db.add_all([a, h, h2, f]); db.commit()
        cls.ids = dict(a=a.id, h=h.id, h2=h2.id, f=f.id)
        cls.A, cls.H, cls.H2 = tok(a.id, "admin"), tok(h.id, "headoffice"), tok(h2.id, "headoffice")
        db.close()
        cls.c = TestClient(app)

    def grant(self, uid, perms, h=None):
        return self.c.put(f"/api/perms/user/{uid}", json={"perms": perms}, headers=h or self.A)

    def test_1_catalog_flow(self):
        body = {"bank": "TESTBANK", "product": "PL1", "closing_type": "month_end"}
        self.assertEqual(self.c.post("/api/catalog/product", json=body, headers=self.H).status_code, 403)
        r = self.grant(self.ids["h"], ["catalog", "bogus"]); self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["perms"], ["catalog"])
        me = self.c.get("/api/auth/me", headers=self.H).json()
        self.assertEqual(me.get("extra_perms"), ["catalog"])
        r = self.c.post("/api/catalog/product", json=body, headers=self.H)
        self.assertIn(r.status_code, (200, 201), r.text)
        # other HO still blocked
        self.assertEqual(self.c.post("/api/catalog/product", json={"bank": "X2", "product": "Y"}, headers=self.H2).status_code, 403)
        # audit + notification written
        db = SessionLocal()
        self.assertTrue(db.query(models.AuditLog).filter_by(action="permissions", target_user_id=self.ids["h"]).count() >= 1)
        self.assertTrue(db.query(models.Notification).filter_by(user_id=self.ids["h"], type="permissions").count() >= 1)
        db.close()
        # revoke
        self.assertEqual(self.grant(self.ids["h"], []).status_code, 200)
        self.assertEqual(self.c.post("/api/catalog/product", json={"bank": "Z", "product": "Q"}, headers=self.H).status_code, 403)

    def test_2_only_admin_can_grant(self):
        self.grant(self.ids["h"], ["users", "catalog"])
        self.assertEqual(self.grant(self.ids["h2"], ["catalog"], h=self.H).status_code, 403)
        self.assertEqual(self.c.get("/api/perms", headers=self.H).status_code, 403)
        self.assertEqual(self.c.get("/api/perms", headers=self.A).status_code, 200)
        # field staff cannot receive permissions
        self.assertEqual(self.grant(self.ids["f"], ["catalog"]).status_code, 400)
        self.grant(self.ids["h"], [])

    def test_3_users_perm_never_touches_admin(self):
        self.grant(self.ids["h"], ["users"])
        r = self.c.patch(f"/api/users/{self.ids['a']}", json={"name": "Hacked"}, headers=self.H)
        self.assertEqual(r.status_code, 403, r.text)
        r = self.c.patch(f"/api/users/{self.ids['f']}", json={"role": "admin"}, headers=self.H)
        self.assertEqual(r.status_code, 403, r.text)
        r = self.c.post("/api/users", json={"name": "N", "email": "n@x", "password": "Passw0rd!x", "role": "admin"}, headers=self.H)
        self.assertEqual(r.status_code, 403, r.text)
        # a granted HO also cannot grant itself more
        self.assertEqual(self.grant(self.ids["h"], ["users", "payroll"], h=self.H).status_code, 403)
        self.grant(self.ids["h"], [])

    def test_4_archive_and_signature(self):
        self.assertEqual(self.c.get("/api/archive/periods", headers=self.H).status_code, 403)
        self.grant(self.ids["h"], ["archive", "signature"])
        self.assertEqual(self.c.get("/api/archive/periods", headers=self.H).status_code, 200)
        self.assertTrue(self.c.get("/api/manpower/company-signature", headers=self.H).json()["can_edit"])
        self.grant(self.ids["h"], [])


if __name__ == "__main__":
    unittest.main()
