package `in`.recoveriq.app.ui.fos

import android.annotation.SuppressLint
import android.content.Context
import android.os.Looper
import android.speech.tts.TextToSpeech
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import com.google.android.gms.maps.model.LatLng
import `in`.recoveriq.app.data.Api
import `in`.recoveriq.app.data.PlanStop
import `in`.recoveriq.app.data.RouteResp
import `in`.recoveriq.app.ui.common.Actions
import `in`.recoveriq.app.ui.common.GoogleNavMap
import `in`.recoveriq.app.ui.common.useGoogleMaps
import `in`.recoveriq.app.ui.theme.BrandBlue
import `in`.recoveriq.app.ui.theme.Good
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.osmdroid.config.Configuration
import org.osmdroid.tileprovider.tilesource.TileSourceFactory
import org.osmdroid.util.GeoPoint
import org.osmdroid.views.MapView
import org.osmdroid.views.overlay.Marker
import org.osmdroid.views.overlay.Polyline
import java.util.Locale

private fun dist(a: Double, b: Double, c: Double, d: Double): Float {
    val r = FloatArray(1); android.location.Location.distanceBetween(a, b, c, d, r); return r[0]
}

private fun fmtDist(m: Double): String = if (m >= 1000) String.format("%.1f km", m / 1000) else "${(m / 10).toInt() * 10} m"

/** Shortest distance (m) from a point to the route polyline (approximate, vertex-based). */
private fun offRoute(lat: Double, lng: Double, route: List<LatLng>): Float =
    route.minOfOrNull { dist(lat, lng, it.latitude, it.longitude) } ?: 0f

/**
 * 🧭 Full-screen in-app navigation to a stop: road route (self-hosted OSRM — or a straight line when it
 * isn't set up), live position, distance/ETA, spoken turn instructions, re-route when off track, and
 * an "arrived" step. Supervisors see "heading to" on the live Field Tracking map.
 */
@SuppressLint("MissingPermission")
@Composable
fun InAppNavScreen(stop: PlanStop, onClose: () -> Unit, onOpenCase: (Int) -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val dest = LatLng(stop.lat ?: 0.0, stop.lng ?: 0.0)
    var me by remember { mutableStateOf<LatLng?>(null) }
    var route by remember { mutableStateOf<RouteResp?>(null) }
    var stepIdx by remember { mutableStateOf(0) }
    var follow by remember { mutableStateOf(true) }
    var arrived by remember { mutableStateOf(false) }
    var lastRouteAt by remember { mutableStateOf(0L) }
    var lastSpoken by remember { mutableStateOf(-1) }
    var muted by remember { mutableStateOf(false) }

    val tts = remember { arrayOfNulls<TextToSpeech>(1) }
    DisposableEffect(Unit) {
        tts[0] = TextToSpeech(ctx) { ok -> if (ok == TextToSpeech.SUCCESS) tts[0]?.language = Locale("en", "IN") }
        onDispose { tts[0]?.stop(); tts[0]?.shutdown() }
    }
    fun say(t: String) { if (!muted) tts[0]?.speak(t, TextToSpeech.QUEUE_FLUSH, null, "nav") }

    suspend fun fetchRoute(from: LatLng) {
        lastRouteAt = System.currentTimeMillis()
        val r = runCatching { Api.service.roadRoute(from.latitude, from.longitude, stop.caseId) }.getOrNull() ?: return
        route = r; stepIdx = 0; lastSpoken = -1
        runCatching {
            Api.service.routeHeading(mapOf("case_id" to stop.caseId, "distance_m" to r.distanceM, "duration_s" to r.durationS,
                "route" to r.coords, "source" to r.source))
        }
    }

    // live GPS while the screen is open
    DisposableEffect(Unit) {
        val client = LocationServices.getFusedLocationProviderClient(ctx)
        val cb = object : LocationCallback() {
            override fun onLocationResult(res: LocationResult) {
                val l = res.lastLocation ?: return
                me = LatLng(l.latitude, l.longitude)
            }
        }
        runCatching {
            client.requestLocationUpdates(LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, 2000L)
                .setMinUpdateIntervalMillis(1000L).build(), cb, Looper.getMainLooper())
        }
        onDispose {
            client.removeLocationUpdates(cb)
            scope.launch { runCatching { Api.service.routeHeading(mapOf("case_id" to null)) } }
        }
    }

    // react to each new position: first route, re-route when off track, speak upcoming turns, arrival
    LaunchedEffect(me) {
        val p = me ?: return@LaunchedEffect
        val r = route
        if (r == null) { if (System.currentTimeMillis() - lastRouteAt > 5000) fetchRoute(p); return@LaunchedEffect }
        val toDest = dist(p.latitude, p.longitude, dest.latitude, dest.longitude)
        if (!arrived && toDest < 60f) { arrived = true; say("You have arrived at ${stop.customer ?: "the customer"}"); return@LaunchedEffect }
        val line = r.coords.map { LatLng(it[0], it[1]) }
        if (r.source == "osrm" && offRoute(p.latitude, p.longitude, line) > 70f && System.currentTimeMillis() - lastRouteAt > 20_000) {
            say("Re-routing"); fetchRoute(p); return@LaunchedEffect
        }
        // advance to the next maneuver we haven't passed
        val steps = r.steps
        while (stepIdx < steps.size - 1) {
            val s = steps[stepIdx]
            if (s.lat != null && dist(p.latitude, p.longitude, s.lat, s.lng!!) < 25f) stepIdx++ else break
        }
        val nx = steps.getOrNull(stepIdx)
        if (nx?.lat != null) {
            val d = dist(p.latitude, p.longitude, nx.lat, nx.lng!!)
            if (stepIdx != lastSpoken && (d < 150f || stepIdx == 0)) {
                lastSpoken = stepIdx
                say(if (d >= 40f) "In ${fmtDist(d.toDouble())}, ${nx.text}" else nx.text)
            }
        }
    }
    // keep supervisors' "distance left" fresh
    LaunchedEffect(Unit) {
        while (true) {
            delay(60_000)
            val p = me ?: continue
            val left = dist(p.latitude, p.longitude, dest.latitude, dest.longitude).toDouble() * 1.3
            runCatching { Api.service.routeHeading(mapOf("case_id" to stop.caseId, "distance_m" to left,
                "duration_s" to left / (18 / 3.6), "route" to route?.coords, "source" to route?.source)) }
        }
    }

    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Box(Modifier.fillMaxSize().background(Color.White)) {
            val line = route?.coords?.map { LatLng(it[0], it[1]) } ?: emptyList()
            if (useGoogleMaps) GoogleNavMap(line, dest, me, follow, Modifier.fillMaxSize())
            else AndroidView(modifier = Modifier.fillMaxSize(), factory = { c ->
                Configuration.getInstance().userAgentValue = c.packageName
                MapView(c).apply { setTileSource(TileSourceFactory.MAPNIK); setMultiTouchControls(true); controller.setZoom(16.0) }
            }, update = { map ->
                map.overlays.clear()
                if (line.size > 1) map.overlays.add(Polyline().apply {
                    setPoints(line.map { GeoPoint(it.latitude, it.longitude) }); outlinePaint.color = BrandBlue.toArgb(); outlinePaint.strokeWidth = 12f })
                map.overlays.add(Marker(map).apply { position = GeoPoint(dest.latitude, dest.longitude); title = stop.customer })
                me?.let { p ->
                    map.overlays.add(Marker(map).apply { position = GeoPoint(p.latitude, p.longitude); setTextIcon("●") })
                    if (follow) map.controller.animateTo(GeoPoint(p.latitude, p.longitude))
                }
                map.invalidate()
            })

            // top: next instruction
            val r = route
            val nx = r?.steps?.getOrNull(stepIdx)
            Surface(color = BrandBlue, shape = RoundedCornerShape(14.dp), modifier = Modifier.fillMaxWidth().padding(10.dp).align(Alignment.TopCenter)) {
                Column(Modifier.padding(14.dp)) {
                    val d = if (nx?.lat != null && me != null) dist(me!!.latitude, me!!.longitude, nx.lat, nx.lng!!).toDouble() else null
                    Text(when {
                        arrived -> "You have arrived"
                        r == null -> "Finding the route…"
                        else -> nx?.text ?: "Head to the customer"
                    }, color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Bold)
                    if (d != null && !arrived) Text("in ${fmtDist(d)}", color = Color.White.copy(alpha = 0.85f), fontSize = 13.sp)
                    if (r?.source == "straight") Text("Road routing not set up — showing a straight line. Use 🔊 Google Maps for turn-by-turn.",
                        color = Color.White.copy(alpha = 0.8f), fontSize = 11.sp)
                }
            }
            // bottom: destination + remaining + actions
            Surface(color = Color.White, shape = RoundedCornerShape(topStart = 18.dp, topEnd = 18.dp), shadowElevation = 8.dp,
                modifier = Modifier.fillMaxWidth().align(Alignment.BottomCenter)) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("#${stop.seq} ${stop.customer ?: "Case"}" + (if (stop.ptp) "  ★ PTP" else ""), fontWeight = FontWeight.Bold, fontSize = 16.sp)
                    val left = me?.let { dist(it.latitude, it.longitude, dest.latitude, dest.longitude).toDouble() }
                    val roadLeft = if (r != null && left != null && r.distanceM > 0) minOf(r.distanceM, left * 1.4) else left
                    if (roadLeft != null) Text("${fmtDist(roadLeft)} left · ~${maxOf(1, (roadLeft / (18 / 3.6) / 60).toInt())} min",
                        color = BrandBlue, fontWeight = FontWeight.SemiBold)
                    if (arrived) Button(onClick = { onClose(); onOpenCase(stop.caseId) }, modifier = Modifier.fillMaxWidth()) {
                        Text("✓ Arrived — open case & log visit")
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = { Actions.navigate(ctx, dest.latitude, dest.longitude, stop.customer) }, modifier = Modifier.weight(1f)) {
                            Text("🔊 Google Maps", fontSize = 12.sp)
                        }
                        OutlinedButton(onClick = { follow = !follow }, modifier = Modifier.weight(1f)) { Text(if (follow) "Overview" else "Follow me", fontSize = 12.sp) }
                        OutlinedButton(onClick = { muted = !muted; if (muted) tts[0]?.stop() }, modifier = Modifier.weight(0.8f)) { Text(if (muted) "🔇" else "🔈", fontSize = 12.sp) }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        TextButton(onClick = { onClose(); onOpenCase(stop.caseId) }, modifier = Modifier.weight(1f)) { Text("Open case") }
                        TextButton(onClick = onClose, modifier = Modifier.weight(1f)) { Text("End navigation", color = Good) }
                    }
                }
            }
        }
    }
}
