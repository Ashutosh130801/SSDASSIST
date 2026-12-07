package `in`.recoveriq.app.location

import android.content.Context
import `in`.recoveriq.app.Notifier
import `in`.recoveriq.app.data.Api
import `in`.recoveriq.app.data.PlanStop

/**
 * 🗺️ "You're at Ravi Kumar — log the visit?" When a GPS fix lands within ~150 m of a pending stop of
 * today's route plan, post one reminder per stop per day. The plan is refreshed every 10 minutes.
 */
object PlanArrival {
    private const val RADIUS_M = 150f
    private var stops: List<PlanStop> = emptyList()
    private var fetchedAt = 0L
    private var day = ""
    private val notified = HashSet<Int>()

    suspend fun refreshIfStale() {
        if (System.currentTimeMillis() - fetchedAt < 10 * 60_000L) return
        fetchedAt = System.currentTimeMillis()
        val p = runCatching { Api.service.routePlan() }.getOrNull() ?: return
        if (p.day != day) { day = p.day; notified.clear() }
        stops = p.stops.filter { it.status == "pending" && it.lat != null && it.lng != null && !it.rough }
    }

    fun onFix(ctx: Context, lat: Double, lng: Double) {
        val res = FloatArray(1)
        for (s in stops) {
            if (s.stopId in notified) continue
            android.location.Location.distanceBetween(lat, lng, s.lat!!, s.lng!!, res)
            if (res[0] <= RADIUS_M) {
                notified += s.stopId
                Notifier.show(ctx, 7000 + s.stopId, "📍 You're at ${s.customer ?: "stop #${s.seq}"}",
                    "Stop #${s.seq} of today's plan. Open the case in RecoverIQ and log the visit.")
                break
            }
        }
    }
}
