package `in`.recoveriq.app.data

import okhttp3.MultipartBody
import okhttp3.RequestBody
import okhttp3.ResponseBody
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Multipart
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Part
import retrofit2.http.Path
import retrofit2.http.Query
import retrofit2.http.Streaming

/** Retrofit interface mapping the RecoverIQ FastAPI endpoints. */
interface ApiService {

    @POST("api/auth/login-json")
    suspend fun login(@Body body: LoginRequest): Token

    @GET("api/auth/me")
    suspend fun me(): User

    // Dual-role: flip the active "view" (e.g. caller ↔ team lead). Returns a fresh token.
    @POST("api/auth/switch-view")
    suspend fun switchView(@Body body: Map<String, String>): Token

    // --- Tracking ---
    @POST("api/tracking/ping")
    suspend fun ping(@Body body: PingCreate): PingOut

    @POST("api/tracking/ping/batch")
    suspend fun pingBatch(@Body body: PingBatch): PingBatchResult

    @GET("api/tracking/live")
    suspend fun liveOfficers(): List<OfficerLocation>

    @GET("api/tracking/me/today")
    suspend fun myTodayRoute(): TodayRoute

    @GET("api/tracking/officer/{id}/route")
    suspend fun officerRoute(
        @Path("id") officerId: Int,
        @Query("date") date: String? = null,
    ): List<PingOut>

    // --- Cases ---
    @GET("api/cases")
    suspend fun cases(
        @Query("bank") bank: String? = null,
        @Query("product") product: String? = null,
        @Query("branch") branch: String? = null,
        @Query("status") status: String? = null,
        @Query("paid_status") paidStatus: String? = null,
        @Query("search") search: String? = null,
        @Query("cycles") cycles: String? = null,
        @Query("fos_ids") fosIds: String? = null,
        @Query("caller_ids") callerIds: String? = null,
        @Query("limit") limit: Int = 500,
    ): List<Case>

    // Joint cases: cases another FOS owns that were sent to me for a new-address visit.
    @GET("api/cases/joint-mine")
    suspend fun jointMine(): List<Case>

    // Export the given (already-filtered) cases as a styled Excel or PDF file.
    @Streaming
    @POST("api/cases/export")
    suspend fun exportCases(@Body body: CaseExportRequest): ResponseBody

    // Bank-first portfolio navigation + filter dropdown options.
    @GET("api/cases/portfolio-banks")
    suspend fun portfolioBanks(@Query("month_bucket") monthBucket: String? = null): List<PortfolioBank>

    @GET("api/cases/product-summary")
    suspend fun productSummary(@Query("month_bucket") monthBucket: String? = null): List<ProductSummary>

    // Full MIS for one portfolio — the whole payload (overall + every pivot/leaderboard/insight
    // table) returned as a generic map so the screen can render each block the web shows.
    @GET("api/mis")
    suspend fun mis(
        @Query("bank") bank: String,
        @Query("product") product: String,
        @Query("month_bucket") monthBucket: String? = null,
        @Query("area") area: String? = null,
        @Query("branch") branch: String? = null,
        @Query("cycles") cycles: String? = null,
        @Query("fos_ids") fosIds: String? = null,
        @Query("caller_ids") callerIds: String? = null,
        @Query("paid") paid: String? = null,
    ): Map<String, Any?>

    @GET("api/cases/filter-options")
    suspend fun filterOptions(
        @Query("bank") bank: String? = null,
        @Query("product") product: String? = null,
        @Query("branch") branch: String? = null,
    ): FilterOptions

    // Distinct AREA/region codes for a portfolio (for the MIS area filter).
    @GET("api/cases/areas")
    suspend fun areas(
        @Query("bank") bank: String? = null,
        @Query("product") product: String? = null,
        @Query("branch") branch: String? = null,
    ): List<String>

    // ---- Attendance ----
    @GET("api/attendance/me/today")
    suspend fun attMeToday(): MeToday

    @POST("api/attendance/checkin")
    suspend fun attCheckin(@Body body: Map<String, @JvmSuppressWildcards Any?>):Map<String, Any?>

    @Multipart
    @POST("api/attendance/checkin/photo")
    suspend fun attCheckinPhoto(
        @Part file: MultipartBody.Part,
        @Part("lat") lat: RequestBody?,
        @Part("lng") lng: RequestBody?,
        @Part("platform") platform: RequestBody,
        @Part("device_id") deviceId: RequestBody? = null,
    ): Map<String, Any?>

    @POST("api/attendance/checkout")
    suspend fun attCheckout(@Body body: Map<String, @JvmSuppressWildcards Any?>):Map<String, Any?>

    @POST("api/attendance/overtime")
    suspend fun attOvertime(): Map<String, Any?>

    @POST("api/attendance/heartbeat")
    suspend fun attHeartbeat(@Body body: Map<String, @JvmSuppressWildcards Any?>):HeartbeatResp

    @GET("api/attendance/day")
    suspend fun attDay(@Query("date") date: String? = null, @Query("role") role: String? = null): AttDay

    @GET("api/attendance/month")
    suspend fun attMonth(@Query("month") month: String? = null, @Query("role") role: String? = null,
                         @Query("start") start: String? = null, @Query("end") end: String? = null): Map<String, Any?>

    @retrofit2.http.Streaming
    @GET("api/attendance/download")
    suspend fun attDownload(@Query("month") month: String? = null, @Query("role") role: String? = null,
                            @Query("start") start: String? = null, @Query("end") end: String? = null): okhttp3.ResponseBody

    // Any FOS/caller's performance (clickable name → performance screen).
    @GET("api/mis/performance")
    suspend fun performance(
        @Query("emp_id") empId: Int,
        @Query("role") role: String? = null,
        @Query("month_bucket") monthBucket: String = "current",
    ): Performance

    // The signed-in caller's/FOS's OWN scorecard + per-portfolio leaderboard.
    @GET("api/mis/my-performance")
    suspend fun myPerformance(
        @Query("month_bucket") monthBucket: String = "current",
        @Query("bank") bank: String? = null,
        @Query("product") product: String? = null,
    ): Performance

    @GET("api/cases/{id}")
    suspend fun case(@Path("id") id: Int): Case

    // Personal colour highlight (review later) — empty color clears it.
    @POST("api/cases/{id}/review-flag")
    suspend fun setReviewFlag(@Path("id") id: Int, @Body body: Map<String, String?>): Case

    @PATCH("api/cases/{id}")
    suspend fun updateCase(@Path("id") id: Int, @Body body: CaseUpdate): Case

    @POST("api/cases/{id}/payment")
    suspend fun recordPayment(@Path("id") id: Int, @Body body: PaymentRequest): Case

    @GET("api/cases/{id}/payment-check")
    suspend fun paymentCheck(@Path("id") id: Int, @Query("amount") amount: Double): PaymentCheck

    @GET("api/cases/{id}/timeline")
    suspend fun timeline(@Path("id") id: Int): List<TimelineEvent>

    // --- Calls (telecaller) ---
    @POST("api/calls")
    suspend fun logCall(@Body body: CallCreate): CallOut

    @GET("api/calls/queue")
    suspend fun callQueue(@Query("bank") bank: String? = null): QueueResponse

    @GET("api/reminders")
    suspend fun reminders(): RemindersResponse

    @GET("api/calls/ptp-tracker")
    suspend fun ptpTracker(
        @Query("bank") bank: String? = null,
        @Query("date_from") dateFrom: String? = null,
        @Query("date_to") dateTo: String? = null,
        @Query("caller_id") callerId: Int? = null,
        @Query("fos_id") fosId: Int? = null,
    ): PtpResponse

    @GET("api/calls/case/{id}")
    suspend fun callsForCase(@Path("id") id: Int): List<CallOut>

    // --- Visits (field) ---
    @GET("api/visits/case/{id}")
    suspend fun visitsForCase(@Path("id") id: Int): List<VisitOut>

    // A field officer's own visits for a day (defaults to today) — each joined to its case.
    @GET("api/visits/officer/{id}/day")
    suspend fun officerDayVisits(@Path("id") id: Int,
                                 @Query("date") date: String? = null): OfficerDayVisits

    @Multipart
    @POST("api/visits")
    suspend fun createVisit(
        @Part("case_id") caseId: RequestBody,
        @Part("latitude") latitude: RequestBody?,
        @Part("longitude") longitude: RequestBody?,
        @Part("gps_accuracy") gpsAccuracy: RequestBody?,
        @Part("person_moved") personMoved: RequestBody,
        @Part("paid") paid: RequestBody,
        @Part("amount_collected") amountCollected: RequestBody,
        @Part("norm_stab") normStab: RequestBody?,
        @Part("disposition") disposition: RequestBody?,
        @Part("ptp_date") ptpDate: RequestBody?,
        @Part("note") note: RequestBody?,
        @Part photo: MultipartBody.Part?,
        @Part paymentPhoto: MultipartBody.Part?,
        @Part("address_slot") addressSlot: RequestBody? = null,
        @Part("gps_mock") gpsMock: RequestBody? = null,
        @Part("gps_fix_age_s") gpsFixAgeS: RequestBody? = null,
        @Part("gps_pincode") gpsPincode: RequestBody? = null,
        @Part("gps_address") gpsAddress: RequestBody? = null,
        @Part("gps_city") gpsCity: RequestBody? = null,
    ): VisitOut

    // --- Templates / messaging ---
    @GET("api/templates")
    suspend fun templates(): List<Template>

    @POST("api/templates")
    suspend fun createTemplate(@Body body: TemplateCreate): Template

    @DELETE("api/templates/{id}")
    suspend fun deleteTemplate(@Path("id") id: Int)

    @POST("api/templates/log")
    suspend fun logComm(@Body body: CommLog)

    // --- Dashboard / activity ---
    @GET("api/analytics/dashboard")
    suspend fun dashboard(): DashboardResponse

    // FTD/MTD/LMTD/Overall achievement for one person (self, or a report for a manager/TL).
    @GET("api/mis/employee-trends")
    suspend fun employeeTrends(@Query("user_id") userId: Int): EmployeeTrends

    @GET("api/analytics/activity")
    suspend fun activity(@Query("kind") kind: String = "all", @Query("limit") limit: Int = 100): List<ActivityItem>

    // --- Litigation ---
    @GET("api/legal")
    suspend fun legalCases(): List<Legal>

    @POST("api/legal")
    suspend fun createLegal(@Body body: LegalCreate): Legal

    @DELETE("api/legal/{id}")
    suspend fun deleteLegal(@Path("id") id: Int)

    @GET("api/legal/insights")
    suspend fun legalInsights(): LegalInsights

    // --- Team lead ---
    @GET("api/team/overview")
    suspend fun teamOverview(@Query("month_bucket") monthBucket: String = "current"): TeamOverview

    @GET("api/team/my-team")
    suspend fun myTeam(): List<TeamMemberCard>

    // --- Team / users ---
    @GET("api/users")
    suspend fun users(@Query("role") role: String? = null): List<User>

    @POST("api/users")
    suspend fun createUser(@Body body: UserCreate): User

    @PATCH("api/users/{id}")
    suspend fun updateUser(@Path("id") id: Int, @Body body: UserUpdate): User

    @DELETE("api/users/{id}")
    suspend fun deleteUser(@Path("id") id: Int)

    // --- Leave ---
    @GET("api/leaves")
    suspend fun leaves(@Query("status") status: String? = null, @Query("scope") scope: String = "auto",
                       @Query("leave_type") leaveType: String? = null,
                       @Query("from_date") fromDate: String? = null,
                       @Query("to_date") toDate: String? = null,
                       @Query("q") q: String? = null): List<Leave>

    @POST("api/leaves")
    suspend fun applyLeave(@Body body: LeaveCreate): Leave

    @GET("api/leaves/balance")
    suspend fun leaveBalance(): List<LeaveBalance>

    @POST("api/leaves/{id}/{decision}")
    suspend fun decideLeave(@Path("id") id: Int, @Path("decision") decision: String): Leave

    // --- Devices ---
    @GET("api/devices")
    suspend fun devices(): List<Device>

    @POST("api/devices/{id}/approve")
    suspend fun approveDevice(@Path("id") id: Int)

    @POST("api/devices/{id}/revoke")
    suspend fun revokeDevice(@Path("id") id: Int)

    @DELETE("api/devices/{id}")
    suspend fun deleteDevice(@Path("id") id: Int)

    // --- 2FA (security) ---
    @GET("api/auth/2fa/status")
    suspend fun twoFAStatus(): TwoFAStatus

    @POST("api/auth/2fa/setup")
    suspend fun twoFASetup(): TwoFASetup

    @POST("api/auth/2fa/enable")
    suspend fun twoFAEnable(@Body body: OtpBody): TwoFAStatus

    @POST("api/auth/2fa/disable")
    suspend fun twoFADisable(@Body body: OtpBody): TwoFAStatus

    // --- AI Assist ---
    @POST("api/ai")
    suspend fun aiAssist(@Body body: AIRequest): AIResponse

    // --- My E-ID / profile ---
    @GET("api/manpower/me")
    suspend fun myProfile(): EmployeeProfile

    @PATCH("api/manpower/me")
    suspend fun updateMyProfile(@Body body: Map<String, String?>): Map<String, Any?>

    @Multipart
    @POST("api/manpower/me/photo")
    suspend fun uploadProfilePhoto(@Part file: MultipartBody.Part): Map<String, Any?>

    @POST("api/auth/change-password")
    suspend fun changePassword(@Body body: ChangePasswordRequest): Token

    // --- Profile change requests ---
    @GET("api/manpower/me/change-fields")
    suspend fun myChangeFields(): List<ChangeField>

    @POST("api/manpower/me/change-request")
    suspend fun submitChangeRequest(@Body body: Map<String, String?>): ProfileChangeRequest

    @GET("api/manpower/me/change-requests")
    suspend fun myChangeRequests(): List<ProfileChangeRequest>

    @GET("api/manpower/change-requests")
    suspend fun changeRequests(@Query("status") status: String? = null,
                               @Query("q") q: String? = null): List<ProfileChangeRequest>

    @POST("api/manpower/change-requests/{id}/{decision}")
    suspend fun decideChangeRequest(@Path("id") id: Int, @Path("decision") decision: String,
                                    @Body body: Map<String, String?>): ProfileChangeRequest

    // --- Notifications (bell) ---
    @GET("api/notifications")
    suspend fun notifications(@Query("limit") limit: Int = 30): NotificationList

    @POST("api/notifications/{id}/read")
    suspend fun markNotificationRead(@Path("id") id: Int)

    @POST("api/notifications/read-all")
    suspend fun markAllNotificationsRead()

    // --- 🗺️ Daily route plan ---
    @GET("api/route-plan/me")
    suspend fun routePlan(@Query("day") day: String? = null): RoutePlanResp

    @POST("api/route-plan/me/generate")
    suspend fun routePlanGenerate(@Body body: Map<String, @JvmSuppressWildcards Any?>): RoutePlanResp

    @GET("api/route-plan/route")
    suspend fun roadRoute(@Query("from_lat") fromLat: Double, @Query("from_lng") fromLng: Double,
                          @Query("case_id") caseId: Int): RouteResp

    @POST("api/route-plan/me/heading")
    suspend fun routeHeading(@Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    @GET("api/route-plan/me/nearby")
    suspend fun routePlanNearby(@Query("case_id") caseId: Int? = null, @Query("lat") lat: Double? = null,
                                @Query("lng") lng: Double? = null, @Query("radius_km") radiusKm: Double? = null): NearbyResp

    @POST("api/route-plan/me/start")
    suspend fun routePlanStart(@Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    @POST("api/route-plan/me/stops")
    suspend fun routePlanAdd(@Body body: Map<String, @JvmSuppressWildcards Any?>): RoutePlanResp

    @POST("api/route-plan/me/stops/{id}/remove")
    suspend fun routePlanRemove(@Path("id") stopId: Int, @Body body: Map<String, @JvmSuppressWildcards Any?>): RoutePlanResp

    @POST("api/route-plan/me/reorder")
    suspend fun routePlanReorder(@Body body: Map<String, @JvmSuppressWildcards Any?>): RoutePlanResp

    // --- 📍 Better pins: phone geocoder candidates/results + place shared from Google Maps ---
    @GET("api/pins/candidates")
    suspend fun pinCandidates(): PinCandidates

    @POST("api/pins/suggest")
    suspend fun pinSuggest(@Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    @POST("api/pins/from-maps/{id}")
    suspend fun pinFromMaps(@Path("id") id: Int, @Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    // --- ⏰ Field discipline (not checked in by 8:00 / no visit for 60 min) ---
    @GET("api/field-alerts/my-status")
    suspend fun fieldStatus(): FieldStatus

    // --- 📝 Case work log ---
    @GET("api/case-work/{id}")
    suspend fun workLog(@Path("id") id: Int): WorkLogList

    @POST("api/case-work/{id}")
    suspend fun addWorkLog(@Path("id") id: Int, @Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    // --- Customer contact update (caller / head office) ---
    @POST("api/cases/{id}/contact-update")
    suspend fun contactUpdate(@Path("id") id: Int, @Body body: Map<String, String?>): Case

    // --- Collaboration / ops (RTSB, To-Do, Live Monitor, Liner, Chat) ---
    @GET("api/mis/rtsb")
    suspend fun rtsb(@Query("month_bucket") monthBucket: String? = null,
                     @Query("role") role: String? = null): Map<String, Any?>

    @GET("api/todo/me")
    suspend fun todoMe(): Map<String, Any?>

    @GET("api/monitor/live")
    suspend fun monitorLive(): Map<String, Any?>

    @GET("api/liner")
    suspend fun liner(@Query("fos_id") fosId: Int? = null): Map<String, Any?>

    // --- 🚩 Case management (lead / office roles): escalate ↔ release, mark paid / unpaid, undo ---
    @POST("api/cases/{id}/escalate")
    suspend fun escalateCase(@retrofit2.http.Path("id") id: Int,
                             @Body body: Map<String, @JvmSuppressWildcards Any?> = emptyMap()): Map<String, Any?>

    @POST("api/cases/{id}/deescalate")
    suspend fun deescalateCase(@retrofit2.http.Path("id") id: Int,
                               @Body body: Map<String, @JvmSuppressWildcards Any?> = emptyMap()): Map<String, Any?>

    @POST("api/cases/{id}/mark-paid")
    suspend fun markPaid(@retrofit2.http.Path("id") id: Int,
                         @Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    @POST("api/cases/{id}/mark-unpaid")
    suspend fun markUnpaid(@retrofit2.http.Path("id") id: Int,
                           @Body body: Map<String, @JvmSuppressWildcards Any?> = emptyMap()): Map<String, Any?>

    @POST("api/cases/{id}/undo")
    suspend fun undoLast(@retrofit2.http.Path("id") id: Int,
                         @Body body: Map<String, @JvmSuppressWildcards Any?> = emptyMap()): Map<String, Any?>

    // --- 🚨 Team-lead feedback alerts ---
    @GET("api/tl-alerts")
    suspend fun tlAlerts(@Query("month_bucket") monthBucket: String? = "current",
                         @Query("source") source: String? = "all",
                         @Query("status") status: String? = null,
                         @Query("severity") severity: String? = null,
                         @Query("q") q: String? = null): Map<String, Any?>

    @GET("api/tl-alerts/count")
    suspend fun tlAlertCount(): Map<String, Any?>

    @POST("api/tl-alerts/seen")
    suspend fun tlAlertsSeen(@Body body: Map<String, @JvmSuppressWildcards Any?> = emptyMap()): Map<String, Any?>

    @POST("api/tl-alerts/{kind}/{id}/review")
    suspend fun tlAlertReview(@retrofit2.http.Path("kind") kind: String, @retrofit2.http.Path("id") id: Int,
                              @Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    // --- 🗺️ Route plans — team view ---
    @GET("api/route-plan/team")
    suspend fun routePlanTeam(@Query("day") day: String? = null): Map<String, Any?>

    @GET("api/route-plan/team/{uid}")
    suspend fun routePlanTeamOne(@retrofit2.http.Path("uid") uid: Int, @Query("day") day: String? = null): Map<String, Any?>

    @POST("api/route-plan/team/{uid}/review")
    suspend fun routePlanReview(@retrofit2.http.Path("uid") uid: Int, @Query("day") day: String?,
                                @Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    @POST("api/route-plan/team/{uid}/push")
    suspend fun routePlanPush(@retrofit2.http.Path("uid") uid: Int,
                              @Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    @GET("api/route-plan/team/{uid}/cases")
    suspend fun routePlanFosCases(@retrofit2.http.Path("uid") uid: Int, @Query("q") q: String = ""): Map<String, Any?>

    // --- 🚩 Escalated cases ---
    @GET("api/cases/escalated")
    suspend fun escalatedCases(@Query("mine") mine: Boolean = false): List<Case>

    // --- 🤝 Joint allocation review ---
    @GET("api/cases/joint-list")
    suspend fun jointList(@Query("fos_id") fosId: Int? = null): Map<String, Any?>

    @POST("api/cases/joint-unallocate")
    suspend fun jointUnallocate(@Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    // --- ⬇ Generic file download (any server-relative path incl. query, e.g. Excel reports) ---
    @Streaming
    @GET
    suspend fun downloadFile(@retrofit2.http.Url url: String): ResponseBody

    // --- ⏰ Field alerts ---
    @GET("api/field-alerts")
    suspend fun fieldAlerts(@Query("day_from") dayFrom: String? = null, @Query("day_to") dayTo: String? = null,
                            @Query("kind") kind: String? = null, @Query("status") status: String? = null): Map<String, Any?>

    // --- 📍 Pin approvals ---
    @GET("api/pin-requests")
    suspend fun pinRequests(@Query("status") status: String = "pending"): Map<String, Any?>

    @POST("api/pin-requests/{id}/decide")
    suspend fun pinDecide(@retrofit2.http.Path("id") id: Int,
                          @Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    // --- 📜 Audit log ---
    @GET("api/audit/filters")
    suspend fun auditFilters(): Map<String, Any?>

    @GET("api/audit")
    suspend fun auditList(@Query("action") action: String? = null, @Query("emp") emp: Int? = null,
                          @Query("role") role: String? = null, @Query("bank") bank: String? = null,
                          @Query("q") q: String? = null, @Query("days") days: Int? = null,
                          @Query("limit") limit: Int = 100, @Query("offset") offset: Int = 0): Map<String, Any?>

    // --- 🏦 Bank feedback ---
    @GET("api/feedback")
    suspend fun bankFeedback(@Query("bank") bank: String, @Query("product") product: String,
                             @Query("day") day: String? = null,
                             @Query("month_bucket") monthBucket: String? = null): Map<String, Any?>

    // --- 🆘 Help & Support tickets ---
    @GET("api/support/meta")
    suspend fun supportMeta(): Map<String, Any?>

    @GET("api/support/tickets")
    suspend fun supportTickets(@Query("status") status: String? = null): Map<String, Any?>

    @POST("api/support/tickets")
    suspend fun supportCreate(@Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    @GET("api/support/tickets/{id}")
    suspend fun supportTicket(@retrofit2.http.Path("id") id: Int): Map<String, Any?>

    @POST("api/support/tickets/{id}/reply")
    suspend fun supportReply(@retrofit2.http.Path("id") id: Int,
                             @Body body: Map<String, @JvmSuppressWildcards Any?>): Map<String, Any?>

    // --- 👁️ Field TL (Team Follow-up) board ---
    @GET("api/team-follow/me/members")
    suspend fun teamFollowMembers(@Query("month_bucket") monthBucket: String? = "current"): Map<String, Any?>

    @GET("api/chat/contacts")
    suspend fun chatContacts(): Map<String, Any?>

    @GET("api/chat/thread")
    suspend fun chatThread(@Query("with_id") withId: Int? = null,
                           @Query("office") office: Boolean? = null): Map<String, Any?>

    @POST("api/chat/send")
    suspend fun chatSend(@Body body: Map<String, @JvmSuppressWildcards Any?>):Map<String, Any?>

    @POST("api/chat/request")
    suspend fun chatRequest(@Body body: Map<String, @JvmSuppressWildcards Any?>):Map<String, Any?>

    @GET("api/chat/requests")
    suspend fun chatRequests(): Map<String, Any?>

    @POST("api/chat/request/{id}/decide")
    suspend fun chatRequestDecide(@retrofit2.http.Path("id") id: Int,
                                  @Body body: Map<String, @JvmSuppressWildcards Any?>):Map<String, Any?>

    @POST("api/chat/broadcast")
    suspend fun chatBroadcast(@Body body: Map<String, @JvmSuppressWildcards Any?>):Map<String, Any?>

    @POST("api/chat/callback")
    suspend fun chatCallback(@Body body: Map<String, @JvmSuppressWildcards Any?>):Map<String, Any?>

    @GET("api/chat/unread")
    suspend fun chatUnread(): Map<String, Any?>

    // --- My payslips + tax statement (payroll) ---
    @GET("api/payroll/my")
    suspend fun myPayslips(): List<Map<String, Any?>>

    @Streaming
    @GET("api/payroll/my/{id}.pdf")
    suspend fun myPayslipPdf(@Path("id") id: Int): ResponseBody

    @GET("api/payroll/my/tax")
    suspend fun myTax(): Map<String, Any?>

    @Streaming
    @GET("api/payroll/my/form16.pdf")
    suspend fun myForm16(@Query("fy") fy: String? = null): ResponseBody
}
