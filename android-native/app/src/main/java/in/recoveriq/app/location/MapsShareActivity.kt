package `in`.recoveriq.app.location

import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.unit.dp
import `in`.recoveriq.app.data.Api
import `in`.recoveriq.app.data.Session
import `in`.recoveriq.app.ui.theme.RecoverIQTheme
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Receives "Share" from Google Maps (place / dropped pin) and sets it as the pin of the address
 * the FOS was searching from a case (remembered when they tapped 🔍 Search in Maps).
 */
class MapsShareActivity : ComponentActivity() {

    companion object {
        private const val PREFS = "maps_pick"
        private const val MAX_AGE_MS = 3 * 60 * 60 * 1000L

        /** Called when the FOS taps 🔍 Search in Maps on a case address. */
        fun remember(ctx: Context, caseId: Int, slot: String, name: String?, slots: Int) {
            ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putInt("case", caseId).putString("slot", slot).putString("name", name ?: "Case #$caseId")
                .putInt("slots", slots).putLong("at", System.currentTimeMillis()).apply()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val text = listOfNotNull(intent?.getStringExtra(Intent.EXTRA_SUBJECT), intent?.getStringExtra(Intent.EXTRA_TEXT),
            intent?.dataString).joinToString("\n")
        val p = getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val fresh = System.currentTimeMillis() - p.getLong("at", 0L) < MAX_AGE_MS
        val caseId = if (fresh) p.getInt("case", 0) else 0
        val name = p.getString("name", "") ?: ""
        val slotCount = p.getInt("slots", 1).coerceIn(1, 3)
        setContent {
            RecoverIQTheme {
                val scope = rememberCoroutineScope()
                var slot by remember { mutableStateOf(p.getString("slot", "1") ?: "1") }
                var busy by remember { mutableStateOf(false) }
                var result by remember { mutableStateOf<String?>(null) }
                if (caseId == 0) {
                    AlertDialog(onDismissRequest = { finish() },
                        title = { Text("📍 Which case?") },
                        text = { Text("Open the case in RecoverIQ, tap 🔍 Search in Maps under the address, find the exact place, then Share → RecoverIQ.") },
                        confirmButton = { TextButton(onClick = { finish() }) { Text("OK") } })
                } else if (result != null) {
                    AlertDialog(onDismissRequest = { finish() }, title = { Text("📍 Pin") }, text = { Text(result!!) },
                        confirmButton = { TextButton(onClick = { finish() }) { Text("OK") } })
                } else {
                    AlertDialog(onDismissRequest = { if (!busy) finish() },
                        title = { Text("📍 Set this place as the pin?") },
                        text = {
                            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("$name — Navigate will take field officers here.", style = MaterialTheme.typography.bodyMedium)
                                if (slotCount > 1) Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    (1..slotCount).forEach { n ->
                                        FilterChip(selected = slot == "$n", onClick = { slot = "$n" }, label = { Text("Address $n") })
                                    }
                                }
                                Text("If the current pin already looked exact, your team lead approves the change.",
                                    style = MaterialTheme.typography.labelSmall)
                            }
                        },
                        confirmButton = {
                            TextButton(enabled = !busy, onClick = {
                                busy = true
                                scope.launch {
                                    result = withContext(Dispatchers.IO) {
                                        try {
                                            if (Api.token.isNullOrBlank()) Api.token = Session(applicationContext).token()
                                            val r = Api.service.pinFromMaps(caseId, mapOf("slot" to slot, "text" to text))
                                            p.edit().remove("case").apply()
                                            (r["message"] as? String) ?: "Saved."
                                        } catch (e: Exception) {
                                            val d = (e as? retrofit2.HttpException)?.response()?.errorBody()?.string()
                                                ?.let { Regex("\"detail\"\\s*:\\s*\"([^\"]+)\"").find(it)?.groupValues?.get(1) }
                                            d ?: "Couldn't save — check your signal and share again."
                                        }
                                    }
                                    busy = false
                                }
                            }) { Text(if (busy) "Saving…" else "Set pin") }
                        },
                        dismissButton = { TextButton(enabled = !busy, onClick = { finish() }) { Text("Cancel") } })
                }
            }
        }
    }
}
