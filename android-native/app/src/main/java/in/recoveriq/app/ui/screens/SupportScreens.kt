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
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import `in`.recoveriq.app.data.User
import `in`.recoveriq.app.ui.AuthViewModel
import `in`.recoveriq.app.ui.common.AsyncContent
import `in`.recoveriq.app.ui.common.rememberLiveKey
import `in`.recoveriq.app.ui.theme.Bad
import `in`.recoveriq.app.ui.theme.BrandBlue
import `in`.recoveriq.app.ui.theme.CardWhite
import `in`.recoveriq.app.ui.theme.Good
import `in`.recoveriq.app.ui.theme.Muted
import `in`.recoveriq.app.ui.theme.TextDark
import `in`.recoveriq.app.ui.theme.Warn
import kotlinx.coroutines.launch

// ---- generic-map helpers (these endpoints return Map<String, Any?>) ----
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

private fun shortWhen(iso: String?): String {
    if (iso.isNullOrBlank()) return ""
    return try {
        val t = java.time.OffsetDateTime.parse(if (iso.endsWith("Z") || iso.contains("+")) iso else iso + "Z")
        java.text.SimpleDateFormat("d MMM, h:mm a").format(java.util.Date(t.toInstant().toEpochMilli()))
    } catch (_: Exception) { iso.take(16).replace('T', ' ') }
}

private val CATEGORY_LABEL = mapOf(
    "login" to "Login / access", "data" to "Wrong data", "bug" to "Something broken",
    "feature" to "Feature request", "performance" to "Slow / not loading", "other" to "Other",
)

private fun statusChip(st: String): Triple<String, Color, Color> = when (st) {
    "open" -> Triple("Open", Warn, Warn.copy(alpha = 0.14f))
    "in_progress" -> Triple("In progress", BrandBlue, BrandBlue.copy(alpha = 0.12f))
    "resolved" -> Triple("Resolved", Good, Good.copy(alpha = 0.12f))
    else -> Triple(st, Muted, Muted.copy(alpha = 0.12f))
}

/* ============================ 🆘 Help & Support ============================ */
/** Raise a query to tech support and follow the conversation — same tickets as the web Help & Support. */
@Composable
fun HelpSupportScreen(vm: AuthViewModel) {
    var reload by remember { mutableIntStateOf(0) }
    var showNew by remember { mutableStateOf(false) }
    var openId by remember { mutableStateOf<Int?>(null) }
    val live = rememberLiveKey()

    openId?.let { id ->
        TicketThread(vm, id, onBack = { openId = null; reload++ })
        return
    }
    Column(Modifier.fillMaxSize().padding(12.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text("🆘 Help & Support", fontWeight = FontWeight.Bold, fontSize = 18.sp, color = TextDark,
                modifier = Modifier.weight(1f))
            Button(onClick = { showNew = true }) { Text("+ New query") }
        }
        Text("Facing a problem in the app? Raise a query — tech support replies here and on your 🔔.",
            color = Muted, fontSize = 12.sp, modifier = Modifier.padding(vertical = 6.dp))
        AsyncContent(key = "$reload|$live", block = { vm.repo.supportTickets() }) { d, _ ->
            val c = d["counts"].m()
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(bottom = 8.dp)) {
                listOf("open" to "Open", "in_progress" to "In progress", "resolved" to "Resolved").forEach { (k, lbl) ->
                    val (_, fg, bg) = statusChip(k)
                    Surface(color = bg, shape = RoundedCornerShape(8.dp)) {
                        Text("$lbl ${c[k].i()}", color = fg, fontSize = 12.sp, fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp))
                    }
                }
            }
            val list = d["tickets"].l()
            if (list.isEmpty()) {
                Text("No queries yet. Tap “+ New query” if something isn’t working.", color = Muted)
            }
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(list) { row ->
                    val t = row.m()
                    val (lbl, fg, bg) = statusChip(t["status"].s())
                    val msgs = t["messages"].l()
                    Card(colors = CardDefaults.cardColors(containerColor = CardWhite),
                        modifier = Modifier.fillMaxWidth().clickable { openId = t["id"].i() }) {
                        Column(Modifier.padding(12.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text("#${t["id"].i()}  ${t["subject"].s()}", fontWeight = FontWeight.SemiBold,
                                    color = TextDark, modifier = Modifier.weight(1f), maxLines = 2)
                                Surface(color = bg, shape = RoundedCornerShape(6.dp)) {
                                    Text(lbl, color = fg, fontSize = 11.sp, modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp))
                                }
                            }
                            Text("${CATEGORY_LABEL[t["category"].s()] ?: t["category"].s()} · ${msgs.size} message" +
                                (if (msgs.size == 1) "" else "s") + " · " + shortWhen(t["updated_at"] as? String),
                                color = Muted, fontSize = 12.sp)
                            msgs.lastOrNull()?.m()?.let { last ->
                                Text("${last["name"].s()}: ${last["text"].s()}", color = TextDark, fontSize = 13.sp,
                                    maxLines = 2, modifier = Modifier.padding(top = 4.dp))
                            }
                        }
                    }
                }
            }
        }
    }
    if (showNew) NewTicketDialog(vm, onDismiss = { showNew = false }, onCreated = { id -> showNew = false; reload++; openId = id })
}

@Composable
private fun NewTicketDialog(vm: AuthViewModel, onDismiss: () -> Unit, onCreated: (Int) -> Unit) {
    var cat by remember { mutableStateOf("bug") }
    var subject by remember { mutableStateOf("") }
    var message by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var err by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text("New support query") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("What is it about?", color = Muted, fontSize = 12.sp)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    CATEGORY_LABEL.forEach { (k, lbl) ->
                        FilterChip(selected = cat == k, onClick = { cat = k }, label = { Text(lbl) })
                    }
                }
                OutlinedTextField(value = subject, onValueChange = { subject = it.take(200); err = null },
                    label = { Text("Subject") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(value = message, onValueChange = { message = it; err = null },
                    label = { Text("Describe the problem") }, minLines = 3, modifier = Modifier.fillMaxWidth())
                err?.let { Text(it, color = Bad, fontSize = 12.sp) }
            }
        },
        confirmButton = {
            Button(enabled = !busy, onClick = {
                if (subject.isBlank() || message.isBlank()) { err = "Enter a subject and describe the problem."; return@Button }
                busy = true
                scope.launch {
                    val r = runCatching { vm.repo.supportCreate(cat, subject.trim(), message.trim()) }
                    busy = false
                    if (r.isSuccess) onCreated(r.getOrNull()?.get("id").i()) else err = errText(r.exceptionOrNull())
                }
            }) { Text(if (busy) "Sending…" else "Send") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
private fun TicketThread(vm: AuthViewModel, id: Int, onBack: () -> Unit) {
    var reload by remember { mutableIntStateOf(0) }
    var reply by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var err by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val live = rememberLiveKey()
    androidx.activity.compose.BackHandler(onBack = onBack)
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(12.dp)) {
        TextButton(onClick = onBack) { Text("‹ All queries") }
        AsyncContent(key = "$reload|$live", block = { vm.repo.supportTicket(id) }) { t, _ ->
            val (lbl, fg, bg) = statusChip(t["status"].s())
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("#${t["id"].i()}  ${t["subject"].s()}", fontWeight = FontWeight.Bold, fontSize = 16.sp,
                    color = TextDark, modifier = Modifier.weight(1f))
                Surface(color = bg, shape = RoundedCornerShape(6.dp)) {
                    Text(lbl, color = fg, fontSize = 11.sp, modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp))
                }
            }
            Spacer(Modifier.height(8.dp))
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                t["messages"].l().forEach { row ->
                    val mm = row.m()
                    val support = mm["role"].s() in setOf("techsupport", "admin")
                    Card(colors = CardDefaults.cardColors(
                        containerColor = if (support) BrandBlue.copy(alpha = 0.08f) else CardWhite)) {
                        Column(Modifier.padding(10.dp).fillMaxWidth()) {
                            Text((if (support) "🛠️ " else "") + mm["name"].s() + " · " + shortWhen(mm["at"] as? String),
                                color = Muted, fontSize = 11.sp)
                            Text(mm["text"].s(), color = TextDark, fontSize = 14.sp)
                        }
                    }
                }
            }
            if (t["status"].s() != "resolved") {
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(value = reply, onValueChange = { reply = it; err = null },
                    label = { Text("Reply") }, minLines = 2, modifier = Modifier.fillMaxWidth())
                err?.let { Text(it, color = Bad, fontSize = 12.sp) }
                Button(enabled = !busy, modifier = Modifier.padding(top = 6.dp), onClick = {
                    if (reply.isBlank()) { err = "Type a reply first."; return@Button }
                    busy = true
                    scope.launch {
                        val r = runCatching { vm.repo.supportReply(id, reply.trim()) }
                        busy = false
                        if (r.isSuccess) { reply = ""; reload++ } else err = errText(r.exceptionOrNull())
                    }
                }) { Text(if (busy) "Sending…" else "Send reply") }
            } else {
                Text("✅ Resolved. Raise a new query if the problem comes back.", color = Good, fontSize = 13.sp,
                    modifier = Modifier.padding(top = 8.dp))
            }
        }
    }
}

/* ============================ 👁️ Field TL (Team Follow-up) ============================ */
/** Read-only board of the people this Field TL follows — same data as the web "Field TL" screen. */
@Composable
fun FieldTlScreen(vm: AuthViewModel, user: User) {
    var mb by remember { mutableStateOf("current") }
    var q by remember { mutableStateOf("") }
    val live = rememberLiveKey()
    Column(Modifier.fillMaxSize().padding(12.dp)) {
        Text("👁️ Field TL — your group", fontWeight = FontWeight.Bold, fontSize = 18.sp, color = TextDark)
        Row(Modifier.padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf("current" to "This month", "last" to "Last month").forEach { (v, lbl) ->
                FilterChip(selected = mb == v, onClick = { mb = v }, label = { Text(lbl) })
            }
        }
        AsyncContent(key = "$mb|$live", block = { vm.repo.teamFollowMembers(mb) }) { d, _ ->
            val t = d["totals"].m()
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                TlKpi("People", "${t["members"].i()}")
                TlKpi("Present today", "${t["present"].i()}", Good)
                TlKpi("Cases", "${t["assigned"].i()}")
                TlKpi("Paid", "${t["paid"].i()}", Good)
                TlKpi("Open PTP", "${t["ptp_open"].i()}", Warn)
                TlKpi("Recovered", rupee(t["recovered"].d()), Good)
                TlKpi("Recovery %", "${t["recovery_pct"].d()}%")
                TlKpi("Visits today", "${t["visits_today"].i()}")
                TlKpi("Calls today", "${t["calls_today"].i()}")
            }
            OutlinedTextField(value = q, onValueChange = { q = it }, singleLine = true,
                label = { Text("Search name / ID") }, modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp))
            val rows = d["members"].l().map { it.m() }.filter {
                q.isBlank() || ("${it["name"].s()} ${it["emp_code"].s()}").contains(q.trim(), ignoreCase = true)
            }
            if (rows.isEmpty()) Text(if (q.isBlank()) "No one is in your group yet — HR / admin adds members." else "No match.", color = Muted)
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(rows) { r ->
                    val att = r["attendance"].m(); val cs = r["cases"].m(); val mo = r["money"].m(); val ac = r["activity"].m()
                    val pres = r["presence"].m()["state"].s()
                    Card(colors = CardDefaults.cardColors(containerColor = CardWhite), modifier = Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(r["name"].s() + (r["emp_code"].s().takeIf { it.isNotBlank() }?.let { " ($it)" } ?: ""),
                                    fontWeight = FontWeight.SemiBold, color = TextDark, modifier = Modifier.weight(1f))
                                val (txt, col) = when {
                                    att["check_in_at"] == null -> "Not checked in" to Bad
                                    pres in setOf("active", "online") -> "● Online" to Good
                                    pres == "idle" -> "● Idle" to Warn
                                    else -> "Checked in" to Muted
                                }
                                Text(txt + (if (att["late"] == true) " · late" else ""), color = col, fontSize = 12.sp)
                            }
                            Text((if (r["fos_hat"] == true) "Field" else "") +
                                (if (r["fos_hat"] == true && r["caller_hat"] == true) " + " else "") +
                                (if (r["caller_hat"] == true) "Caller" else ""), color = Muted, fontSize = 11.sp)
                            Text("Cases ${cs["assigned"].i()} · Paid ${cs["paid"].i()} · Partial ${cs["partial"].i()} · Open PTP ${cs["ptp_open"].i()}",
                                color = TextDark, fontSize = 13.sp)
                            Text("Recovered ${rupee(mo["recovered"].d())} of ${rupee(mo["enr"].d())} (${mo["recovery_pct"].d()}%) · Today ${rupee(mo["collected_today"].d())}",
                                color = TextDark, fontSize = 13.sp)
                            Text("Visits ${ac["visits_today"].i()} today / ${ac["visits_month"].i()} month · Calls ${ac["calls_today"].i()} today / ${ac["calls_month"].i()} month",
                                color = Muted, fontSize = 12.sp)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun TlKpi(label: String, value: String, color: Color = TextDark) {
    Card(colors = CardDefaults.cardColors(containerColor = CardWhite), modifier = Modifier.width(118.dp)) {
        Column(Modifier.padding(10.dp)) {
            Text(label, color = Muted, fontSize = 11.sp)
            Text(value, color = color, fontWeight = FontWeight.Bold, fontSize = 15.sp)
        }
    }
}

/* ============================ 🚩 Case management card ============================ */
/** Escalate ↔ release, mark paid / unpaid and undo — for lead / office roles, mirroring the web case drawer. */
@Composable
fun CaseManageCard(vm: AuthViewModel, user: User, caseId: Int, escalated: Boolean, paid: Boolean,
                   pending: Double, isCreditCard: Boolean, onChanged: () -> Unit) {
    val role = user.role
    val canEscalate = role in setOf("admin", "manager", "backend", "teamlead")
    val canMarkPaid = role in setOf("admin", "headoffice", "manager", "backend", "teamlead")
    val canUndo = role in setOf("admin", "headoffice", "manager", "backend", "telecaller", "teamlead")
    if (!canEscalate && !canMarkPaid && !canUndo) return
    val scope = rememberCoroutineScope()
    val ctx = androidx.compose.ui.platform.LocalContext.current
    var busy by remember { mutableStateOf(false) }
    var confirm by remember { mutableStateOf<String?>(null) }   // "escalate" | "release" | "unpaid" | "undo"
    var showPaid by remember { mutableStateOf(false) }
    fun act(okMsg: String, block: suspend () -> Unit) {
        busy = true
        scope.launch {
            val r = runCatching { block() }
            busy = false
            android.widget.Toast.makeText(ctx, if (r.isSuccess) okMsg else errText(r.exceptionOrNull()),
                android.widget.Toast.LENGTH_LONG).show()
            if (r.isSuccess) onChanged()
        }
    }
    Card(colors = CardDefaults.cardColors(containerColor = CardWhite), modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("Manage case", fontWeight = FontWeight.SemiBold, color = TextDark)
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (canEscalate) OutlinedButton(enabled = !busy, onClick = { confirm = if (escalated) "release" else "escalate" }) {
                    Text(if (escalated) "↩ Release escalation" else "🚩 Escalate to me")
                }
                if (canMarkPaid) {
                    if (paid) OutlinedButton(enabled = !busy, onClick = { confirm = "unpaid" }) { Text("✖ Mark unpaid") }
                    else OutlinedButton(enabled = !busy, onClick = { showPaid = true }) { Text("✔ Mark paid") }
                }
                if (canUndo) OutlinedButton(enabled = !busy, onClick = { confirm = "undo" }) { Text("↶ Undo last") }
            }
        }
    }
    confirm?.let { what ->
        val (title, body) = when (what) {
            "escalate" -> "Escalate this case?" to "It comes to you and leaves the FOS / caller’s queue and performance. It stays in MIS and feedback."
            "release" -> "Release the escalation?" to "The case goes back to its FOS / caller’s queue."
            "unpaid" -> "Mark this case unpaid?" to "This reverses the logged collection and returns the case to the working pool."
            else -> "Undo the last change?" to "This reverses the most recent payment, or restores the last edited field."
        }
        AlertDialog(
            onDismissRequest = { confirm = null },
            title = { Text(title) }, text = { Text(body) },
            confirmButton = {
                Button(onClick = {
                    confirm = null
                    when (what) {
                        "escalate" -> act("Escalated to you.") { vm.repo.escalateCase(caseId) }
                        "release" -> act("Released back to the pool.") { vm.repo.deescalateCase(caseId) }
                        "unpaid" -> act("Marked unpaid.") { vm.repo.markUnpaid(caseId) }
                        else -> act("Last change undone.") { vm.repo.undoLast(caseId) }
                    }
                }) { Text("Yes") }
            },
            dismissButton = { TextButton(onClick = { confirm = null }) { Text("Cancel") } },
        )
    }
    if (showPaid) {
        var amount by remember { mutableStateOf(if (pending > 0) "%.0f".format(pending) else "") }
        var ns by remember { mutableStateOf("") }
        var autoDebit by remember { mutableStateOf(false) }
        var note by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showPaid = false },
            title = { Text("Mark case paid") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        androidx.compose.material3.Checkbox(checked = autoDebit, onCheckedChange = { autoDebit = it })
                        Text("Auto-debit / e-NACH (paid at ₹0, no cash)", fontSize = 13.sp)
                    }
                    if (!autoDebit) OutlinedTextField(value = amount, onValueChange = { v -> amount = v.filter { it.isDigit() || it == '.' } },
                        label = { Text("Amount received (blank = full pending)") }, singleLine = true,
                        keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(
                            keyboardType = androidx.compose.ui.text.input.KeyboardType.Decimal),
                        modifier = Modifier.fillMaxWidth())
                    if (isCreditCard) Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf("" to "Auto", "NORM" to "NORM", "STAB" to "STAB").forEach { (v, lbl) ->
                            FilterChip(selected = ns == v, onClick = { ns = v }, label = { Text(lbl) })
                        }
                    }
                    OutlinedTextField(value = note, onValueChange = { note = it.take(200) }, label = { Text("Note (optional)") },
                        modifier = Modifier.fillMaxWidth())
                }
            },
            confirmButton = {
                Button(onClick = {
                    showPaid = false
                    val amt = if (autoDebit) null else amount.toDoubleOrNull()
                    act("Marked paid.") { vm.repo.markPaid(caseId, amt, ns, autoDebit, note) }
                }) { Text("Mark paid") }
            },
            dismissButton = { TextButton(onClick = { showPaid = false }) { Text("Cancel") } },
        )
    }
}
