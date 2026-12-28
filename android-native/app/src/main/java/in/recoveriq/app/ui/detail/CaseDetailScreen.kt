package `in`.recoveriq.app.ui.detail

import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Call
import androidx.compose.material.icons.filled.Chat
import androidx.compose.material.icons.filled.Navigation
import androidx.compose.material.icons.filled.Payments
import androidx.compose.material.icons.filled.PhotoCamera
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import `in`.recoveriq.app.data.Case
import `in`.recoveriq.app.data.TimelineEvent
import `in`.recoveriq.app.data.User
import `in`.recoveriq.app.ui.AuthViewModel
import `in`.recoveriq.app.ui.common.Actions
import `in`.recoveriq.app.ui.common.AsyncContent
import `in`.recoveriq.app.ui.common.DateUtil
import `in`.recoveriq.app.ui.common.InfoCard
import `in`.recoveriq.app.ui.common.SectionTitle
import `in`.recoveriq.app.ui.common.StatusChip
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.shape.RoundedCornerShape
import `in`.recoveriq.app.ui.common.REVIEW_COLOR_NAMES
import `in`.recoveriq.app.ui.common.reviewColorOf
import `in`.recoveriq.app.ui.theme.GlassStroke
import `in`.recoveriq.app.ui.theme.TextDark
import `in`.recoveriq.app.ui.theme.Bad
import `in`.recoveriq.app.ui.theme.Warn
import `in`.recoveriq.app.ui.theme.BrandBlue
import `in`.recoveriq.app.ui.theme.Good
import `in`.recoveriq.app.ui.theme.Muted
import `in`.recoveriq.app.ui.theme.MutedDim
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class, ExperimentalFoundationApi::class)
@Composable
fun CaseDetailScreen(vm: AuthViewModel, user: User, caseId: Int, onBack: () -> Unit) {
    var refresh by remember { mutableIntStateOf(0) }
    var showPay by remember { mutableStateOf(false) }
    var showLogCall by remember { mutableStateOf(false) }
    var showVisit by remember { mutableStateOf(false) }
    var showWork by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    // "Are you entering the correct amount?" — shown before a payment is saved when the amount was
    // already recorded on this case, or equals / is almost the ENR or TOS. The agent can still save.
    var amountWarn by remember { mutableStateOf<Pair<List<String>, kotlinx.coroutines.CompletableDeferred<Boolean>>?>(null) }
    suspend fun confirmAmount(amount: Double): Boolean {
        val w = vm.repo.paymentWarnings(caseId, amount)
        if (w.isEmpty()) return true
        val answer = kotlinx.coroutines.CompletableDeferred<Boolean>()
        amountWarn = w to answer
        return answer.await()
    }
    val context = LocalContext.current

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Case details") },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back")
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = androidx.compose.ui.graphics.Color(0xF2FFFFFF),
                    titleContentColor = BrandBlue,
                    navigationIconContentColor = BrandBlue,
                ),
            )
        },
        containerColor = androidx.compose.ui.graphics.Color.Transparent,
    ) { pad ->
        AsyncContent(key = refresh, modifier = Modifier.padding(pad), block = { vm.repo.case(caseId) }) { case, _ ->
            // Apply the Scaffold inset (pad) to the CONTENT too: AsyncContent only forwards the
            // modifier to its loading/error states, so without this the loaded header scrolls up
            // under the top bar. padding(pad) reserves the app-bar space; padding(16) is the gutter.
            Column(
                Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                // Long-press any text in the header / details to select & copy it.
                SelectionContainer { Column(Modifier.fillMaxWidth()) { CaseHeader(case) } }
                // Tap: copy the key case info. Double-tap: copy EVERY field on the case.
                fun copy(text: String, msg: String) {
                    val cm = context.getSystemService(android.content.Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
                    cm.setPrimaryClip(android.content.ClipData.newPlainText("Case info", text))
                    android.widget.Toast.makeText(context, msg, android.widget.Toast.LENGTH_SHORT).show()
                }
                Surface(
                    shape = RoundedCornerShape(50),
                    border = BorderStroke(1.dp, BrandBlue.copy(alpha = 0.5f)),
                    color = androidx.compose.ui.graphics.Color.Transparent,
                    contentColor = BrandBlue,
                    modifier = Modifier.combinedClickable(
                        onClick = { copy(caseInfoText(case), "Case info copied · double-tap for ALL details") },
                        onDoubleClick = { copy(caseFullText(case), "ALL case details copied") },
                    ),
                ) {
                    Column(Modifier.padding(horizontal = 20.dp, vertical = 8.dp)) {
                        Text("📋 Copy case info", fontWeight = FontWeight.SemiBold)
                        Text("Tap: key info · Double-tap: all details",
                            style = MaterialTheme.typography.labelSmall, color = Muted)
                    }
                }
                // Escalated cases are locked for the front-line FOS/caller (handled by their lead).
                val frontLine = user.isFieldAgent || user.isTelecaller
                val closedForMe = case.closed == true && frontLine
                val lockedForMe = (case.escalated == true && frontLine) || closedForMe
                if (closedForMe) {
                    Surface(shape = RoundedCornerShape(12.dp), color = Muted.copy(alpha = 0.15f)) {
                        Text("🔒 Case closed" + (case.closeDate?.let { " on $it" } ?: "") +
                            " — locked. No visits, calls, payments or changes. You can still view it.",
                            modifier = Modifier.padding(12.dp), style = MaterialTheme.typography.bodySmall,
                            fontWeight = FontWeight.SemiBold)
                    }
                } else if (lockedForMe) {
                    Surface(shape = RoundedCornerShape(12.dp), color = Bad.copy(alpha = 0.12f), contentColor = Bad) {
                        Text("🚩 Escalated — locked. Your team lead / manager is handling this case.",
                            modifier = Modifier.padding(12.dp), style = MaterialTheme.typography.bodySmall,
                            fontWeight = FontWeight.SemiBold)
                    }
                }
                ActionBar(
                    case = case,
                    meId = user.id,
                    canPay = !lockedForMe,
                    canLogCall = !lockedForMe && (user.isTelecaller || user.isAdmin || user.isManager || user.isFieldAgent),
                    canLogVisit = !lockedForMe && user.isFieldAgent,
                    onPay = { showPay = true },
                    onLogCall = { showLogCall = true },
                    onLogVisit = { showVisit = true },
                    onRequestCallback = if (user.isFieldAgent && !lockedForMe) {
                        { scope.launch { runCatching { vm.repo.chatCallback(case.id, null) } } }
                    } else null,
                )
                // 🚩 Lead / office tools: escalate ↔ release, mark paid / unpaid, undo last change.
                if (!frontLine || (user.isTelecaller && !lockedForMe)) {
                    `in`.recoveriq.app.ui.screens.CaseManageCard(
                        vm = vm, user = user, caseId = case.id, escalated = case.escalated == true,
                        paid = (case.paidStatus ?: "").equals("PAID", true) || case.status == "paid",
                        pending = case.pendingAmount, isCreditCard = case.segment == "Credit Card" ||
                            case.normAmount > 0 || case.stabAmount > 0,
                        onChanged = { refresh++ },
                    )
                }
                // 📝 Work trail between calls & visits: when the case was last worked + the next step.
                AsyncContent(key = refresh, block = { runCatching { vm.repo.workLog(caseId) }.getOrNull() ?: `in`.recoveriq.app.data.WorkLogList() }) { wl, _ ->
                    val lt = wl.lastTouch
                    val (bg, fg, txt) = when {
                        lt == null -> Triple(Bad.copy(alpha = 0.12f), Bad, "Not worked yet")
                        lt.days >= 3 -> Triple(Warn.copy(alpha = 0.16f), Warn, "Last worked ${lt.days} days ago")
                        else -> Triple(Good.copy(alpha = 0.12f), Good, "Last worked " + (if (lt.days == 0) "today" else if (lt.days == 1) "yesterday" else "${lt.days} days ago"))
                    }
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Surface(color = bg, shape = RoundedCornerShape(8.dp)) {
                            Text(txt + (lt?.source?.let { "  ·  " + (if (it == "work") "work update" else it) } ?: ""),
                                color = fg, style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp))
                        }
                        wl.nextStep?.let { n ->
                            Text("Next: ${n.nextActionLabel ?: "follow-up"} on ${DateUtil.humanDate(n.nextActionDate ?: "")}",
                                color = BrandBlue, style = MaterialTheme.typography.labelMedium)
                        }
                    }
                }
                if (!lockedForMe) OutlinedButton(onClick = { showWork = true }, modifier = Modifier.fillMaxWidth()) {
                    Text("📝 Work update — trace / new number / address / next step")
                }
                // Personal colour highlight — flag to review later (only you see your colours).
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("🔖 Highlight:", color = Muted, style = MaterialTheme.typography.labelMedium)
                    REVIEW_COLOR_NAMES.forEach { col ->
                        val c = reviewColorOf(col)!!
                        val selected = case.reviewColor == col
                        Surface(color = c, shape = CircleShape,
                            border = if (selected) BorderStroke(3.dp, TextDark) else BorderStroke(1.dp, GlassStroke),
                            modifier = Modifier.size(24.dp).clickable {
                                scope.launch { runCatching { vm.repo.setReviewFlag(caseId, if (selected) null else col) }; refresh++ }
                            }) {}
                    }
                    // Explicit "Clear" to remove the highlight once it's no longer needed.
                    if (!case.reviewColor.isNullOrBlank()) {
                        TextButton(onClick = { scope.launch { runCatching { vm.repo.setReviewFlag(caseId, null) }; refresh++ } }) {
                            Text("Clear")
                        }
                    }
                }

                // SelectionContainer stacks its children like a Box — the details are several cards,
                // so they MUST sit in a Column or they draw on top of each other.
                SelectionContainer {
                    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) { DetailFields(case) }
                }

                SectionTitle("Activity log")
                AsyncContent(key = refresh, block = { vm.repo.timeline(caseId) }) { events, _ ->
                    if (events.isEmpty()) {
                        Text("No activity yet.", color = MutedDim)
                    } else {
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            events.forEach { TimelineRow(it) }
                        }
                    }
                }
                Spacer(Modifier.height(24.dp))
            }

            val isCC = case.segment == "Credit Card"
            if (showPay) {
                PaymentDialog(
                    maxAmount = case.pendingAmount,
                    isCreditCard = isCC,
                    onDismiss = { showPay = false },
                    onConfirm = { amount, mode, normStab ->
                        scope.launch {
                            if (!confirmAmount(amount)) return@launch   // dialog stays open to correct it
                            runCatching { vm.repo.recordPayment(caseId, amount, mode, normStab = normStab) }
                            showPay = false; refresh++
                        }
                    },
                )
            }
            if (showLogCall) {
                LogCallDialog(
                    isCreditCard = isCC,
                    phonePtpOnly = user.isFieldAgent,
                    onDismiss = { showLogCall = false },
                    onConfirm = { call ->
                        scope.launch {
                            if (call.disposition.equals("PAID", true) && call.paidAmount > 0 && !confirmAmount(call.paidAmount)) return@launch
                            runCatching { vm.repo.logCall(call.copy(caseId = caseId)) }
                            showLogCall = false; refresh++
                        }
                    },
                )
            }
            if (showVisit) {
                LogVisitDialog(
                    isCreditCard = isCC,
                    agentName = user.name,
                    caseLabel = "Case #${case.id}" + (case.customerName?.let { " • $it" } ?: ""),
                    addresses = visitAddresses(case),
                    onDismiss = { showVisit = false },
                    onSubmit = { v ->
                        // Returns null only on a confirmed save; on failure returns the REAL reason
                        // (the server's message, e.g. "escalated — locked", or a network hint) so the
                        // agent isn't misled into thinking it's always a signal problem. Entry is kept.
                        if (v.paid && v.amount > 0 && !confirmAmount(v.amount)) {
                            return@LogVisitDialog "Not saved — check the amount collected, then tap Save again. Your entry is kept."
                        }
                        val res = runCatching {
                            vm.repo.createVisit(
                                caseId = caseId, lat = v.lat, lng = v.lng, accuracy = v.accuracy,
                                personMoved = v.personMoved, paid = v.paid, amount = v.amount,
                                disposition = v.disposition, note = v.note, photoJpeg = v.photoJpeg,
                                normStab = v.normStab, ptpDate = v.ptpDate,
                                paymentPhotoJpeg = v.paymentPhotoJpeg,
                                addressSlot = v.addressSlot, gpsMock = v.gpsMock,
                                gpsFixAgeS = v.gpsFixAgeS, gpsPincode = v.gpsPincode,
                                gpsAddress = v.gpsAddress, gpsCity = v.gpsCity,
                            )
                        }
                        if (res.isSuccess) {
                            refresh++
                            // Open WhatsApp's contact picker so the agent can forward the
                            // visit summary + geotagged photo to anyone (office/colleague/self).
                            Actions.shareVisit(context, buildVisitMessage(case, user, v), v.photoJpeg, v.paymentPhotoJpeg)
                            null
                        } else {
                            val e = res.exceptionOrNull()
                            val detail = (e as? retrofit2.HttpException)?.response()?.errorBody()?.string()
                                ?.let { Regex("\"detail\"\\s*:\\s*\"([^\"]+)\"").find(it)?.groupValues?.get(1) }
                            when {
                                !detail.isNullOrBlank() -> detail
                                e is java.io.IOException -> "Couldn't submit — check your signal and tap Save again. Your entry is kept."
                                else -> (e?.message ?: "Couldn't submit — please try again.") + " Your entry is kept."
                            }
                        }
                    },
                )
            }
            if (showWork) {
                WorkLogDialog(onDismiss = { showWork = false }, onSave = { body ->
                    val res = runCatching { vm.repo.addWorkLog(caseId, body) }
                    if (res.isSuccess) { refresh++; null } else {
                        val e = res.exceptionOrNull()
                        val detail = (e as? retrofit2.HttpException)?.response()?.errorBody()?.string()
                            ?.let { Regex("\"detail\"\\s*:\\s*\"([^\"]+)\"").find(it)?.groupValues?.get(1) }
                        detail ?: if (e is java.io.IOException) "No signal — tap Save again. Your entry is kept." else (e?.message ?: "Couldn't save")
                    }
                })
            }
            amountWarn?.let { (texts, answer) ->
                AlertDialog(
                    onDismissRequest = { amountWarn = null; answer.complete(false) },
                    title = { Text("Are you entering the correct amount?") },
                    text = { Text(texts.joinToString("\n\n") { "• $it" }) },
                    confirmButton = { TextButton(onClick = { amountWarn = null; answer.complete(true) }) { Text("Yes, save it") } },
                    dismissButton = { TextButton(onClick = { amountWarn = null; answer.complete(false) }) { Text("Correct the amount") } },
                )
            }
        }
    }
}

@Composable
private fun CaseHeader(case: Case) {
    InfoCard {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Surface(color = BrandBlue.copy(alpha = 0.12f), shape = CircleShape) {
                Box(Modifier.size(46.dp), Alignment.Center) {
                    Text((case.customerName ?: "?").take(1).uppercase(),
                        color = BrandBlue, fontWeight = FontWeight.Bold)
                }
            }
            Column(Modifier.weight(1f)) {
                Text(case.customerName ?: "Unnamed customer",
                    style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                Text(listOfNotNull(case.bank, case.product, case.bucket).joinToString(" · "),
                    style = MaterialTheme.typography.bodySmall, color = Muted)
            }
            StatusChip(case.status)
        }
        Spacer(Modifier.height(12.dp))
        // CC & PL/BL sheets have no FUNDING AMOUNT, so base pending on TOS (then ENR) — never negative.
        val payBase = if (case.fundingAmount > 0) case.fundingAmount
            else if (case.totalOutstanding > 0) case.totalOutstanding else case.enr
        val pend = (payBase - case.receivedAmount).coerceAtLeast(0.0)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Amount("Pending", pend, BrandBlue)
            Amount("Received", case.receivedAmount, Good)
            Amount(if (case.fundingAmount > 0) "Funded" else "Outstanding", payBase, Muted)
        }
        if (case.propensity != null) {
            Spacer(Modifier.height(8.dp))
            Text("Recovery propensity: ${case.propensity}%", style = MaterialTheme.typography.labelMedium,
                color = if ((case.propensity ?: 0) >= 60) Good else Muted)
        }
    }
}

@Composable
private fun Amount(label: String, value: Double, color: androidx.compose.ui.graphics.Color) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Text("₹${"%,.0f".format(value)}", fontWeight = FontWeight.Bold, color = color)
        Text(label, style = MaterialTheme.typography.labelSmall, color = MutedDim)
    }
}

@Composable
private fun ActionBar(
    case: Case, meId: Int, canPay: Boolean, canLogCall: Boolean, canLogVisit: Boolean,
    onPay: () -> Unit, onLogCall: () -> Unit, onLogVisit: () -> Unit,
    onRequestCallback: (() -> Unit)? = null,
) {
    val context = LocalContext.current
    var showCallChoice by remember { mutableStateOf(false) }
    if (showCallChoice) {
        AlertDialog(
            onDismissRequest = { showCallChoice = false },
            title = { Text("Place the call") },
            text = { Text("Call ${case.customerName ?: "this customer"} through Zoiper (recommended) or your phone dialer?") },
            confirmButton = {
                TextButton(onClick = { showCallChoice = false; Actions.dialViaZoiper(context, case.phone) }) { Text("Call via Zoiper") }
            },
            dismissButton = {
                TextButton(onClick = { showCallChoice = false; Actions.dial(context, case.phone) }) { Text("Phone dialer") }
            },
        )
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        ActionBtn("Call", Icons.Filled.Call, Modifier.weight(1f)) { showCallChoice = true }
        ActionBtn("WhatsApp", Icons.Filled.Chat, Modifier.weight(1f)) { Actions.whatsapp(context, case.phone) }
        ActionBtn("Navigate", Icons.Filled.Navigation, Modifier.weight(1f)) {
            // A pincode/city-level pin can be kilometres off — search the address text instead.
            val roughPin = case.locationSource !in setOf("field", "fos_maps") && case.geoPrecision in setOf("pincode", "city")
            if (case.latitude == null || roughPin)
                Actions.mapsSearch(context, listOfNotNull(case.address, case.pincode).joinToString(", "))
            else Actions.navigate(context, case.latitude, case.longitude, case.customerName)
        }
    }
    // Contact the case's assigned field agent / caller (team lead & callers use this).
    val showFos = !case.assignedFosPhone.isNullOrBlank() && case.assignedFosId != meId
    val showCaller = !case.assignedCallerPhone.isNullOrBlank() && case.assignedCallerId != meId
    if (showFos || showCaller) {
        Spacer(Modifier.height(4.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (showFos) ActionBtn("Call FOS", Icons.Filled.Call, Modifier.weight(1f)) { Actions.dial(context, case.assignedFosPhone) }
            if (showCaller) ActionBtn("Call caller", Icons.Filled.Call, Modifier.weight(1f)) { Actions.dial(context, case.assignedCallerPhone) }
        }
    }
    // FOS: ping the assigned telecaller to call this customer.
    if (onRequestCallback != null && case.assignedCallerId != null) {
        Spacer(Modifier.height(4.dp))
        var cbSent by remember { mutableStateOf(false) }
        OutlinedButton(onClick = { cbSent = true; onRequestCallback() }, enabled = !cbSent, modifier = Modifier.fillMaxWidth()) {
            Text(if (cbSent) "✓ Callback requested" else "📞 Request callback")
        }
    }
    Spacer(Modifier.height(4.dp))
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (canPay) Button(onClick = onPay, modifier = Modifier.weight(1f)) {
            Icon(Icons.Filled.Payments, null, Modifier.size(18.dp)); Spacer(Modifier.size(6.dp)); Text("Payment")
        }
        if (canLogCall) OutlinedButton(onClick = onLogCall, modifier = Modifier.weight(1f)) { Text("Log call") }
        if (canLogVisit) Button(onClick = onLogVisit, modifier = Modifier.weight(1f)) {
            Icon(Icons.Filled.PhotoCamera, null, Modifier.size(18.dp)); Spacer(Modifier.size(6.dp)); Text("Visit")
        }
    }
}

@Composable
private fun ActionBtn(label: String, icon: androidx.compose.ui.graphics.vector.ImageVector, modifier: Modifier, onClick: () -> Unit) {
    OutlinedButton(onClick = onClick, modifier = modifier) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(icon, null, Modifier.size(20.dp))
            Text(label, style = MaterialTheme.typography.labelSmall)
        }
    }
}

@Composable
private fun DetailFields(case: Case) {
    val ctx = LocalContext.current
    // Latest address / phone a caller or head-office found mid-cycle — highlighted for the FOS.
    if (!case.newPhone.isNullOrBlank() || !case.newAddress.isNullOrBlank()) {
        SectionTitle("🆕 Latest customer contact")
        InfoCard {
            if (!case.newContactBy.isNullOrBlank())
                Text("Updated by ${case.newContactBy}", style = MaterialTheme.typography.labelSmall, color = MutedDim)
            if (!case.newPhone.isNullOrBlank()) {
                Text("📞 ${case.newPhone}", fontWeight = FontWeight.SemiBold, color = BrandBlue)
                Row(Modifier.padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { Actions.dial(ctx, case.newPhone) }) { Text("Call") }
                    OutlinedButton(onClick = { Actions.whatsapp(ctx, case.newPhone) }) { Text("WhatsApp") }
                }
            }
            if (!case.newAddress.isNullOrBlank()) {
                Spacer(Modifier.height(8.dp))
                Text("📍 ${case.newAddress}")
                OutlinedButton(onClick = { Actions.mapsSearch(ctx, case.newAddress) }, modifier = Modifier.padding(top = 4.dp)) { Text("🔍 Search in Maps") }
            }
        }
    }
    SectionTitle("Customer")
    InfoCard {
        Field("Name", case.customerName)
        Field("Phone", case.phone)
        Field("Alt phone", case.altPhone)
        Field("Card no", case.cardNo)
        Field("Account no", case.accountNo)
        AddressBlock(case, ctx)
    }
    SectionTitle("Account")
    InfoCard {
        Field("Bank", case.bank)
        Field("Branch", case.branch)
        Field("Product", case.product)
        Field("Bucket", case.bucket)
        Field("Cycle", case.cycle)
        Field("Month", case.period ?: case.month)
        Field("Total outstanding", money(case.totalOutstanding))
        Field("Principal", money(case.principalOutstanding))
        Field("Min due", money(case.minAmountDue))
        if (case.fundingAmount > 0) Field("Funding target", money(case.fundingAmount))
        Field("Received", money(case.receivedAmount))
        val base = if (case.fundingAmount > 0) case.fundingAmount
            else if (case.totalOutstanding > 0) case.totalOutstanding else case.enr
        Field("Pending", money((base - case.receivedAmount).coerceAtLeast(0.0)))
    }
    SectionTitle("Recovery (MIS)")
    InfoCard {
        Field("Segment", case.segment)
        Field("ENR", if (case.enr > 0) money(case.enr) else null)
        Field("NORM amount", if (case.normAmount > 0) money(case.normAmount) else null)
        Field("STAB amount", if (case.stabAmount > 0) money(case.stabAmount) else null)
        // Pending settlement — how much more to reach NORM / STAB (0 once reached). Shown to FOS too.
        if (case.isSettlementCase && (case.paidStatus ?: "").uppercase() != "PAID") {
            Field("Pending NORM", case.remainingToNorm?.let { money(it) })
            Field("Pending STAB", case.remainingToStab?.let { money(it) })
        }
        Field("Paid at (NORM/STAB)", case.normStab)
        if (case.autoDebit) Field("Payment type", "⚡ Auto-debit / e-NACH — PAID (cash not counted)")
        Field("Caller", case.callerName)
        Field("Field agent (FOS)", case.fosName)
    }
    SectionTitle("Status")
    InfoCard {
        Field("Status", case.status)
        Field("Paid status", case.paidStatus)
        Field("Disposition", case.disposition)
        Field("Follow-up", case.followUpDate?.let { DateUtil.humanDate(it) })
        Field("Remarks", case.remarks)
        if (case.latitude != null && case.longitude != null)
            Field("Location", "${"%.5f".format(case.latitude)}, ${"%.5f".format(case.longitude)}")
    }
}

private fun money(v: Double): String? = if (v > 0.0) "₹${"%,.0f".format(v)}" else null

/** The customer's addresses the FOS can choose from in the visit form (only non-blank ones). */
internal fun visitAddresses(case: Case): List<VisitAddress> = buildList {
    case.address?.takeIf { it.isNotBlank() }?.let { add(VisitAddress("1", "Address 1", it)) }
    case.address2?.takeIf { it.isNotBlank() }?.let { add(VisitAddress("2", "Address 2", it)) }
    case.address3?.takeIf { it.isNotBlank() }?.let { add(VisitAddress("3", "Address 3", it)) }
    case.newAddress?.takeIf { it.isNotBlank() }?.let { add(VisitAddress("new", "New address", it)) }
}

/** WhatsApp caption for a just-logged visit — shared (with the geotagged photo) to anyone the agent picks. */
private fun buildVisitMessage(case: Case, user: User, v: VisitDraft): String = buildString {
    appendLine("🧾 SSD Enterprises — Field visit logged")
    appendLine("Customer: ${case.customerName ?: "—"}")
    case.phone?.let { appendLine("Phone: $it") }
    case.cardNo?.let { appendLine("Card no: $it") }
    case.accountNo?.let { appendLine("A/C no: $it") }
    // Full portfolio the case belongs to: bank · product · segment (e.g. "ICICI · 2 BKT · Credit Card").
    val portfolio = listOfNotNull(
        case.bank?.takeIf { it.isNotBlank() },
        case.product?.takeIf { it.isNotBlank() },
        case.segment?.takeIf { it.isNotBlank() },
    ).joinToString(" · ")
    if (portfolio.isNotBlank()) appendLine("Portfolio: $portfolio")
    // Collections identifiers the office needs on the visit slip: cycle, bucket and ENR (or TOS).
    case.cycle?.takeIf { it.isNotBlank() }?.let { appendLine("CYC: $it") }
    case.bucket?.takeIf { it.isNotBlank() }?.let { appendLine("BKT: $it") }
    when {
        case.enr > 0 -> appendLine("ENR: ₹${"%,.0f".format(case.enr)}")
        case.totalOutstanding > 0 -> appendLine("TOS: ₹${"%,.0f".format(case.totalOutstanding)}")
    }
    // Only the address he actually visited (chosen in the visit form), with its own pincode.
    val picked = visitAddresses(case).firstOrNull { it.key == v.addressSlot } ?: visitAddresses(case).firstOrNull()
    picked?.let { a ->
        val pin = when (a.key) { "1" -> case.pincode; "2" -> case.pincode2; "3" -> case.pincode3; else -> null }
        val withPin = if (!pin.isNullOrBlank() && !a.text.contains(pin)) "${a.text}, $pin" else a.text
        appendLine("Visited (${a.label}): $withPin")
    }
    // What the phone detected at the photo spot — the office can compare it with the line above.
    if (v.gpsAddress != null || v.gpsPincode != null) {
        val acc = v.accuracy?.let { m ->
            val q = when { m <= 10 -> "Excellent"; m <= 30 -> "Good"; m <= 100 -> "Fair"; else -> "Weak" }
            " · GPS ±${m.toInt()} m ($q)"
        } ?: ""
        appendLine("Detected at photo: ${v.gpsAddress ?: "—"} · PIN ${v.gpsPincode ?: "—"}$acc")
    }
    appendLine("Outcome: ${v.disposition ?: "—"}")
    if (v.paid && v.amount > 0) appendLine("Collected: ₹${"%,.0f".format(v.amount)}")
    if (v.personMoved) appendLine("⚠ Person has moved")
    v.note?.let { appendLine("Note: $it") }
    if (v.lat != null && v.lng != null) {
        appendLine("Location: ${"%.5f".format(v.lat)}, ${"%.5f".format(v.lng)}")
        appendLine("Map: https://maps.google.com/?q=${v.lat},${v.lng}")
    }
    append("Agent: ${user.name}")
}

/* Each address line a case carries (up to 3), with its own pincode and geocoded pin + its own
   Navigate button. Uses the geotagged coordinate when available, else a maps search of the text. */
@Composable
private fun AddressBlock(case: Case, ctx: android.content.Context) {
    data class Addr(val label: String, val addr: String?, val pin: String?, val lat: Double?, val lng: Double?, val prec: String?)
    val rows = listOf(
        Addr("Address 1", case.address, case.pincode, case.latitude, case.longitude,
            when (case.locationSource) { "field" -> "field"; "fos_maps" -> "fos"; else -> case.geoPrecision }),
        Addr("Address 2", case.address2, case.pincode2, case.latitude2, case.longitude2, case.geoPrecision2),
        Addr("Address 3", case.address3, case.pincode3, case.latitude3, case.longitude3, case.geoPrecision3),
    ).filter { !it.addr.isNullOrBlank() || !it.pin.isNullOrBlank() }
    if (rows.isEmpty()) { Field("Address", null); return }
    val multi = rows.size > 1
    rows.forEachIndexed { idx, r ->
        val label = if (multi) r.label else "Address"
        val text = listOfNotNull(r.addr?.takeIf { it.isNotBlank() },
            r.pin?.takeIf { it.isNotBlank() }?.let { "($it)" }).joinToString(" ")
        // How trustworthy the saved map pin is — so the FOS knows when to search instead.
        val pinNote = when (r.prec) {
            null -> if (r.lat == null) "Not on map yet — use Search" else null
            "field" -> "📍 Pin confirmed at doorstep"
            "fos" -> "📍 Pin set by FOS in Google Maps"
            "rooftop" -> "📍 Pin: building"
            "street" -> "📍 Pin: street"
            "locality" -> "📍 Pin: area only — Search may be closer"
            "pincode" -> "⚠ Pin: pincode centre only — use Search"
            "city" -> "⚠ Pin: city only — use Search"
            else -> null
        }
        val query = listOfNotNull(r.addr?.takeIf { it.isNotBlank() }, r.pin?.takeIf { it.isNotBlank() }).joinToString(", ")
        Column(Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
            Text(label, color = MutedDim, style = MaterialTheme.typography.bodySmall)
            Text(text.ifBlank { "—" }, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
            pinNote?.let { Text(it, color = MutedDim, style = MaterialTheme.typography.labelSmall) }
            Row(Modifier.fillMaxWidth().padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (r.lat != null && r.lng != null) OutlinedButton(
                    onClick = { Actions.navigate(ctx, r.lat, r.lng, case.customerName) },
                    modifier = Modifier.weight(1f),
                ) { Text("🧭 Navigate to pin") }
                OutlinedButton(
                    onClick = {
                        // Remember which case/address — if the FOS finds the place and taps Share →
                        // RecoverIQ in Google Maps, it becomes this address's pin.
                        `in`.recoveriq.app.location.MapsShareActivity.remember(ctx, case.id,
                            r.label.removePrefix("Address ").toIntOrNull()?.toString() ?: "${idx + 1}", case.customerName,
                            rows.maxOf { it.label.removePrefix("Address ").toIntOrNull() ?: 1 })
                        Actions.mapsSearch(ctx, query)
                    },
                    modifier = Modifier.weight(1f),
                ) { Text("🔍 Search in Maps") }
            }
            if (r.prec != "field" && r.prec != "fos")
                Text("Found the exact place in Maps? Tap Share → RecoverIQ to fix this pin.",
                    color = MutedDim, style = MaterialTheme.typography.labelSmall)
        }
    }
}

@Composable
private fun Field(label: String, value: String?) {
    if (value.isNullOrBlank()) return
    Row(Modifier.fillMaxWidth().padding(vertical = 3.dp), horizontalArrangement = Arrangement.SpaceBetween) {
        Text(label, color = MutedDim, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(0.4f))
        Text(value, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium,
            modifier = Modifier.weight(0.6f))
    }
}

@Composable
private fun TimelineRow(e: TimelineEvent) {
    val dotColor = when (e.type) {
        "payment" -> Good
        "visit" -> BrandBlue
        "call" -> androidx.compose.ui.graphics.Color(0xFFD97706)
        "work" -> androidx.compose.ui.graphics.Color(0xFF7C9CBF)
        else -> MutedDim
    }
    val fresh = run {
        val ms = try { DateUtil.millisFromIso(e.at) ?: 0L } catch (ex: Exception) { 0L }
        ms > 0L && System.currentTimeMillis() - ms < 24L * 3600 * 1000
    }
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp),
        modifier = if (fresh) Modifier.background(Warn.copy(alpha = 0.12f), RoundedCornerShape(8.dp)).padding(6.dp) else Modifier) {
        Surface(color = dotColor, shape = CircleShape, modifier = Modifier.size(10.dp).padding(top = 4.dp)) {}
        Column(Modifier.weight(1f)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text(e.title + (if (fresh) "  🆕" else ""), fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyMedium)
                Text(DateUtil.humanTime(e.at), style = MaterialTheme.typography.labelSmall, color = MutedDim)
            }
            if (!e.detail.isNullOrBlank())
                Text(e.detail, style = MaterialTheme.typography.bodySmall, color = Muted)
            if ((e.amount ?: 0.0) > 0.0)
                Text("₹${"%,.0f".format(e.amount)}", style = MaterialTheme.typography.labelMedium, color = Good)
            if (!e.by.isNullOrBlank())
                Text("by ${e.by}", style = MaterialTheme.typography.labelSmall, color = MutedDim)
        }
    }
}

/** Plain-text summary of a case for the clipboard: every number, the money breakdown and all addresses. */
private fun caseInfoText(c: Case): String {
    fun rs(v: Double) = "Rs " + String.format("%,.0f", v)
    fun line(label: String, v: String?) = if (v.isNullOrBlank()) null else "$label: ${v.trim()}"
    fun addr(a: String?, pin: String?) = listOfNotNull(a?.takeIf { it.isNotBlank() }?.trim(),
        pin?.takeIf { it.isNotBlank() }?.let { "PIN $it" }).joinToString(" - ").ifBlank { null }
    return listOfNotNull(
        line("Customer", c.customerName),
        line("Account", c.accountNo),
        line("Card", c.cardNo),
        line("Phone", c.phone),
        line("Alt phone", c.altPhone),
        line("New phone", c.newPhone),
        line("Bank / Product", listOfNotNull(c.bank, c.product).joinToString(" / ").ifBlank { null }),
        line("Bucket / Cycle / Month", listOfNotNull(c.bucket?.let { "Bkt $it" }, c.cycle?.let { "Cyc $it" }, c.period ?: c.month).joinToString(" | ").ifBlank { null }),
        "Pending: ${rs(c.pendingAmount)}   Received: ${rs(c.receivedAmount)}",
        "TOS: ${rs(c.totalOutstanding)}   NORM: ${rs(c.normAmount)}   STAB: ${rs(c.stabAmount)}" +
            (c.normStab?.takeIf { it.isNotBlank() }?.let { "   N/S: $it" } ?: ""),
        line("Status", c.paidStatus ?: c.status),
        line("Disposition", c.disposition),
        line("PTP / follow-up", c.followUpDate),
        line("Address 1", addr(c.address, c.pincode)),
        line("Address 2", addr(c.address2, c.pincode2)),
        line("Address 3", addr(c.address3, c.pincode3)),
        line("New address", c.newAddress),
        line("FOS", c.assignedFosName ?: c.fosName),
        line("Caller", c.assignedCallerName ?: c.callerName),
        line("Remarks", c.remarks),
    ).joinToString("\n")
}

/** Double-tap copy: every field the app has for the case, grouped, blanks skipped. */
private fun caseFullText(c: Case): String {
    fun rs(v: Double?) = if (v == null) null else "Rs " + String.format("%,.0f", v)
    fun yn(b: Boolean?) = if (b == true) "Yes" else null
    fun map(lat: Double?, lng: Double?) = if (lat == null || lng == null) null
        else "https://maps.google.com/?q=$lat,$lng"
    fun sec(title: String, vararg rows: Pair<String, String?>): String? {
        val body = rows.filter { !it.second.isNullOrBlank() }.joinToString("\n") { "${it.first}: ${it.second!!.trim()}" }
        return if (body.isBlank()) null else "— $title —\n$body"
    }
    fun money(v: Double) = if (v == 0.0) null else rs(v)
    return listOfNotNull(
        sec("CUSTOMER",
            "Case ID" to c.id.toString(),
            "Customer" to c.customerName,
            "Account" to c.accountNo,
            "Card" to c.cardNo,
            "Phone" to c.phone,
            "Alt phone" to c.altPhone,
            "New phone" to c.newPhone,
            "New contact by" to listOfNotNull(c.newContactBy, c.newContactAt).joinToString(" · ").ifBlank { null }),
        sec("PORTFOLIO",
            "Bank" to c.bank, "Product" to c.product, "Segment" to c.segment, "Branch" to c.branch,
            "Bucket" to c.bucket, "Cycle" to c.cycle, "Month" to (c.period ?: c.month), "Category" to c.cat),
        sec("AMOUNTS",
            "TOS" to rs(c.totalOutstanding),
            "Principal (POS)" to money(c.principalOutstanding),
            "Min amount due" to money(c.minAmountDue),
            "Funding" to money(c.fundingAmount),
            "ENR" to money(c.enr),
            "NORM" to rs(c.normAmount),
            "STAB" to rs(c.stabAmount),
            "N/S" to c.normStab,
            "Pending NORM" to rs(c.remainingToNorm),
            "Pending STAB" to rs(c.remainingToStab),
            "Received" to rs(c.receivedAmount),
            "Pending" to rs(c.pendingAmount),
            "Settlement case" to yn(c.isSettlementCase),
            "Auto-debit" to yn(c.autoDebit)),
        sec("STATUS",
            "Status" to c.status, "Paid status" to c.paidStatus, "Disposition" to c.disposition,
            "PTP / follow-up" to c.followUpDate, "Last contacted" to c.lastContactedAt,
            "Visited" to yn(c.visited), "Escalated" to yn(c.escalated),
            "Flag" to (c.flagReason ?: yn(c.flagged)),
            "Propensity" to c.propensity?.toString(),
            "My note" to c.reviewNote, "Remarks" to c.remarks),
        sec("ADDRESSES",
            "Address 1" to listOfNotNull(c.address, c.pincode?.let { "PIN $it" }).joinToString(" - ").ifBlank { null },
            "Map 1" to map(c.latitude, c.longitude),
            "Address 2" to listOfNotNull(c.address2, c.pincode2?.let { "PIN $it" }).joinToString(" - ").ifBlank { null },
            "Map 2" to map(c.latitude2, c.longitude2),
            "Address 3" to listOfNotNull(c.address3, c.pincode3?.let { "PIN $it" }).joinToString(" - ").ifBlank { null },
            "Map 3" to map(c.latitude3, c.longitude3),
            "New address" to c.newAddress,
            "DIGIPIN" to c.digipin),
        sec("TEAM",
            "FOS" to listOfNotNull(c.assignedFosName ?: c.fosName, c.assignedFosCode, c.assignedFosPhone).joinToString(" · ").ifBlank { null },
            "Caller" to listOfNotNull(c.assignedCallerName ?: c.callerName, c.assignedCallerCode, c.assignedCallerPhone).joinToString(" · ").ifBlank { null },
            "Joint FOS" to listOfNotNull(c.jointFosName, c.jointNote).joinToString(" · ").ifBlank { null },
            "Team" to c.team, "Team lead" to c.teamLead),
    ).joinToString("\n\n")
}
