package `in`.recoveriq.app.location

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.util.Log
import androidx.core.app.NotificationCompat
import com.google.android.gms.location.FusedLocationProviderClient
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import `in`.recoveriq.app.MainActivity
import `in`.recoveriq.app.R
import `in`.recoveriq.app.data.Api
import `in`.recoveriq.app.data.AuthEvents
import `in`.recoveriq.app.data.PingBatch
import `in`.recoveriq.app.data.PingCreate
import `in`.recoveriq.app.data.Repository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.launch

/**
 * Always-on foreground location service.
 *
 * This is the piece that makes tracking survive the app being backgrounded or the phone
 * locked — a native foreground service with foregroundServiceType=location, unlike the
 * old WebView bridge. It posts each fix to /api/tracking/ping over the shared authed
 * OkHttp client (JWT + cert pinning). START_STICKY + BootReceiver keep it alive.
 */
class LocationService : Service() {

    companion object {
        private const val TAG = "RQTrack"
        const val CHANNEL_ID = "recoveriq_location"
        const val NOTIF_ID = 1001

        const val ACTION_START = "in.recoveriq.app.action.START_TRACKING"
        const val ACTION_STOP = "in.recoveriq.app.action.STOP_TRACKING"

        /** Update cadence. Baseline (e.g. standing still) a fix about every 20s — enough to stay
         *  "live" (presence window is 3 min) without writing a LocationPing row every few seconds
         *  per officer, which hammered the DB's single writer. While MOVING the provider may still
         *  deliver as fast as every 3s, so route tracking stays real-time. */
        private const val INTERVAL_MS = 10_000L
        private const val FASTEST_MS = 2_000L
        /** Fixes worse than this (indoors, cold start, multipath) are not used for the route. */
        private const val MAX_ACCURACY_M = 60f
        private const val BATCH = 200

        private val ISO = java.text.SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", java.util.Locale.US)
            .apply { timeZone = java.util.TimeZone.getTimeZone("UTC") }
        fun iso(ms: Long): String = synchronized(ISO) { ISO.format(java.util.Date(ms)) }
    }

    private lateinit var client: FusedLocationProviderClient
    private lateinit var repo: Repository
    private lateinit var queue: PingQueue
    private val flushing = java.util.concurrent.atomic.AtomicBoolean(false)
    private var lastGoodMs = 0L
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    @Volatile private var stopping = false

    private val callback = object : LocationCallback() {
        override fun onLocationResult(result: LocationResult) {
            // Every fix in the batch (the provider can deliver several at once), oldest first.
            val locs = result.locations.ifEmpty { listOfNotNull(result.lastLocation) }
            if (locs.isEmpty()) { Log.w(TAG, "location result had no location"); return }
            for (loc in locs) {
                val acc = if (loc.hasAccuracy()) loc.accuracy else 999f
                // Skip poor fixes, but never go silent for more than a minute (keeps "live" status).
                val now = System.currentTimeMillis()
                if (acc > MAX_ACCURACY_M && now - lastGoodMs < 60_000L) {
                    Log.i(TAG, "skip low-accuracy fix acc=$acc"); continue
                }
                if (acc <= MAX_ACCURACY_M) lastGoodMs = now
                var use = loc
                if (Motion.activity == "still") {
                    val a0 = anchor
                    when {
                        a0 == null -> anchor = loc
                        loc.distanceTo(a0) > 60f -> anchor = loc            // really moved (sensor lagging) → follow
                        else -> {                                           // drift → keep the pinned spot,
                            if (loc.hasAccuracy() && a0.hasAccuracy() && loc.accuracy < a0.accuracy) anchor = loc
                            use = anchor!!                                  //   refined if a sharper fix arrives
                        }
                    }
                }
                Log.i(TAG, "fix ${use.latitude},${use.longitude} acc=$acc act=${Motion.activity}")
                runCatching { PlanArrival.onFix(applicationContext, use.latitude, use.longitude) }   // 🗺️ at a planned stop?
                postLocation(use.latitude, use.longitude, if (use.hasAccuracy()) use.accuracy.toDouble() else null,
                    if (loc.hasSpeed()) loc.speed.toDouble() else null,
                    if (loc.time > 0) loc.time else now)
            }
        }
    }

    override fun onCreate() {
        super.onCreate()
        client = LocationServices.getFusedLocationProviderClient(this)
        repo = Repository(applicationContext)
        queue = PingQueue(applicationContext)
        createChannel()
        // ⏰ While on duty: ask the server every 5 min whether to ring (no visit in the last hour,
        // or still not checked in). The server decides; this only rings and repeats every 15 min.
        scope.launch {
            kotlinx.coroutines.delay(60_000L)
            while (!stopping) {
                runCatching { FieldAlarm.check(applicationContext) }
                runCatching { PhoneGeocode.runDaily(applicationContext) }   // 📍 once a day: improve weak pins
                runCatching { PlanArrival.refreshIfStale() }                 // 🗺️ today's plan stops for arrival prompts
                kotlinx.coroutines.delay(5 * 60_000L)
            }
        }
        // Stop tracking the moment the session ends (logout OR a 401 token-expiry, which the
        // network interceptor broadcasts). Without this the GPS + 20s pings keep running with a
        // dead token — wasting the officer's battery and spamming 401s. When logged out, nothing
        // should touch the location radio until they sign in again (which restarts this service).
        scope.launch {
            AuthEvents.forceLogout.collect {
                if (!stopping) {
                    stopping = true
                    Log.i(TAG, "auth ended (logout/401) — stopping location tracking to save battery")
                    stopSelf()
                }
            }
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            Log.i(TAG, "onStartCommand: STOP")
            stopSelf()
            return START_NOT_STICKY
        }

        Log.i(TAG, "onStartCommand: START")
        startAsForeground()

        // Make sure the shared token cache is hydrated even after a cold process restart.
        scope.launch { repo.bootstrapToken() }
        Motion.listener = { act ->
            // Mode changed (e.g. stopped at a house / got on the bike) → re-tune the GPS on the main thread.
            if (!stopping && cadence(act) != cadence(currentAct)) android.os.Handler(mainLooper).post { requestUpdates() }
            if (act != "still") anchor = null
        }
        Motion.start(applicationContext)
        requestUpdates()
        return START_STICKY
    }

    private fun startAsForeground() {
        val notif = buildNotification()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
        } else {
            startForeground(NOTIF_ID, notif)
        }
    }

    /** GPS cadence by what the phone's motion sensors say the officer is doing. */
    private fun cadence(act: String): Pair<Long, Long> = when (act) {
        "vehicle", "cycling" -> 3_000L to 1_000L      // two-wheeler / car: fast, like ride apps
        "walking", "running" -> 5_000L to 2_000L
        "still" -> 30_000L to 15_000L                 // sitting with a customer: slow down, hold position
        else -> INTERVAL_MS to FASTEST_MS
    }

    private var currentAct = "unknown"
    // Position hold while STILL: GPS "wanders" 10–50 m indoors; delivery apps pin the dot instead.
    private var anchor: android.location.Location? = null

    private fun requestUpdates() {
        val (interval, fastest) = cadence(Motion.activity)
        currentAct = Motion.activity
        val request = LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, interval)
            .setMinUpdateIntervalMillis(fastest)
            .setWaitForAccurateLocation(false)
            .build()
        try {
            client.removeLocationUpdates(callback)
            client.requestLocationUpdates(request, callback, mainLooper)
            Log.i(TAG, "requested location updates OK")
        } catch (e: SecurityException) {
            Log.e(TAG, "NO LOCATION PERMISSION — cannot start updates", e)
            stopSelf()
        }
    }

    private fun postLocation(lat: Double, lng: Double, acc: Double?, speed: Double?, atMs: Long) {
        if (stopping) return                     // session ended — don't touch the network/GPS
        val at = iso(atMs)
        val act = Motion.activity.takeIf { it != "unknown" }
        scope.launch {
            try {
                if (Api.token.isNullOrBlank()) repo.bootstrapToken()
                if (Api.token.isNullOrBlank()) {
                    // Not signed in yet (cold start) — keep the fix, send it once we are.
                    queue.add(PingQueue.Fix(lat, lng, acc, speed, at, act))
                    Log.w(TAG, "no token yet — fix buffered"); return@launch
                }
                // Tag every ping with this device's id so the server only tracks the device the
                // officer checked in from today (other signed-in devices are ignored).
                val devId = try { repo.deviceId() } catch (e: Exception) { null }
                Api.service.ping(PingCreate(latitude = lat, longitude = lng, accuracy = acc, speed = speed,
                    deviceId = devId, recordedAt = at, activity = act))
                Log.i(TAG, "POST ping OK")
                flushQueue(devId)                // back online → upload everything collected offline
            } catch (e: retrofit2.HttpException) {
                // 5xx = server busy/restarting → keep the fix; 4xx = rejected for good → drop it.
                if (e.code() >= 500) queue.add(PingQueue.Fix(lat, lng, acc, speed, at, act))
                Log.e(TAG, "POST ping HTTP ${e.code()}")
            } catch (e: Exception) {
                // No internet / timeout: the GPS still works offline — store the fix on the phone.
                queue.add(PingQueue.Fix(lat, lng, acc, speed, at, act))
                Log.w(TAG, "offline — fix buffered (${queue.size()} waiting): ${e.message}")
            }
        }
    }

    /** Upload fixes collected while offline, oldest first, in batches. One flush at a time. */
    private suspend fun flushQueue(devId: String?) {
        if (!flushing.compareAndSet(false, true)) return
        try {
            var guard = 0
            while (queue.size() > 0 && guard++ < 50 && !stopping) {
                val chunk = queue.peek(BATCH)
                if (chunk.isEmpty()) break
                Api.service.pingBatch(PingBatch(
                    pings = chunk.map { PingCreate(latitude = it.lat, longitude = it.lng, accuracy = it.acc,
                        speed = it.speed, deviceId = devId, recordedAt = it.at, activity = it.act) },
                    deviceId = devId, sentAt = iso(System.currentTimeMillis())))
                queue.drop(chunk.size)
                Log.i(TAG, "uploaded ${chunk.size} offline fixes (${queue.size()} left)")
            }
        } catch (e: retrofit2.HttpException) {
            if (e.code() in 400..499 && e.code() != 401) {   // permanently rejected batch → don't retry forever
                queue.drop(minOf(BATCH, queue.size()))
            }
            Log.e(TAG, "offline upload HTTP ${e.code()}")
        } catch (e: Exception) {
            Log.w(TAG, "offline upload paused: ${e.message}")
        } finally {
            flushing.set(false)
        }
    }

    private fun buildNotification(): Notification {
        val open = PendingIntent.getActivity(
            this, 0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle(getString(R.string.tracking_notification_title))
            .setContentText(getString(R.string.tracking_notification_text))
            .setSmallIcon(R.drawable.ic_stat_location)
            .setOngoing(true)
            .setContentIntent(open)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val ch = NotificationChannel(
                CHANNEL_ID,
                getString(R.string.tracking_channel_name),
                NotificationManager.IMPORTANCE_LOW
            )
            ch.setShowBadge(false)
            getSystemService(NotificationManager::class.java).createNotificationChannel(ch)
        }
    }

    override fun onDestroy() {
        Log.i(TAG, "onDestroy — removing updates")
        client.removeLocationUpdates(callback)
        Motion.listener = null
        Motion.stop(applicationContext)
        scope.cancel()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
