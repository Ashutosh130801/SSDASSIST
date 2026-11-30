package `in`.recoveriq.app.location

import android.Manifest
import android.annotation.SuppressLint
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log
import androidx.core.content.ContextCompat
import com.google.android.gms.location.ActivityRecognition
import com.google.android.gms.location.ActivityRecognitionResult
import com.google.android.gms.location.DetectedActivity

/**
 * Phone motion sensors (Google Activity Recognition — accelerometer + gyroscope fused on the phone),
 * the way delivery / ride apps do it:
 *   • STILL      → GPS slows down and the position is held steady (no "drifting" dots while the
 *                  officer sits at a customer's house), saving battery;
 *   • ON FOOT    → a fix every ~5 s, snapped to walking paths;
 *   • VEHICLE / BICYCLE → a fix every ~2–3 s, snapped to roads.
 * Works without extra hardware; needs the "Physical activity" permission (asked with location).
 * If it's refused, tracking simply runs as before (speed-based).
 */
object Motion {
    private const val TAG = "RQMotion"
    @Volatile var activity: String = "unknown"      // still / walking / running / cycling / vehicle / unknown
        private set
    @Volatile var since: Long = 0L
        private set
    @Volatile var listener: ((String) -> Unit)? = null

    fun granted(ctx: Context): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.Q ||
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.ACTIVITY_RECOGNITION) == PackageManager.PERMISSION_GRANTED

    private fun pending(ctx: Context): PendingIntent {
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or
            (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0)
        return PendingIntent.getBroadcast(ctx, 7301, Intent(ctx, MotionReceiver::class.java), flags)
    }

    @SuppressLint("MissingPermission")
    fun start(ctx: Context) {
        if (!granted(ctx)) { Log.i(TAG, "activity permission not granted — speed-based tracking only"); return }
        try {
            ActivityRecognition.getClient(ctx).requestActivityUpdates(8_000L, pending(ctx))
                .addOnSuccessListener { Log.i(TAG, "activity updates on") }
                .addOnFailureListener { Log.w(TAG, "activity updates failed: ${it.message}") }
        } catch (e: Exception) { Log.w(TAG, "activity updates unavailable: ${e.message}") }
    }

    @SuppressLint("MissingPermission")
    fun stop(ctx: Context) {
        try { if (granted(ctx)) ActivityRecognition.getClient(ctx).removeActivityUpdates(pending(ctx)) } catch (e: Exception) { }
    }

    internal fun update(type: Int, confidence: Int) {
        val a = when (type) {
            DetectedActivity.STILL -> "still"
            DetectedActivity.WALKING, DetectedActivity.ON_FOOT -> "walking"
            DetectedActivity.RUNNING -> "running"
            DetectedActivity.ON_BICYCLE -> "cycling"
            DetectedActivity.IN_VEHICLE -> "vehicle"
            else -> return                     // TILTING / UNKNOWN: keep the last known activity
        }
        if (confidence < 60) return            // not sure → don't flip modes on noise
        if (a != activity) {
            activity = a; since = System.currentTimeMillis()
            Log.i(TAG, "activity → $a ($confidence%)")
            listener?.invoke(a)
        }
    }
}

class MotionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (!ActivityRecognitionResult.hasResult(intent)) return
        val r = ActivityRecognitionResult.extractResult(intent) ?: return
        val best = r.mostProbableActivity
        Motion.update(best.type, best.confidence)
    }
}
