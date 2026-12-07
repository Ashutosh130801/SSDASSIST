package `in`.recoveriq.app.ui.detail

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import `in`.recoveriq.app.ui.common.DatePickerField
import `in`.recoveriq.app.ui.theme.Bad
import `in`.recoveriq.app.ui.theme.MutedDim
import kotlinx.coroutines.launch

/** key, label, needs (phone / address / ref / null) — same list as the server (routers/work_log.py). */
internal val WORK_KINDS = listOf(
    Triple("trace_phone", "📞 New number traced", "phone"),
    Triple("trace_address", "📍 New address traced", "address"),
    Triple("reference", "👥 Reference / relative contacted", "ref"),
    Triple("neighbour", "🏘️ Neighbour / locality enquiry", null),
    Triple("employer", "🏢 Employer / office enquiry", null),
    Triple("trace_fail", "🔎 Trace attempt — not found", null),
    Triple("customer_info", "ℹ️ Customer situation update", null),
    Triple("message", "💬 WhatsApp / SMS sent", null),
    Triple("followup", "📅 Follow-up planned", null),
    Triple("needs_help", "🆘 Needs TL / legal help", null),
    Triple("other", "📝 Other work", null),
)
private val NEXT = listOf("call" to "Call", "visit" to "Visit", "message" to "Message", "legal" to "Legal", "none" to "No action")

/**
 * 📝 Work update — what the agent did on the case between calls & visits. A traced number /
 * address is written onto the case (everyone sees it) and the people on the case are alerted.
 * [onSave] returns null on success, or the reason it failed (dialog stays open, entry kept).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun WorkLogDialog(onDismiss: () -> Unit, onSave: suspend (Map<String, Any?>) -> String?) {
    var kind by remember { mutableStateOf<String?>(null) }
    var remark by remember { mutableStateOf("") }
    var phone by remember { mutableStateOf("") }
    var address by remember { mutableStateOf("") }
    var refName by remember { mutableStateOf("") }
    var refRel by remember { mutableStateOf("") }
    var refPhone by remember { mutableStateOf("") }
    var next by remember { mutableStateOf<String?>(null) }
    var nextDate by remember { mutableStateOf("") }
    var err by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val needs = WORK_KINDS.firstOrNull { it.first == kind }?.third

    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text("📝 Work update") },
        text = {
            Column(Modifier.heightIn(max = 520.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("What did you do on this case? Record every step between calls and visits.",
                    style = MaterialTheme.typography.labelSmall, color = MutedDim)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    WORK_KINDS.forEach { (k, label, _) ->
                        FilterChip(selected = kind == k, onClick = { kind = k; err = null }, label = { Text(label) })
                    }
                }
                if (kind != null) {
                    if (needs == "phone" || needs == null || needs == "ref") OutlinedTextField(
                        value = phone, onValueChange = { phone = it.filter { c -> c.isDigit() || c == '+' || c == ' ' } },
                        label = { Text(if (needs == "phone") "New number traced *" else "New number (if found)") },
                        singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                        modifier = Modifier.fillMaxWidth())
                    if (needs == "address" || needs == null) OutlinedTextField(
                        value = address, onValueChange = { address = it },
                        label = { Text(if (needs == "address") "New address traced *" else "New address (if found)") },
                        minLines = if (needs == "address") 2 else 1, modifier = Modifier.fillMaxWidth())
                    if (needs == "ref") {
                        OutlinedTextField(value = refName, onValueChange = { refName = it }, label = { Text("Reference name") },
                            singleLine = true, modifier = Modifier.fillMaxWidth())
                        OutlinedTextField(value = refRel, onValueChange = { refRel = it }, label = { Text("Relation (brother, friend…)") },
                            singleLine = true, modifier = Modifier.fillMaxWidth())
                        OutlinedTextField(value = refPhone, onValueChange = { refPhone = it.filter { c -> c.isDigit() || c == '+' } },
                            label = { Text("Reference phone") }, singleLine = true,
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone), modifier = Modifier.fillMaxWidth())
                    }
                    OutlinedTextField(value = remark, onValueChange = { remark = it },
                        label = { Text(if (needs == null) "Remark *" else "Remark") }, minLines = 2,
                        placeholder = { Text("What did you do / learn? Who did you speak to?") },
                        modifier = Modifier.fillMaxWidth())
                    Text("Next step", style = MaterialTheme.typography.labelSmall, color = MutedDim)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        NEXT.forEach { (k, l) -> FilterChip(selected = next == k, onClick = { next = if (next == k) null else k }, label = { Text(l) }) }
                    }
                    DatePickerField("Next-step date", nextDate) { nextDate = it }
                }
                err?.let { Text(it, color = Bad, style = MaterialTheme.typography.bodySmall) }
            }
        },
        confirmButton = {
            TextButton(enabled = kind != null && !busy, onClick = {
                busy = true; err = null
                scope.launch {
                    val body = mapOf(
                        "kind" to kind, "remark" to remark.trim(),
                        "new_phone" to phone.trim().ifBlank { null }, "new_address" to address.trim().ifBlank { null },
                        "ref_name" to refName.trim().ifBlank { null }, "ref_relation" to refRel.trim().ifBlank { null },
                        "ref_phone" to refPhone.trim().ifBlank { null },
                        "next_action" to next, "next_action_date" to nextDate.ifBlank { null },
                    )
                    val res = onSave(body)
                    busy = false
                    if (res == null) onDismiss() else err = res
                }
            }) { Text(if (busy) "Saving…" else "Save") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("Cancel") } },
    )
}
