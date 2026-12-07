package `in`.recoveriq.app.location

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.Build
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import `in`.recoveriq.app.data.Api
import `in`.recoveriq.app.data.Session
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import java.util.Calendar
import java.util.TimeZone

/**
 * ⏰ Field discipline alarm for FOS.
 *
 *  - A local alarm fires every day at 08:00 IST (works with the app closed — the server can't
 *    reach a phone whose app isn't connected). It asks the server whether to ring.
 *  - While ringing conditions hold it re-checks every 15 min (the server's repeat_minutes).
 *  - The location service (running while on duty) also checks every 5 min, which is what
 *    catches the "no visit in the last hour" case during the day.
 * The server decides (Sundays, approved leave, shift hours, last visit) — the phone only rings.
 */
object FieldAlarm {
    private const val TAG = "RQAlarm"
    const val CHANNEL_ID = "recoveriq_field_alarm"
    const val NOTIF_ID = 8008
    const val ACTION_MORNING = "in.recoveriq.app.FIELD_ALARM_MORNING"
    const val ACTION_RECHECK = "in.recoveriq.app.FIELD_ALARM_RECHECK"
    private const val PREFS = "field_alarm"
    private val IST: TimeZone = TimeZone.getTimeZone("Asia/Kolkata")

    // ── scheduling ─────────────────────────────────────────────────────────────────────────────
    private fun pending(ctx: Context, action: String, code: Int): PendingIntent =
        PendingIntent.getBroadcast(ctx, code, Intent(ctx, FieldAlarmReceiver::class.java).setAction(action),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

    private fun setExact(ctx: Context, atMs: Long, pi: PendingIntent) {
        val am = ctx.getSystemService(AlarmManager::class.java) ?: return
        val exactOk = Build.VERSION.SDK_INT < Build.VERSION_CODES.S || am.canScheduleExactAlarms()
        try {
            if (exactOk) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMs, pi)
            else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMs, pi)     // may be a few minutes late
        } catch (e: SecurityException) {
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMs, pi)
        }
    }

    /** Next 08:00 IST (today if still ahead, else tomorrow). Safe to call repeatedly. */
    fun scheduleMorning(ctx: Context) {
        val c = Calendar.getInstance(IST).apply {
            set(Calendar.HOUR_OF_DAY, 8); set(Calendar.MINUTE, 0); set(Calendar.SECOND, 5); set(Calendar.MILLISECOND, 0)
        }
        if (c.timeInMillis <= System.currentTimeMillis()) c.add(Calendar.DAY_OF_YEAR, 1)
        setExact(ctx, c.timeInMillis, pending(ctx, ACTION_MORNING, 801))
        Log.i(TAG, "morning alarm set for ${c.time}")
    }

    fun scheduleRecheck(ctx: Context, minutes: Int) {
        setExact(ctx, System.currentTimeMillis() + minutes.coerceAtLeast(5) * 60_000L, pending(ctx, ACTION_RECHECK, 802))
    }

    fun cancelAll(ctx: Context) {
        val am = ctx.getSystemService(AlarmManager::class.java) ?: return
        am.cancel(pending(ctx, ACTION_MORNING, 801)); am.cancel(pending(ctx, ACTION_RECHECK, 802))
        NotificationManagerCompat.from(ctx).cancel(NOTIF_ID)
    }

    // ── check with the server and ring if needed ────────────────────────────────────────────────
    /**
     * @param force ring even if we rang for the same alert recently (used by the scheduled alarms).
     * @return true when an alarm condition is active (caller may schedule a re-check).
     */
    suspend fun check(ctx: Context, force: Boolean = false): Boolean {
        val session = Session(ctx.applicationContext)
        val user = session.user() ?: return false
        if (!user.isFieldAgent) return false
        if (Api.token.isNullOrBlank()) Api.token = session.token()
        if (Api.token.isNullOrBlank()) return false
        val st = try { Api.service.fieldStatus() } catch (e: Exception) {
            Log.w(TAG, "status check failed: ${e.message}"); return false
        }
        val al = st.alarm
        if (!st.applies || al == null) {
            NotificationManagerCompat.from(ctx).cancel(NOTIF_ID)
            return false
        }
        val prefs = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val lastRef = prefs.getString("ref", null)
        val lastMs = prefs.getLong("at", 0L)
        val repeatMs = st.repeatMinutes.coerceAtLeast(5) * 60_000L - 30_000L
        if (force || lastRef != al.ref || System.currentTimeMillis() - lastMs >= repeatMs) {
            ring(ctx, al.title, al.body)
            prefs.edit().putString("ref", al.ref).putLong("at", System.currentTimeMillis()).apply()
        }
        return true
    }

    private fun ensureChannel(ctx: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val nm = ctx.getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL_ID) != null) return
        val ch = NotificationChannel(CHANNEL_ID, "Field alarms", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "Rings when you haven't checked in by 8:00 or haven't logged a visit for an hour"
            setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM),
                AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
            enableVibration(true)
            vibrationPattern = longArrayOf(0, 800, 400, 800, 400, 800)
            setBypassDnd(true)
            lockscreenVisibility = android.app.Notification.VISIBILITY_PUBLIC
        }
        nm.createNotificationChannel(ch)
    }

    /** Alarm sound + vibration for ~20 s, and a full-screen pop-up the agent must acknowledge. */
    fun ring(ctx: Context, title: String, body: String) {
        ensureChannel(ctx)
        val full = Intent(ctx, FieldAlarmActivity::class.java)
            .putExtra("title", title).putExtra("body", body)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        val fullPi = PendingIntent.getActivity(ctx, 803, full, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val b = NotificationCompat.Builder(ctx, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_MAX)
            .setCategory(NotificationCompat.CATEGORY_ALARM)
            .setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM), android.media.AudioManager.STREAM_ALARM)
            .setVibrate(longArrayOf(0, 800, 400, 800, 400, 800))
            .setContentIntent(fullPi)
            .setAutoCancel(true)
            .setTimeoutAfter(20_000L)
        val canFull = Build.VERSION.SDK_INT < 34 ||
            ctx.getSystemService(NotificationManager::class.java).canUseFullScreenIntent()
        if (canFull) b.setFullScreenIntent(fullPi, true)
        val n = b.build().apply { flags = flags or android.app.Notification.FLAG_INSISTENT }
        try {
            NotificationManagerCompat.from(ctx).notify(NOTIF_ID, n)
        } catch (_: SecurityException) { /* notifications not allowed */ }
        // If the app is in front, show the pop-up right away as well.
        if (!canFull) runCatching { ctx.startActivity(full) }
    }
}

/** Fires at 08:00 and on each 15-min re-check. */
class FieldAlarmReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val action = intent?.action ?: return
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                if (action == FieldAlarm.ACTION_MORNING) FieldAlarm.scheduleMorning(context)   // tomorrow's
                val active = FieldAlarm.check(context, force = true)
                if (active) FieldAlarm.scheduleRecheck(context, 15)
            } catch (e: Exception) {
                Log.w("RQAlarm", "receiver failed: ${e.message}")
            } finally {
                pending.finish()
            }
        }
    }
}
