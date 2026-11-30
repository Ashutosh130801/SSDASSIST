package `in`.recoveriq.app.location

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

/**
 * GPS fixes taken while the phone had no internet. Stored on the phone (survives app restarts and
 * reboots) and uploaded in batches as soon as a ping gets through again, each with the time it was
 * actually taken — so the day's route has no hole and every point shows its real time.
 */
class PingQueue(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("riq_ping_queue", Context.MODE_PRIVATE)
    private val lock = Any()

    companion object {
        private const val KEY = "q"
        private const val MAX = 6000            // ≈ 16 hours at a fix every 10 s — oldest dropped beyond that
    }

    data class Fix(val lat: Double, val lng: Double, val acc: Double?, val speed: Double?, val at: String, val act: String? = null)

    private fun load(): JSONArray = try { JSONArray(prefs.getString(KEY, "[]")) } catch (e: Exception) { JSONArray() }

    fun add(f: Fix) = synchronized(lock) {
        val a = load()
        a.put(JSONObject().apply {
            put("lat", f.lat); put("lng", f.lng); put("at", f.at)
            f.acc?.let { put("acc", it) }; f.speed?.let { put("spd", it) }; f.act?.let { put("act", it) }
        })
        val trimmed = if (a.length() > MAX) JSONArray().also { n -> for (i in a.length() - MAX until a.length()) n.put(a.get(i)) } else a
        prefs.edit().putString(KEY, trimmed.toString()).apply()
    }

    fun size(): Int = synchronized(lock) { load().length() }

    /** Oldest [n] fixes (not removed — call [drop] after the server confirms). */
    fun peek(n: Int): List<Fix> = synchronized(lock) {
        val a = load(); val out = ArrayList<Fix>()
        for (i in 0 until minOf(n, a.length())) {
            val o = a.getJSONObject(i)
            out.add(Fix(o.getDouble("lat"), o.getDouble("lng"),
                if (o.has("acc")) o.getDouble("acc") else null,
                if (o.has("spd")) o.getDouble("spd") else null, o.getString("at"),
                if (o.has("act")) o.getString("act") else null))
        }
        out
    }

    fun drop(n: Int) = synchronized(lock) {
        val a = load(); val rest = JSONArray()
        for (i in n until a.length()) rest.put(a.get(i))
        prefs.edit().putString(KEY, rest.toString()).apply()
    }
}
