package `in`.recoveriq.app.ui.screens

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
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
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
import `in`.recoveriq.app.ui.AuthViewModel
import `in`.recoveriq.app.ui.common.Actions
import `in`.recoveriq.app.ui.common.AsyncContent
import `in`.recoveriq.app.ui.common.downloadAndOpen
import `in`.recoveriq.app.ui.common.queryPath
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

private fun err(e: Throwable?): String {
    val body = (e as? retrofit2.HttpException)?.response()?.errorBody()?.string()
    val detail = body?.let { Regex("\"detail\"\\s*:\\s*\"([^\"]+)\"").find(it)?.groupValues?.get(1) }
    return detail ?: if (e is java.io.IOException) "No signal — please try again." else (e?.message ?: "Something went wrong")
}

private fun at(iso: String?): String {
    if (iso.isNullOrBlank()) return ""
    return try {
        val s = if (iso.endsWith("Z") || Regex("[+-]\\d\\d:\\d\\d$").containsMatchIn(iso)) iso else iso + "Z"
        java.text.SimpleDateFormat("d MMM, h:mm a").format(java.util.Date(java.time.OffsetDateTime.parse(s).toInstant().toEpochMilli()))
    } catch (_: Exception) { iso.take(16).replace('T', ' ') }
}

private fun ist(offset: Long = 0): String =
    java.time.LocalDate.now(java.time.ZoneId.of("Asia/Kolkata")).plusDays(offset).toString()

private fun monthStart(): String =
    java.time.LocalDate.now(java.time.ZoneId.of("Asia/Kolkata")).withDayOfMonth(1).toString()

@Composable
private fun Tag(text: String, fg: Color) {
    Surface(color = fg.copy(alpha = 0.13f), shape = RoundedCornerShape(6.dp)) {
        Text(text, color = fg, fontSize = 11.sp, fontWeight = FontWeight.SemiBold,
            modifier = Modifier.padding(horizontal = 7.dp, vertical = 3.dp))
    }
}

@Composable
private fun Stat(label: String, value: String, color: Color = TextDark) {
    Card(colors = CardDefaults.cardColors(containerColor = CardWhite), modifier = Modifier.width(110.dp)) {
        Column(Modifier.padding(10.dp)) {
            Text(label, color = Muted, fontSize = 11.sp)
            Text(value, color = color, fontWeight = FontWeight.Bold, fontSize = 15.sp)
        }
    }
}

private fun toast(ctx: android.content.Context, msg: String) =
    android.widget.Toast.makeText(ctx, msg, android.widget.Toast.LENGTH_LONG).show()

/* ============================ ⏰ Field alerts ============================ */
/** FOS not checked in by 8:00, or no visit for 60+ min during the shift — same list as the web. */
@Composable
fun FieldAlertsScreen(vm: AuthViewModel) {
    var range by remember { mutableStateOf("today") }
    var kind by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    val live = rememberLiveKey()
    val (from, to) = when (range) {
        "yesterday" -> ist(-1) to ist(-1)
        "week" -> ist(-6) to ist()
        "month" -> monthStart() to ist()
        else -> ist() to ist()
    }
    Column(Modifier.fillMaxSize().padding(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("⏰ Field alerts", fontWeight = FontWeight.Bold, fontSize = 18.sp, color = TextDark, modifier = Modifier.weight(1f))
            OutlinedButton(onClick = { scope.launch {
                downloadAndOpen(ctx, vm, queryPath("api/field-alerts/export.xlsx", "day_from" to from, "day_to" to to, "kind" to kind),
                    "Field_alerts_${from}_to_$to.xlsx")
            } }) { Text("⬇ Excel") }
        }
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf("today" to "Today", "yesterday" to "Yesterday", "week" to "7 days", "month" to "This month").forEach { (v, l) ->
                FilterChip(selected = range == v, onClick = { range = v }, label = { Text(l) })
            }
        }
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf("" to "All types", "no_checkin" to "Not checked in", "idle" to "No visit 60+ min").forEach { (v, l) ->
                FilterChip(selected = kind == v, onClick = { kind = v }, label = { Text(l) })
            }
            listOf("" to "Any", "open" to "Open", "resolved" to "Resolved").forEach { (v, l) ->
                FilterChip(selected = status == v, onClick = { status = v }, label = { Text(l) })
            }
        }
        AsyncContent(key = "$from|$to|$kind|$status|$live", block = { vm.repo.fieldAlerts(from, to, kind, status) }) { d, _ ->
            val s = d["summary"].m()
            Row(Modifier.horizontalScroll(rememberScrollState()).padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Stat("Alerts", "${s["total"].i()}")
                Stat("Still open", "${s["open"].i()}", Bad)
                Stat("No check-in", "${s["no_checkin"].i()}", Warn)
                Stat("Idle", "${s["idle"].i()}", Warn)
                Stat("People", "${s["people"].i()}")
            }
            val rows = d["rows"].l().map { it.m() }
            if (rows.isEmpty()) Text("No alerts. 👍", color = Muted)
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(rows) { r ->
                    Card(colors = CardDefaults.cardColors(containerColor = CardWhite), modifier = Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Text(r["name"].s() + (r["emp_code"].s().takeIf { it.isNotBlank() }?.let { " ($it)" } ?: ""),
                                    fontWeight = FontWeight.SemiBold, color = TextDark, modifier = Modifier.weight(1f))
                                Tag(if (r["open"] == true) "Open" else "Resolved", if (r["open"] == true) Bad else Good)
                            }
                            Text(r["label"].s() + (r["idle_minutes"]?.let { " · ${it.i()} min" } ?: ""),
                                color = if (r["kind"] == "no_checkin") Warn else Bad, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                            Text("${r["day"].s()} · raised ${at(r["at"] as? String).substringAfter(", ")}" +
                                (r["resolved_at"]?.let { " · resolved ${at(it as? String).substringAfter(", ")}" } ?: "") +
                                (r["branch"].s().takeIf { it.isNotBlank() }?.let { " · $it" } ?: ""), color = Muted, fontSize = 12.sp)
                            val leads = r["leads"].l().joinToString(", ") { it.s() }
                            if (leads.isNotBlank()) Text("Team lead notified: $leads", color = Muted, fontSize = 12.sp)
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                r["phone"].s().takeIf { it.isNotBlank() }?.let { ph ->
                                    OutlinedButton(onClick = { Actions.dial(ctx, ph) }) { Text("📞 Call") }
                                }
                                val lat = r["lat"]; val lng = r["lng"]
                                if (lat != null && lng != null) OutlinedButton(onClick = {
                                    Actions.mapsSearch(ctx, "${lat.d()},${lng.d()}")
                                }) { Text("📍 Last location") }
                            }
                        }
                    }
                }
            }
        }
    }
}

/* ============================ 📍 Pin approvals ============================ */
/** A FOS says a strong pin is wrong (Maps share / doorstep visit far away) — approve or keep the old one. */
@Composable
fun PinApprovalsScreen(vm: AuthViewModel, onOpenCase: (Int) -> Unit) {
    var status by remember { mutableStateOf("pending") }
    var reload by remember { mutableIntStateOf(0) }
    var deciding by remember { mutableStateOf<Pair<Map<String, Any?>, Boolean>?>(null) }
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    val live = rememberLiveKey()
    Column(Modifier.fillMaxSize().padding(12.dp)) {
        Text("📍 Pin approvals", fontWeight = FontWeight.Bold, fontSize = 18.sp, color = TextDark)
        Text("Weak pins are fixed automatically. These replace a pin that looked exact, so they need your OK.",
            color = Muted, fontSize = 12.sp)
        Row(Modifier.padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf("pending" to "Waiting", "approved" to "Approved", "rejected" to "Rejected").forEach { (v, l) ->
                FilterChip(selected = status == v, onClick = { status = v }, label = { Text(l) })
            }
        }
        AsyncContent(key = "$status|$reload|$live", block = { vm.repo.pinRequests(status) }) { d, _ ->
            val rows = d["rows"].l().map { it.m() }
            if (rows.isEmpty()) Text(if (status == "pending") "Nothing waiting. 👍" else "None.", color = Muted)
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(rows) { r ->
                    Card(colors = CardDefaults.cardColors(containerColor = CardWhite), modifier = Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Text("${r["customer"].s()} · ${r["account"].s()}", fontWeight = FontWeight.SemiBold, color = TextDark,
                                modifier = Modifier.clickable { onOpenCase(r["case_id"].i()) })
                            Text("${r["bank"].s()} ${r["product"].s()} · address ${r["slot"].i()}: ${r["address"].s()} ${r["pincode"].s()}",
                                color = Muted, fontSize = 12.sp)
                            Text("Asked by ${r["by"].s()}" + (r["by_code"].s().takeIf { it.isNotBlank() }?.let { " ($it)" } ?: "") +
                                " · ${r["source"].s()} · ${at(r["at"] as? String)}", color = TextDark, fontSize = 13.sp)
                            Text("Old pin: ${r["old_label"].s()}" +
                                (r["distance_m"]?.let { " · new pin is ${it.i()} m away" } ?: ""), color = Warn, fontSize = 13.sp)
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                if (r["old_lat"] != null) TextButton(onClick = {
                                    Actions.mapsSearch(ctx, "${r["old_lat"].d()},${r["old_lng"].d()}") }) { Text("Old on map") }
                                if (r["lat"] != null) TextButton(onClick = {
                                    Actions.mapsSearch(ctx, "${r["lat"].d()},${r["lng"].d()}") }) { Text("New on map") }
                            }
                            if (r["status"] == "pending") Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Button(onClick = { deciding = r to true }) { Text("✓ Use new pin") }
                                OutlinedButton(onClick = { deciding = r to false }) { Text("Keep old") }
                            } else Text("${r["status"].s().replaceFirstChar { it.uppercase() }} by ${r["decided_by"].s()}" +
                                (r["note"].s().takeIf { it.isNotBlank() }?.let { " — $it" } ?: ""),
                                color = if (r["status"] == "approved") Good else Muted, fontSize = 12.sp)
                        }
                    }
                }
            }
        }
    }
    deciding?.let { (r, approve) ->
        var note by remember(r["id"], approve) { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { deciding = null },
            title = { Text(if (approve) "Use the new pin?" else "Keep the old pin?") },
            text = {
                OutlinedTextField(value = note, onValueChange = { note = it.take(300) }, label = { Text("Note to the FOS (optional)") },
                    modifier = Modifier.fillMaxWidth())
            },
            confirmButton = {
                Button(onClick = {
                    deciding = null
                    scope.launch {
                        val res = runCatching { vm.repo.pinDecide(r["id"].i(), approve, note) }
                        toast(ctx, if (res.isSuccess) (if (approve) "New pin saved." else "Kept the old pin.") else err(res.exceptionOrNull()))
                        if (res.isSuccess) reload++
                    }
                }) { Text(if (approve) "Approve" else "Reject") }
            },
            dismissButton = { TextButton(onClick = { deciding = null }) { Text("Cancel") } },
        )
    }
}

/* ============================ 📜 Audit log ============================ */
/** Who changed what and when — the same feed as the web Audit Log (branch-scoped for managers). */
@Composable
fun AuditLogScreen(vm: AuthViewModel, onOpenCase: (Int) -> Unit) {
    var days by remember { mutableStateOf<Int?>(7) }
    var action by remember { mutableStateOf("") }
    var emp by remember { mutableStateOf<Int?>(null) }
    var q by remember { mutableStateOf("") }
    var page by remember { mutableIntStateOf(0) }
    val live = rememberLiveKey()
    Column(Modifier.fillMaxSize().padding(12.dp)) {
        Text("📜 Audit log", fontWeight = FontWeight.Bold, fontSize = 18.sp, color = TextDark)
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf(1 to "Today", 7 to "7 days", 30 to "30 days", null to "All").forEach { (v, l) ->
                FilterChip(selected = days == v, onClick = { days = v; page = 0 }, label = { Text(l) })
            }
        }
        AsyncContent(key = "filters", block = { runCatching { vm.repo.auditFilters() }.getOrDefault(emptyMap()) }) { f, _ ->
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                FilterChip(selected = action.isBlank(), onClick = { action = ""; page = 0 }, label = { Text("All actions") })
                f["actions"].l().map { it.s() }.forEach { a ->
                    FilterChip(selected = action == a, onClick = { action = if (action == a) "" else a; page = 0 },
                        label = { Text(a.replace('_', ' ')) })
                }
            }
            val emps = f["employees"].l().map { it.m() }
            if (emps.isNotEmpty()) Row(Modifier.horizontalScroll(rememberScrollState()).padding(top = 4.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                FilterChip(selected = emp == null, onClick = { emp = null; page = 0 }, label = { Text("Everyone") })
                emps.forEach { e ->
                    FilterChip(selected = emp == e["id"].i(), onClick = { emp = if (emp == e["id"].i()) null else e["id"].i(); page = 0 },
                        label = { Text(e["name"].s()) })
                }
            }
        }
        OutlinedTextField(value = q, onValueChange = { q = it; page = 0 }, singleLine = true,
            label = { Text("Search details / names / field") }, modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp))
        AsyncContent(key = "$days|$action|$emp|$q|$page|$live",
            block = { vm.repo.auditList(action, emp, q, days, page * 100) }) { d, _ ->
            val total = d["total"].i()
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("$total entr${if (total == 1) "y" else "ies"} · showing ${page * 100 + 1}–${page * 100 + d["count"].i()}",
                    color = Muted, fontSize = 12.sp, modifier = Modifier.weight(1f))
                if (page > 0) TextButton(onClick = { page-- }) { Text("‹ Newer") }
                if ((page + 1) * 100 < total) TextButton(onClick = { page++ }) { Text("Older ›") }
            }
            LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                items(d["items"].l().map { it.m() }) { e ->
                    Card(colors = CardDefaults.cardColors(containerColor = CardWhite), modifier = Modifier.fillMaxWidth()
                        .clickable(enabled = e["case_id"] != null) { onOpenCase(e["case_id"].i()) }) {
                        Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Tag(e["action"].s().replace('_', ' '), BrandBlue)
                                Text(e["actor"].s() + " · " + e["role"].s(), color = TextDark, fontSize = 13.sp,
                                    fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                                Text(at(e["at"] as? String), color = Muted, fontSize = 11.sp)
                            }
                            if (e["customer"] != null) Text("Case: ${e["customer"].s()}" +
                                (e["bank"].s().takeIf { it.isNotBlank() }?.let { " · $it ${e["product"].s()}" } ?: ""), color = Muted, fontSize = 12.sp)
                            if (e["field"].s().isNotBlank()) Text("${e["field"].s()}: ${e["old"].s().ifBlank { "—" }} → ${e["new"].s().ifBlank { "—" }}",
                                color = TextDark, fontSize = 13.sp)
                            if (e["detail"].s().isNotBlank()) Text(e["detail"].s(), color = TextDark, fontSize = 13.sp, maxLines = 4)
                        }
                    }
                }
            }
        }
    }
}

/* ============================ 🏦 Bank feedback ============================ */
/** The day's bank feedback sheet per portfolio — view on the phone and download the Excel to send. */
@Composable
fun BankFeedbackScreen(vm: AuthViewModel, onOpenCase: (Int) -> Unit) {
    var pick by remember { mutableStateOf<Pair<String, String>?>(null) }
    var day by remember { mutableStateOf(ist()) }
    var q by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    Column(Modifier.fillMaxSize().padding(12.dp)) {
        Text("🏦 Bank feedback", fontWeight = FontWeight.Bold, fontSize = 18.sp, color = TextDark)
        Text("Live from call & visit logs. Editing the sheet is done on the web; here you can check it and download it.",
            color = Muted, fontSize = 12.sp)
        AsyncContent(key = "ps", block = { vm.repo.productSummary("current") }) { list, _ ->
            val ports = list.map { it.bank to it.product }.filter { it.first != "—" }.distinct()
            androidx.compose.runtime.LaunchedEffect(ports) { if (pick == null && ports.isNotEmpty()) pick = ports.first() }
            Row(Modifier.horizontalScroll(rememberScrollState()).padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                ports.forEach { p -> FilterChip(selected = pick == p, onClick = { pick = p }, label = { Text("${p.first} · ${p.second}") }) }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            FilterChip(selected = day == ist(), onClick = { day = ist() }, label = { Text("Today") })
            FilterChip(selected = day == ist(-1), onClick = { day = ist(-1) }, label = { Text("Yesterday") })
            Spacer(Modifier.weight(1f))
            pick?.let { (b, p) ->
                Button(onClick = { scope.launch {
                    downloadAndOpen(ctx, vm, queryPath("api/feedback/download", "bank" to b, "product" to p, "day" to day),
                        "Feedback_${b}_${p}_$day.xlsx")
                } }) { Text("⬇ Excel") }
            }
        }
        val cur = pick ?: return@Column
        OutlinedTextField(value = q, onValueChange = { q = it }, singleLine = true, label = { Text("Search customer / loan no") },
            modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp))
        AsyncContent(key = "${cur.first}|${cur.second}|$day", block = { vm.repo.bankFeedback(cur.first, cur.second, day) }) { d, _ ->
            val rows = d["rows"].l().map { it.m() }.filter {
                q.isBlank() || "${it["customer"].s()} ${it["loan_no"].s()}".contains(q.trim(), ignoreCase = true)
            }
            Text("${d["count"].i()} cases · $day", color = Muted, fontSize = 12.sp)
            LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                items(rows) { r ->
                    Card(colors = CardDefaults.cardColors(containerColor = CardWhite), modifier = Modifier.fillMaxWidth()
                        .clickable { onOpenCase(r["case_id"].i()) }) {
                        Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text("${r["customer"].s()} · ${r["loan_no"].s()}", fontWeight = FontWeight.SemiBold, color = TextDark,
                                    modifier = Modifier.weight(1f))
                                val paid = r["paid_status"].s().uppercase()
                                Tag(paid, if (paid == "PAID") Good else if (paid == "PARTIAL") Warn else Bad)
                            }
                            Text(listOfNotNull(r["visited"].s().ifBlank { null }, r["dispo_code"].s().ifBlank { null },
                                r["visit_date"].s().ifBlank { null }?.let { "visit $it" }, r["ptp_date"].s().ifBlank { null }?.let { "PTP $it" })
                                .joinToString(" · ").ifBlank { "No feedback yet" }, color = BrandBlue, fontSize = 13.sp)
                            if (r["tc_remarks"].s().isNotBlank()) Text("📞 ${r["tc_name"].s()}: ${r["tc_remarks"].s()}", color = TextDark, fontSize = 12.sp, maxLines = 3)
                            if (r["fe_remark"].s().isNotBlank()) Text("🧍 ${r["fe_name"].s()}: ${r["fe_remark"].s()}", color = TextDark, fontSize = 12.sp, maxLines = 3)
                        }
                    }
                }
            }
        }
    }
}
