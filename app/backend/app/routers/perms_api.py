"""🔑 Extra permissions — ADMIN ONLY. Grant individual admin tasks to specific non-admin users."""
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import audit, models
from ..database import get_db
from ..deps import get_current_user
from ..perms import GRANTABLE_ROLES, PERMS, perms_of

router = APIRouter(prefix="/api/perms", tags=["permissions"])


def _admin(user: models.User = Depends(get_current_user)) -> models.User:
    # Strictly the admin account — no granted permission, tech-support or read-only role may grant.
    if user.role != "admin":
        raise HTTPException(403, "Only an admin can grant or remove permissions.")
    return user


@router.get("")
def list_perms(db: Session = Depends(get_db), admin: models.User = Depends(_admin)):
    users = (db.query(models.User).filter(models.User.role.in_(GRANTABLE_ROLES))
             .order_by(models.User.is_active.desc(), models.User.role, models.User.name).all())
    return {
        "perms": [{"key": k, "label": v[0], "desc": v[1], "danger": k == "reset_cases"} for k, v in PERMS.items()],
        "roles": list(GRANTABLE_ROLES),
        "users": [{"id": u.id, "name": u.name, "emp_code": u.emp_code, "role": u.role, "branch": u.branch,
                   "active": bool(u.is_active), "ho_manager": bool(getattr(u, "ho_manager", False)),
                   "perms": perms_of(u)} for u in users],
    }


@router.put("/user/{uid}")
def set_user_perms(uid: int, body: dict = Body(...), db: Session = Depends(get_db),
                   admin: models.User = Depends(_admin)):
    u = db.get(models.User, uid)
    if not u:
        raise HTTPException(404, "User not found")
    if u.role not in GRANTABLE_ROLES:
        raise HTTPException(400, f"Extra permissions can be given to {', '.join(GRANTABLE_ROLES)} users only.")
    want = [p for p in (body.get("perms") or []) if p in PERMS]
    want = [k for k in PERMS if k in set(want)]          # canonical order, no duplicates
    before = perms_of(u)
    u.extra_perms = want
    added = [k for k in want if k not in before]
    removed = [k for k in before if k not in want]
    if added or removed:
        detail = f"Permissions for {u.name} ({u.emp_code or u.role})"
        if added:
            detail += " · granted: " + ", ".join(PERMS[k][0] for k in added)
        if removed:
            detail += " · removed: " + ", ".join(PERMS[k][0] for k in removed)
        audit.record(db, admin, "permissions", None, entity_type="staff", target_user_id=u.id,
                     old=", ".join(before) or "—", new=", ".join(want) or "—", detail=detail)
        try:                                              # tell them, in their normal notifications
            from .notifications import push
            push(db, u.id, "🔑 Your admin permissions changed",
                 ("Granted: " + ", ".join(PERMS[k][0] for k in added) + ". " if added else "")
                 + ("Removed: " + ", ".join(PERMS[k][0] for k in removed) + ". " if removed else "")
                 + "Refresh the app if a screen doesn't appear.", ntype="permissions", by_name=admin.name)
        except Exception:
            pass
    db.commit()
    return {"ok": True, "perms": want}
