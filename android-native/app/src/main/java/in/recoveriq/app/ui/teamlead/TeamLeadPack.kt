package `in`.recoveriq.app.ui.teamlead

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import `in`.recoveriq.app.data.User
import `in`.recoveriq.app.ui.AuthViewModel
import `in`.recoveriq.app.ui.common.AsyncContent
import `in`.recoveriq.app.ui.common.CaseCard
import `in`.recoveriq.app.ui.common.rememberLiveKey
import `in`.recoveriq.app.ui.theme.Bad
import `in`.recoveriq.app.ui.theme.BrandBlue
import `in`.recoveriq.app.ui.theme.CardWhite
import `in`.recoveriq.app.ui.theme.Good
import `in`.recoveriq.app.ui.theme.Muted
import `in`.recoveriq.app.ui.theme.TextDark
import `in`.recoveriq.app.ui.theme.Warn
import kotlinx.coroutines.launch

// ---- generic-map helpers ----
@Suppress("UNCHECKED_CAST")
private fun Any?.m(): Map<String, Any?> = this as? Map<String, Any?> ?: emptyMap()
@Suppress("UNCHECKED_CAST")
private fun Any?.l(): List<Any?> = this as? List<Any?> ?: emptyList()
private fun Any?.d(): Double = (this as? Number)?.toDouble() ?: 0.0
private fun Any?.i(): Int = (this as? Number)?.toInt() ?: 0
private fun Any?.s(): String = this?.toString() ?: ""
private fun rupee(v: Double) = "₹" + "%,.0f".format(v)

private fun errText(e: Throwable?): String {
    val body = (e as? retrofit2.HttpException)?.response()?.errorBody()?.string()
    val detail = body?.let { Regex("\"detail\"\\s*:\\s*\"([^\"]+)\"").find(it)?.groupValues?.get(1) }
    return detail ?: if (e is java.io.IOException) "No signal — please try again." else (e?.message ?: "Something went wrong")
}

private fun whenText(iso: String?): String {
    if (iso.isNullOrBlank()) return ""
    return try {
        val t = java.time.OffsetDateTime.parse(iso).toInstant().toEpochMilli()
        java.text.SimpleDateFormat("d MMM, h:mm a").format(java.util.Date(t))
    } catch (_: Exception) { iso.take(16).replace('T', ' ') }
}

private fun istDay(offsetDays: Long = 0): String =
    java.time.LocalDate.now(java.time.ZoneId.of("Asia/Kolkata")).plusDays(offsetDays).toString()

@Composable
private fun Pill(text: String, fg: Color, bg: Color = fg.copy(alpha = 0.13f)) {
    Surface(color = bg, shape = RoundedCornerShape(6.dp)) {
        Text(text, color = fg, fontSize = 11.sp, fontWeight = FontWeight.SemiBold,
            modifier = Modifier.padding(horizontal = 7.dp, vertical = 3.dp))
    }
}

@Composable
private fun Kpi(label: String, value: String, color: Color = TextDark) {
    Card(colors = CardDefaults.cardColors(containerColor = CardWhite), modifier = Modifier.width(112.dp)) {
        Column(Modifier.padding(10.dp)) {
            Text(label, color = Muted, fontSize = 11.sp)
            Text(value, color = color, fontWeight = FontWeight.Bold, fontSize = 15.sp)
        }
    }
}

private fun toast(ctx: android.content.Context, msg: String) =
    android.widget.Toast.makeText(ctx, msg, android.widget.Toast.LENGTH_LONG).show()

/* ============================ 🚨 Feedback alerts ============================ */
/** Negative dispositions / remarks logged on the lead's cases — FOS visit feedback first. Same as web. */
@Composable
fun TlAlertsScreen(vm: AuthViewModel, onOpenCase: (Int) -> Unit) {
    var source by remember { mutableStateOf("all") }
    var status by remember { mutableStateOf("open") }
    var highOnly by remember { mutableStateOf(false) }
    var q by remember { mutableStateOf("") }
    var reload by remember { mutableIntStateOf(0) }
    var reviewing by remember { mutableStateOf<Map<String, Any?>?>(null) }
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    val live = rememberLiveKey()
    LaunchedEffect(Unit) { runCatching { vm.repo.tlAlertsSeen() } }   // clears the 🚨 "new" badge
    Column(Modifier.fillMaxSize().padding(12.dp)) {
        Text("🚨 Feedback alerts", fontWeight = FontWeight.Bold, fontSize = 18.sp, color = TextDark)
        Text("Negative feedback on your team's cases this month — FOS visits first.", color = Muted, fontSize = 12.sp)
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf("all" to "All", "fos" to "🧍 FOS visits", "tc" to "📞 Caller").forEach { (v, lbl) ->
                FilterChip(selected = source == v, onClick = { source = v }, label = { Text(lbl) })
            }
            listOf("open" to "To review", "reviewed" to "Reviewed", "" to "Any").forEach { (v, lbl) ->
                FilterChip(selected = status == v, onClick = { status = v }, label = { Text(lbl) })
            }
            FilterChip(selected = highOnly, onClick = { highOnly = !highOnly }, label = { Text("High only") })
        }
        OutlinedTextField(value = q, onValueChange = { q = it }, singleLine = true, label = { Text("Search customer / account / staff") },
            modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp))
        AsyncContent(key = "$source|$status|$highOnly|$q|$reload|$live",
            block = { vm.repo.tlAlerts(source, status, if (highOnly) "high" else null, q) }) { d, _ ->
            val c = d["counts"].m()
            Text("${d["total"].i()} shown · ${c["open"].i()} to review · ${c["high"].i()} high · FOS ${c["fos"].i()} · Caller ${c["tc"].i()}",
                color = Muted, fontSize = 12.sp, modifier = Modifier.padding(bottom = 6.dp))
            val items = d["items"].l().map { it.m() }
            if (items.isEmpty()) Text("Nothing here. 👍", color = Muted)
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(items) { a ->
                    val sev = a["severity"].s()
                    val sevCol = when (sev) { "high" -> Bad; "medium" -> Warn; else -> BrandBlue }
                    Card(colors = CardDefaults.cardColors(containerColor = CardWhite),
                        border = if (sev == "high" && a["reviewed"] != true) BorderStroke(1.dp, Bad.copy(alpha = 0.5f)) else null,
                        modifier = Modifier.fillMaxWidth().clickable { onOpenCase(a["case_id"].i()) }) {
                        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Pill(sev.uppercase(), sevCol)
                                Pill(if (a["source"] == "FOS") "🧍 FOS visit" else "📞 Caller", Muted)
                                if (a["reviewed"] == true) Pill("✓ Reviewed", Good)
                                Spacer(Modifier.weight(1f))
                                Text(whenText(a["at"] as? String), color = Muted, fontSize = 11.sp)
                            }
                            Text(a["customer"].s() + "  ·  " + a["account"].s(), fontWeight = FontWeight.SemiBold, color = TextDark)
                            Text("${a["bank"].s()} ${a["product"].s()} · ENR ${rupee(a["enr"].d())}", color = Muted, fontSize = 12.sp)
                            Text("${a["disposition_label"].s().ifBlank { a["disposition"].s() }} — by ${a["by"].s()}" +
                                (a["by_code"].s().takeIf { it.isNotBlank() }?.let { " ($it)" } ?: ""),
                                color = sevCol, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                            if (a["remark"].s().isNotBlank()) Text("“${a["remark"].s()}”", color = TextDark, fontSize = 13.sp)
                            a["reasons"].l().takeIf { it.isNotEmpty() }?.let { rs ->
                                Text("Why flagged: " + rs.joinToString(", ") { it.s() }, color = Muted, fontSize = 11.sp)
                            }
                            if (a["reviewed"] == true && a["review_note"].s().isNotBlank())
                                Text("Your note: ${a["review_note"].s()}", color = Good, fontSize = 12.sp)
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                if (a["reviewed"] == true) OutlinedButton(onClick = {
                                    scope.launch {
                                        val r = runCatching { vm.repo.tlAlertReview(a["kind"].s(), a["id"].i(), null, undo = true) }
                                        if (r.isSuccess) reload++ else toast(ctx, errText(r.exceptionOrNull()))
                                    }
                                }) { Text("Un-review") }
                                else Button(onClick = { reviewing = a }) { Text("✓ Mark reviewed") }
                                OutlinedButton(onClick = { onOpenCase(a["case_id"].i()) }) { Text("Open case") }
                            }
                        }
                    }
                }
            }
        }
    }
    reviewing?.let { a ->
        var note by remember(a["key"]) { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { reviewing = null },
            title = { Text("Mark reviewed") },
            text = {
                Column {
                    Text("${a["customer"].s()} · ${a["disposition_label"].s().ifBlank { a["disposition"].s() }}", color = Muted, fontSize = 13.sp)
                    OutlinedTextField(value = note, onValueChange = { note = it.take(300) }, label = { Text("Action taken (optional)") },
                        modifier = Modifier.fillMaxWidth().padding(top = 8.dp))
                }
            },
            confirmButton = {
                Button(onClick = {
                    val target = a; reviewing = null
                    scope.launch {
                        val r = runCatching { vm.repo.tlAlertReview(target["kind"].s(), target["id"].i(), note) }
                        if (r.isSuccess) reload++ else toast(ctx, errText(r.exceptionOrNull()))
                    }
                }) { Text("Save") }
            },
            dismissButton = { TextButton(onClick = { reviewing = null }) { Text("Cancel") } },
        )
    }
}

/* ============================ 🗺️ Route plans — team view ============================ */
private val RP_WHY = mapOf("first" to "Chosen first", "ptp" to "PTP due", "high_pos" to "💰 High POS",
    "high_stab" to "💰 High STAB", "high_norm" to "💰 High NORM", "overdue" to "Not visited 7+ days",
    "carry" to "Missed yesterday", "nearby" to "Nearby", "added" to "Added by FOS", "tl_push" to "Added by you")

private fun stopStatus(st: String): Pair<String, Color> = when (st) {
    "visited" -> "✓ Visited" to Good
    "missed" -> "Missed" to Bad
    "removed" -> "Removed" to Muted
    else -> "Pending" to BrandBlue
}

/** Each FOS's daily plan vs what they actually did — review, add a required stop. */
@Composable
fun RoutePlansTeamScreen(vm: AuthViewModel, onOpenCase: (Int) -> Unit) {
    var day by remember { mutableStateOf(istDay()) }
    var open by remember { mutableStateOf<Int?>(null) }
    val live = rememberLiveKey()
    open?.let { uid ->
        RoutePlanDetailScreen(vm, uid, day, onOpenCase, onBack = { open = null })
        return
    }
    Column(Modifier.fillMaxSize().padding(12.dp)) {
        Text("🗺️ Route plans", fontWeight = FontWeight.Bold, fontSize = 18.sp, color = TextDark)
        Row(Modifier.padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf(istDay(-1) to "Yesterday", istDay() to "Today", istDay(1) to "Tomorrow").forEach { (v, lbl) ->
                FilterChip(selected = day == v, onClick = { day = v }, label = { Text(lbl) })
            }
        }
        AsyncContent(key = "$day|$live", block = { vm.repo.routePlanTeam(day) }) { d, _ ->
            val s = d["summary"].m()
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Kpi("FOS", "${s["fos"].i()}")
                Kpi("Planned", "${s["planned"].i()}")
                Kpi("Visited", "${s["visited"].i()}", Good)
                Kpi("Done", s["done_pct"]?.let { "${it.i()}%" } ?: "—")
                Kpi("PTP done", "${s["ptp_done"].i()}/${s["ptp_total"].i()}", Warn)
                Kpi("Off-plan", "${s["off_plan"].i()}")
                Kpi("No plan", "${s["no_plan"].i()}", Bad)
            }
            Spacer(Modifier.height(8.dp))
            val rows = d["rows"].l().map { it.m() }
            if (rows.isEmpty()) Text("No field officers in your view.", color = Muted)
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(rows) { r ->
                    val (lbl, col) = when (r["status"].s()) {
                        "good" -> "On track" to Good; "no_plan" -> "No plan" to Bad; else -> "Review" to Warn
                    }
                    Card(colors = CardDefaults.cardColors(containerColor = CardWhite),
                        modifier = Modifier.fillMaxWidth().clickable { open = r["user_id"].i() }) {
                        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Text(r["name"].s() + (r["emp_code"].s().takeIf { it.isNotBlank() }?.let { " ($it)" } ?: ""),
                                    fontWeight = FontWeight.SemiBold, color = TextDark, modifier = Modifier.weight(1f))
                                if (r["reviewed"] == true) Pill("✓ Reviewed", Good)
                                Pill(lbl, col)
                            }
                            if (r["has_plan"] == true) {
                                Text("Visited ${r["visited"].i()} of ${r["planned"].i()} planned" +
                                    (r["done_pct"]?.let { " (${it.i()}%)" } ?: "") +
                                    " · PTP ${r["ptp_done"].i()}/${r["ptp_total"].i()} · Off-plan ${r["off_plan"].i()}",
                                    color = TextDark, fontSize = 13.sp)
                                Text("Pending ${r["pending"].i()} · Missed ${r["missed"].i()}" +
                                    (r["actual_km"]?.let { " · ${"%.1f".format(it.d())} km travelled" } ?: "") +
                                    (if (r["auto"] == true) " · auto-built 8:00" else ""), color = Muted, fontSize = 12.sp)
                            } else Text("No plan" + (if (r["off_plan"].i() > 0) " · ${r["off_plan"].i()} visits off-plan" else ""),
                                color = Muted, fontSize = 13.sp)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun RoutePlanDetailScreen(vm: AuthViewModel, uid: Int, day: String, onOpenCase: (Int) -> Unit, onBack: () -> Unit) {
    var reload by remember { mutableIntStateOf(0) }
    var showAdd by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    BackHandler(onBack = onBack)
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(12.dp)) {
        TextButton(onClick = onBack) { Text("‹ All field officers") }
        AsyncContent(key = "$uid|$day|$reload", block = { vm.repo.routePlanTeamOne(uid, day) }) { d, _ ->
            val fos = d["fos"].m(); val s = d["summary"].m()
            Text("${fos["name"].s()} — $day", fontWeight = FontWeight.Bold, fontSize = 17.sp, color = TextDark)
            if (d["has_plan"] != true) Text("No plan for this day.", color = Muted)
            Row(Modifier.horizontalScroll(rememberScrollState()).padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Kpi("Planned", "${s["planned"].i()}")
                Kpi("Visited", "${s["visited"].i()}", Good)
                Kpi("Missed", "${s["missed"].i()}", Bad)
                Kpi("PTP done", "${s["ptp_done"].i()}/${s["ptp_total"].i()}", Warn)
                Kpi("Off-plan", "${s["off_plan"].i()}")
                s["plan_km"]?.let { Kpi("Plan km", "%.1f".format(it.d())) }
                s["actual_km"]?.let { Kpi("Travelled", "%.1f km".format(it.d())) }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (day >= istDay()) Button(onClick = { showAdd = true }) { Text("+ Add a required stop") }
                fos["phone"].s().takeIf { it.isNotBlank() }?.let { ph ->
                    OutlinedButton(onClick = { `in`.recoveriq.app.ui.common.Actions.dial(ctx, ph) }) { Text("📞 Call FOS") }
                }
            }
            Spacer(Modifier.height(8.dp))
            Text("Plan", fontWeight = FontWeight.SemiBold, color = TextDark)
            d["stops"].l().map { it.m() }.forEach { st ->
                val (lbl, col) = stopStatus(st["status"].s())
                Card(colors = CardDefaults.cardColors(containerColor = CardWhite),
                    modifier = Modifier.fillMaxWidth().padding(vertical = 3.dp).clickable { onOpenCase(st["case_id"].i()) }) {
                    Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text("#${st["seq"].i()}", fontWeight = FontWeight.Bold, color = BrandBlue)
                            Text(st["customer"].s(), fontWeight = FontWeight.SemiBold, color = TextDark, modifier = Modifier.weight(1f))
                            if (st["ptp"] == true) Pill("★ PTP", Bad)
                            Pill(lbl, col)
                        }
                        Text("${st["bank"].s()} · pending ${rupee(st["pending"].d())} · ${RP_WHY[st["reason"].s()] ?: st["reason"].s()}" +
                            (st["visited_at"]?.let { " · visited ${whenText(it as? String).substringAfter(", ")}" } ?: "") +
                            (st["remove_reason"].s().takeIf { it.isNotBlank() }?.let { " · removed: $it" } ?: ""),
                            color = Muted, fontSize = 12.sp)
                    }
                }
            }
            val off = d["off_plan"].l().map { it.m() }
            if (off.isNotEmpty()) {
                Spacer(Modifier.height(8.dp))
                Text("Visits outside the plan (${off.size})", fontWeight = FontWeight.SemiBold, color = TextDark)
                off.forEach { v ->
                    Text("• ${v["customer"].s()} — ${v["disposition"].s()}" + (if (v["paid"] == true) " · paid ${rupee(v["amount"].d())}" else "") +
                        " · ${whenText(v["at"] as? String).substringAfter(", ")}", color = TextDark, fontSize = 13.sp,
                        modifier = Modifier.padding(vertical = 2.dp).clickable { onOpenCase(v["case_id"].i()) })
                }
            }
            if (d["has_plan"] == true) {
                Spacer(Modifier.height(10.dp))
                val rv = d["review"].m()
                var note by remember(rv["note"]) { mutableStateOf(rv["note"].s()) }
                Text("Your review", fontWeight = FontWeight.SemiBold, color = TextDark)
                if (rv["at"] != null) Text("Reviewed ${whenText(rv["at"] as? String)}" +
                    (rv["by_name"].s().takeIf { it.isNotBlank() }?.let { " by $it" } ?: ""), color = Good, fontSize = 12.sp)
                OutlinedTextField(value = note, onValueChange = { note = it.take(500) }, label = { Text("Note to the FOS (optional)") },
                    modifier = Modifier.fillMaxWidth())
                Button(modifier = Modifier.padding(top = 6.dp), onClick = {
                    scope.launch {
                        val r = runCatching { vm.repo.routePlanReview(uid, day, note.trim()) }
                        toast(ctx, if (r.isSuccess) "Review saved" + (if (note.isNotBlank()) " — FOS notified." else ".") else errText(r.exceptionOrNull()))
                        if (r.isSuccess) reload++
                    }
                }) { Text("✓ Mark reviewed") }
            }
        }
    }
    if (showAdd) AddStopDialog(vm, uid, day, onDismiss = { showAdd = false }, onAdded = { showAdd = false; reload++ })
}

@Composable
private fun AddStopDialog(vm: AuthViewModel, uid: Int, day: String, onDismiss: () -> Unit, onAdded: () -> Unit) {
    var q by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Add a required stop") },
        text = {
            Column(Modifier.height(380.dp)) {
                OutlinedTextField(value = q, onValueChange = { q = it }, singleLine = true, label = { Text("Search this FOS's cases") },
                    modifier = Modifier.fillMaxWidth())
                AsyncContent(key = q, block = { kotlinx.coroutines.delay(300); vm.repo.routePlanFosCases(uid, q) }) { d, _ ->
                    LazyColumn(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        items(d["items"].l().map { it.m() }) { c ->
                            Row(Modifier.fillMaxWidth().clickable {
                                scope.launch {
                                    val r = runCatching { vm.repo.routePlanPush(uid, c["case_id"].i(), day) }
                                    toast(ctx, if (r.isSuccess) "Added — the FOS is notified." else errText(r.exceptionOrNull()))
                                    if (r.isSuccess) onAdded()
                                }
                            }.padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                                Column(Modifier.weight(1f)) {
                                    Text(c["customer"].s(), fontWeight = FontWeight.SemiBold, color = TextDark)
                                    Text("${c["bank"].s()} · ${c["account"].s()} · ${rupee(c["pending"].d())}" +
                                        (if (c["located"] != true) " · no pin" else ""), color = Muted, fontSize = 12.sp)
                                }
                                if (c["ptp"] == true) Pill("PTP", Bad)
                            }
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Close") } },
    )
}

/* ============================ 🚩 Escalations ============================ */
/** Cases pulled off the FOS / caller. Team leads see the ones escalated to them; office roles can see all. */
@Composable
fun EscalationsScreen(vm: AuthViewModel, user: User, onOpenCase: (Int) -> Unit) {
    var mine by remember { mutableStateOf(true) }
    var reload by remember { mutableIntStateOf(0) }
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    val live = rememberLiveKey()
    Column(Modifier.fillMaxSize().padding(12.dp)) {
        Text("🚩 Escalations", fontWeight = FontWeight.Bold, fontSize = 18.sp, color = TextDark)
        Text("Escalated cases leave the FOS / caller's queue and performance until released.", color = Muted, fontSize = 12.sp)
        if (!user.isTeamLead) Row(Modifier.padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            FilterChip(selected = mine, onClick = { mine = true }, label = { Text("Escalated to me") })
            FilterChip(selected = !mine, onClick = { mine = false }, label = { Text("All") })
        }
        AsyncContent(key = "$mine|$reload|$live", block = { vm.repo.escalatedCases(mine || user.isTeamLead) }) { list, _ ->
            Text("${list.size} case${if (list.size == 1) "" else "s"}", color = Muted, fontSize = 12.sp,
                modifier = Modifier.padding(vertical = 4.dp))
            if (list.isEmpty()) Text("No escalated cases.", color = Muted)
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(list) { c ->
                    Column {
                        CaseCard(case = c, onClick = { onOpenCase(c.id) }, showQuickActions = false)
                        TextButton(onClick = {
                            scope.launch {
                                val r = runCatching { vm.repo.deescalateCase(c.id) }
                                toast(ctx, if (r.isSuccess) "Released back to the pool." else errText(r.exceptionOrNull()))
                                if (r.isSuccess) reload++
                            }
                        }) { Text("↩ Release back to FOS / caller") }
                    }
                }
            }
        }
    }
}

/* ============================ 🤝 Joint cases — review & remove ============================ */
/** Every joint-allocated case in the viewer's scope; select cases and remove one joint FOS from them. */
@Composable
fun JointReviewScreen(vm: AuthViewModel, onOpenCase: (Int) -> Unit) {
    var who by remember { mutableStateOf<Int?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    val picked = remember { mutableStateMapOf<Int, Boolean>() }
    var confirm by remember { mutableStateOf(false) }
    var reason by remember { mutableStateOf("") }
    var q by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    val live = rememberLiveKey()
    Column(Modifier.fillMaxSize().padding(12.dp)) {
        Text("🤝 Joint-allocated cases", fontWeight = FontWeight.Bold, fontSize = 18.sp, color = TextDark)
        Text("Select cases and remove the joint FOS. The case stays with its primary FOS.", color = Muted, fontSize = 12.sp)
        AsyncContent(key = "$reload|$live", block = { vm.repo.jointList(null) }) { d, _ ->
            val people = d["people"].l().map { it.m() }
            Row(Modifier.horizontalScroll(rememberScrollState()).padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                FilterChip(selected = who == null, onClick = { who = null; picked.clear() }, label = { Text("All (${d["total"].i()})") })
                people.forEach { p ->
                    FilterChip(selected = who == p["id"].i(), onClick = { who = p["id"].i(); picked.clear() },
                        label = { Text("${p["name"].s()} · ${p["count"].i()}") })
                }
            }
            OutlinedTextField(value = q, onValueChange = { q = it }, singleLine = true, label = { Text("Search customer / account") },
                modifier = Modifier.fillMaxWidth())
            val rows = d["rows"].l().map { it.m() }.filter {
                (who == null || it["joint_fos_id"].i() == who) &&
                    (q.isBlank() || "${it["customer"].s()} ${it["account"].s()}".contains(q.trim(), ignoreCase = true))
            }
            val sel = rows.filter { picked[it["id"].i()] == true }.map { it["id"].i() }
            Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                TextButton(onClick = {
                    val all = rows.isNotEmpty() && rows.all { picked[it["id"].i()] == true }
                    rows.forEach { picked[it["id"].i()] = !all }
                }) { Text(if (rows.isNotEmpty() && rows.all { picked[it["id"].i()] == true }) "Clear selection" else "Select all ${rows.size}") }
                Spacer(Modifier.weight(1f))
                Button(enabled = sel.isNotEmpty(), onClick = { confirm = true },
                    colors = ButtonDefaults.buttonColors(containerColor = Bad)) { Text("Remove from ${sel.size}") }
            }
            if (rows.isEmpty()) Text("No joint-allocated cases here.", color = Muted)
            LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                items(rows) { r ->
                    val id = r["id"].i()
                    Card(colors = CardDefaults.cardColors(containerColor = CardWhite), modifier = Modifier.fillMaxWidth()
                        .clickable { picked[id] = !(picked[id] ?: false) }) {
                        Row(Modifier.padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(checked = picked[id] == true, onCheckedChange = { picked[id] = it })
                            Column(Modifier.weight(1f)) {
                                Text(r["customer"].s() + " · " + r["account"].s(), fontWeight = FontWeight.SemiBold, color = TextDark)
                                Text("Primary ${r["primary_fos"].s()} → Joint ${r["joint_fos"].s()}" +
                                    (r["joint_fos_code"].s().takeIf { it.isNotBlank() }?.let { " ($it)" } ?: ""), color = TextDark, fontSize = 12.sp)
                                Text("${r["bank"].s()} ${r["product"].s()} · pending ${rupee(r["pending"].d())}" +
                                    (r["note"].s().takeIf { it.isNotBlank() }?.let { " · $it" } ?: ""), color = Muted, fontSize = 12.sp)
                            }
                            if (r["collected"] == true) Pill("✅ collected", Good)
                            TextButton(onClick = { onOpenCase(id) }) { Text("Open") }
                        }
                    }
                }
            }
            if (confirm) {
                val whoName = people.firstOrNull { it["id"].i() == who }?.get("name").s()
                AlertDialog(
                    onDismissRequest = { confirm = false },
                    title = { Text("Remove joint FOS?") },
                    text = {
                        Column {
                            Text("Remove ${if (who != null) "$whoName as " else "the "}joint FOS from ${sel.size} case(s). " +
                                "The primary FOS keeps the case.")
                            OutlinedTextField(value = reason, onValueChange = { reason = it.take(200) }, label = { Text("Reason (optional)") },
                                modifier = Modifier.fillMaxWidth().padding(top = 8.dp))
                        }
                    },
                    confirmButton = {
                        Button(colors = ButtonDefaults.buttonColors(containerColor = Bad), onClick = {
                            confirm = false
                            val ids = sel
                            scope.launch {
                                val r = runCatching { vm.repo.jointUnallocate(ids, who, reason) }
                                toast(ctx, if (r.isSuccess) "Joint FOS removed from ${r.getOrNull()?.get("joint_unallocated").i()} case(s)."
                                    else errText(r.exceptionOrNull()))
                                if (r.isSuccess) { picked.clear(); reason = ""; reload++ }
                            }
                        }) { Text("Remove") }
                    },
                    dismissButton = { TextButton(onClick = { confirm = false }) { Text("Cancel") } },
                )
            }
        }
    }
}
