from datetime import datetime, timezone

from sqlalchemy import (
    Column, Integer, String, Numeric, DateTime, Date, Boolean, ForeignKey, Text, JSON, Float,
    UniqueConstraint
)
from sqlalchemy.orm import relationship

from .database import Base


def utcnow():
    return datetime.now(timezone.utc)


# Roles: "admin", "fos" (field officer), "telecaller"
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    email = Column(String(160), unique=True, index=True, nullable=False)
    phone = Column(String(20))
    hashed_password = Column(String(255))
    google_sub = Column(String(120), unique=True, nullable=True)
    role = Column(String(20), nullable=False, default="telecaller")
    emp_code = Column(String(20), unique=True, index=True, nullable=True)  # e.g. TC001 — caller ID used in upload sheets
    branch = Column(String(80))                 # e.g. Vizag, Hyderabad
    team_lead_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)  # FOS/caller → their team lead
    banks = Column(JSON, default=list)          # ["ICICI","RBL","AXIS"]
    assigned_products = Column(JSON, default=list)  # ["PL X BKT","BL X BKT","DR"] — FOS product coverage
    assigned_pincodes = Column(JSON, default=list)  # ["530001","530016"]
    home_lat = Column(Float)                    # base location for GPS allocation
    home_lng = Column(Float)
    # HRMS profile
    employment_type = Column(String(30))        # Full-time / Part-time / Contract
    joining_date = Column(Date, nullable=True)
    address = Column(Text)
    emergency_contact = Column(String(60))
    photo_url = Column(String(255))
    signature_uri = Column(Text)                # HR's signature PNG as a base64 data URI (for letters)
    # Live presence (attendance / who's-online). Updated by the heartbeat + work actions.
    last_seen = Column(DateTime(timezone=True), nullable=True)        # last heartbeat from any device
    last_active_at = Column(DateTime(timezone=True), nullable=True)   # last real activity (input or a logged call/visit/payment)
    last_platform = Column(String(10))                                # 'web' | 'android'
    is_active = Column(Boolean, default=True)   # False = blocked / left → login denied, hidden from active pickers
    blocked_reason = Column(String(200))        # why the account was blocked (e.g. "left org", "on hold")
    blocked_at = Column(DateTime, nullable=True)
    blocked_by = Column(Integer, nullable=True) # id of the HR/HO/admin who blocked them
    # Full manpower / HR record (from the SSDE manpower sheet)
    designation = Column(String(80))            # real job title (Field Executive, HR Manager...)
    location = Column(String(80))               # duty location / region
    hr_ref = Column(String(30))                 # official employee id (SSD0001)
    gender = Column(String(10))
    dob = Column(Date, nullable=True)
    blood_group = Column(String(16))
    marital_status = Column(String(20))
    ctc = Column(String(30))
    emergency_name = Column(String(80))
    emergency_relation = Column(String(30))
    dra_status = Column(String(20))
    pvc_status = Column(String(20))
    aadhar_number = Column(String(20))
    pan_number = Column(String(20))
    bank_holder = Column(String(120))
    bank_account = Column(String(40))
    ifsc_code = Column(String(20))
    bank_name = Column(String(80))
    aadhar_address = Column(Text)
    current_address = Column(Text)
    rent_own = Column(String(20))
    # Dual role: a caller/FOS can ALSO be a team lead. They keep their primary role/emp_code
    # and get a second team-lead ID (tl_emp_code). On login they pick which "view" to use and
    # can switch anytime — one hat at a time (the active view drives all scoping).
    also_team_lead = Column(Boolean, default=False)
    tl_emp_code = Column(String(20), nullable=True)      # e.g. TL014, alongside FO012 / TC003
    # Dual role: a caller can ALSO work field cases, and a field agent can ALSO make calls (for a
    # few of their cases). They keep their primary role/emp_code and get a SECOND id for the other
    # hat — a caller gets a field-agent id (fos_emp_code, e.g. FO210), a field agent gets a caller
    # id (tc_emp_code, e.g. TC210). On login they pick a "view" and can switch anytime; the active
    # view drives all scoping. The importer maps the case's FOS/CALLER column to whichever id fits.
    also_field_agent = Column(Boolean, default=False)   # a telecaller who also works field cases
    fos_emp_code = Column(String(20), nullable=True)    # e.g. FO210, their field-agent id
    also_caller = Column(Boolean, default=False)        # a field agent who also makes calls
    tc_emp_code = Column(String(20), nullable=True)     # e.g. TC210, their caller id
    # Team Follow-up: a person who regularly tracks the COMPLETE performance of a chosen group of
    # FOS / callers (irrespective of case or portfolio). It can be a primary role ('teamfollower')
    # or an extra hat on a team lead / FOS / caller, who then gets a second id (tf_emp_code, e.g.
    # FTL004) and switches view like the other dual roles. Members live in team_follow.
    also_team_follower = Column(Boolean, default=False)
    tf_emp_code = Column(String(20), nullable=True)     # e.g. FTL004, their team-follower id
    # A head-office user additionally titled "Head Office Manager" (admin-only). Same access as
    # head office; only the label differs and they have no attendance login-window restriction.
    ho_manager = Column(Boolean, default=False)
    # Extra admin tasks granted to this (non-admin) user by an admin — see app/perms.py. JSON list of keys.
    extra_perms = Column(JSON, nullable=True)
    home_lat = Column(Float, nullable=True)              # 🗺️ FOS start point for daily route plans
    home_lng = Column(Float, nullable=True)
    home_label = Column(String(120), nullable=True)
    plan_size = Column(Integer, nullable=True)           # stops per daily plan (default 10)
    heading_case_id = Column(Integer, nullable=True)     # 🧭 case the FOS is navigating to in-app right now
    heading_at = Column(DateTime(timezone=True), nullable=True)
    heading_info = Column(JSON, nullable=True)           # {distance_m, duration_s, route:[[lat,lng]...]}
    # E-ID / profile lifecycle: staff may edit their own profile ONCE after first login.
    profile_completed = Column(Boolean, default=False)   # they finished their one-time edit
    must_change_password = Column(Boolean, default=False)
    # Brute-force protection
    failed_login_count = Column(Integer, default=0)
    lockout_until = Column(DateTime(timezone=True), nullable=True)
    # Two-factor (TOTP authenticator app)
    totp_secret = Column(String(64), nullable=True)
    twofa_enabled = Column(Boolean, default=False)
    # WebAuthn passkey ceremony challenge (transient)
    webauthn_challenge = Column(String(255), nullable=True)
    # Telecaller live-sheet layout (visible columns, order, widths, custom formula columns)
    sheet_prefs = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    visits = relationship("Visit", back_populates="officer")
    pings = relationship("LocationPing", back_populates="officer")


class TeamFollow(Base):
    """Team Follow-up membership: follower (a 'teamfollower' or a user with the extra hat) →
    member (a FOS / caller they track). Many-to-many; a member may be followed by several people."""
    __tablename__ = "team_follow"
    __table_args__ = (UniqueConstraint("follower_id", "member_id", name="uq_team_follow_pair"),)
    id = Column(Integer, primary_key=True)
    follower_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    member_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    added_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Case(Base):
    __tablename__ = "cases"

    id = Column(Integer, primary_key=True, index=True)
    # identity
    bank = Column(String(40), index=True)       # ICICI / RBL / AXIS
    branch = Column(String(80))
    # True only when a branch/location was EXPLICITLY chosen at upload (drives portfolio
    # branch-splitting). A branch inherited from the case's FOS leaves this False, so those
    # cases stay merged in one bank→product portfolio.
    branch_explicit = Column(Boolean, default=False)
    product = Column(String(80))                 # bank product, e.g. "2 BKT", "180+", "DR"
    segment = Column(String(30))                 # "Credit Card" / "PL/BL" / "AUTO LOANS" (chosen at upload)
    # AUTO LOANS segment fields — not MIS; used for filtering/searching the portfolio.
    vehicle_type = Column(String(40))            # e.g. Car / Two-Wheeler / Commercial
    brand = Column(String(60))                   # vehicle make/brand
    vehicle_num = Column(String(40), index=True) # registration number (searchable)
    old_new = Column(String(10))                 # "Old" or "New" (filter)
    account_no = Column(String(60), index=True)
    card_no = Column(String(40))
    customer_name = Column(String(160))
    phone = Column(String(20))
    alt_phone = Column(String(20))
    address = Column(Text)                        # ADD 1 (primary address line)
    address2 = Column(Text)                        # ADD 2
    address3 = Column(Text)                        # ADD 3
    pincode = Column(String(10), index=True)       # pincode for ADD 1
    pincode2 = Column(String(10))                  # pincode for ADD 2
    pincode3 = Column(String(10))                  # pincode for ADD 3
    # Per-address geocode pins (ADD 2 / ADD 3). ADD 1 uses latitude/longitude above.
    latitude2 = Column(Float)
    longitude2 = Column(Float)
    geo_precision2 = Column(String(12))
    latitude3 = Column(Float)
    longitude3 = Column(Float)
    geo_precision3 = Column(String(12))
    # Field-corrected contact: a caller / head-office user adds the customer's latest
    # address / phone discovered mid-cycle. Surfaced to the assigned FOS (+ notified).
    new_address = Column(Text)
    new_phone = Column(String(20))
    new_contact_by = Column(String(120))          # who last updated it (name)
    new_contact_at = Column(DateTime)             # when
    latitude = Column(Float)                      # EFFECTIVE pin used everywhere (field GPS if known, else geocoded)
    longitude = Column(Float)
    # Geocoding provenance (address -> lat/long) so the map can show exact vs approximate, and so
    # the field-captured GPS can override the geocoded guess without losing it.
    geo_lat = Column(Float)                        # geocoder's result (kept even after a field fix)
    geo_lng = Column(Float)
    geo_precision = Column(String(12))            # rooftop / locality / pincode / city / none
    phone_geo_at = Column(DateTime(timezone=True), nullable=True)   # last on-phone (Android Geocoder) lookup
    location_source = Column(String(12))          # 'geocoded' | 'field' (FOS doorstep GPS)
    location_updated_at = Column(DateTime)
    geo_attempted_at = Column(DateTime)           # last time we tried to geocode this address — set on
    # success OR failure, so a repeat "Geocode" run skips addresses already tried (only NEW/never-tried
    # ones are processed). Cleared when the address changes so the new address gets located.
    address_clean = Column(Text)                  # cleaned, readable address used for geocoding + navigate
    digipin = Column(String(15))                  # India Post DIGIPIN for the effective location

    # bucket / cycle
    bucket = Column(String(30))                  # 3RD BKT / X-BKT
    cycle = Column(String(10))
    month = Column(String(20))                   # free-text month from the sheet (legacy)

    # Monthly lifecycle: the period a case belongs to (chosen at upload) and the date it
    # closes out of the live views into admin-only history (per product closing rule).
    period = Column(String(7), index=True)       # "YYYY-MM"
    close_date = Column(Date, index=True)        # last day it shows to FOS/caller/etc.
    closing_type = Column(String(12))            # cyc / month_end / due_date

    # amounts (Decimal, 2dp)
    total_outstanding = Column(Numeric(14, 2), default=0)
    principal_outstanding = Column(Numeric(14, 2), default=0)
    min_amount_due = Column(Numeric(14, 2), default=0)
    funding_amount = Column(Numeric(14, 2), default=0)     # committed / target
    received_amount = Column(Numeric(14, 2), default=0)    # AMOUNT collected (= CASH COLL)
    pending_amount = Column(Numeric(14, 2), default=0)

    # MIS core fields (from the CC/MAIN loading sheet)
    enr = Column(Numeric(14, 2), default=0)               # End Net Receivables = EMI 0/S + CURR_BAL
    norm_amount = Column(Numeric(14, 2), default=0)       # NORM target amount
    stab_amount = Column(Numeric(14, 2), default=0)       # STAB (settlement) target amount
    rollback_amount = Column(Numeric(14, 2), default=0)   # ROLLBACK target (2/3/4 BKT products)
    norm_stab = Column(String(10))                        # "NORM" / "STAB" / "ROLLBACK" — paid category
    # Auto-debit settlement: the case is resolved via an auto-debit / e-NACH mandate, so it counts
    # as PAID even when ₹0 has actually been collected (cash stays 0; pending stays the full balance).
    auto_debit = Column(Boolean, default=False)
    # DPR-confirmed settlement: the bank's DPR marked this case PAID under a NORM/STAB plan, so it
    # stays PAID with that tag even if the amount collected is below the settlement target (the bank
    # accepted it as a full settlement). Set only by DPR; keeps paymath from re-tagging it PARTIAL.
    paid_locked = Column(Boolean, default=False)
    caller_name = Column(String(80), index=True)          # CALLER (as named in the sheet)
    fos_name = Column(String(120), index=True)            # FOS NAME (name/area,phone text)
    team = Column(String(40), index=True)                 # AREA / region code (GTR, KDP, TS...)
    team_lead = Column(String(40), index=True)            # TEAM column — caller team lead (SAMBA...)
    cat = Column(String(20), index=True)                  # CAT ALLO category (J / I / C ...)
    visited = Column(Boolean, default=False)              # FOS logged a visit
    extra = Column(JSON, default=dict)                    # free-form caller-added sheet columns

    # workflow
    status = Column(String(30), default="new", index=True)   # new/allocated/in_progress/paid/unpaid/ptp/closed
    paid_status = Column(String(20), default="UNPAID")       # PAID / UNPAID / PARTIAL
    disposition = Column(String(60))                          # RTP, PTP, RNR, NC, WRONG NO...
    remarks = Column(Text)
    final_status = Column(String(40))

    # telecaller follow-up workflow
    last_contacted_at = Column(DateTime(timezone=True), nullable=True)   # last call logged
    follow_up_date = Column(Date, nullable=True, index=True)             # day the case is next due in the queue

    # allocation
    assigned_fos_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    assigned_caller_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    allocation_reason = Column(String(120))

    # JOINT allocation — a SECOND FOS sent to a new address (customer not available at the
    # original one). The case stays allocated to the PRIMARY (assigned_fos_id) and keeps counting
    # in the primary's allocation/target. The joint FOS sees it in a SEPARATE "Joint cases" list;
    # it does NOT count in his own cases/performance UNTIL he logs a PAID visit himself. The moment
    # he collects, joint_collected_at is stamped and the COLLECTION credit (paid amount) moves to
    # the joint FOS (the primary keeps the allocation but loses that collection credit).
    joint_fos_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    joint_assigned_at = Column(DateTime(timezone=True), nullable=True)
    joint_assigned_by = Column(Integer, nullable=True)          # HO/TL who joint-allocated
    joint_collected_at = Column(DateTime(timezone=True), nullable=True)  # set when joint FOS logs a paid visit
    joint_note = Column(String(200))                            # reason / new-address note

    # Caution flag — a red mark drawing attention to a case that needs manual review
    # (e.g. an old RTP "Refuse to Pay" that was wrongly sitting in PTP).
    flagged = Column(Boolean, default=False, index=True)
    flag_reason = Column(String(160))

    # escalation — pulled off the FOS/caller by admin/manager/backend to handle personally.
    # Excluded from the FOS/caller's individual performance, but STILL counted in MIS & feedback.
    escalated = Column(Boolean, default=False, index=True)
    escalated_to = Column(Integer, ForeignKey("users.id"), nullable=True)   # who owns it now
    escalated_by = Column(Integer, nullable=True)
    escalated_at = Column(DateTime(timezone=True), nullable=True)
    # Original assignees kept when escalated, so the case stays visible (locked) in their list
    # and can be restored on de-escalation. The live assigned_* are nulled while escalated,
    # which is what keeps escalated work out of their performance / MIS / queue.
    esc_prev_fos_id = Column(Integer, nullable=True)
    esc_prev_caller_id = Column(Integer, nullable=True)

    # Soft delete — head office can remove cases (bad/duplicate loads); they move to the
    # "Removed cases" bin, drop out of every list/MIS/dashboard, and can be restored.
    removed = Column(Boolean, default=False, index=True)
    removed_at = Column(DateTime(timezone=True), nullable=True)
    removed_by = Column(Integer, nullable=True)

    # who last changed this case (any field / cell / reassignment) and when
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_by_name = Column(String(120))

    import_batch_id = Column(Integer, ForeignKey("import_batches.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    fos = relationship("User", foreign_keys=[assigned_fos_id])
    caller = relationship("User", foreign_keys=[assigned_caller_id])
    visits = relationship("Visit", back_populates="case", cascade="all, delete-orphan")
    calls = relationship("CallLog", back_populates="case", cascade="all, delete-orphan")

    @property
    def closed(self) -> bool:
        """True once the case has passed its close date (cycle day / month-end / due date).
        A closed case stays visible for the rest of its month but is LOCKED — field/calling
        staff can no longer act on it. Admin can still edit for corrections."""
        if not self.close_date:
            return False
        from datetime import timedelta
        today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
        return self.close_date < today


class Visit(Base):
    __tablename__ = "visits"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    officer_id = Column(Integer, ForeignKey("users.id"), nullable=False)

    latitude = Column(Float)                 # GPS where the photo was taken
    longitude = Column(Float)
    gps_accuracy = Column(Float)
    distance_from_case_m = Column(Float)     # metres between visit GPS and case location (geo-fence)
    photo_path = Column(String(255))         # gps-camera image
    payment_photo_path = Column(String(255)) # payment screenshot from the customer (optional)
    location_correct = Column(Boolean)       # is the address correct?
    person_moved = Column(Boolean, default=False)

    paid = Column(Boolean, default=False)
    amount_collected = Column(Numeric(14, 2), default=0)
    disposition = Column(String(60))         # PAID/PTP/NOT AVAILABLE/MOVED/DISPUTE...
    note = Column(Text)
    # Which of the customer's addresses the FOS says he visited: '1' / '2' / '3' / 'new'.
    address_slot = Column(String(8))
    # Anti-fake-visit evidence from the phone + the computed trust score (see visit_trust.py).
    gps_mock = Column(Boolean)                # Android reported a mock (fake-GPS app) location
    gps_fix_age_s = Column(Float)             # how old the GPS fix was when the photo was taken
    gps_pincode = Column(String(10))          # pincode where the photo was taken (phone reverse-geocode)
    gps_address = Column(Text)                # address the phone detected at the photo spot
    gps_city = Column(String(80))             # city of that detected address (excluded from street matching)
    trust_level = Column(String(12))          # ok / check / suspicious
    trust_reasons = Column(Text)              # JSON list [{sev, text}]
    reviewed_by = Column(String(120))         # TL/HO who reviewed a flagged visit
    reviewed_at = Column(DateTime(timezone=True))
    review_status = Column(String(12))        # genuine / fake
    review_note = Column(Text)

    created_at = Column(DateTime(timezone=True), default=utcnow)

    case = relationship("Case", back_populates="visits")
    officer = relationship("User", back_populates="visits")


class CallLog(Base):
    __tablename__ = "call_logs"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    caller_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    disposition = Column(String(60))          # RTP/PTP/RNR/SWITCHED OFF/WRONG NO...
    ptp_amount = Column(Numeric(14, 2), default=0)
    ptp_date = Column(DateTime(timezone=True), nullable=True)
    note = Column(Text)
    recording_url = Column(Text, nullable=True)   # dialer call recording (WAV) link, if any
    created_at = Column(DateTime(timezone=True), default=utcnow)

    case = relationship("Case", back_populates="calls")


class LocationPing(Base):
    __tablename__ = "location_pings"

    id = Column(Integer, primary_key=True, index=True)
    officer_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    accuracy = Column(Float)
    speed = Column(Float)
    active_case_id = Column(Integer, ForeignKey("cases.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)   # when the GPS fix was TAKEN
    uploaded_late = Column(Boolean, default=False)   # recorded while the phone was offline, sent when back online
    activity = Column(String(16))                    # phone motion sensor: still / walking / running / cycling / vehicle

    officer = relationship("User", back_populates="pings")


class RouteSnapCache(Base):
    """Road-snapped geometry for one chunk of an officer's route (Mapbox Map Matching), so each chunk
    is sent to Mapbox only once — keeps us inside the free monthly quota."""
    __tablename__ = "route_snap_cache"
    id = Column(Integer, primary_key=True)
    key = Column(String(80), unique=True, nullable=False, index=True)   # o<officer>:<first ping>:<last ping>:<n>
    officer_id = Column(Integer, index=True)
    geometry = Column(Text)                        # JSON [[lat,lng],...] or "" when Mapbox found no road match
    distance_m = Column(Float)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255))
    bank = Column(String(40))
    product = Column(String(80))                     # the portfolio this upload loaded into
    segment = Column(String(40), nullable=True)      # segment chosen at upload (Credit Card / PL/BL / …)
    period = Column(String(7), nullable=True)        # month this upload belongs to, 'YYYY-MM'
    branch = Column(String(60), nullable=True)       # location chosen at upload (blank = by pincode/FOS)
    sheet = Column(String(80))
    rows_total = Column(Integer, default=0)
    rows_imported = Column(Integer, default=0)
    rows_skipped = Column(Integer, default=0)
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class EmployeeDocument(Base):
    """HR document vault — one row per uploaded file for an employee (PAN, Aadhaar, …)."""
    __tablename__ = "employee_documents"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    doc_type = Column(String(40), index=True)         # pan / aadhaar / photo / signature / ...
    filename = Column(String(255))                    # original filename
    ref = Column(String(400))                         # storage reference (/uploads/.. or gcs://..)
    content_type = Column(String(100))
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    uploaded_at = Column(DateTime(timezone=True), default=utcnow)


class Leave(Base):
    __tablename__ = "leaves"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    leave_type = Column(String(20))                 # Casual / Sick / Earned / Unpaid
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    days = Column(Integer, default=0)               # calendar-day count (half-day stores 1, counts 0.5)
    half_day = Column(Boolean, default=False)       # single-date half-day leave (0.5 day)
    reason = Column(Text)
    status = Column(String(20), default="pending", index=True)   # pending / approved / rejected
    approver_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    decision_note = Column(Text, nullable=True)      # reason for rejection / note on a partial approval
    requested_start = Column(Date, nullable=True)    # what the employee asked for (kept on partial approval)
    requested_end = Column(Date, nullable=True)
    parent_id = Column(Integer, nullable=True)       # extra approved block split out of request #parent_id

    user = relationship("User", foreign_keys=[user_id])


class MessageTemplate(Base):
    """Reusable WhatsApp/SMS/email template with merge fields like {name}, {bank}, {pending}."""
    __tablename__ = "message_templates"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120))
    channel = Column(String(20), default="whatsapp")   # whatsapp / sms / email
    body = Column(Text)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class LegalCase(Base):
    """Litigation record for a borrower — Sec 138 / SARFAESI / Arbitration etc."""
    __tablename__ = "legal_cases"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=True, index=True)
    borrower_name = Column(String(160))
    bank = Column(String(40))
    matter_type = Column(String(40))          # Sec 138 / SARFAESI / Arbitration / IBC / Civil / Criminal
    court = Column(String(160))
    case_number = Column(String(80))
    stage = Column(String(80))                # Notice / Filed / Evidence / Arguments / Order ...
    filed_date = Column(Date, nullable=True)
    next_hearing_date = Column(Date, nullable=True, index=True)
    status = Column(String(20), default="open")   # open / closed / won / lost / settled
    amount = Column(Numeric(14, 2), default=0)
    notes = Column(Text)
    branch = Column(String(80))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Device(Base):
    """A browser/phone a user logs in from. New devices (beyond the first) must be
    approved by an admin/manager before login is allowed — anti-attendance-fraud."""
    __tablename__ = "devices"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    device_id = Column(String(80), nullable=False, index=True)   # client-generated stable id
    label = Column(String(160))                                  # user agent / friendly name
    approved = Column(Boolean, default=False)
    approved_at = Column(DateTime(timezone=True), nullable=True)  # when it became approved (for the keep-latest-2 rule)
    last_seen = Column(DateTime(timezone=True), default=utcnow)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    user = relationship("User")


class WebAuthnCredential(Base):
    """A registered passkey / biometric credential (Face ID, fingerprint, security key)."""
    __tablename__ = "webauthn_credentials"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    credential_id = Column(String(400), unique=True, index=True, nullable=False)  # base64url
    public_key = Column(Text, nullable=False)                                     # base64url COSE key
    sign_count = Column(Integer, default=0)
    transports = Column(String(120))
    label = Column(String(120))
    created_at = Column(DateTime(timezone=True), default=utcnow)
    last_used = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User")


class MisTarget(Base):
    """Per-employee monthly target % for a product's MIS (manager-entered)."""
    __tablename__ = "mis_targets"

    id = Column(Integer, primary_key=True, index=True)
    bank = Column(String(40), index=True)
    product = Column(String(80), index=True)
    emp_name = Column(String(120), index=True)
    target_pct = Column(Numeric(6, 2), default=0)     # e.g. 30 means 30%
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class FeedbackEntry(Base):
    """Daily feedback row a caller/back-office maintains per case, to hand to the bank.
    One row per (case, day). Log-derived fields are auto-filled from the latest call /
    visit and remain editable; manual edits are preserved."""
    __tablename__ = "feedback_entries"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), index=True, nullable=False)
    bank = Column(String(40), index=True)
    product = Column(String(80), index=True)
    day = Column(Date, index=True)                     # feedback day (IST)

    agency_name = Column(String(160))                  # AGENCY NAME
    visited = Column(String(20))                       # Visited / Not Visited
    dispo_code = Column(String(40))                    # Dispo Code
    visit_date = Column(String(20))                    # Visit Date
    nature_of_business = Column(String(60))            # Nature Of Business
    default_reason = Column(String(60))                # Default Reason
    tc_code = Column(String(30))                       # Tc Code
    fe_code = Column(String(30))                       # Fe Code
    tc_final_code = Column(String(30))                 # Tc Final Code
    fe_final_code = Column(String(30))                 # Fe Final Code
    tc_remarks = Column(Text)                          # Tc Remarks
    fe_remark = Column(Text)                           # Fe Remark
    ptp_date = Column(String(20))                      # PTP Date

    edited = Column(JSON, default=dict)                # {field: true} — fields a human overrode
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    case = relationship("Case")
    __table_args__ = (UniqueConstraint("case_id", "day", name="uq_feedback_case_day"),)


class CatalogProduct(Base):
    """Admin-added banks / products, merged on top of the built-in catalog. Lets the
    agency onboard a new bank or product (with its closing rule) without a code change.
    A row with product=NULL just registers a new bank name in the dropdown."""
    __tablename__ = "catalog_products"

    id = Column(Integer, primary_key=True, index=True)
    bank = Column(String(60), index=True, nullable=False)
    product = Column(String(80))                       # NULL = bank-only entry
    segment = Column(String(30))                       # suggested segment (Credit Card / PL/BL)
    closing_type = Column(String(12))                  # cyc / month_end / due_date
    is_active = Column(Boolean, default=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    """Immutable record of every mutating action in the system — who did what, when,
    to which case, and the before/after value. Powers the admin/manager Activity Log
    with branch / role / employee filters. Never edited after write."""
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    at = Column(DateTime(timezone=True), default=utcnow, index=True)

    # who
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    actor_name = Column(String(120))
    actor_role = Column(String(20), index=True)

    # what
    action = Column(String(40), index=True)        # reassign / deallocate / transfer / edit /
                                                   # cell_edit / paid / unpaid / payment / visit /
                                                   # call / delete / restore / escalate / import / login
    entity_type = Column(String(20), default="case", index=True)   # case / staff / import ...
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=True, index=True)
    target_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)   # e.g. reassigned-to

    # denormalised context so the log filters/reads without extra joins
    branch = Column(String(80), index=True)
    bank = Column(String(40), index=True)
    product = Column(String(80), index=True)
    # Every location an entry covers, as '|KADAPA|TIRUPATI|' — for summaries (DPR upload, bulk actions,
    # imports) that span several branches, so the Branch filter still finds them.
    branches = Column(Text, nullable=True)

    field = Column(String(60))                     # which field/cell changed (for edits)
    old_value = Column(Text)
    new_value = Column(Text)
    detail = Column(Text)                          # human summary
    meta = Column(JSON, default=dict)              # anything extra (case_ids, counts...)


class CaseWorkLog(Base):
    """📝 Continuous work trail on a case BETWEEN calls and visits — tracing a new number /
    address, reference or neighbour enquiries, messages sent, the customer's situation, the next
    planned step. Shown in the case History, notes, live sheet and bank-feedback remarks.
    A traced phone / address is also written onto the case (new_phone / new_address)."""
    __tablename__ = "case_work_logs"

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id"), index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    user_name = Column(String(120))
    user_role = Column(String(20))
    kind = Column(String(30), index=True)            # see routers/work_log.KINDS
    remark = Column(Text)
    new_phone = Column(String(30))
    new_address = Column(Text)
    ref_name = Column(String(120))                   # reference / relative / neighbour contacted
    ref_phone = Column(String(30))
    ref_relation = Column(String(60))
    next_action = Column(String(20))                 # call / visit / message / legal / none
    next_action_date = Column(Date, index=True)
    latitude = Column(Float)
    longitude = Column(Float)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class FieldAlert(Base):
    """⏰ Field discipline alert for a FOS: not checked in by 08:00, or no visit logged for 60 min
    during the shift. Rings an alarm on the FOS phone and alerts their team lead(s)."""
    __tablename__ = "field_alerts"
    __table_args__ = (UniqueConstraint("user_id", "kind", "ref", name="uq_field_alert"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    day = Column(Date, index=True, nullable=False)              # IST working day
    kind = Column(String(20), index=True)                       # no_checkin / idle
    ref = Column(String(40))                                    # day, or day + gap start (one alert per gap)
    gap_start = Column(DateTime(timezone=True))                 # idle: last visit / check-in time
    idle_minutes = Column(Integer, default=0)                   # grows while the gap continues
    lat = Column(Float)
    lng = Column(Float)
    lead_ids = Column(JSON)                                     # team leads alerted
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)
    resolved_at = Column(DateTime(timezone=True))               # checked in / visit logged


class PinChangeRequest(Base):
    """📍 A FOS says the map pin of an address is wrong (picked the right place in Google Maps, or
    confirmed the doorstep on a visit far from a precise-looking pin). Weak pins are fixed at once;
    a request is raised only when the current pin looked exact — the team lead approves it."""
    __tablename__ = "pin_change_requests"

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id"), index=True, nullable=False)
    slot = Column(String(2), default="1")                      # 1 / 2 / 3
    source = Column(String(12))                                # maps / visit
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    label = Column(String(300))                                # place name from Maps, if any
    old_lat = Column(Float)
    old_lng = Column(Float)
    old_precision = Column(String(12))
    distance_m = Column(Float)
    visit_id = Column(Integer, ForeignKey("visits.id"), nullable=True)
    requested_by = Column(Integer, ForeignKey("users.id"), index=True)
    status = Column(String(10), default="pending", index=True)  # pending / approved / rejected
    decided_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    decided_at = Column(DateTime(timezone=True))
    note = Column(String(300))
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class RoutePlan(Base):
    """🗺️ A FOS's planned visits for one day: ~10 nearby cases in an efficient order from their start
    point, PTPs due today forced in on top. Missed stops carry to the next day."""
    __tablename__ = "route_plans"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_route_plan_day"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    day = Column(Date, index=True, nullable=False)
    start_lat = Column(Float)
    start_lng = Column(Float)
    start_label = Column(String(120))
    first_case_id = Column(Integer, ForeignKey("cases.id"), nullable=True)
    auto = Column(Boolean, default=False)                 # made by the 08:00 auto-planner
    total_km = Column(Float)
    reviewed_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True))
    review_note = Column(String(500))
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class RoutePlanStop(Base):
    __tablename__ = "route_plan_stops"
    __table_args__ = (UniqueConstraint("plan_id", "case_id", name="uq_route_plan_case"),)

    id = Column(Integer, primary_key=True)
    plan_id = Column(Integer, ForeignKey("route_plans.id"), index=True, nullable=False)
    case_id = Column(Integer, ForeignKey("cases.id"), index=True, nullable=False)
    seq = Column(Integer, default=0)
    reason = Column(String(12))           # first / ptp / overdue / carry / nearby / added / tl_push
    required = Column(Boolean, default=False)
    pinned_pos = Column(Integer, nullable=True)   # FOS moved it here by hand — stays at this position
    added_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    removed = Column(Boolean, default=False)
    remove_reason = Column(String(200))
    visited_at = Column(DateTime(timezone=True))
    visit_id = Column(Integer, ForeignKey("visits.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Notification(Base):
    """A message delivered to one user (e.g. a FOS) — currently used when a caller /
    head-office updates a customer's new address or phone on one of their cases."""
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)   # recipient
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=True, index=True)
    type = Column(String(30), default="contact_update", index=True)
    title = Column(String(160))
    body = Column(Text)
    read = Column(Boolean, default=False, index=True)
    created_at = Column(DateTime, default=utcnow, index=True)
    created_by = Column(String(120))               # who triggered it (name)


class CaseReviewFlag(Base):
    """A personal colour highlight a user puts on a case to review later. Per-user (each user
    sees only their own colours) so it never clashes with others or the system 'flagged' flag."""
    __tablename__ = "case_review_flags"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), index=True)
    color = Column(String(20))                    # e.g. red / amber / green / blue / purple
    note = Column(String(200), nullable=True)     # optional short reminder
    created_at = Column(DateTime, default=utcnow)


class SupportTicket(Base):
    """A help/support query raised by any user; handled by the hidden 'techsupport' role.
    The back-and-forth is kept as a list of messages so both sides can reply."""
    __tablename__ = "support_tickets"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)   # who raised it
    user_name = Column(String(120))
    user_role = Column(String(30))
    branch = Column(String(80))
    category = Column(String(40), default="other")                 # login / data / bug / feature / other
    subject = Column(String(200))
    status = Column(String(20), default="open", index=True)         # open / in_progress / resolved
    messages = Column(JSON, default=list)                           # [{by_id,name,role,text,at,kind}]
    resolved_by = Column(Integer, nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, index=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class ProfileChangeRequest(Base):
    """A locked employee's request to change one of their own profile fields. HR/Admin
    review it; on approval the new value is applied to the user's profile."""
    __tablename__ = "profile_change_requests"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    field = Column(String(40), nullable=False)         # profile attribute being changed
    field_label = Column(String(80))                   # human label shown in the UI
    old_value = Column(Text)                            # snapshot at request time
    new_value = Column(Text)                            # requested value (applied on approve)
    note = Column(String(300), nullable=True)          # employee's reason / context
    status = Column(String(20), default="pending", index=True)   # pending / approved / rejected
    reviewed_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_note = Column(String(300), nullable=True)   # HR remark on decision
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)

    user = relationship("User", foreign_keys=[user_id])


class AppSetting(Base):
    """Tiny key/value store for company-level settings kept in the DB (e.g. the Managing
    Partner's signature image as a base64 data URI). Auto-created by create_all()."""
    __tablename__ = "app_settings"
    key = Column(String(60), primary_key=True)
    value = Column(Text)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Attendance(Base):
    """One row per employee per day: check-in/out (with GPS), status, and the day's worked /
    active / idle time. Populated by the check-in screen + presence heartbeat, and read by the
    Attendance dashboards. Unique per (user_id, date)."""
    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("user_id", "date", name="uq_attendance_user_day"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    date = Column(Date, index=True, nullable=False)               # the working day (IST)

    check_in_at = Column(DateTime(timezone=True), nullable=True)
    check_in_lat = Column(Float, nullable=True)
    check_in_lng = Column(Float, nullable=True)
    check_in_photo = Column(String(255), nullable=True)   # GPS-tagged check-in selfie (FOS)
    check_out_at = Column(DateTime(timezone=True), nullable=True)
    check_out_lat = Column(Float, nullable=True)
    check_out_lng = Column(Float, nullable=True)

    status = Column(String(12), default="present")   # present / absent / leave / weekoff / holiday
    late = Column(Boolean, default=False)            # checked in after the allowed window
    source = Column(String(10), default="checkin")   # checkin / auto
    auto_checkout = Column(Boolean, default=False)   # closed by the 7pm auto-logout

    shift_start = Column(String(5))                  # snapshot "08:00" / "09:00"
    shift_end = Column(String(5))                    # "19:00"

    worked_seconds = Column(Integer, default=0)      # check-in → check-out (or now)
    active_seconds = Column(Integer, default=0)      # heartbeat-attributed active time
    idle_seconds = Column(Integer, default=0)        # heartbeat-attributed idle time
    overtime = Column(Boolean, default=False)        # chose to keep working past shift end
    overtime_seconds = Column(Integer, default=0)
    overtime_start_at = Column(DateTime(timezone=True), nullable=True)  # when "Continue working" was pressed

    last_platform = Column(String(10))               # last device seen that day
    checkin_device_id = Column(String(80), nullable=True)   # the device the FOS checked in from —
    # only THIS device's location pings are tracked for the day (other logged-in devices are ignored)
    note = Column(String(240), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user = relationship("User", foreign_keys=[user_id])


class ChatMessage(Base):
    """In-app messaging: FOS <-> telecaller <-> office, plus FOS 'request callback' pings.
    to_id NULL = posted to the office/team desk (privileged roles see it)."""
    __tablename__ = "chat_messages"
    id = Column(Integer, primary_key=True, index=True)
    from_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    to_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=True)
    body = Column(Text)
    kind = Column(String(16), default="chat")     # chat | callback
    read = Column(Boolean, default=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class ChatRequest(Base):
    """A lower-tier user (FOS/caller/TL/manager) asking to chat with a Head Office member.
    Chatting with HO is request-based: HO must approve before the two can message freely."""
    __tablename__ = "chat_requests"
    id = Column(Integer, primary_key=True, index=True)
    from_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)   # requester
    to_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)     # the HO member
    status = Column(String(12), default="pending", index=True)   # pending | approved | declined
    note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)


class DialerConnection(Base):
    """A connected external Autodialer (a separate, standalone product). RecoverIQ pushes call
    queues to it and ingests call/PTP events back. Several can exist (e.g. one per branch). The
    shared api_key authenticates the dialer's calls into RecoverIQ's integration endpoints and
    RecoverIQ's calls out to the dialer. The same table shape will serve the AI-Voice product
    later (kind = 'dialer' | 'aivoice')."""
    __tablename__ = "dialer_connections"
    id = Column(Integer, primary_key=True, index=True)
    kind = Column(String(16), default="dialer", index=True)   # dialer | aivoice
    name = Column(String(80), nullable=False)
    base_url = Column(String(255), nullable=False)            # e.g. https://100.x.y.z:8090
    api_key = Column(String(120), nullable=False)             # shared secret (both directions)
    branch = Column(String(40), nullable=True)               # optional branch scoping
    enabled = Column(Boolean, default=True, index=True)
    status = Column(String(16), default="unknown")           # ok | down | unknown
    capabilities = Column(JSON, nullable=True)
    last_seen = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ScreenPop(Base):
    """Legacy Web Form callback records. Kept for compatibility, not used for live delivery.
    New Start Call callbacks use PredictiveCallEvent below."""
    __tablename__ = "screen_pops"
    id = Column(Integer, primary_key=True, index=True)
    conn_id = Column(Integer, index=True)
    agent_user = Column(String(60), index=True)      # ViciDial agent user id
    case_id = Column(Integer, index=True)
    phone = Column(String(30), nullable=True)
    consumed = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class PredictiveCallEvent(Base):
    """Authenticated Start Call callbacks. Persist before notifying the user's socket.

    Separate from legacy ScreenPop rows so existing databases need no ALTER migration.
    """
    __tablename__ = "predictive_call_events"
    id = Column(Integer, primary_key=True)
    event_key = Column(String(64), unique=True, nullable=False, index=True)
    conn_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    agent_user = Column(String(60), nullable=False)
    case_id = Column(Integer, nullable=False)
    call_id = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


# ---------------------------------------------------------------- payouts (salary via gateway)
# Money moves ONLY from an Admin-approved batch. Amounts are integer paise (no float rounding).
# Full bank account numbers are never stored here — only last-4 + a SHA-256 fingerprint taken at
# approval; the number is read from the employee record at send time and must still match.
class PayoutBatch(Base):
    __tablename__ = "payout_batches"
    id = Column(Integer, primary_key=True)
    ref = Column(String(40), unique=True, nullable=False, index=True)    # PB-20261104-0001
    provider = Column(String(20), nullable=False, default="razorpayx")
    mode = Column(String(8), nullable=False, default="test")             # test | live (frozen at creation)
    title = Column(String(160))
    purpose = Column(String(30), default="salary")
    period = Column(String(20), index=True)                              # e.g. 2026-11 — one salary per employee per period
    source = Column(String(30), default="manual")                       # manual | payroll_run
    source_id = Column(Integer, nullable=True)
    # draft → approved → sending → completed | partial | failed ; draft → cancelled
    status = Column(String(20), nullable=False, default="draft", index=True)
    total_paise = Column(Integer, nullable=False, default=0)
    item_count = Column(Integer, nullable=False, default=0)
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), default=utcnow)
    approved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    approval_hash = Column(String(64))                                   # SHA-256 over every (item, amount, account fp)
    sent_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    note = Column(Text)


class PayoutItem(Base):
    __tablename__ = "payout_items"
    __table_args__ = (UniqueConstraint("batch_id", "user_id", name="uq_payout_batch_user"),)
    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer, ForeignKey("payout_batches.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    emp_code = Column(String(30))
    name = Column(String(160))
    account_last4 = Column(String(4))
    account_fp = Column(String(64))          # SHA-256(account|ifsc) frozen at approval
    ifsc = Column(String(20))
    amount_paise = Column(Integer, nullable=False)
    pay_mode = Column(String(8), default="NEFT")     # NEFT | IMPS | RTGS
    narration = Column(String(30))
    reference_id = Column(String(40), unique=True, index=True)
    attempt = Column(Integer, nullable=False, default=1)
    idempotency_key = Column(String(36), unique=True)     # per attempt — a retry of the SAME attempt can never pay twice
    fund_account_id = Column(String(40))
    payout_id = Column(String(40), index=True)
    # pending (not sent) → queued/processing/pending_approval → processed | reversed | failed | rejected | cancelled | blocked
    status = Column(String(20), nullable=False, default="pending", index=True)
    utr = Column(String(40))
    fees_paise = Column(Integer)
    tax_paise = Column(Integer)
    failure_reason = Column(String(300))
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PayoutFundAccount(Base):
    """Cache of gateway contact + fund-account ids per employee bank account (by fingerprint)."""
    __tablename__ = "payout_fund_accounts"
    __table_args__ = (UniqueConstraint("provider", "mode", "user_id", "account_fp", name="uq_payout_fa"),)
    id = Column(Integer, primary_key=True)
    provider = Column(String(20), nullable=False)
    mode = Column(String(8), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    account_fp = Column(String(64), nullable=False)
    contact_id = Column(String(40))
    fund_account_id = Column(String(40))
    created_at = Column(DateTime(timezone=True), default=utcnow)


class PayrollConfig(Base):
    """Company payroll rules (one row, id=1): salary cycle, pay-day basis, LOP/late rules, salary
    components, statutory (PF/ESI/PT/LWF/TDS), payslip look. JSON so every org can set its own."""
    __tablename__ = "payroll_config"
    id = Column(Integer, primary_key=True)
    data = Column(JSON, default=dict)
    updated_by = Column(Integer, nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class EmployeeSalary(Base):
    """An employee's salary structure from `effective_from` (a revision = a new row; history kept)."""
    __tablename__ = "employee_salaries"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    effective_from = Column(Date, nullable=False)
    monthly_gross = Column(Numeric(12, 2), nullable=False, default=0)
    overrides = Column(JSON, default=dict)           # {component_code: fixed monthly amount}
    on_payroll = Column(Boolean, default=True)       # False = exempt from payroll (partner, consultant…)
    exempt_reason = Column(String(160))
    pf_applicable = Column(Boolean, default=True)
    esi_applicable = Column(Boolean, default=True)
    pt_applicable = Column(Boolean, default=True)
    lwf_applicable = Column(Boolean, default=False)
    attendance_exempt = Column(Boolean, default=False)   # no LOP from attendance (e.g. senior staff)
    tds_monthly = Column(Numeric(12, 2), default=0)
    payment_mode = Column(String(10), default="bank")    # bank / cash / cheque
    uan = Column(String(20))
    pf_number = Column(String(30))
    esic_number = Column(String(20))
    note = Column(String(300))
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class SalaryAdvance(Base):
    """Salary advance / loan recovered in instalments by payroll."""
    __tablename__ = "salary_advances"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String(12), default="advance")     # advance / loan
    principal = Column(Numeric(12, 2), nullable=False)
    emi = Column(Numeric(12, 2), nullable=False)
    balance = Column(Numeric(12, 2), nullable=False)
    start_period = Column(String(7))                 # first payroll month (YYYY-MM) to recover in
    status = Column(String(10), default="active")    # active / closed
    note = Column(String(300))
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class PayrollRun(Base):
    __tablename__ = "payroll_runs"
    id = Column(Integer, primary_key=True)
    period = Column(String(7), nullable=False, index=True)   # YYYY-MM = the month the cycle ends in
    cycle_start = Column(Date, nullable=False)
    cycle_end = Column(Date, nullable=False)
    pay_date = Column(Date, nullable=True)
    # draft → approved (locked) → paid ; draft → cancelled ; approved → draft (reopen, admin)
    status = Column(String(12), default="draft", index=True)
    rules_snapshot = Column(JSON, default=dict)      # the rules used, frozen with the run
    totals = Column(JSON, default=dict)
    approval_hash = Column(String(64))
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    computed_at = Column(DateTime(timezone=True), nullable=True)
    approved_by = Column(Integer, nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    paid_at = Column(DateTime(timezone=True), nullable=True)
    released = Column(Boolean, default=False)        # payslips visible to employees
    payout_batch_id = Column(Integer, nullable=True)
    note = Column(Text)


class PayrollLine(Base):
    __tablename__ = "payroll_lines"
    __table_args__ = (UniqueConstraint("run_id", "user_id", name="uq_payroll_run_user"),)
    id = Column(Integer, primary_key=True)
    run_id = Column(Integer, ForeignKey("payroll_runs.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    salary_id = Column(Integer, nullable=True)
    snapshot = Column(JSON, default=dict)            # name, code, designation, bank (masked), PAN, UAN…
    included = Column(Boolean, default=True)
    exclude_reason = Column(String(200))
    hold = Column(Boolean, default=False)            # computed but not paid this cycle
    attendance = Column(JSON, default=dict)          # days, present, leave, absent, lop, paid_days…
    paid_days_override = Column(Numeric(6, 2), nullable=True)
    earnings = Column(JSON, default=list)            # [{code,name,full,amount}]
    deductions = Column(JSON, default=list)          # [{code,name,amount}]
    employer = Column(JSON, default=list)            # [{code,name,amount}]
    gross = Column(Numeric(12, 2), default=0)
    total_deductions = Column(Numeric(12, 2), default=0)
    net = Column(Numeric(12, 2), default=0)
    flags = Column(JSON, default=list)               # [{level: error|warn|info, text}]
    pay_status = Column(String(12), default="unpaid")  # unpaid / paid / failed
    utr = Column(String(40))
    paid_on = Column(Date, nullable=True)
    bank_ref = Column(String(40))


class PayrollAdjustment(Base):
    """One-off earnings/deductions for a run: incentive, bonus, arrears, reimbursement, recovery…"""
    __tablename__ = "payroll_adjustments"
    id = Column(Integer, primary_key=True)
    run_id = Column(Integer, ForeignKey("payroll_runs.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String(10), nullable=False)        # earning / deduction
    code = Column(String(30), nullable=False)        # INCENTIVE, BONUS, ARREARS, REIMB, OTHER_DED…
    amount = Column(Numeric(12, 2), nullable=False)
    note = Column(String(300))
    source = Column(String(12), default="manual")    # manual / upload / auto
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class BankFileTemplate(Base):
    """A bank's bulk-salary upload layout, mapped column by column (uploaded from the bank's own
    sample file or built by hand). Any bank, any format — no code change per bank."""
    __tablename__ = "bank_file_templates"
    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    bank = Column(String(60))
    file_type = Column(String(6), default="xlsx")    # xlsx / csv / txt
    delimiter = Column(String(4), default=",")
    include_header = Column(Boolean, default=True)
    columns = Column(JSON, default=list)             # [{header, field, value?, format?}]
    options = Column(JSON, default=dict)             # debit_account, same_bank_ifsc, mode codes, date_format
    is_default = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class TaxDeclaration(Base):
    """An employee's income-tax choices for one financial year: regime + investment declarations."""
    __tablename__ = "tax_declarations"
    __table_args__ = (UniqueConstraint("user_id", "fy", name="uq_tax_decl_user_fy"),)
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    fy = Column(String(7), nullable=False)               # 2026-27
    regime = Column(String(4), default="new")            # new / old
    metro = Column(Boolean, default=False)               # rent in a metro city (50% HRA rule)
    data = Column(JSON, default=dict)                    # sec80c, sec80d, rent_paid_annual, prev_employer_* …
    locked = Column(Boolean, default=False)              # HR can lock after proof verification
    updated_by = Column(Integer, nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class FnfSettlement(Base):
    """Full & final settlement for an employee who is leaving."""
    __tablename__ = "fnf_settlements"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    last_working_day = Column(Date, nullable=False)
    reason = Column(String(40))                          # resigned / terminated / absconding / retired …
    status = Column(String(12), default="draft", index=True)   # draft → approved → paid ; cancelled
    items = Column(JSON, default=list)                   # [{kind: earning|deduction, code, name, amount, note}]
    workings = Column(JSON, default=dict)                # how each suggested amount was worked out
    total_earnings = Column(Numeric(12, 2), default=0)
    total_deductions = Column(Numeric(12, 2), default=0)
    net = Column(Numeric(12, 2), default=0)              # negative = employee owes the company
    note = Column(Text)
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    approved_by = Column(Integer, nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    paid_on = Column(Date, nullable=True)
    utr = Column(String(40))


class AiConversation(Base):
    __tablename__ = "ai_conversations"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(160))
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AiMessage(Base):
    __tablename__ = "ai_messages"
    id = Column(Integer, primary_key=True)
    conversation_id = Column(Integer, ForeignKey("ai_conversations.id"), nullable=False, index=True)
    role = Column(String(10), nullable=False)        # user / assistant
    content = Column(Text)
    meta = Column(JSON, default=dict)                # files, actions, tools used
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class AiArtifact(Base):
    """A file or a pending action the AI produced for one user."""
    __tablename__ = "ai_artifacts"
    id = Column(Integer, primary_key=True)
    token = Column(String(40), unique=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String(10))                        # file / action
    name = Column(String(200))
    path = Column(String(300))
    payload = Column(JSON, default=dict)
    status = Column(String(12), default="ready")     # ready / pending / done / cancelled
    created_at = Column(DateTime(timezone=True), default=utcnow)


class PayoutWebhookEvent(Base):
    """Every verified gateway webhook (dedupe by event id; replay-safe)."""
    __tablename__ = "payout_webhook_events"
    id = Column(Integer, primary_key=True)
    event_id = Column(String(80), unique=True, nullable=False)
    event = Column(String(40))
    payout_id = Column(String(40), index=True)
    status = Column(String(20))
    applied = Column(Boolean, default=False)
    received_at = Column(DateTime(timezone=True), default=utcnow)


# ================================================================ 🧩 Add-ons
class AgentCertification(Base):
    """Compliance: an agent's certificate (e.g. IIBF Debt Recovery Agent) with validity."""
    __tablename__ = "agent_certifications"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(120), default="IIBF Debt Recovery Agent")
    number = Column(String(60))
    valid_until = Column(Date)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class DataRequest(Base):
    """Compliance: a customer's data request under the DPDP Act (access / correction / erasure / grievance)."""
    __tablename__ = "data_requests"
    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=True, index=True)
    kind = Column(String(16))                       # access / correction / erasure / grievance
    requester = Column(String(160))
    contact = Column(String(80))
    details = Column(Text)
    status = Column(String(12), default="open")     # open / done / rejected
    resolution = Column(Text)
    due_date = Column(Date)
    created_by = Column(Integer)
    closed_by = Column(Integer)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    closed_at = Column(DateTime(timezone=True))


class PaymentLink(Base):
    __tablename__ = "payment_links"
    id = Column(Integer, primary_key=True)
    token = Column(String(32), unique=True, index=True)          # public /pay/<token>
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False, index=True)
    amount = Column(Numeric(14, 2))
    allow_partial = Column(Boolean, default=True)
    provider = Column(String(16))                                 # razorpay / manual_upi
    provider_id = Column(String(60), index=True)
    short_url = Column(String(300))
    status = Column(String(12), default="created", index=True)   # created / paid / partial / expired / cancelled
    paid_amount = Column(Numeric(14, 2), default=0)
    utr = Column(String(80))
    paid_at = Column(DateTime(timezone=True))
    expires_at = Column(DateTime(timezone=True))
    created_by = Column(Integer)
    applied = Column(Boolean, default=False)                      # payment posted to the case
    created_at = Column(DateTime(timezone=True), default=utcnow)


class PaymentEvent(Base):
    """Gateway webhook / statement line already applied (dedupe)."""
    __tablename__ = "payment_events"
    id = Column(Integer, primary_key=True)
    ref = Column(String(120), unique=True, nullable=False)
    link_id = Column(Integer, index=True)
    case_id = Column(Integer, index=True)
    amount = Column(Numeric(14, 2))
    source = Column(String(16))                                   # webhook / statement
    created_at = Column(DateTime(timezone=True), default=utcnow)


class OutreachJourney(Base):
    __tablename__ = "outreach_journeys"
    id = Column(Integer, primary_key=True)
    name = Column(String(120))
    trigger = Column(String(16), default="dpd")      # dpd (days into cycle) / ptp (days around PTP date) / unpaid
    filters = Column(JSON, default=dict)             # bank, product, bucket, branch
    steps = Column(JSON, default=list)               # [{offset, channel, text}]
    active = Column(Boolean, default=True)
    created_by = Column(Integer)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class OutreachMessage(Base):
    __tablename__ = "outreach_messages"
    id = Column(Integer, primary_key=True)
    journey_id = Column(Integer, index=True)
    case_id = Column(Integer, index=True)
    step = Column(Integer)
    channel = Column(String(10))                     # sms / whatsapp
    to = Column(String(20))
    text = Column(Text)
    status = Column(String(12), default="queued", index=True)   # queued / sent / failed / skipped / manual
    error = Column(String(300))
    run_date = Column(Date, index=True)
    sent_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=utcnow)


class SettlementOffer(Base):
    __tablename__ = "settlement_offers"
    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False, index=True)
    outstanding = Column(Numeric(14, 2))
    offer_amount = Column(Numeric(14, 2))
    waiver_pct = Column(Numeric(6, 2))
    installments = Column(JSON, default=list)        # [{due: date, amount, paid: bool}]
    reason = Column(Text)
    status = Column(String(12), default="pending", index=True)  # pending / approved / rejected / accepted / completed / cancelled
    needs_role = Column(String(16))                  # teamlead / manager / admin — who must approve
    created_by = Column(Integer)
    approved_by = Column(Integer)
    approved_at = Column(DateTime(timezone=True))
    decision_note = Column(Text)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class NoticeBatch(Base):
    __tablename__ = "notice_batches"
    id = Column(Integer, primary_key=True)
    name = Column(String(160))
    kind = Column(String(20))                        # demand / sec138 / arbitration / pre_sarfaesi / custom
    subject = Column(String(200))
    body = Column(Text)                              # with {placeholders}
    count = Column(Integer, default=0)
    created_by = Column(Integer)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class LegalNotice(Base):
    __tablename__ = "legal_notices"
    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer, ForeignKey("notice_batches.id"), index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), index=True)
    ref_no = Column(String(40), index=True)
    status = Column(String(12), default="generated")   # generated / dispatched / delivered / returned
    mode = Column(String(20))                          # speed_post / courier / email / hand
    tracking_no = Column(String(60))
    dispatched_at = Column(Date)
    delivered_at = Column(Date)
    note = Column(String(300))
    created_at = Column(DateTime(timezone=True), default=utcnow)


class BillingRate(Base):
    __tablename__ = "billing_rates"
    id = Column(Integer, primary_key=True)
    bank = Column(String(40), index=True)
    product = Column(String(80))                       # blank = all products of the bank
    bucket = Column(String(30))                        # blank = any bucket
    basis = Column(String(16), default="percent")     # percent (of collection) / per_case (paid case) / fixed (monthly)
    rate = Column(Numeric(10, 4), default=0)
    note = Column(String(200))


class Invoice(Base):
    __tablename__ = "invoices"
    id = Column(Integer, primary_key=True)
    number = Column(String(40), unique=True)
    bank = Column(String(40), index=True)
    period = Column(String(7), index=True)
    lines = Column(JSON, default=list)
    subtotal = Column(Numeric(14, 2))
    gst_rate = Column(Numeric(6, 2))
    gst = Column(Numeric(14, 2))
    total = Column(Numeric(14, 2))
    status = Column(String(12), default="draft")      # draft / issued / paid / cancelled
    bill_to = Column(Text)
    created_by = Column(Integer)
    issued_at = Column(DateTime(timezone=True))
    paid_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=utcnow)


class ApiKey(Base):
    __tablename__ = "api_keys"
    id = Column(Integer, primary_key=True)
    name = Column(String(120))
    prefix = Column(String(16), index=True)
    key_hash = Column(String(128))
    scopes = Column(JSON, default=list)               # cases:read / payments:write / events:read
    banks = Column(JSON, default=list)                # limit to these banks ([] = all)
    created_by = Column(Integer)
    last_used_at = Column(DateTime(timezone=True))
    revoked = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Webhook(Base):
    __tablename__ = "webhooks"
    id = Column(Integer, primary_key=True)
    url = Column(String(400))
    events = Column(JSON, default=list)
    secret = Column(String(80))
    banks = Column(JSON, default=list)
    active = Column(Boolean, default=True)
    created_by = Column(Integer)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"
    id = Column(Integer, primary_key=True)
    webhook_id = Column(Integer, index=True)
    event = Column(String(40))
    payload = Column(JSON)
    status = Column(String(10), default="pending")    # pending / ok / failed
    attempts = Column(Integer, default=0)
    response_code = Column(Integer)
    error = Column(String(300))
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)
    delivered_at = Column(DateTime(timezone=True))


# ---------------------------------------------------------------- branch synonyms
# Different spellings of the SAME place. Any branch/location written with a synonym is stored
# under the one canonical name, so filters, portfolios and reports never split it in two.
BRANCH_SYNONYMS = {
    "VIZAG": "VISAKHAPATNAM", "VSKP": "VISAKHAPATNAM", "VISAKAPATNAM": "VISAKHAPATNAM",
    "VISHAKAPATNAM": "VISAKHAPATNAM", "VISHAKHAPATNAM": "VISAKHAPATNAM", "VISAKHAPATANAM": "VISAKHAPATNAM",
    "VISAKHAPATNAM": "VISAKHAPATNAM",
    "HYDARABAD": "HYDERABAD", "HYDRABAD": "HYDERABAD", "HYDERBAD": "HYDERABAD", "HYDERBAAD": "HYDERABAD",
    "HYDARBAD": "HYDERABAD", "HYDERABADH": "HYDERABAD", "HYD": "HYDERABAD", "HYDERABAD": "HYDERABAD",
}


def canonical_place(v):
    if v is None:
        return v
    s = str(v).strip()
    return BRANCH_SYNONYMS.get(s.upper().replace(" ", ""), s) if s else s


def _install_branch_synonyms():
    from sqlalchemy import event
    for col in (User.branch, User.location, Case.branch, ImportBatch.branch, LegalCase.branch,
                SupportTicket.branch, DialerConnection.branch):
        @event.listens_for(col, "set", retval=True)
        def _norm(target, value, oldvalue, initiator):   # noqa: ARG001
            return canonical_place(value)


_install_branch_synonyms()


class TLAlertReview(Base):
    """A team lead marking one negative-feedback alert (a call or a visit) as reviewed, with a note.
    Alerts themselves are derived live from call logs / visits; only the review is stored."""
    __tablename__ = "tl_alert_reviews"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    kind = Column(String(10), nullable=False)            # 'visit' | 'call'
    ref_id = Column(Integer, nullable=False, index=True)  # Visit.id / CallLog.id
    note = Column(Text, nullable=True)
    at = Column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("user_id", "kind", "ref_id", name="uq_tl_alert_review"),)
