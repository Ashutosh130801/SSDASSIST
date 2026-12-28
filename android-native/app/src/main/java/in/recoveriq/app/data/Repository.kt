package `in`.recoveriq.app.data

import android.content.Context
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.toRequestBody

/**
 * Thin repository over ApiService. Keeps the in-memory token cache (Api.token)
 * in lockstep with the persisted Session so both UI and the background service authenticate.
 */
class Repository(context: Context) {

    private val session = Session(context.applicationContext)

    suspend fun bootstrapToken() {
        Api.token = session.token()
    }

    // On-duty flag (persisted) so the tracking toggle reflects real state everywhere.
    val onDutyFlow get() = session.onDutyFlow
    suspend fun setOnDuty(v: Boolean) = session.setOnDuty(v)
    suspend fun onDuty(): Boolean = session.onDuty()

    suspend fun currentUser(): User? = session.user()

    suspend fun isLoggedIn(): Boolean = !session.token().isNullOrBlank()

    suspend fun login(email: String, password: String, otp: String?): Token {
        val deviceId = session.deviceId()
        val token = Api.service.login(
            LoginRequest(
                email = email.trim().lowercase(),
                password = password,
                otp = otp?.ifBlank { null },
                deviceId = deviceId,
                deviceLabel = android.os.Build.MANUFACTURER + " " + android.os.Build.MODEL,
            )
        )
        Api.token = token.accessToken
        session.save(token)
        return token
    }

    suspend fun switchView(view: String): Token {
        val token = Api.service.switchView(mapOf("view" to view))
        Api.token = token.accessToken
        session.save(token)
        return token
    }

    suspend fun logout() {
        Api.token = null
        session.clear()
    }

    private suspend fun myId(): Int? = session.user()?.id

    /** Cases assigned to the signed-in user (fos or caller), filtered client-side. */
    suspend fun myCases(): List<Case> {
        val id = myId()
        // Live cases assigned to me, plus cases escalated away from me (kept visible, locked).
        return Api.service.cases(limit = 1000).filter {
            it.assignedFosId == id || it.assignedCallerId == id ||
                (it.escalated == true && (it.escPrevFosId == id || it.escPrevCallerId == id))
        }
    }

    suspend fun allCases(
        bank: String? = null, status: String? = null, search: String? = null,
    ): List<Case> = Api.service.cases(bank = bank, status = status, search = search?.ifBlank { null })

    /** Download the given cases as a styled Excel or PDF (fmt = "xlsx" | "pdf"). */
    suspend fun exportCases(ids: List<Int>, fmt: String, title: String): okhttp3.ResponseBody =
        Api.service.exportCases(CaseExportRequest(ids = ids, fmt = fmt, title = title))

    // ---- Bank-first portfolio navigation + filters + performance ----
    suspend fun portfolioBanks(monthBucket: String? = null): List<PortfolioBank> =
        Api.service.portfolioBanks(monthBucket?.ifBlank { null })
    suspend fun productSummary(monthBucket: String? = null): List<ProductSummary> =
        Api.service.productSummary(monthBucket?.ifBlank { null })
    suspend fun filterOptions(bank: String? = null, product: String? = null, branch: String? = null): FilterOptions =
        Api.service.filterOptions(bank = bank, product = product, branch = branch?.ifBlank { null })
    suspend fun areas(bank: String? = null, product: String? = null, branch: String? = null): List<String> =
        Api.service.areas(bank = bank, product = product, branch = branch?.ifBlank { null })

    // ---- Attendance ----
    /** The stable per-install device id — used to pin location tracking to the check-in device. */
    suspend fun deviceId(): String = session.deviceId()
    suspend fun attMeToday(): MeToday = Api.service.attMeToday()
    suspend fun attCheckin(lat: Double?, lng: Double?): Map<String, Any?> =
        Api.service.attCheckin(mapOf("lat" to lat, "lng" to lng, "platform" to "android",
            "device_id" to session.deviceId()))
    suspend fun attCheckinPhoto(bytes: ByteArray, lat: Double?, lng: Double?): Map<String, Any?> {
        val part = MultipartBody.Part.createFormData(
            "file", "checkin.jpg", bytes.toRequestBody("image/jpeg".toMediaType()))
        fun t(v: String?) = v?.toRequestBody("text/plain".toMediaType())
        return Api.service.attCheckinPhoto(part, t(lat?.toString()), t(lng?.toString()),
            "android".toRequestBody("text/plain".toMediaType()), t(session.deviceId()))
    }
    suspend fun attCheckout(lat: Double?, lng: Double?): Map<String, Any?> =
        Api.service.attCheckout(mapOf("lat" to lat, "lng" to lng))
    suspend fun attOvertime(): Map<String, Any?> = Api.service.attOvertime()
    suspend fun attHeartbeat(active: Boolean): HeartbeatResp =
        Api.service.attHeartbeat(mapOf("platform" to "android", "active" to active))
    suspend fun attDay(date: String? = null, role: String? = null): AttDay =
        Api.service.attDay(date, role?.ifBlank { null })
    suspend fun attMonth(month: String? = null, role: String? = null, start: String? = null, end: String? = null): Map<String, Any?> =
        Api.service.attMonth(month, role?.ifBlank { null }, start, end)
    suspend fun attDownload(month: String? = null, role: String? = null, start: String? = null, end: String? = null): okhttp3.ResponseBody =
        Api.service.attDownload(month, role?.ifBlank { null }, start, end)
    suspend fun performance(empId: Int, role: String?, monthBucket: String = "current"): Performance =
        Api.service.performance(empId = empId, role = role?.ifBlank { null }, monthBucket = monthBucket)

    suspend fun myPerformance(monthBucket: String = "current", bank: String? = null, product: String? = null): Performance =
        Api.service.myPerformance(monthBucket = monthBucket, bank = bank?.ifBlank { null }, product = product?.ifBlank { null })

    // Full MIS for one portfolio (generic map — every block the web MIS renders).
    suspend fun mis(
        bank: String, product: String, monthBucket: String? = null, area: String? = null,
        branch: String? = null, cycles: String? = null, fosIds: String? = null,
        callerIds: String? = null, paid: String? = null,
    ): Map<String, Any?> = Api.service.mis(
        bank = bank, product = product, monthBucket = monthBucket?.ifBlank { null },
        area = area?.ifBlank { null }, branch = branch?.ifBlank { null },
        cycles = cycles?.ifBlank { null }, fosIds = fosIds?.ifBlank { null },
        callerIds = callerIds?.ifBlank { null }, paid = paid?.ifBlank { null })
    suspend fun portfolioCases(
        bank: String?, product: String?, branch: String?, paid: String?,
        cycles: String?, fosIds: String?, callerIds: String?,
    ): List<Case> = Api.service.cases(
        bank = bank, product = product, branch = branch?.ifBlank { null }, paidStatus = paid?.ifBlank { null },
        cycles = cycles?.ifBlank { null }, fosIds = fosIds?.ifBlank { null }, callerIds = callerIds?.ifBlank { null },
        limit = 1000,
    )

    suspend fun case(id: Int): Case = Api.service.case(id)
    suspend fun setReviewFlag(id: Int, color: String?): Case =
        Api.service.setReviewFlag(id, mapOf("color" to (color ?: "")))
    suspend fun updateCase(id: Int, update: CaseUpdate): Case = Api.service.updateCase(id, update)
    suspend fun recordPayment(id: Int, amount: Double, mode: String = "UPI", note: String? = null, normStab: String? = null): Case =
        Api.service.recordPayment(id, PaymentRequest(amount, mode, note, normStab))
    /** Warnings to confirm before saving a payment (same amount already recorded / looks like the
     *  ENR or TOS). Empty when all is fine — and never blocks a save if the check itself fails. */
    suspend fun paymentWarnings(id: Int, amount: Double): List<String> =
        if (amount <= 0.0) emptyList()
        else runCatching { Api.service.paymentCheck(id, amount).warnings.map { it.text }.filter { it.isNotBlank() } }
            .getOrDefault(emptyList())
    suspend fun timeline(id: Int): List<TimelineEvent> = Api.service.timeline(id)
    suspend fun callsForCase(id: Int): List<CallOut> = Api.service.callsForCase(id)
    suspend fun visitsForCase(id: Int): List<VisitOut> = Api.service.visitsForCase(id)

    /** The signed-in FOS's own visits for a day (default today), each joined to its case. */
    suspend fun myVisitsForDay(date: String? = null): OfficerDayVisits {
        val uid = session.user()?.id ?: throw IllegalStateException("Not signed in")
        return Api.service.officerDayVisits(uid, date)
    }

    // Joint cases sent to me (another FOS owns them) for a new-address visit.
    suspend fun jointCases(): List<Case> = Api.service.jointMine()

    suspend fun logCall(body: CallCreate): CallOut = Api.service.logCall(body)

    suspend fun liveOfficers(): List<OfficerLocation> = Api.service.liveOfficers()
    suspend fun myTodayRoute(): TodayRoute = Api.service.myTodayRoute()
    suspend fun officerRoute(id: Int, date: String? = null): List<PingOut> =
        Api.service.officerRoute(id, date)

    suspend fun callQueue(bank: String? = null): QueueResponse = Api.service.callQueue(bank)
    suspend fun ptpTracker(bank: String? = null, dateFrom: String? = null, dateTo: String? = null,
                           callerId: Int? = null, fosId: Int? = null): PtpResponse =
        Api.service.ptpTracker(bank, dateFrom?.ifBlank { null }, dateTo?.ifBlank { null }, callerId, fosId)
    suspend fun reminders(): RemindersResponse = Api.service.reminders()

    suspend fun templates(): List<Template> = Api.service.templates()
    suspend fun logComm(caseId: Int, channel: String, text: String?) =
        Api.service.logComm(CommLog(caseId, channel, text))

    suspend fun aiAssist(prompt: String, context: String? = null): String =
        Api.service.aiAssist(AIRequest(prompt, context)).reply

    // --- Dashboard / activity ---
    suspend fun dashboard(): DashboardResponse = Api.service.dashboard()
    suspend fun activity(kind: String = "all"): List<ActivityItem> = Api.service.activity(kind)
    suspend fun employeeTrends(userId: Int): EmployeeTrends = Api.service.employeeTrends(userId)
    suspend fun myTrends(): EmployeeTrends {
        val id = myId() ?: throw IllegalStateException("Not logged in")
        return Api.service.employeeTrends(id)
    }

    // --- Litigation ---
    suspend fun legalCases(): List<Legal> = Api.service.legalCases()
    suspend fun legalInsights(): LegalInsights = Api.service.legalInsights()
    suspend fun createLegal(body: LegalCreate): Legal = Api.service.createLegal(body)
    suspend fun deleteLegal(id: Int) = Api.service.deleteLegal(id)

    // --- Team ---
    suspend fun users(): List<User> = Api.service.users()
    suspend fun usersByRole(role: String): List<User> = Api.service.users(role)
    suspend fun teamOverview(monthBucket: String = "current"): TeamOverview = Api.service.teamOverview(monthBucket)
    suspend fun myTeam(): List<TeamMemberCard> = Api.service.myTeam()
    suspend fun createUser(body: UserCreate): User = Api.service.createUser(body)
    suspend fun updateUser(id: Int, body: UserUpdate): User = Api.service.updateUser(id, body)
    suspend fun deleteUser(id: Int) = Api.service.deleteUser(id)

    // --- Leave ---
    suspend fun leaves(status: String? = null, scope: String = "auto",
                       leaveType: String? = null, fromDate: String? = null,
                       toDate: String? = null, q: String? = null): List<Leave> =
        Api.service.leaves(status, scope, leaveType, fromDate, toDate, q)
    suspend fun applyLeave(body: LeaveCreate): Leave = Api.service.applyLeave(body)
    suspend fun leaveBalance(): List<LeaveBalance> = Api.service.leaveBalance()
    suspend fun decideLeave(id: Int, approve: Boolean): Leave =
        Api.service.decideLeave(id, if (approve) "approve" else "reject")

    // --- Profile change requests ---
    suspend fun myChangeFields(): List<ChangeField> = Api.service.myChangeFields()
    suspend fun submitChangeRequest(field: String, value: String, note: String?): ProfileChangeRequest =
        Api.service.submitChangeRequest(mapOf("field" to field, "value" to value, "note" to note))
    suspend fun myChangeRequests(): List<ProfileChangeRequest> = Api.service.myChangeRequests()
    suspend fun changeRequests(status: String? = null, q: String? = null): List<ProfileChangeRequest> =
        Api.service.changeRequests(status, q)
    suspend fun decideChangeRequest(id: Int, approve: Boolean, reviewNote: String?): ProfileChangeRequest =
        Api.service.decideChangeRequest(id, if (approve) "approve" else "reject", mapOf("review_note" to reviewNote))

    // --- Devices ---
    suspend fun devices(): List<Device> = Api.service.devices()
    suspend fun approveDevice(id: Int) = Api.service.approveDevice(id)
    suspend fun revokeDevice(id: Int) = Api.service.revokeDevice(id)
    suspend fun deleteDevice(id: Int) = Api.service.deleteDevice(id)

    // --- Templates ---
    suspend fun createTemplate(body: TemplateCreate): Template = Api.service.createTemplate(body)
    suspend fun deleteTemplate(id: Int) = Api.service.deleteTemplate(id)

    // --- 2FA ---
    suspend fun twoFAStatus(): TwoFAStatus = Api.service.twoFAStatus()
    suspend fun twoFASetup(): TwoFASetup = Api.service.twoFASetup()
    suspend fun twoFAEnable(otp: String): TwoFAStatus = Api.service.twoFAEnable(OtpBody(otp))
    suspend fun twoFADisable(otp: String): TwoFAStatus = Api.service.twoFADisable(OtpBody(otp))

    // --- Field visit (multipart, optional photo) ---
    suspend fun createVisit(
        caseId: Int, lat: Double?, lng: Double?, accuracy: Double?,
        personMoved: Boolean, paid: Boolean, amount: Double,
        disposition: String?, note: String?, photoJpeg: ByteArray?, normStab: String? = null,
        ptpDate: String? = null, paymentPhotoJpeg: ByteArray? = null,
        addressSlot: String? = null, gpsMock: Boolean = false, gpsFixAgeS: Double? = null,
        gpsPincode: String? = null, gpsAddress: String? = null, gpsCity: String? = null,
    ): VisitOut {
        fun t(v: String) = v.toRequestBody("text/plain".toMediaType())
        val photoPart = photoJpeg?.let {
            MultipartBody.Part.createFormData(
                "photo", "visit.jpg", it.toRequestBody("image/jpeg".toMediaType()),
            )
        }
        val paymentPart = paymentPhotoJpeg?.let {
            MultipartBody.Part.createFormData(
                "payment_photo", "payment.jpg", it.toRequestBody("image/jpeg".toMediaType()),
            )
        }
        return Api.service.createVisit(
            caseId = t(caseId.toString()),
            latitude = lat?.let { t(it.toString()) },
            longitude = lng?.let { t(it.toString()) },
            gpsAccuracy = accuracy?.let { t(it.toString()) },
            personMoved = t(personMoved.toString()),
            paid = t(paid.toString()),
            amountCollected = t(amount.toString()),
            normStab = normStab?.let { t(it) },
            disposition = disposition?.let { t(it) },
            ptpDate = ptpDate?.let { t(it) },
            note = note?.let { t(it) },
            photo = photoPart,
            paymentPhoto = paymentPart,
            addressSlot = addressSlot?.let { t(it) },
            gpsMock = t(gpsMock.toString()),
            gpsFixAgeS = gpsFixAgeS?.let { t(it.toString()) },
            gpsPincode = gpsPincode?.let { t(it) },
            gpsAddress = gpsAddress?.let { t(it) },
            gpsCity = gpsCity?.let { t(it) },
        )
    }

    // --- My E-ID / profile ---
    suspend fun myProfile(): EmployeeProfile = Api.service.myProfile()

    suspend fun updateMyProfile(patch: Map<String, String?>) {
        Api.service.updateMyProfile(patch)
    }

    /** Upload/replace the signed-in employee's profile photo. Returns the new photo URL. */
    suspend fun uploadProfilePhoto(bytes: ByteArray, filename: String = "photo.jpg"): String? {
        val part = MultipartBody.Part.createFormData(
            "file", filename, bytes.toRequestBody("image/*".toMediaType()),
        )
        val r = Api.service.uploadProfilePhoto(part)
        return r["photo_url"] as? String
    }

    /** Set a new password; refreshes the stored token + user so the app continues signed in. */
    suspend fun changePassword(current: String, new: String): Token {
        val t = Api.service.changePassword(ChangePasswordRequest(current, new))
        Api.token = t.accessToken
        session.save(t)
        return t
    }

    // --- Notifications ---
    suspend fun notifications(limit: Int = 30): NotificationList = Api.service.notifications(limit)
    suspend fun markNotificationRead(id: Int) = Api.service.markNotificationRead(id)
    suspend fun markAllNotificationsRead() = Api.service.markAllNotificationsRead()

    /** 📝 Work trail of a case (tracing, enquiries, messages, next step) + when it was last worked. */
    suspend fun workLog(caseId: Int): WorkLogList = Api.service.workLog(caseId)
    suspend fun addWorkLog(caseId: Int, body: Map<String, Any?>): Map<String, Any?> = Api.service.addWorkLog(caseId, body)

    /** Caller / head office records the customer's latest address / phone (notifies the FOS). */
    suspend fun contactUpdate(caseId: Int, newAddress: String?, newPhone: String?): Case =
        Api.service.contactUpdate(caseId, mapOf("new_address" to newAddress, "new_phone" to newPhone))

    // --- Case management (escalate / mark paid / undo) ---
    suspend fun escalateCase(id: Int) = Api.service.escalateCase(id)
    suspend fun deescalateCase(id: Int) = Api.service.deescalateCase(id)
    suspend fun markPaid(id: Int, amount: Double?, normStab: String?, autoDebit: Boolean, note: String?) =
        Api.service.markPaid(id, mapOf("amount" to amount, "norm_stab" to normStab?.ifBlank { null },
            "auto_debit" to autoDebit, "note" to note?.ifBlank { null }, "mode" to "MANUAL"))
    suspend fun markUnpaid(id: Int) = Api.service.markUnpaid(id)
    suspend fun undoLast(id: Int) = Api.service.undoLast(id)

    // --- Team-lead pack ---
    suspend fun tlAlerts(source: String, status: String?, severity: String?, q: String?) =
        Api.service.tlAlerts("current", source, status?.ifBlank { null }, severity?.ifBlank { null }, q?.ifBlank { null })
    suspend fun tlAlertCount() = Api.service.tlAlertCount()
    suspend fun tlAlertsSeen() = Api.service.tlAlertsSeen()
    suspend fun tlAlertReview(kind: String, id: Int, note: String?, undo: Boolean = false) =
        Api.service.tlAlertReview(kind, id, if (undo) mapOf("undo" to true) else mapOf("note" to note?.ifBlank { null }))
    suspend fun routePlanTeam(day: String?) = Api.service.routePlanTeam(day)
    suspend fun routePlanTeamOne(uid: Int, day: String?) = Api.service.routePlanTeamOne(uid, day)
    suspend fun routePlanReview(uid: Int, day: String?, note: String) = Api.service.routePlanReview(uid, day, mapOf("note" to note))
    suspend fun routePlanPush(uid: Int, caseId: Int, day: String?) =
        Api.service.routePlanPush(uid, mapOf("case_id" to caseId, "day" to day))
    suspend fun routePlanFosCases(uid: Int, q: String) = Api.service.routePlanFosCases(uid, q)
    suspend fun escalatedCases(mine: Boolean) = Api.service.escalatedCases(mine)
    suspend fun jointList(fosId: Int?) = Api.service.jointList(fosId)
    suspend fun jointUnallocate(caseIds: List<Int>, fosId: Int?, reason: String?) =
        Api.service.jointUnallocate(mapOf("case_ids" to caseIds, "fos_id" to fosId, "reason" to reason?.ifBlank { null }))

    // --- Manager / head-office pack ---
    suspend fun downloadFile(path: String): okhttp3.ResponseBody = Api.service.downloadFile(path.removePrefix("/"))
    suspend fun fieldAlerts(from: String?, to: String?, kind: String?, status: String?) =
        Api.service.fieldAlerts(from, to, kind?.ifBlank { null }, status?.ifBlank { null })
    suspend fun pinRequests(status: String) = Api.service.pinRequests(status)
    suspend fun pinDecide(id: Int, approve: Boolean, note: String?) =
        Api.service.pinDecide(id, mapOf("approve" to approve, "note" to note?.ifBlank { null }))
    suspend fun auditFilters() = Api.service.auditFilters()
    suspend fun auditList(action: String?, emp: Int?, q: String?, days: Int?, offset: Int) =
        Api.service.auditList(action = action?.ifBlank { null }, emp = emp, q = q?.ifBlank { null }, days = days, offset = offset)
    suspend fun bankFeedback(bank: String, product: String, day: String?) = Api.service.bankFeedback(bank, product, day)

    // --- Help & Support ---
    suspend fun supportMeta() = Api.service.supportMeta()
    suspend fun supportTickets() = Api.service.supportTickets()
    suspend fun supportCreate(category: String, subject: String, message: String) =
        Api.service.supportCreate(mapOf("category" to category, "subject" to subject, "message" to message))
    suspend fun supportTicket(id: Int) = Api.service.supportTicket(id)
    suspend fun supportReply(id: Int, text: String) = Api.service.supportReply(id, mapOf("text" to text))

    // --- Field TL (Team Follow-up) ---
    suspend fun teamFollowMembers(monthBucket: String) = Api.service.teamFollowMembers(monthBucket)

    // --- Collaboration / ops ---
    suspend fun rtsb(monthBucket: String?, role: String?) =
        Api.service.rtsb(monthBucket?.ifBlank { null }, role?.ifBlank { null })
    suspend fun todoMe() = Api.service.todoMe()
    suspend fun monitorLive() = Api.service.monitorLive()
    suspend fun chatContacts() = Api.service.chatContacts()
    suspend fun chatThread(withId: Int?, office: Boolean) =
        Api.service.chatThread(withId, if (office) true else null)
    suspend fun chatSend(body: Map<String, Any?>) = Api.service.chatSend(body)
    suspend fun chatRequest(toId: Int) = Api.service.chatRequest(mapOf("to_id" to toId))
    suspend fun chatBroadcast(toIds: List<Int>, body: String) =
        Api.service.chatBroadcast(mapOf("to_ids" to toIds, "body" to body))
    suspend fun chatCallback(caseId: Int, note: String?) =
        Api.service.chatCallback(mapOf("case_id" to caseId, "note" to note))
    suspend fun chatUnread(): Int =
        ((Api.service.chatUnread()["unread"] as? Number)?.toInt()) ?: 0

    // Payroll self-service
    suspend fun myPayslips(): List<Map<String, Any?>> = Api.service.myPayslips()
    suspend fun myPayslipPdf(id: Int): okhttp3.ResponseBody = Api.service.myPayslipPdf(id)
    suspend fun myTax(): Map<String, Any?> = Api.service.myTax()
    suspend fun myForm16(fy: String?): okhttp3.ResponseBody = Api.service.myForm16(fy)
}
