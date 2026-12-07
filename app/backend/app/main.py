import os

from .xlsx_safe import install as _xlsx_safe
_xlsx_safe()      # Excel exports never fail on stray control characters in bank data
from fastapi import FastAPI, Depends
from sqlalchemy.orm import Session
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from sqlalchemy import inspect, text, func

from .database import Base, engine, get_db
from .config import get_settings
from . import models  # noqa: F401  (register models)
from . import allocation_notify  # noqa: F401  (alerts FOS/callers on new allocations)
from . import close_sync  # noqa: F401  (close date follows the case's current cycle)
from .routers import (auth, users, cases, imports, visits, calls, tracking, analytics, ai,
                      devices, leaves, templates, legal, twofa, webauthn_auth, sheet, realtime,
                      team, mis, feedback, reminders, audit_log, archive, catalog, manpower,
                      notifications, dpr, support, attendance, collab, integrations, payouts, payroll_extra, payroll, services_api,
                      compliance, paylinks, outreach, settlements, smart, notices, insights, billing, skiptrace, open_api,
                      fos_reports, team_follow, case_query, tl_alerts, perms_api, work_log, field_alerts, pins_api, route_plans)

settings = get_settings()

Base.metadata.create_all(bind=engine)


def _ensure_columns():
    """Lightweight auto-migration: add columns introduced after a DB was first
    created, so existing SQLite/Postgres databases keep working without a reset."""
    wanted = {
        "cases": {
            "phone_geo_at": "TIMESTAMP",
            "address2": "TEXT",
            "address3": "TEXT",
            "pincode2": "VARCHAR(10)",
            "pincode3": "VARCHAR(10)",
            "latitude2": "DOUBLE PRECISION",
            "longitude2": "DOUBLE PRECISION",
            "geo_precision2": "VARCHAR(12)",
            "latitude3": "DOUBLE PRECISION",
            "longitude3": "DOUBLE PRECISION",
            "geo_precision3": "VARCHAR(12)",
            "new_address": "TEXT",
            "new_phone": "VARCHAR(20)",
            "new_contact_by": "VARCHAR(120)",
            "new_contact_at": "TIMESTAMP",
            "period": "VARCHAR(7)",
            "close_date": "DATE",
            "closing_type": "VARCHAR(12)",
            "updated_by": "INTEGER",
            "updated_by_name": "VARCHAR(120)",
            "last_contacted_at": "TIMESTAMP",
            "follow_up_date": "DATE",
            "segment": "VARCHAR(30)",
            "enr": "NUMERIC(14,2)",
            "norm_amount": "NUMERIC(14,2)",
            "stab_amount": "NUMERIC(14,2)",
            "rollback_amount": "NUMERIC(14,2)",
            "norm_stab": "VARCHAR(10)",
            "caller_name": "VARCHAR(80)",
            "fos_name": "VARCHAR(120)",
            "team": "VARCHAR(40)",
            "team_lead": "VARCHAR(40)",
            "cat": "VARCHAR(20)",
            "visited": "BOOLEAN",
            "extra": "JSON",
            "escalated": "BOOLEAN",
            "escalated_to": "INTEGER",
            "escalated_by": "INTEGER",
            "escalated_at": "TIMESTAMP",
            "esc_prev_fos_id": "INTEGER",
            "esc_prev_caller_id": "INTEGER",
            "joint_fos_id": "INTEGER",
            "joint_assigned_at": "TIMESTAMP",
            "joint_assigned_by": "INTEGER",
            "joint_collected_at": "TIMESTAMP",
            "joint_note": "VARCHAR(200)",
            "removed": "BOOLEAN",
            "removed_at": "TIMESTAMP",
            "removed_by": "INTEGER",
            "flagged": "BOOLEAN",
            "flag_reason": "VARCHAR(160)",
            "branch_explicit": "BOOLEAN",
            "auto_debit": "BOOLEAN",
            "paid_locked": "BOOLEAN",
            "geo_lat": "DOUBLE PRECISION",
            "geo_lng": "DOUBLE PRECISION",
            "geo_precision": "VARCHAR(12)",
            "location_source": "VARCHAR(12)",
            "location_updated_at": "TIMESTAMP",
            "geo_attempted_at": "TIMESTAMP",
            "address_clean": "TEXT",
            "digipin": "VARCHAR(15)",
            # AUTO LOANS segment fields (filter/search)
            "vehicle_type": "VARCHAR(40)",
            "brand": "VARCHAR(60)",
            "vehicle_num": "VARCHAR(40)",
            "old_new": "VARCHAR(10)",
        },
        "route_plan_stops": {
            "pinned_pos": "INTEGER",
        },
        "users": {
            "home_lat": "DOUBLE PRECISION",
            "home_lng": "DOUBLE PRECISION",
            "home_label": "VARCHAR(120)",
            "plan_size": "INTEGER",
            "heading_case_id": "INTEGER",
            "heading_at": "TIMESTAMP",
            "heading_info": "JSON",
            "extra_perms": "JSON",
            "employment_type": "VARCHAR(30)",
            "joining_date": "DATE",
            "address": "TEXT",
            "designation": "VARCHAR(80)",
            "location": "VARCHAR(80)",
            "hr_ref": "VARCHAR(30)",
            "gender": "VARCHAR(10)",
            "dob": "DATE",
            "blood_group": "VARCHAR(8)",
            "marital_status": "VARCHAR(20)",
            "ctc": "VARCHAR(30)",
            "emergency_name": "VARCHAR(80)",
            "emergency_relation": "VARCHAR(30)",
            "dra_status": "VARCHAR(20)",
            "pvc_status": "VARCHAR(20)",
            "aadhar_number": "VARCHAR(20)",
            "pan_number": "VARCHAR(20)",
            "bank_holder": "VARCHAR(120)",
            "bank_account": "VARCHAR(40)",
            "ifsc_code": "VARCHAR(20)",
            "bank_name": "VARCHAR(80)",
            "aadhar_address": "TEXT",
            "current_address": "TEXT",
            "rent_own": "VARCHAR(10)",
            "also_team_lead": "BOOLEAN",
            "tl_emp_code": "VARCHAR(20)",
            "also_field_agent": "BOOLEAN",
            "fos_emp_code": "VARCHAR(20)",
            "also_caller": "BOOLEAN",
            "tc_emp_code": "VARCHAR(20)",
            "also_team_follower": "BOOLEAN",
            "tf_emp_code": "VARCHAR(20)",
            "profile_completed": "BOOLEAN",
            "must_change_password": "BOOLEAN",
            "emergency_contact": "VARCHAR(60)",
            "photo_url": "VARCHAR(255)",
            "blocked_reason": "VARCHAR(200)",
            "blocked_at": "TIMESTAMP",
            "blocked_by": "INTEGER",
            "failed_login_count": "INTEGER",
            "lockout_until": "TIMESTAMP",
            "totp_secret": "VARCHAR(64)",
            "twofa_enabled": "BOOLEAN",
            "webauthn_challenge": "VARCHAR(255)",
            "sheet_prefs": "JSON",
            "assigned_products": "JSON",
            "emp_code": "VARCHAR(20)",
            "team_lead_id": "INTEGER",
            "signature_uri": "TEXT",
            "last_seen": "TIMESTAMP",
            "last_active_at": "TIMESTAMP",
            "last_platform": "VARCHAR(10)",
            "ho_manager": "BOOLEAN",
        },
        "attendance": {
            "check_in_photo": "VARCHAR(255)",
            "overtime_start_at": "TIMESTAMP",
            "checkin_device_id": "VARCHAR(80)",
        },
        "visits": {
            "distance_from_case_m": "FLOAT",
            "payment_photo_path": "VARCHAR(255)",
            "address_slot": "VARCHAR(8)",
            "gps_mock": "BOOLEAN",
            "gps_fix_age_s": "FLOAT",
            "gps_pincode": "VARCHAR(10)",
            "gps_address": "TEXT",
            "gps_city": "VARCHAR(80)",
            "trust_level": "VARCHAR(12)",
            "trust_reasons": "TEXT",
            "reviewed_by": "VARCHAR(120)",
            "reviewed_at": "TIMESTAMP",
            "review_status": "VARCHAR(12)",
            "review_note": "TEXT",
        },
        "call_logs": {
            "recording_url": "TEXT",      # dialer call-recording link
        },
        "location_pings": {
            "uploaded_late": "BOOLEAN",   # GPS fix stored offline on the phone, uploaded later
            "activity": "VARCHAR(16)",    # phone motion sensor (still / walking / vehicle …)
        },
        "devices": {
            "approved_at": "TIMESTAMP",
        },
        "import_batches": {
            "product": "VARCHAR(80)",
            "segment": "VARCHAR(40)",
            "period": "VARCHAR(7)",
            "branch": "VARCHAR(60)",
        },
        "audit_logs": {
            "branches": "TEXT",
        },
        "leaves": {
            "half_day": "BOOLEAN DEFAULT FALSE",
            "decision_note": "TEXT",
            "requested_start": "DATE",
            "requested_end": "DATE",
            "parent_id": "INTEGER",
        },
    }
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, cols in wanted.items():
            if not insp.has_table(table):
                continue
            existing = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in cols.items():
                if name not in existing:
                    conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {ddl}'))
        # Earlier interrupted builds added a nullable flag. Preserve old full-day requests.
        if insp.has_table("leaves"):
            conn.execute(text('UPDATE leaves SET half_day = FALSE WHERE half_day IS NULL'))


_ensure_columns()


def _upgrade_old_dpr_audit():
    """One-off, idempotent: DPR uploads logged before the single-line view were saved as action
    'import' (with meta.dpr). Rename them to 'dpr_upload' and fill bank/product so they look and
    filter exactly like new uploads in the Audit Log."""
    from .database import SessionLocal
    from . import models as _m
    db = SessionLocal()
    try:
        n = 0
        for r in db.query(_m.AuditLog).filter(_m.AuditLog.action == "import").all():
            m = r.meta or {}
            if isinstance(m, dict) and m.get("dpr"):
                r.action = "dpr_upload"
                r.bank = r.bank or m.get("bank")
                r.product = r.product or m.get("product")
                n += 1
        if n:
            db.commit()
            print(f"[SSD] Audit log: {n} earlier DPR upload(s) moved to the single-line DPR view", flush=True)
    except Exception as e:
        db.rollback()
        print(f"[SSD] DPR audit upgrade skipped: {e!r}", flush=True)
    finally:
        db.close()


_upgrade_old_dpr_audit()


def _group_old_bulk_audit():
    """One-off: bulk actions done before single-line logging left one row per case. Group runs of the
    same person doing the same bulk action (re-allocate, transfer, remove, restore, joint allocate)
    within seconds of each other into one summary line; the per-case rows stay for case History."""
    from datetime import timedelta as _td
    from .database import SessionLocal
    from . import models as _m
    db = SessionLocal()
    try:
        if db.get(_m.AppSetting, "audit_bulk_grouped"):
            return
        kinds = {"reassign": ("reassign", "Bulk re-allocation"), "deallocate": ("reassign", "Bulk re-allocation"),
                 "transfer": ("transfer", "Caseload transfer"), "delete": ("delete", "Cases removed"),
                 "restore": ("restore", "Cases restored"), "joint_allocate": ("joint_allocate", "Joint allocation"),
                 "joint_unallocate": ("joint_unallocate", "Joint FOS removed")}
        rows = (db.query(_m.AuditLog).filter(_m.AuditLog.action.in_(list(kinds)), _m.AuditLog.case_id.isnot(None),
                                             _m.AuditLog.entity_type == "case")
                .order_by(_m.AuditLog.actor_id, _m.AuditLog.at, _m.AuditLog.id).all())
        groups, cur = [], []
        for r in rows:
            if cur and (r.actor_id == cur[-1].actor_id and kinds[r.action][0] == kinds[cur[-1].action][0]
                        and r.at and cur[-1].at and (r.at - cur[-1].at) <= _td(seconds=3)):
                cur.append(r)
            else:
                if cur:
                    groups.append(cur)
                cur = [r]
        if cur:
            groups.append(cur)
        made = 0
        for g in groups:
            if len({r.case_id for r in g}) < 2:
                continue
            kind, label = kinds[g[0].action]
            names = {c.id: (c.account_no, c.customer_name) for c in db.query(_m.Case.id, _m.Case.account_no, _m.Case.customer_name)
                     .filter(_m.Case.id.in_([r.case_id for r in g]))}
            items = [{"case_id": r.case_id, "account": names.get(r.case_id, (None, None))[0], "customer": names.get(r.case_id, (None, None))[1],
                      "bank": r.bank, "product": r.product, "action": r.action, "field": r.field, "old": r.old_value,
                      "new": r.new_value, "detail": r.detail} for r in g]
            ports, branches = {(r.bank, r.product) for r in g}, {r.branch for r in g}
            first = g[0]
            sumrow = _m.AuditLog(at=first.at, actor_id=first.actor_id, actor_name=first.actor_name, actor_role=first.actor_role,
                                 action=f"bulk_{kind}", entity_type="batch",
                                 bank=next(iter(ports))[0] if len(ports) == 1 else None,
                                 product=next(iter(ports))[1] if len(ports) == 1 else None,
                                 branch=next(iter(branches)) if len(branches) == 1 else None,
                                 branches=__import__('app.audit', fromlist=['x']).pack_branches(branches),
                                 detail=f"{label}: {len({r.case_id for r in g})} cases — {g[0].detail or ''}"[:500],
                                 meta={"bulk": True, "kind": kind, "label": label, "cases": len({r.case_id for r in g}),
                                       "changes": len(g), "grouped_later": True, "items": items})
            db.add(sumrow)
            for r in g:
                r.entity_type = "batch_item"
            made += 1
        db.add(_m.AppSetting(key="audit_bulk_grouped", value=str(made)))
        db.commit()
        if made:
            print(f"[SSD] Audit log: grouped {made} earlier bulk action(s) into single lines", flush=True)
    except Exception as e:
        db.rollback()
        print(f"[SSD] Bulk audit grouping skipped: {e!r}", flush=True)
    finally:
        db.close()


_group_old_bulk_audit()


def _backfill_audit_branches():
    """Older summary entries (DPR uploads, bulk actions, imports) were saved without the locations
    they touched, so the Audit Log's Branch filter hid them. Fill `branches` once from their cases."""
    from . import models as _m, audit as _au
    from .database import SessionLocal
    db = SessionLocal()
    try:
        rows = db.query(_m.AuditLog).filter(_m.AuditLog.branches.is_(None),
                                            _m.AuditLog.entity_type.in_(("import", "batch"))).limit(5000).all()
        n = 0
        for r in rows:
            m = r.meta or {}
            ids = [c.get("case_id") for c in (m.get("changes") or m.get("items") or []) if isinstance(c, dict)]
            if not ids and m.get("batch_id"):
                ids = [i for (i,) in db.query(_m.Case.id).filter(_m.Case.import_batch_id == m["batch_id"]).all()] \
                    if hasattr(_m.Case, "import_batch_id") else []
            r.branches = _au.branches_of_cases(db, ids) or (_au.pack_branches([r.branch]) if r.branch else "|")
            n += 1
        # plain per-case rows: copy their single branch across (cheap, one UPDATE)
        db.query(_m.AuditLog).filter(_m.AuditLog.branches.is_(None), _m.AuditLog.branch.isnot(None)) \
            .update({_m.AuditLog.branches: "|" + _m.AuditLog.branch + "|"}, synchronize_session=False)
        db.commit()
        if n:
            print(f"[SSD] audit: filled locations for {n} summary entries", flush=True)
    except Exception as exc:
        db.rollback()
        print(f"[SSD] audit branch backfill skipped: {exc!r}", flush=True)
    finally:
        db.close()


_backfill_audit_branches()


def _recompute_pay_status():
    """Re-derive every case's PAID / PARTIAL / UNPAID + pending against the settlement (NORM/STAB)
    money rules, so historical rows match the single source of truth in app.paymath. Idempotent:
    only rows whose status/pending actually change are written."""
    from .database import SessionLocal
    from . import models as _m, paymath as _pm
    db = SessionLocal()
    try:
        changed = 0
        for c in db.query(_m.Case).filter(_m.Case.removed.isnot(True)).yield_per(500):
            before = (c.paid_status, c.pending_amount, c.status)
            _pm.recompute(c)
            if (c.paid_status, c.pending_amount, c.status) != before:
                changed += 1
        if changed:
            db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


# NOTE: intentionally NOT run on startup. Re-deriving every case on each restart silently
# changed user/DPR-entered values (NORM/STAB tag, status, extra-over-settlement) a day or two
# later. Cases are now recomputed ONLY when a user acts on them (payment, live-sheet edit, DPR).
# _recompute_pay_status()   # disabled on purpose


def _backfill_emp_codes():
    """Give every existing staff member a caller/staff ID (emp_code) if they don't have one."""
    from .database import SessionLocal
    from .routers.users import generate_emp_code
    from . import models as _m
    db = SessionLocal()
    try:
        missing = db.query(_m.User).filter((_m.User.emp_code.is_(None)) | (_m.User.emp_code == "")).all()
        for u in missing:
            u.emp_code = generate_emp_code(db, u.role)
            db.flush()
        if missing:
            db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def _backfill_norm_stab():
    """Retrofit the NORM/STAB mark onto cases imported before that rule existed, using the
    STATUS (final_status) they already carry — so the MIS NORM%/STAB% populate on restart
    without re-uploading."""
    from .database import SessionLocal
    from . import models as _m
    db = SessionLocal()
    try:
        rows = db.query(_m.Case).filter(
            (_m.Case.norm_stab.is_(None)) | (_m.Case.norm_stab == ""),
            func.upper(_m.Case.final_status).in_(("NORM", "STAB")),
        ).all()
        for c in rows:
            c.norm_stab = (c.final_status or "").upper()
        if rows:
            db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def _fix_negative_pending():
    """One-time repair: an earlier amount-edit path computed pending as funding − received
    (funding is 0 for CC/PL-BL) without using TOS, leaving negative pendings. Recompute those
    from the real base (funding → TOS → ENR) − received, floored at 0, so pending shows the
    true remaining balance (TOS − received) even on resolved cases. Self-limiting: only touches
    rows where pending < 0, so it's a no-op on every restart after the first."""
    from decimal import Decimal
    from .database import SessionLocal
    from . import models as _m
    from .routers.cases import _pay_base_total
    db = SessionLocal()
    try:
        rows = db.query(_m.Case).filter(_m.Case.pending_amount < 0).all()
        for c in rows:
            pend = _pay_base_total(c) - Decimal(c.received_amount or 0)
            c.pending_amount = pend if pend > 0 else Decimal(0)
        if rows:
            db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def _backfill_pending():
    """Fill the stored pending_amount on any case that still shows 0/NULL but actually has a
    balance. Freshly-uploaded rows never had pending written (it was only set when a payment or
    edit landed), so their portfolio cards read ₹0 even though TOS/ENR carry a real figure. Here
    we recompute pending = base(FUNDING → TOS → ENR) − received, floored at 0, for exactly those
    stale rows. Self-limiting: only touches pending 0/NULL rows whose real balance is > 0, so a
    genuinely resolved case (received ≥ base → 0) and any already-correct row are left untouched,
    making this a no-op on every restart after the first."""
    from decimal import Decimal
    from sqlalchemy import or_
    from .database import SessionLocal
    from . import models as _m
    from .routers.cases import _pay_base_total
    db = SessionLocal()
    try:
        rows = (db.query(_m.Case)
                .filter(_m.Case.removed.isnot(True),
                        or_(_m.Case.pending_amount.is_(None), _m.Case.pending_amount == 0))
                .all())
        changed = 0
        for c in rows:
            pend = _pay_base_total(c) - Decimal(c.received_amount or 0)
            if pend > 0:
                c.pending_amount = pend
                changed += 1
        if changed:
            db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def _backfill_dual_role_flag():
    """The also_team_lead column is new, so rows created before it exists carry NULL. Set them
    to 0 so the value is a real boolean everywhere (the native app rejects a null here)."""
    from sqlalchemy import text
    with engine.begin() as conn:
        try:
            conn.execute(text("UPDATE users SET also_team_lead = 0 WHERE also_team_lead IS NULL"))
        except Exception:
            pass
        for col in ("also_field_agent", "also_caller", "also_team_follower"):
            try:
                conn.execute(text(f"UPDATE users SET {col} = 0 WHERE {col} IS NULL"))
            except Exception:
                pass


def _reset_rtp_promises():
    """One-time cleanup: RTP = 'Refuse to Pay' was previously treated as a promise, so those
    cases are stuck in 'ptp' status with a follow-up date. Pull them out of PTP and drop a red
    caution flag so HR/managers can spot and reconsider them. Self-limiting: only touches RTP
    cases still parked in ptp / with a follow-up, so it's a no-op after the first run."""
    from .database import SessionLocal
    from . import models as _m
    from sqlalchemy import func, or_
    db = SessionLocal()
    try:
        rows = (db.query(_m.Case)
                .filter(func.upper(_m.Case.disposition) == "RTP",
                        or_(_m.Case.status == "ptp", _m.Case.follow_up_date.isnot(None)))
                .all())
        for c in rows:
            if (c.paid_status or "").upper() == "PAID":
                continue                                  # already resolved — leave it
            c.status = "in_progress"
            c.follow_up_date = None
            c.flagged = True
            c.flag_reason = "RTP (Refuse to Pay) — was in PTP; review / take action"
        if rows:
            db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def _fix_dup_tl_codes():
    """Repair dual-role team-lead IDs: earlier every 'also a team lead' grant reused the same
    tl_emp_code. Give every dual-role user a UNIQUE tl_emp_code (keeping any already-unique one)."""
    from .database import SessionLocal
    from . import models as _m
    from .routers.users import generate_emp_code
    db = SessionLocal()
    try:
        used = set()
        for u in db.query(_m.User).filter(_m.User.role == "teamlead").all():
            if u.emp_code:
                used.add(u.emp_code.strip().upper())
        duals = (db.query(_m.User)
                 .filter(_m.User.also_team_lead.is_(True))
                 .order_by(_m.User.id).all())
        changed = False
        for u in duals:
            code = (u.tl_emp_code or "").strip().upper()
            if not code or code in used:              # missing or duplicate → reassign
                fresh = generate_emp_code(db, "teamlead")
                u.tl_emp_code = fresh
                used.add(fresh.strip().upper())
                db.flush()                            # so the next generate sees it
                changed = True
            else:
                used.add(code)
        if changed:
            db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def _clear_random_allocations():
    """One-time cleanup of the old pincode/GPS auto-allocator's work: strip any FOS/caller
    assignment that ISN'T backed by the upload sheet. When a case is allocated from its Excel ID,
    the importer overwrites fos_name/caller_name with the matched user's real name — so an
    assignment whose stored name doesn't match the assigned user (or where the sheet name is blank)
    was a 'random' allocation. Those are cleared so the case is unallocated, per the ID-only policy."""
    import os
    from .database import SessionLocal
    from . import models as _m
    # Run ONCE (not every restart) so we never undo an admin's later manual reassignments.
    marker = os.path.join(os.path.dirname(__file__), "..", ".alloc_cleaned_v1")
    if os.path.exists(marker):
        return
    db = SessionLocal()
    try:
        users = {u.id: ((u.name or "").strip().upper(), (u.emp_code or "").strip().upper())
                 for u in db.query(_m.User.id, _m.User.name, _m.User.emp_code).all()}
        changed = 0
        for c in db.query(_m.Case).filter(_m.Case.removed.isnot(True)).all():
            for id_attr, name_attr in (("assigned_fos_id", "fos_name"),
                                       ("assigned_caller_id", "caller_name")):
                uid = getattr(c, id_attr)
                if not uid:
                    continue
                uname, ucode = users.get(uid, ("", ""))
                sheet = (getattr(c, name_attr) or "").strip().upper()
                # Keep only if the sheet clearly names this person (ID-matched rows store the
                # user's real name); otherwise it was auto/randomly allocated → clear it.
                ok = bool(sheet) and (
                    (uname and (uname in sheet or sheet in uname))
                    or (ucode and ucode in sheet))
                if not ok:
                    setattr(c, id_attr, None)
                    changed += 1
        if changed:
            db.commit()
        try:                                   # mark done so it runs only once
            with open(marker, "w") as _f:
                _f.write("done")
        except Exception:
            pass
    except Exception:
        db.rollback()
    finally:
        db.close()


def _cleanup_dpr_overcredit():
    """One-time cleanup after the DPR rework (snapshot-reconcile model). The OLD DPR always ADDED
    the amount (and, for 'paid, no amount', added the full base) — so partially-paid settlement
    cases got over-credited past their settlement, inflating cash. Here we UNDO that overshoot:
    for every settlement (NORM/STAB) case whose received exceeds the settlement max (NORM if set,
    else STAB), cap received at that max, then recompute (re-tag NORM/STAB + status + pending under
    the new rules). Plain cases and correctly-sized cases are untouched. Runs ONCE (marker file).
    Going forward, re-uploading the current DPR file per portfolio SETS received = the cumulative
    total, self-correcting anything this pass can't perfectly reconstruct."""
    import os
    from decimal import Decimal
    from .database import SessionLocal
    from . import models as _m, paymath as _pm
    marker = os.path.join(os.path.dirname(__file__), "..", ".dpr_cleanup_v1")
    if os.path.exists(marker):
        return
    db = SessionLocal()
    try:
        capped = 0
        for c in db.query(_m.Case).filter(_m.Case.removed.isnot(True)).yield_per(500):
            n = Decimal(str(c.norm_amount or 0)); s = Decimal(str(c.stab_amount or 0))
            if n <= 0 and s <= 0:
                continue                              # plain case → no settlement ceiling
            ceiling = n if n > 0 else s               # the most that counts as settlement
            recv = Decimal(str(c.received_amount or 0))
            if ceiling > 0 and recv > ceiling:
                c.received_amount = ceiling           # undo the double-count overshoot
                capped += 1
            _pm.recompute(c)                          # re-tag NORM/STAB + status + pending
        db.commit()
        try:
            with open(marker, "w") as _f:
                _f.write("done")
        except Exception:
            pass
    except Exception:
        db.rollback()
    finally:
        db.close()


_backfill_emp_codes()
_backfill_norm_stab()
_fix_negative_pending()
_backfill_pending()
_backfill_dual_role_flag()
_reset_rtp_promises()
_fix_dup_tl_codes()
_clear_random_allocations()
# _cleanup_dpr_overcredit()  # disabled: this capped received down to the NORM/STAB ceiling,
# wiping legitimate extra-over-settlement collections, and re-ran when its marker didn't persist.
# Extra above the settlement now stays as-is (counts as cash). Old additive-DPR overshoot is
# cleaned once, deliberately, via app/backend/dpr_reset.py — not automatically on restart.


def _maybe_seed():
    """First-deploy convenience: create demo staff/admin when SEED_ON_START=1."""
    if not settings.seed_on_start:
        return
    from .database import SessionLocal
    from .seed import seed_users
    db = SessionLocal()
    try:
        seed_users(db)
    finally:
        db.close()


def _ensure_techsupport():
    """Create the hidden tech-support account once, if it doesn't exist. It never appears in
    Manpower/team lists but can open every screen to diagnose issues and handle Help tickets."""
    from .database import SessionLocal
    from .security import hash_password
    from . import models as _m
    email = "techsupportashu@gmail.com"
    db = SessionLocal()
    try:
        if db.query(_m.User).filter(_m.User.email == email).first():
            return
        db.add(_m.User(
            name="Tech Support", email=email, role="techsupport",
            emp_code="TS001", is_active=True, must_change_password=True,
            profile_completed=True, hashed_password=hash_password("SsdSupport@2026"),
        ))
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


_maybe_seed()
_ensure_techsupport()


def _merge_branch_spellings():
    """One branch = one spelling: fold "Hyderabad"/"hyderabad "/"HYDERABAD" into the dominant spelling
    (startup, idempotent) and normalise every future save the same way. See app/branch_norm.py."""
    from . import branch_norm
    from .database import SessionLocal
    branch_norm.install()
    db = SessionLocal()
    try:
        moved = branch_norm.merge_case_variants(db)
        for m in moved:
            print(f"[SSD] branch merged: {m['from']!r} -> {m['to']!r} {m['moved']}", flush=True)
    except Exception as exc:
        db.rollback()
        print(f"[SSD] branch merge skipped: {exc!r}", flush=True)
    finally:
        db.close()


_merge_branch_spellings()

# Production guardrails
_is_prod = settings.environment.lower() == "production"
if _is_prod and settings.secret_key in ("dev-secret-change-me", "", "change-this-to-a-long-random-string"):
    raise RuntimeError("Refusing to start in production with a default SECRET_KEY — set a strong one.")

app = FastAPI(title="SSD Recovery API", version="1.0.0",
              docs_url=None if _is_prod else "/docs",
              redoc_url=None)

# CORS: same-origin by default (backend serves the frontend). Only widen if configured.
_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins if _origins else ([] if _is_prod else ["*"]),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_gate = {"busy": False, "logged": 0.0}


def _gate_refresh():
    """Reload the Services switchboard in a worker thread (never on the event loop)."""
    from . import services as _svc
    from .database import SessionLocal
    db = SessionLocal()
    try:
        return _svc.load(db, fresh=True)
    finally:
        db.close()


async def _gate_refresh_bg():
    import asyncio
    import time as _t
    try:
        await asyncio.to_thread(_gate_refresh)
    except Exception as exc:
        if _t.time() - _gate["logged"] > 60:      # don't flood the console
            _gate["logged"] = _t.time()
            print(f"[SSD] service switchboard refresh failed (using last known): {exc!r}", flush=True)
    finally:
        _gate["busy"] = False


@app.middleware("http")
async def _service_gate(request, call_next):
    """A service switched off in ⚙️ Services answers 423 on its API (menus hide it too).
    Uses the in-memory switchboard; a stale copy is refreshed in the background so this check
    never blocks the server, even when the database is busy."""
    path = request.url.path
    if path.startswith("/api/") or path.startswith("/pay/"):
        import asyncio
        import time as _t
        from . import services as _svc
        key = _svc.api_owner(path)
        if key:
            state = _svc._cache["v"]
            if state is None:                         # first request / just saved: wait briefly
                try:
                    state = await asyncio.wait_for(asyncio.to_thread(_gate_refresh), timeout=5)
                except Exception:
                    state = None                      # can't tell → allow (never block work)
            elif _t.time() - _svc._cache["t"] >= 5 and not _gate["busy"]:
                _gate["busy"] = True
                asyncio.create_task(_gate_refresh_bg())
            on = True if state is None else state.get(key, {}).get("enabled", True)
            if not on:
                from fastapi.responses import JSONResponse
                return JSONResponse({"detail": f"{_svc.BY_KEY[key]['name']} is turned off by your administrator."}, status_code=423)
    return await call_next(request)


@app.middleware("http")
async def _security_headers(request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return resp


for r in (auth, users, cases, imports, visits, calls, tracking, analytics, ai, devices,
          leaves, templates, legal, twofa, webauthn_auth, sheet, realtime, team, mis, feedback,
          reminders, audit_log, archive, catalog, manpower, notifications, dpr, support,
          attendance, collab, integrations, payouts, payroll_extra, payroll, services_api,
          compliance, paylinks, outreach, settlements, smart, notices, insights, billing, skiptrace, open_api,
          fos_reports, team_follow, case_query, tl_alerts, perms_api, work_log, field_alerts, pins_api, route_plans):
    app.include_router(r.router)
app.include_router(paylinks.public)          # /pay/<token> customer page (gated by the Payments add-on)
app.include_router(open_api.admin_router)    # /api/apikeys


@app.on_event("startup")
async def _capture_loop():
    import asyncio
    from .log_redaction import install
    install()
    from .routers import realtime as _rt
    _rt.set_loop(asyncio.get_running_loop())
    asyncio.create_task(_attendance_sweeper())
    asyncio.create_task(_addons_sweeper())


async def _addons_sweeper():
    """🧩 Add-ons background work: deliver webhooks; run outreach journeys once a day when set to automatic."""
    import asyncio
    state = {"last_outreach": None}

    def _tick():
        from . import services as _svc, webhooks_out
        from .database import SessionLocal
        db = SessionLocal()
        try:
            if _svc.is_on(db, "open_api"):
                webhooks_out.deliver_pending(db)
            if _svc.is_on(db, "outreach") and _svc.settings_of(db, "outreach").get("auto_run"):
                from .addons_common import now_ist
                from .routers import outreach as _out
                today = now_ist().date()
                if state["last_outreach"] != today and _out._in_hours(db) and now_ist().hour >= 10:
                    base = (settings.public_base_url or "").rstrip("/")
                    _out.run(db, today, base)
                    state["last_outreach"] = today
        finally:
            db.close()

    while True:
        await asyncio.sleep(30)
        try:
            await asyncio.to_thread(_tick)      # DB work off the event loop
        except Exception:
            pass


async def _attendance_sweeper():
    """Auto-check-out anyone still 'in' past shift end + grace, even with no heartbeat."""
    import asyncio
    from .routers import attendance as _att
    from .database import SessionLocal
    while True:
        try:
            def _sweep():
                db = SessionLocal()
                try:
                    _att.sweep(db)
                except Exception:
                    db.rollback()
                try:
                    from .routers import field_alerts as _fa
                    _fa.sweep(db)                 # ⏰ FOS not checked in by 8:00 / idle 60 min
                except Exception:
                    db.rollback()
                try:
                    from . import route_plan as _rp
                    _rp.auto_plan_all(db)         # 🗺️ 08:00 auto-plan for FOS who made none
                except Exception:
                    db.rollback()
                finally:
                    db.close()
            await asyncio.to_thread(_sweep)     # DB work off the event loop
        except Exception:
            pass
        await asyncio.sleep(180)


def _ai_on(db) -> bool:
    try:
        from . import services as _svc
        from . import ai_llm
        conf = {**_svc.settings_of(db, "ai_assist"), **_svc.secrets_of(db, "ai_assist")}
        return _svc.is_on(db, "ai_assist") and ai_llm.provider_status(conf)["configured"]
    except Exception:
        return bool(settings.gemini_api_key)


@app.get("/api/config")
def config(db: Session = Depends(get_db)):
    from .products import catalog
    from .routers.cases import _current_period, _next_period, branch_canon_map
    from . import models as _m
    # One canonical spelling per branch (case-insensitive) so the upload dropdown never shows
    # KADAPA and kadapa as two options; prefers the uppercase spelling.
    branches = sorted(set(branch_canon_map(db).values()))
    return {
        "bank_products": catalog(db),
        "branches": branches,
        "current_period": _current_period(),
        "next_period": _next_period(),
        "google_maps_api_key": settings.google_maps_api_key,
        "google_client_id": settings.google_client_id,
        "location_ping_seconds": settings.location_ping_seconds,
        "ai_enabled": _ai_on(db),
        "upi_vpa": settings.upi_vpa,
        "upi_payee_name": settings.upi_payee_name,
        "geofence_metres": settings.geofence_metres,
        "brand_name": settings.brand_name,
        "brand_tagline": settings.brand_tagline,
        "call_scheme": settings.call_scheme,
    }


@app.get("/api/health")
def health():
    return {"status": "ok"}


BASE_DIR = os.path.dirname(os.path.dirname(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
FRONTEND_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "frontend"))
os.makedirs(UPLOAD_DIR, exist_ok=True)

app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")

# Redesigned UIs — each its own folder + Vite build, served side by side. Purely additive: the classic
# UI at "/" is untouched. Registered before the "/" mount.
#   /v2/ → frontend-v2  Aurora Glass (Enterprise / Premium looks)
#   /v3/ → frontend-v3  Soft Clay
#   /v4/ → frontend-v4  Spatial 3D
from fastapi.responses import RedirectResponse as _Redirect, HTMLResponse as _Html, Response as _Resp
from . import classic_host as _ch
_V2_NOCACHE = {"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache", "Expires": "0"}

# Classic runtime the new UIs embed: a patched copy of the LIVE classic app, generated on the fly
# (the files at "/" are never modified). Shared by every new UI. See app/classic_host.py.
@app.get("/v2/classic/index.html", include_in_schema=False)
def _classic_host_index():
    try:
        return _Html(_ch.host_html(FRONTEND_DIR), headers=_V2_NOCACHE)
    except _ch.PatchError as e:
        return _Html(f"<!-- {e} -->", status_code=503, headers=_V2_NOCACHE)


@app.get("/v2/classic/app.host.jsx", include_in_schema=False)
def _classic_host_js():
    try:
        return _Resp(_ch.host_js(FRONTEND_DIR), media_type="text/babel; charset=utf-8",
                     headers={"Cache-Control": "public, max-age=31536000, immutable"})
    except _ch.PatchError as e:
        return _Resp(f"/* {e} */", status_code=503, media_type="text/plain")


for _p, _folder in (("v2", "frontend-v2"), ("v3", "frontend-v3"), ("v4", "frontend-v4")):
    _dist = os.path.abspath(os.path.join(BASE_DIR, "..", _folder, "dist"))
    if not os.path.isdir(_dist):
        continue

    def _index(d=_dist):
        return FileResponse(os.path.join(d, "index.html"), headers=_V2_NOCACHE)

    app.add_api_route(f"/{_p}", (lambda p=_p: _Redirect(f"/{p}/")), include_in_schema=False)
    app.add_api_route(f"/{_p}/", _index, include_in_schema=False)
    app.add_api_route(f"/{_p}/index.html", _index, include_in_schema=False)
    app.mount(f"/{_p}", StaticFiles(directory=_dist), name=f"frontend_{_p}")

if os.path.isdir(FRONTEND_DIR):
    # index.html (and the service worker) must NEVER be cached: they're the entry point that
    # references app.jsx?v=NNN, so if a client caches index.html it keeps loading the OLD app.jsx
    # and never sees updates. The desktop app (WebView2) caches aggressively and heuristically —
    # this was why it showed stale UI while the browser (which revalidates) updated. Serving these
    # with Cache-Control: no-cache forces a revalidate every load; app.jsx/styles are cache-busted
    # by their ?v= query so they can still be cached safely.
    _NOCACHE = {"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache", "Expires": "0"}

    @app.get("/", include_in_schema=False)
    @app.get("/index.html", include_in_schema=False)
    def _index():
        return FileResponse(os.path.join(FRONTEND_DIR, "index.html"), headers=_NOCACHE)

    @app.get("/sw.js", include_in_schema=False)
    def _sw():
        return FileResponse(os.path.join(FRONTEND_DIR, "sw.js"), headers=_NOCACHE,
                            media_type="application/javascript")

    # Serve the PWA from the site root so index.html's relative assets
    # (styles.css, app.jsx, manifest, sw.js) resolve correctly.
    # Mounted LAST so all /api/*, /uploads and the no-cache routes above take precedence.
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
