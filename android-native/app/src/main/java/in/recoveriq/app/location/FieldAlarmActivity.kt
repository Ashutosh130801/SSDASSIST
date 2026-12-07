package `in`.recoveriq.app.location

import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.app.NotificationManagerCompat
import `in`.recoveriq.app.MainActivity
import `in`.recoveriq.app.ui.theme.RecoverIQTheme

/** Full-screen "⏰" pop-up shown over the lock screen when a field alarm rings. */
class FieldAlarmActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
            setShowWhenLocked(true); setTurnScreenOn(true)
        } else {
            @Suppress("DEPRECATION")
            window.addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON)
        }
        val title = intent.getStringExtra("title") ?: "⏰ RecoverIQ"
        val body = intent.getStringExtra("body") ?: ""
        setContent {
            RecoverIQTheme {
                Surface(color = Color(0xFF0F2A4A), modifier = Modifier.fillMaxSize()) {
                    Box(contentAlignment = Alignment.Center, modifier = Modifier.fillMaxSize().padding(28.dp)) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(18.dp)) {
                            Text("⏰", fontSize = 64.sp)
                            Text(title, color = Color.White, fontSize = 24.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
                            Text(body, color = Color(0xFFD6E4F5), style = MaterialTheme.typography.bodyLarge, textAlign = TextAlign.Center)
                            Text("Your team lead has been informed.", color = Color(0xFF9FB6D3),
                                style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Center)
                            Button(onClick = { stop(); openApp() }, modifier = Modifier.fillMaxWidth()) { Text("Open RecoverIQ") }
                            OutlinedButton(onClick = { stop(); finish() }, modifier = Modifier.fillMaxWidth()) {
                                Text("OK", color = Color.White)
                            }
                        }
                    }
                }
            }
        }
    }

    private fun stop() = NotificationManagerCompat.from(this).cancel(FieldAlarm.NOTIF_ID)

    private fun openApp() {
        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP))
        finish()
    }
}
