"""Team-lead feedback alerts — negative dispositions / remarks logged on the lead's cases.

Every FOS visit and caller (TC) call log on a case that carries the team lead's name is checked:
  • its disposition code against a list of negative codes (RTP, REFUSED, DISPUTE, …), and
  • its remark text against negative keywords ("refused", "abusive", "police", "shifted", …).
A match becomes an alert. FOS visit alerts rank above caller alerts — a field visit is first-hand —
and get severity HIGH / MEDIUM; caller alerts MEDIUM / LOW.

The lead gets their own badge (separate from the general notifications), can filter by source
(FOS / TC / all), bank → product → location, severity, review state, date and search, mark alerts
reviewed with a note, and download a formatted Excel report.

Nothing is stored except the review marks and the lead's "seen up to" time; alerts are derived live,
so editing the rules re-classifies past logs too.
"""
from __future__ import annotations

import io
import json
import re
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import audit, models
from ..database import get_db
from ..deps import get_current_user

router = APIRouter(prefix="/api/tl-alerts", tags=["tl-alerts"])
IST = timezone(timedelta(hours=5, minutes=30))

# ── rules (admin / head office can edit; stored in AppSetting 'tl_alert_rules') ────────────────────
DEFAULT_RULES = {
    # FOS visit dispositions: HIGH = act today, MEDIUM = watch
    "visit_high": ["REFUSED", "RTP", "DISPUTE", "MOVED", "WRONG ADDRESS", "ABSCONDING", "SKIP", "DECEASED",
                   "DEATH", "LEGAL", "POLICE", "ABUSIVE", "THREAT", "FRAUD", "NOT TRACEABLE", "SHIFTED"],
    "visit_medium": ["NOT AVAILABLE", "DOOR LOCKED", "LOCKED", "CALLBACK", "RNR", "NO RESPONSE"],
    # Caller dispositions
    "call_medium": ["RTP", "REFUSED", "DISPUTE", "WRONG NUMBER", "ABUSIVE", "LEGAL", "FRAUD", "DECEASED"],
    "call_low": ["SWITCHED OFF", "NOT REACHABLE", "RNR", "BUSY", "INVALID NUMBER"],
    # Remark keywords (any source) — matched as whole words, case-insensitive
    "keywords_high": ["refuse", "refused", "refusing", "won't pay", "wont pay", "will not pay", "not paying",
                      "no intention", "abuse", "abusive", "abused", "threat", "threatened", "police", "complaint",
                      "legal action", "lawyer", "advocate", "court", "fraud", "dispute", "disputed", "expired",
                      "died", "death", "deceased", "absconding", "absconded", "ran away", "harass", "harassment",
                      "fight", "misbehave", "misbehaved"],
    "keywords_medium": ["shifted", "house shifted", "left the house", "moved", "vacated", "wrong address",
                        "address not found", "not traceable", "wrong number", "not his number", "not her number",
                        "switched off", "not lifting", "not picking", "no response", "door locked", "locked",
                        "out of station", "unemployed", "job lost", "no job", "hospital", "medical", "financial problem",
                        "rtp"],
}
SEV_RANK = {"high": 0, "medium": 1, "low": 2}
REFUSE_CODES = {"REFUSED", "RTP", "REFUSED TO PAY", "REFUSE TO PAY"}


def dispo_key(code) -> str:
    """Grouping key for the disposition filter: REFUSED and RTP are the same outcome (customer
    refused to pay — FOS log it as REFUSED, callers as RTP), so they filter together."""
    d = re.sub(r"\s+", " ", (code or "").strip().upper())
    if not d:
        return "(blank)"
    return "REFUSED / RTP" if d in REFUSE_CODES else d


def dispo_label(code, kind) -> str:
    """What the alert screen / report shows. A FOS visit coded REFUSED reads 'REFUSED / RTP'."""
    d = (code or "").strip()
    if kind == "visit" and d.upper() in REFUSE_CODES:
        return "REFUSED / RTP"
    return d


def _rules(db) -> dict:
    row = db.get(models.AppSetting, "tl_alert_rules")
    out = {k: list(v) for k, v in DEFAULT_RULES.items()}
    if row and row.value:
        try:
            stored = json.loads(row.value)
            for k in out:
                if isinstance(stored.get(k), list):
                    out[k] = [str(x).strip() for x in stored[k] if str(x).strip()]
        except ValueError:
            pass
    return out


def _kw_re(words):
    words = [w for w in (words or []) if w]
    if not words:
        return None
    return re.compile(r"(?<![a-z])(" + "|".join(re.escape(w.lower()) for w in sorted(words, key=len, reverse=True)) + r")(?![a-z])")


class _Classifier:
    def __init__(self, rules):
        self.vh = {x.upper() for x in rules["visit_high"]}
        self.vm = {x.upper() for x in rules["visit_medium"]}
        self.cm = {x.upper() for x in rules["call_medium"]}
        self.cl = {x.upper() for x in rules["call_low"]}
        self.kh = _kw_re(rules["keywords_high"])
        self.km = _kw_re(rules["keywords_medium"])

    @staticmethod
    def _code_hit(dispo, codes):
        d = (dispo or "").strip().upper()
        if not d:
            return None
        if d in codes:
            return d
        for c in codes:                          # "RTP - customer angry" / "DISPUTE(AMOUNT)" style codes
            if len(c) >= 3 and re.search(r"(?<![A-Z])" + re.escape(c) + r"(?![A-Z])", d):
                return c
        return None

    def visit(self, v):
        """(severity, reasons[]) for a FOS visit, or None."""
        reasons, sev = [], None
        c = self._code_hit(v.disposition, self.vh)
        if c:
            sev = "high"; reasons.append(f"Disposition: {c}")
        elif self._code_hit(v.disposition, self.vm):
            sev = "medium"; reasons.append(f"Disposition: {(v.disposition or '').strip()}")
        if getattr(v, "person_moved", False):
            sev = "high"; reasons.append("Person moved (flagged on visit)")
        note = (v.note or "").lower()
        if note:
            m = self.kh.search(note) if self.kh else None
            if m:
                sev = "high"; reasons.append(f"Remark: “{m.group(1)}”")
            else:
                m = self.km.search(note) if self.km else None
                if m:
                    sev = sev or "medium"; reasons.append(f"Remark: “{m.group(1)}”")
        return (sev, reasons) if sev else None

    def call(self, cl):
        """Caller logs rank one step below FOS visits: keyword HIGH → MEDIUM, MEDIUM → LOW."""
        if (cl.disposition or "").upper() in ("PAYMENT", "PAID"):
            return None
        reasons, sev = [], None
        c = self._code_hit(cl.disposition, self.cm)
        if c:
            sev = "medium"; reasons.append(f"Disposition: {c}")
        elif self._code_hit(cl.disposition, self.cl):
            sev = "low"; reasons.append(f"Disposition: {(cl.disposition or '').strip()}")
        note = (cl.note or "").lower()
        if note:
            m = self.kh.search(note) if self.kh else None
            if m:
                sev = "medium"; reasons.append(f"Remark: “{m.group(1)}”")
            else:
                m = self.km.search(note) if self.km else None
                if m:
                    sev = sev or "low"; reasons.append(f"Remark: “{m.group(1)}”")
        return (sev, reasons) if sev else None


# ── who is the lead ────────────────────────────────────────────────────────────────────────────────
def _lead_for(db, user, lead_id):
    """The signed-in team lead, or (for admin / head office / branch manager) the lead they picked."""
    if lead_id and lead_id != user.id:
        if user.role not in ("admin", "headoffice", "manager"):
            raise HTTPException(403, "Only admin, head office or a manager can view another lead's alerts")
        lead = db.get(models.User, lead_id)
        if not lead or not (lead.role == "teamlead" or getattr(lead, "also_team_lead", False)):
            raise HTTPException(404, "Team lead not found")
        if user.role == "manager" and lead.branch != user.branch:
            raise HTTPException(403, "Not a team lead of your branch")
        return lead
    if user.role != "teamlead":
        raise HTTPException(403, "Feedback alerts are for team leads (pick a team lead to view theirs)")
    return user


def _period(month_bucket):
    from .mis import _period_for
    return _period_for(month_bucket or "current")


def _seen_key(uid):
    return f"tl_alert_seen_{uid}"


def _seen_at(db, uid):
    row = db.get(models.AppSetting, _seen_key(uid))
    try:
        return datetime.fromisoformat(row.value) if row and row.value else None
    except ValueError:
        return None


def _utc(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _collect(db, lead, month_bucket="current", days=None):
    """All alerts on the lead's cases for the month (newest first). Cheap: one query for cases, one for
    visits, one for calls."""
    from .cases import teamlead_case_filter
    per = _period(month_bucket)
    cq = db.query(models.Case).filter(teamlead_case_filter(lead), models.Case.removed.isnot(True))
    if per:
        cq = cq.filter(models.Case.period == per)
    cases = {c.id: c for c in cq.all()}
    if not cases:
        return [], per
    ids = list(cases)
    since = datetime.now(timezone.utc) - timedelta(days=int(days)) if days else None
    cls = _Classifier(_rules(db))
    visits, calls = [], []
    for k in range(0, len(ids), 900):
        chunk = ids[k:k + 900]
        vq = db.query(models.Visit).filter(models.Visit.case_id.in_(chunk))
        cq2 = db.query(models.CallLog).filter(models.CallLog.case_id.in_(chunk))
        if since:
            vq = vq.filter(models.Visit.created_at >= since)
            cq2 = cq2.filter(models.CallLog.created_at >= since)
        visits += vq.all()
        calls += cq2.all()
    people = {u.id: u for u in db.query(models.User).filter(
        models.User.id.in_({v.officer_id for v in visits} | {c.caller_id for c in calls} or {-1})).all()}
    reviews = {(r.kind, r.ref_id): r for r in db.query(models.TLAlertReview).filter(models.TLAlertReview.user_id == lead.id)}
    out = []

    def item(kind, x, sev, reasons, by_id, src):
        c = cases.get(x.case_id)
        u = people.get(by_id)
        rv = reviews.get((kind, x.id))
        out.append({
            "key": f"{kind}-{x.id}", "kind": kind, "id": x.id, "source": src, "severity": sev,
            "at": _utc(x.created_at).isoformat() if x.created_at else None,
            "case_id": x.case_id, "customer": c.customer_name if c else None,
            "account": (c.account_no or c.card_no) if c else None, "phone": c.phone if c else None,
            "bank": c.bank if c else None, "product": c.product if c else None, "branch": c.branch if c else None,
            "enr": float(c.enr or 0) if c else 0.0, "paid_status": c.paid_status if c else None,
            "by": u.name if u else None, "by_code": u.emp_code if u else None,
            "disposition": x.disposition, "disposition_label": dispo_label(x.disposition, kind),
            "dispo_key": dispo_key(x.disposition), "remark": x.note, "reasons": reasons,
            "amount": float(getattr(x, "amount_collected", None) or getattr(x, "ptp_amount", None) or 0),
            "reviewed": bool(rv), "review_note": rv.note if rv else None,
            "reviewed_at": _utc(rv.at).isoformat() if rv and rv.at else None,
        })
    for v in visits:
        r = cls.visit(v)
        if r:
            item("visit", v, r[0], r[1], v.officer_id, "FOS")
    for cl in calls:
        r = cls.call(cl)
        if r:
            item("call", cl, r[0], r[1], cl.caller_id, "TC")
    out.sort(key=lambda a: a["at"] or "", reverse=True)
    return out, per


def _filter(items, source=None, bank=None, product=None, branch=None, severity=None, status=None, q=None, dispo=None):
    s = (source or "all").lower()
    want = {x.strip().upper() for x in (dispo or "").split(",") if x.strip()}
    res = []
    for a in items:
        if want and a["dispo_key"].upper() not in want:
            continue
        if s == "fos" and a["source"] != "FOS":
            continue
        if s == "tc" and a["source"] != "TC":
            continue
        if bank and a["bank"] != bank:
            continue
        if product and a["product"] != product:
            continue
        if branch and (a["branch"] or "").strip().lower() != branch.strip().lower():
            continue
        if severity and a["severity"] != severity:
            continue
        if status == "open" and a["reviewed"]:
            continue
        if status == "reviewed" and not a["reviewed"]:
            continue
        if q:
            t = q.strip().lower()
            hay = " ".join(str(a.get(k) or "") for k in ("customer", "account", "phone", "by", "disposition", "remark", "by_code")).lower()
            if t not in hay:
                continue
        res.append(a)
    return res


def _sort(items, order):
    if order == "priority":       # unreviewed first, then FOS before TC, then severity, then newest
        return sorted(items, key=lambda a: (a["reviewed"], a["source"] != "FOS", SEV_RANK.get(a["severity"], 9),
                                            -(datetime.fromisoformat(a["at"]).timestamp() if a["at"] else 0)))
    return items


@router.get("")
def list_alerts(month_bucket: str | None = "current", source: str | None = "all", bank: str | None = None,
                product: str | None = None, branch: str | None = None, severity: str | None = None,
                status: str | None = None, q: str | None = None, days: int | None = None,
                order: str | None = "priority", lead_id: int | None = None, limit: int = 500, dispo: str | None = None,
                db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    lead = _lead_for(db, user, lead_id)
    items, per = _collect(db, lead, month_bucket, days)
    # bank → product → location combos of THIS lead's alert-bearing cases, for cascading filters
    combos = sorted({(a["bank"] or "", a["product"] or "", a["branch"] or "") for a in items})
    shown = _sort(_filter(items, source, bank, product, branch, severity, status, q, dispo), order)
    base = _filter(items, None, bank, product, branch, severity, status, q, dispo)
    # disposition choices for the current tab + other filters (not the dispo filter itself), with counts
    dopts = {}
    for a in _filter(items, source, bank, product, branch, severity, status, q):
        dopts[a["dispo_key"]] = dopts.get(a["dispo_key"], 0) + 1
    seen = _seen_at(db, lead.id)
    unread = sum(1 for a in items if not a["reviewed"] and (not seen or (a["at"] and datetime.fromisoformat(a["at"]) > _utc(seen))))
    counts = {"all": len(base), "fos": sum(1 for a in base if a["source"] == "FOS"),
              "tc": sum(1 for a in base if a["source"] == "TC"),
              "high": sum(1 for a in base if a["severity"] == "high"),
              "open": sum(1 for a in base if not a["reviewed"]), "unread": unread}
    return {"lead": {"id": lead.id, "name": lead.name}, "period": per, "counts": counts,
            "combos": [{"bank": b, "product": p, "branch": br} for b, p, br in combos],
            "dispos": [{"code": k, "count": n} for k, n in sorted(dopts.items(), key=lambda kv: (-kv[1], kv[0]))],
            "total": len(shown), "items": shown[:max(1, min(int(limit or 500), 3000))]}


@router.get("/count")
def alert_count(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """The team lead's OWN alert badge (separate from general notifications): new alerts since they last
    opened the screen, plus the newest few for a quick look."""
    if user.role != "teamlead":
        return {"unread": 0, "open": 0, "latest": []}
    items, _ = _collect(db, user, "current")
    seen = _utc(_seen_at(db, user.id))
    new = [a for a in items if not a["reviewed"] and (not seen or (a["at"] and datetime.fromisoformat(a["at"]) > seen))]
    new = _sort(new, "priority")
    return {"unread": len(new), "open": sum(1 for a in items if not a["reviewed"]),
            "high": sum(1 for a in new if a["severity"] == "high"),
            "latest": [{k: a[k] for k in ("key", "source", "severity", "customer", "by", "disposition", "remark", "at", "case_id")}
                       for a in new[:6]]}


@router.post("/seen")
def mark_seen(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    if user.role != "teamlead":
        return {"ok": True}
    key = _seen_key(user.id)
    row = db.get(models.AppSetting, key) or models.AppSetting(key=key)
    row.value = datetime.now(timezone.utc).isoformat()
    db.merge(row)
    db.commit()
    return {"ok": True}


@router.post("/{kind}/{ref_id}/review")
def review(kind: str, ref_id: int, body: dict = Body(default={}), db: Session = Depends(get_db),
           user: models.User = Depends(get_current_user)):
    """Mark an alert reviewed (with an optional note), or un-review it with {"undo": true}."""
    if kind not in ("visit", "call"):
        raise HTTPException(400, "kind must be visit or call")
    lead = _lead_for(db, user, None)
    src = db.get(models.Visit if kind == "visit" else models.CallLog, ref_id)
    if not src:
        raise HTTPException(404, "Log not found")
    from .cases import teamlead_case_filter
    if not db.query(models.Case.id).filter(models.Case.id == src.case_id, teamlead_case_filter(lead)).first():
        raise HTTPException(403, "Not one of your team's cases")
    row = db.query(models.TLAlertReview).filter_by(user_id=lead.id, kind=kind, ref_id=ref_id).first()
    if body.get("undo"):
        if row:
            db.delete(row)
        db.commit()
        return {"ok": True, "reviewed": False}
    if not row:
        row = models.TLAlertReview(user_id=lead.id, kind=kind, ref_id=ref_id)
        db.add(row)
    row.note = (str(body.get("note") or "").strip() or None)
    row.at = datetime.now(timezone.utc)
    case = db.get(models.Case, src.case_id)
    audit.record(db, lead, "alert_review", case, detail=f"Reviewed negative {('FOS visit' if kind == 'visit' else 'call')} feedback"
                 + (f": {row.note}" if row.note else ""))
    db.commit()
    return {"ok": True, "reviewed": True}


@router.get("/rules")
def get_rules(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    return {"rules": _rules(db), "defaults": DEFAULT_RULES,
            "editable": user.role in ("admin", "headoffice")}


@router.put("/rules")
def put_rules(body: dict = Body(...), db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    if user.role not in ("admin", "headoffice"):
        raise HTTPException(403, "Only admin / head office can change the alert rules")
    clean = {k: [str(x).strip() for x in (body.get(k) or []) if str(x).strip()][:200] for k in DEFAULT_RULES}
    row = db.get(models.AppSetting, "tl_alert_rules") or models.AppSetting(key="tl_alert_rules")
    row.value = json.dumps(clean)
    db.merge(row)
    audit.record(db, user, "settings", None, entity_type="settings", detail="Team-lead feedback alert rules updated")
    db.commit()
    return {"ok": True, "rules": _rules(db)}


# ── Excel report ───────────────────────────────────────────────────────────────────────────────────
@router.get("/export.xlsx")
def export(month_bucket: str | None = "current", source: str | None = "all", bank: str | None = None,
           product: str | None = None, branch: str | None = None, severity: str | None = None,
           status: str | None = None, q: str | None = None, days: int | None = None, lead_id: int | None = None,
           dispo: str | None = None,
           db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    lead = _lead_for(db, user, lead_id)
    items, per = _collect(db, lead, month_bucket, days)
    items = _sort(_filter(items, source, bank, product, branch, severity, status, q, dispo), "priority")
    filt = [("Team lead", lead.name), ("Month", per or "All months"), ("Source", {"fos": "FOS visits", "tc": "Caller (TC) calls"}.get((source or "").lower(), "All")),
            ("Bank", bank or "All"), ("Product", product or "All"), ("Location", branch or "All"),
            ("Disposition", dispo or "All"), ("Severity", (severity or "All").title()), ("Status", {"open": "Open", "reviewed": "Reviewed"}.get(status or "", "All")),
            ("Search", q or "—"), ("Generated", datetime.now(IST).strftime("%d %b %Y, %I:%M %p") + f" by {user.name}")]
    data = _build_xlsx(items, filt, lead.name)
    audit.record(db, user, "download", None, entity_type="download",
                 detail=f"Team-lead feedback alerts Excel — {lead.name} ({len(items)} alerts)")
    db.commit()
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", f"Feedback_alerts_{lead.name}_{per or 'all'}.xlsx").strip("_")
    return StreamingResponse(io.BytesIO(data), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _build_xlsx(items, filt, lead_name) -> bytes:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    NAVY, BLUE, LIGHT, GREY = "0B2A5B", "1E40AF", "EEF4FF", "F6F8FB"
    SEV_FILL = {"high": ("FDE2E1", "B91C1C"), "medium": ("FEF3C7", "B45309"), "low": ("E0F2FE", "0369A1")}
    thin = Side(style="thin", color="D6DEEA")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wb = Workbook()

    # ── Summary ──
    ws = wb.active
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False
    ws.merge_cells("A1:F1")
    ws["A1"] = "Negative Feedback Alerts"
    ws["A1"].font = Font(size=18, bold=True, color="FFFFFF")
    ws["A1"].fill = PatternFill("solid", fgColor=NAVY)
    ws["A1"].alignment = Alignment(vertical="center", indent=1)
    ws.row_dimensions[1].height = 34
    ws.merge_cells("A2:F2")
    ws["A2"] = f"Team lead: {lead_name}   ·   FOS visit alerts are listed first — field feedback needs action first"
    ws["A2"].font = Font(italic=True, color="334155")
    ws["A2"].fill = PatternFill("solid", fgColor=LIGHT)
    r = 4
    ws.cell(r, 1, "Report filters").font = Font(bold=True, size=12, color=BLUE)
    r += 1
    for k, v in filt:
        ws.cell(r, 1, k).font = Font(bold=True, color="475569")
        ws.cell(r, 2, v)
        r += 1
    r += 1

    def table(r, title, header, rows, widths=None):
        ws.cell(r, 1, title).font = Font(bold=True, size=12, color=BLUE)
        r += 1
        for j, h in enumerate(header, 1):
            c = ws.cell(r, j, h)
            c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor=BLUE)
            c.alignment = Alignment(horizontal="center", vertical="center"); c.border = box
        top = r + 1
        for i, row in enumerate(rows):
            r += 1
            for j, v in enumerate(row, 1):
                c = ws.cell(r, j, v)
                c.border = box
                if i % 2:
                    c.fill = PatternFill("solid", fgColor=GREY)
                if j > 1 and isinstance(v, (int, float)):
                    c.alignment = Alignment(horizontal="center")
        return r + 2, top, r

    fos = [a for a in items if a["source"] == "FOS"]
    tc = [a for a in items if a["source"] == "TC"]

    def sev_counts(lst):
        return [sum(1 for a in lst if a["severity"] == s) for s in ("high", "medium", "low")]

    r, t0, t1 = table(r, "Alerts by source", ["Source", "Total", "High", "Medium", "Low", "Open (not reviewed)"],
                      [["FOS visits", len(fos), *sev_counts(fos), sum(1 for a in fos if not a["reviewed"])],
                       ["Caller (TC) calls", len(tc), *sev_counts(tc), sum(1 for a in tc if not a["reviewed"])],
                       ["All", len(items), *sev_counts(items), sum(1 for a in items if not a["reviewed"])]])
    for j in range(1, 7):
        ws.cell(t1, j).font = Font(bold=True)
    if items:
        ch = BarChart(); ch.type = "bar"; ch.style = 10; ch.grouping = "stacked"; ch.overlap = 100
        ch.title = "Alerts by source & severity"; ch.height = 6.5; ch.width = 14
        data = Reference(ws, min_col=3, max_col=5, min_row=t0 - 1, max_row=t0 + 1)
        cats = Reference(ws, min_col=1, min_row=t0, max_row=t0 + 1)
        ch.add_data(data, titles_from_data=True); ch.set_categories(cats)
        ws.add_chart(ch, "H4")

    def group(lst, keyf):
        g = {}
        for a in lst:
            k = keyf(a)
            d = g.setdefault(k, [0, 0, 0])
            d[0] += 1
            d[1] += a["source"] == "FOS"
            d[2] += a["severity"] == "high"
        return sorted(g.items(), key=lambda kv: -kv[1][0])

    r, _, _ = table(r, "By portfolio", ["Bank · Product · Location", "Alerts", "From FOS", "High"],
                    [[k, *v] for k, v in group(items, lambda a: " · ".join(x for x in (a["bank"], a["product"], a["branch"]) if x) or "—")][:40])
    r, _, _ = table(r, "By staff member", ["Staff (who logged it)", "Alerts", "From FOS", "High"],
                    [[k, *v] for k, v in group(items, lambda a: f"{a['by'] or '—'}{' (' + a['by_code'] + ')' if a['by_code'] else ''}")][:40])
    r, _, _ = table(r, "By disposition", ["Disposition", "Alerts", "From FOS", "High"],
                    [[k, *v] for k, v in group(items, lambda a: a["dispo_key"])][:30])
    reasons = {}
    for a in items:
        for x in a["reasons"]:
            reasons[x] = reasons.get(x, 0) + 1
    r, _, _ = table(r, "Most common reasons", ["Reason", "Times"], sorted(reasons.items(), key=lambda kv: -kv[1])[:25])
    for col, w in zip("ABCDEF", (34, 22, 12, 12, 12, 20)):
        ws.column_dimensions[col].width = w

    # ── detail sheets ──
    head = ["#", "Severity", "When (IST)", "Customer", "Account / card", "Phone", "Bank", "Product", "Location",
            "ENR ₹", "Logged by", "Emp ID", "Disposition", "Remark", "Why flagged", "Reviewed", "Review note"]
    widths = [5, 10, 18, 26, 20, 14, 10, 14, 16, 12, 22, 10, 18, 50, 34, 10, 30]

    def sheet(title, lst, tab):
        s = wb.create_sheet(title)
        s.sheet_properties.tabColor = tab
        s.sheet_view.showGridLines = False
        s.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(head))
        s.cell(1, 1, f"{title} — {len(lst)} alert(s) · {lead_name}").font = Font(size=14, bold=True, color="FFFFFF")
        s.cell(1, 1).fill = PatternFill("solid", fgColor=NAVY)
        s.row_dimensions[1].height = 26
        for j, h in enumerate(head, 1):
            c = s.cell(2, j, h)
            c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor=BLUE)
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True); c.border = box
        s.row_dimensions[2].height = 30
        for i, a in enumerate(lst, 1):
            at = datetime.fromisoformat(a["at"]).astimezone(IST).replace(tzinfo=None) if a["at"] else None
            row = [i, (a["severity"] or "").upper(), at, a["customer"], a["account"], a["phone"], a["bank"], a["product"],
                   a["branch"], a["enr"], a["by"], a["by_code"], a["disposition_label"], a["remark"], "; ".join(a["reasons"]),
                   "Yes" if a["reviewed"] else "No", a["review_note"]]
            rr = i + 2
            for j, v in enumerate(row, 1):
                c = s.cell(rr, j, v)
                c.border = box
                c.alignment = Alignment(vertical="top", wrap_text=j in (4, 14, 15, 17))
                if i % 2 == 0:
                    c.fill = PatternFill("solid", fgColor=GREY)
            fill, fg = SEV_FILL.get(a["severity"], ("FFFFFF", "000000"))
            sc = s.cell(rr, 2)
            sc.fill = PatternFill("solid", fgColor=fill); sc.font = Font(bold=True, color=fg)
            sc.alignment = Alignment(horizontal="center", vertical="top")
            s.cell(rr, 3).number_format = "dd-mmm-yyyy hh:mm AM/PM"
            s.cell(rr, 10).number_format = "#,##,##0"
            if not a["reviewed"]:
                s.cell(rr, 16).font = Font(bold=True, color="B91C1C")
        for j, w in enumerate(widths, 1):
            s.column_dimensions[get_column_letter(j)].width = w
        s.freeze_panes = "E3"
        if lst:
            s.auto_filter.ref = f"A2:{get_column_letter(len(head))}{len(lst) + 2}"
        s.page_setup.orientation = "landscape"
        s.page_setup.fitToWidth = 1
        s.sheet_properties.pageSetUpPr.fitToPage = True
        s.print_title_rows = "1:2"

    sheet("FOS visit alerts", fos, "B91C1C")
    sheet("Caller (TC) alerts", tc, "B45309")
    sheet("All alerts", items, "1E40AF")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
