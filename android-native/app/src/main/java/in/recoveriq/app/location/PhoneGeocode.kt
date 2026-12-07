package `in`.recoveriq.app.location

import android.content.Context
import android.location.Address
import android.location.Geocoder
import android.util.Log
import `in`.recoveriq.app.data.Api
import `in`.recoveriq.app.data.Session
import kotlinx.coroutines.delay
import java.util.Locale

/**
 * 📍 Once a day (while on duty) look up the FOS's own weak / missing pins with the phone's built-in
 * geocoder (Google data on most Android phones, no API cost) and send the results to the server,
 * which keeps a result only if it is MORE precise and in the same pincode.
 */
object PhoneGeocode {
    private const val TAG = "RQGeo"
    private const val PREFS = "phone_geocode"

    private fun precisionOf(a: Address): String = when {
        !a.thoroughfare.isNullOrBlank() -> "street"
        !a.subLocality.isNullOrBlank() -> "locality"
        !a.postalCode.isNullOrBlank() && a.locality.isNullOrBlank() -> "pincode"
        !a.locality.isNullOrBlank() -> "city"
        else -> "city"
    }

    @Suppress("DEPRECATION")
    suspend fun runDaily(ctx: Context) {
        val prefs = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val today = java.text.SimpleDateFormat("yyyy-MM-dd", Locale.US).format(java.util.Date())
        if (prefs.getString("day", null) == today) return
        if (!Geocoder.isPresent()) { prefs.edit().putString("day", today).apply(); return }
        val session = Session(ctx.applicationContext)
        if (session.user()?.isFieldAgent != true) return
        if (Api.token.isNullOrBlank()) Api.token = session.token()
        val cands = try { Api.service.pinCandidates().items } catch (e: Exception) {
            Log.w(TAG, "candidates failed: ${e.message}"); return
        }
        val geocoder = Geocoder(ctx, Locale("en", "IN"))
        val results = mutableListOf<Map<String, Any?>>()
        for (c in cands) {
            val q = listOfNotNull(c.address?.takeIf { it.isNotBlank() }, c.pincode?.takeIf { it.isNotBlank() }, "India").joinToString(", ")
            val a = try { geocoder.getFromLocationName(q, 1)?.firstOrNull() } catch (e: Exception) { null }
            results += if (a != null && a.hasLatitude() && a.hasLongitude())
                mapOf("case_id" to c.caseId, "slot" to c.slot, "lat" to a.latitude, "lng" to a.longitude,
                      "precision" to precisionOf(a), "postal" to a.postalCode)
            else mapOf("case_id" to c.caseId, "slot" to c.slot, "lat" to null, "lng" to null)
            delay(1200)                                   // be gentle with the phone's geocoder
        }
        if (results.isNotEmpty()) {
            try {
                val r = Api.service.pinSuggest(mapOf("items" to results))
                Log.i(TAG, "phone geocode: sent ${results.size}, applied ${r["applied"]}")
            } catch (e: Exception) { Log.w(TAG, "suggest failed: ${e.message}"); return }
        }
        prefs.edit().putString("day", today).apply()
    }
}
