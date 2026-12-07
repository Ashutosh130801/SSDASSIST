"""Extra admin permissions — an admin can hand individual admin tasks to specific non-admin users
(typically a Head Office person) without making them admin.

Only an ADMIN can grant or remove them (routers/perms_api.py). The server enforces every one
(deps.admin_or_perm); the screens only show what the user may use. Each change is audit-logged.
"""
from __future__ import annotations

# key → (label, what it unlocks). Order = order shown in the Permissions screen.
PERMS: dict[str, tuple[str, str]] = {
    "catalog":     ("Banks & products", "Add, edit and remove banks and products in the catalog"),
    "allocate":    ("Auto-allocate, geocode & add case", "Run bulk auto-allocation, map geocoding, and add a single case by hand"),
    "branches":    ("Branches", "Create, rename and delete branches (locations)"),
    "users":       ("Manage users", "Create, edit and deactivate logins and reset passwords (never admin accounts)"),
    "devices":     ("Approve devices", "Approve, revoke and remove phones / browsers for any branch"),
    "archive":     ("Monthly Archive", "Open the monthly archive, its case search and month downloads"),
    "services":    ("Services", "Turn features on/off and edit their settings & keys"),
    "payroll":     ("Salary & Payslips", "Run, approve and release payroll; bank files; tax; full & final"),
    "signature":   ("Company signature", "Upload / remove the managing partner's signature used on letters"),
    "reset_cases": ("Reset all cases ⚠️", "DELETE every case to start a fresh upload — use with great care"),
}
# Roles that may RECEIVE extra permissions (field staff never do).
GRANTABLE_ROLES = ("headoffice", "manager", "backend", "hr")


def perms_of(user) -> list[str]:
    if user is None:
        return []
    raw = getattr(user, "extra_perms", None) or []
    if not isinstance(raw, list):
        return []
    return [p for p in raw if p in PERMS]


def has_perm(user, key: str) -> bool:
    """Admin can do everything; a granted non-admin can do exactly what was ticked."""
    if user is None:
        return False
    if getattr(user, "role", None) == "admin":
        return True
    primary = getattr(user, "_primary_role", None) or getattr(user, "role", None)
    if primary not in GRANTABLE_ROLES:
        return False
    return key in perms_of(user)
