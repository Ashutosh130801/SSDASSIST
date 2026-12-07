package `in`.recoveriq.app.ui.fos

import android.annotation.SuppressLint
import android.content.Context
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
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
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import `in`.recoveriq.app.data.Api
import `in`.recoveriq.app.data.Case
import `in`.recoveriq.app.data.PlanStop
import `in`.recoveriq.app.data.RoutePlanResp
import `in`.recoveriq.app.ui.AuthViewModel
import `in`.recoveriq.app.ui.common.Actions
import `in`.recoveriq.app.ui.common.GooglePlanMap
import `in`.recoveriq.app.ui.common.InfoCard
import `in`.recoveriq.app.ui.common.PlanPin
import `in`.recoveriq.app.ui.common.useGoogleMaps
import `in`.recoveriq.app.ui.theme.Bad
import `in`.recoveriq.app.ui.theme.BrandBlue
import `in`.recoveriq.app.ui.theme.Good
import `in`.recoveriq.app.ui.theme.Muted
import `in`.recoveriq.app.ui.theme.MutedDim
import `in`.recoveriq.app.ui.theme.TextDark
import `in`.recoveriq.app.ui.theme.Warn
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import org.osmdroid.config.Configuration
import org.osmdroid.tileprovider.tilesource.TileSourceFactory
import org.osmdroid.util.GeoPoint
import org.osmdroid.views.MapView
import org.osmdroid.views.overlay.Marker
import org.osmdroid.views.overlay.Polyline
import kotlin.coroutines.resume

private fun inr(v: Double) = "₹" + String.format("%,.0f", v)
private val WHY = mapOf("first" to "Chosen first", "ptp" to "PTP due", "high_pos" to "💰 High POS", "high_stab" to "💰 High STAB", "high_norm" to "💰 High NORM", "overdue" to "Not visited 7+ days",
    "carry" to "Missed yesterday", "nearby" to "Nearby", "added" to "Added by you", "tl_push" to "Added by team lead")

/** Best-effort current GPS fix (null if no permission / no fix). */
@SuppressLint("MissingPermission")
private suspend fun currentLatLng(ctx: Context): Pair<Double, Double>? = runCatching {
    suspendCancellableCoroutine<Pair<Double, Double>?> { cont ->
        LocationServices.getFusedLocationProviderClient(ctx)
            .getCurrentLocation(Priority.PRIORITY_HIGH_ACCURACY, null)
            .addOnSuccessListener { l -> cont.resume(l?.let { it.latitude to it.longitude }) }
            .addOnFailureListener { cont.resume(null) }
    }
}.getOrNull()

private fun errText(e: Throwable?): String {
    val d = (e as? retrofit2.HttpException)?.response()?.errorBody()?.string()
        ?.let { Regex("\"detail\"\\s*:\\s*\"([^\"]+)\"").find(it)?.groupValues?.get(1) }
    return d ?: (if (e is java.io.IOException) "No signal — try again." else (e?.message ?: "Something went wrong"))
}

/** 🗺️ Today's route plan for the field officer. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun RoutePlanScreen(vm: AuthViewModel, onOpenCase: (Int) -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var plan by remember { mutableStateOf<RoutePlanResp?>(null) }
    var err by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var tab by remember { mutableStateOf("plan") }
    var showGenerate by remember { mutableStateOf(false) }
    var showAdd by remember { mutableStateOf(false) }
    var removing by remember { mutableStateOf<PlanStop?>(null) }
    var navTo by remember { mutableStateOf<PlanStop?>(null) }       // 🧭 in-app navigation target
    // "Other cases near …": a stop of the plan, or where I am right now
    var nearbyOf by remember { mutableStateOf<Triple<String, Int?, Pair<Double, Double>?>?>(null) }
    var myCases by remember { mutableStateOf<List<Case>>(emptyList()) }

    fun act(block: suspend () -> RoutePlanResp?) {
        busy = true; err = null
        scope.launch {
            runCatching { block() }.onSuccess { r -> if (r != null) plan = r }.onFailure { err = errText(it) }
            busy = false
        }
    }
    LaunchedEffect(Unit) {
        act { Api.service.routePlan() }
        myCases = runCatching { vm.repo.myCases() }.getOrDefault(emptyList())
    }

    Column(Modifier.fillMaxSize().padding(horizontal = 12.dp)) {
        val p = plan
        Row(Modifier.fillMaxWidth().padding(top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Today's plan", style = MaterialTheme.typography.titleMedium, color = BrandBlue, fontWeight = FontWeight.SemiBold)
                if (p != null) Text(
                    "Start: ${p.start?.label ?: p.home?.label ?: "not set"}" +
                        (p.summary.planKm?.let { " · ~$it km" } ?: "") +
                        (p.summary.estMinutes?.let { " · ~${it / 60} h ${it % 60} m" } ?: ""),
                    color = Muted, fontSize = 12.sp)
            }
            if (busy) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
        }
        err?.let { Text(it, color = Bad, fontSize = 12.sp, modifier = Modifier.padding(top = 4.dp)) }

        if (p != null && !p.hasPlan) {
            InfoCard(Modifier.padding(top = 10.dp)) {
                Text("No plan for today yet.", fontWeight = FontWeight.SemiBold, color = TextDark)
                Text("Pick the case you'll visit first (optional) and the app picks ~${p.size} nearby cases in the best order. The day starts at your chosen case (or the one nearest your start). PTPs due today and high POS / STAB / NORM cases are always included, in the most efficient order — use ↑ to visit any of them earlier.",
                    color = Muted, fontSize = 12.5.sp)
                Spacer(Modifier.height(8.dp))
                Button(onClick = { showGenerate = true }, modifier = Modifier.fillMaxWidth()) { Text("Make today's plan") }
            }
        }
        if (p != null && p.home?.lat == null) {
            OutlinedButton(onClick = {
                busy = true
                scope.launch {
                    val here = currentLatLng(ctx)
                    if (here == null) { err = "Couldn't get your location — turn on GPS and try again."; busy = false; return@launch }
                    runCatching { Api.service.routePlanStart(mapOf("lat" to here.first, "lng" to here.second, "label" to "Home / start")) }
                        .onFailure { err = errText(it) }
                    runCatching { Api.service.routePlan() }.onSuccess { plan = it }
                    busy = false
                }
            }, modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) { Text("🏠 Set my home / start point = where I am now") }
        }

        if (p != null && p.hasPlan) {
            val s = p.summary
            Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf("plan" to "Plan ${s.visited}/${s.planned}", "map" to "Map", "off" to "Off-plan (${s.offPlan})",
                    "noloc" to "No location (${p.noLocation.size})").forEach { (k, l) ->
                    FilterChip(selected = tab == k, onClick = { tab = k }, label = { Text(l, fontSize = 11.sp) })
                }
            }
            if (s.ptpTotal > 0) Text("★ PTP today: ${s.ptpDone}/${s.ptpTotal} visited — always in your plan; tap ↑ to go there earlier",
                color = Bad, fontSize = 11.5.sp, modifier = Modifier.padding(start = 4.dp, top = 2.dp))
            Box(Modifier.weight(1f).fillMaxWidth().padding(top = 6.dp)) {
                when (tab) {
                    "map" -> PlanMap(p, onOpenCase)
                    "off" -> LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        if (p.offPlan.isEmpty()) item { Text("No visits outside the plan today.", color = MutedDim, modifier = Modifier.padding(12.dp)) }
                        items(p.offPlan) { v ->
                            InfoCard(Modifier.clickable { onOpenCase(v.caseId) }) {
                                Text(v.customer ?: "Case #${v.caseId}", fontWeight = FontWeight.SemiBold, color = TextDark)
                                Text(listOfNotNull(v.bank, v.account, v.disposition, if (v.paid) "PAID ${inr(v.amount)}" else null).joinToString(" · "),
                                    color = Muted, fontSize = 12.sp)
                            }
                        }
                    }
                    "noloc" -> LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        item { Text("These cases have no map pin yet, so they can't be placed on the route. Add them by hand, or use 🔍 Search in Maps on the case and Share the place → RecoverIQ.",
                            color = MutedDim, fontSize = 12.sp) }
                        items(p.noLocation) { c ->
                            InfoCard(Modifier.clickable { onOpenCase(c.caseId) }) {
                                Text((if (c.ptp) "★ " else "") + (c.customer ?: "Case #${c.caseId}"), fontWeight = FontWeight.SemiBold, color = TextDark)
                                Text(listOfNotNull(c.bank, inr(c.pending), c.address).joinToString(" · "), color = Muted, fontSize = 12.sp, maxLines = 2)
                            }
                        }
                    }
                    else -> LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        val active = p.stops.filter { it.status != "removed" }
                        items(active) { st ->
                            StopRow(st, onOpenCase,
                                onUp = { moveStop(p, st, -1)?.let { ids -> act { Api.service.routePlanReorder(mapOf("stop_ids" to ids, "moved_stop_id" to st.stopId)) } } },
                                onDown = { moveStop(p, st, +1)?.let { ids -> act { Api.service.routePlanReorder(mapOf("stop_ids" to ids, "moved_stop_id" to st.stopId)) } } },
                                onRemove = { removing = st },
                                onNearby = { nearbyOf = Triple("near #${st.seq} ${st.customer ?: ""}", st.caseId, null) })
                        }
                        val gone = p.stops.filter { it.status == "removed" }
                        if (gone.isNotEmpty()) item {
                            Text("Removed: " + gone.joinToString { "${it.customer} (${it.removeReason ?: "no reason"})" },
                                color = MutedDim, fontSize = 11.5.sp, modifier = Modifier.padding(4.dp))
                        }
                        item {
                            Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                OutlinedButton(onClick = {
                                    busy = true
                                    scope.launch {
                                        val here = currentLatLng(ctx)
                                        runCatching { Api.service.routePlanReorder(mapOf("optimize" to true, "lat" to here?.first, "lng" to here?.second)) }
                                            .onSuccess { plan = it }.onFailure { err = errText(it) }
                                        busy = false
                                    }
                                }, modifier = Modifier.weight(1f)) { Text("↻ Re-order from here", fontSize = 12.sp) }
                                OutlinedButton(onClick = { showGenerate = true }, modifier = Modifier.weight(1f)) { Text("Rebuild plan", fontSize = 12.sp) }
                            }
                            if (p.stops.any { it.pinned && it.status == "pending" }) TextButton(onClick = {
                                act { Api.service.routePlanReorder(mapOf("optimize" to true, "clear_pins" to true)) }
                            }, modifier = Modifier.fillMaxWidth()) { Text("Undo my order changes — fully re-optimise", fontSize = 12.sp) }
                            OutlinedButton(onClick = {
                                busy = true
                                scope.launch {
                                    val here = currentLatLng(ctx)
                                    if (here == null) err = "Couldn't get your location — turn on GPS." else nearbyOf = Triple("near you", null, here)
                                    busy = false
                                }
                            }, modifier = Modifier.fillMaxWidth()) { Text("📍 My cases near me (not in the plan)", fontSize = 12.sp) }
                        }
                        item { Spacer(Modifier.height(70.dp)) }
                    }
                }
            }
            Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { showAdd = true }, modifier = Modifier.weight(1f)) { Text("+ Add case") }
                val nx = p.next
                Button(enabled = nx != null, onClick = {
                    nx ?: return@Button
                    // Stays inside the app (road route + voice); rough / missing pins still search the address in Maps.
                    if (nx.lat != null && !nx.rough) navTo = nx
                    else Actions.mapsSearch(ctx, listOfNotNull(nx.address, nx.pincode).joinToString(", "))
                }, modifier = Modifier.weight(1.4f)) { Text(if (nx != null) "Navigate to next (#${nx.seq})" else "All done ✓") }
            }
        }
    }

    if (showGenerate) GenerateDialog(plan, myCases, onDismiss = { showGenerate = false }) { firstId ->
        showGenerate = false
        busy = true
        scope.launch {
            val here = currentLatLng(ctx)
            runCatching {
                Api.service.routePlanGenerate(mapOf("first_case_id" to firstId, "clear_first" to (firstId == null),
                    "lat" to (if (plan?.home?.lat == null) here?.first else null), "lng" to (if (plan?.home?.lat == null) here?.second else null)))
            }.onSuccess { plan = it; tab = "plan" }.onFailure { err = errText(it) }
            busy = false
        }
    }
    if (showAdd) AddCaseDialog(myCases, plan, onDismiss = { showAdd = false }) { cid ->
        showAdd = false
        busy = true
        scope.launch {
            val here = currentLatLng(ctx)
            runCatching { Api.service.routePlanAdd(mapOf("case_id" to cid, "lat" to here?.first, "lng" to here?.second)) }
                .onSuccess { plan = it }.onFailure { err = errText(it) }
            busy = false
        }
    }
    nearbyOf?.let { (title, caseId, here) ->
        NearbyDialog(title, caseId, here, onDismiss = { nearbyOf = null }, onOpen = onOpenCase) { cid ->
            busy = true
            scope.launch {
                runCatching { Api.service.routePlanAdd(mapOf("case_id" to cid, "lat" to here?.first, "lng" to here?.second)) }
                    .onSuccess { plan = it }.onFailure { err = errText(it) }
                busy = false
            }
        }
    }
    navTo?.let { st ->
        InAppNavScreen(st, onClose = {
            navTo = null
            scope.launch { runCatching { Api.service.routePlan() }.onSuccess { plan = it } }
        }, onOpenCase = onOpenCase)
    }
    removing?.let { st ->
        RemoveDialog(st, plan?.removeReasons ?: emptyList(), onDismiss = { removing = null }) { reason ->
            removing = null
            act { Api.service.routePlanRemove(st.stopId, mapOf("reason" to reason)) }
        }
    }
}

private fun moveStop(p: RoutePlanResp, st: PlanStop, dir: Int): List<Int>? {
    val open = p.stops.filter { it.status == "pending" }.toMutableList()
    val i = open.indexOfFirst { it.stopId == st.stopId }
    val j = i + dir
    if (i < 0 || j < 0 || j >= open.size) return null
    val t = open[i]; open[i] = open[j]; open[j] = t
    return open.map { it.stopId }
}

@Composable
private fun StopRow(st: PlanStop, onOpen: (Int) -> Unit, onUp: () -> Unit, onDown: () -> Unit, onRemove: () -> Unit,
                    onNearby: () -> Unit) {
    val col = when { st.status == "visited" -> Good; st.status == "missed" -> MutedDim; st.ptp -> Bad; else -> BrandBlue }
    InfoCard(Modifier.clickable { onOpen(st.caseId) }) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Surface(color = col, shape = CircleShape, modifier = Modifier.size(26.dp)) {
                Box(contentAlignment = Alignment.Center) {
                    Text(if (st.status == "visited") "✓" else "${st.seq}", color = Color.White, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                }
            }
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text((if (st.ptp) "★ " else "") + (st.customer ?: "Case #${st.caseId}"), fontWeight = FontWeight.SemiBold, color = TextDark, fontSize = 14.sp)
                Text(listOfNotNull(st.bank, inr(st.pending), WHY[st.reason], st.legKm?.let { "$it km" }).joinToString(" · "),
                    color = Muted, fontSize = 11.5.sp)
                if (st.rough) Text("⚠ Rough pin (${st.pinLabel}) — Navigate searches the address", color = Warn, fontSize = 11.sp)
                if (st.status == "missed") Text("Missed", color = Bad, fontSize = 11.sp)
                if (st.pinned && st.status == "pending") Text("📌 Placed here by you — the rest of the route adjusts around it",
                    color = BrandBlue, fontSize = 11.sp)
                if (st.nearbyCount > 0 && st.status == "pending") Surface(color = BrandBlue.copy(alpha = 0.1f), shape = RoundedCornerShape(8.dp),
                    modifier = Modifier.padding(top = 3.dp).clickable { onNearby() }) {
                    Text("+${st.nearbyCount} other case${if (st.nearbyCount > 1) "s" else ""} within 1 km — tap to add",
                        color = BrandBlue, fontSize = 11.sp, modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp))
                }
            }
            if (st.status == "pending") {
                Column {
                    IconButton(onClick = onUp, modifier = Modifier.size(28.dp)) { Icon(Icons.Filled.KeyboardArrowUp, "Move up") }
                    IconButton(onClick = onDown, modifier = Modifier.size(28.dp)) { Icon(Icons.Filled.KeyboardArrowDown, "Move down") }
                }
                IconButton(onClick = onRemove) { Icon(Icons.Filled.Close, "Remove", tint = MutedDim) }
            }
        }
    }
}

@Composable
private fun PlanMap(p: RoutePlanResp, onOpen: (Int) -> Unit) {
    val pins = p.stops.filter { it.lat != null && it.lng != null && it.status != "removed" }.map { st ->
        val col = when { st.status == "visited" -> Good; st.status == "missed" -> MutedDim; st.ptp -> Bad; else -> BrandBlue }
        PlanPin(st.seq, st.lat!!, st.lng!!, (if (st.ptp) "★ " else "") + (st.customer ?: "Case"),
            listOfNotNull(st.bank, inr(st.pending), "Tap to open case").joinToString(" · "),
            col.toArgb(), if (st.status == "visited") "✓" else "${st.seq}", st.caseId)
    }
    val start = p.start?.let { s -> if (s.lat != null && s.lng != null) com.google.android.gms.maps.model.LatLng(s.lat, s.lng) else null }
    if (useGoogleMaps) {
        GooglePlanMap(pins, start, Modifier.fillMaxSize(), onOpen)
        return
    }
    AndroidView(modifier = Modifier.fillMaxSize(), factory = { c ->
        Configuration.getInstance().userAgentValue = c.packageName
        MapView(c).apply { setTileSource(TileSourceFactory.MAPNIK); setMultiTouchControls(true); controller.setZoom(13.0) }
    }, update = { map ->
        map.overlays.clear()
        val pts = ArrayList<GeoPoint>()
        start?.let { pts.add(GeoPoint(it.latitude, it.longitude)) }
        pins.forEach { pin ->
            val gp = GeoPoint(pin.lat, pin.lng); pts.add(gp)
            map.overlays.add(Marker(map).apply {
                position = gp; title = pin.title; snippet = pin.snippet
                setTextIcon(pin.label)
                setOnMarkerClickListener { _, _ -> onOpen(pin.caseId); true }
            })
        }
        if (pts.size > 1) map.overlays.add(Polyline().apply { setPoints(pts); outlinePaint.color = BrandBlue.toArgb(); outlinePaint.strokeWidth = 6f })
        pts.firstOrNull()?.let { map.controller.setCenter(it) }
        map.invalidate()
    })
}

@Composable
private fun GenerateDialog(plan: RoutePlanResp?, cases: List<Case>, onDismiss: () -> Unit, onGo: (Int?) -> Unit) {
    var q by remember { mutableStateOf("") }
    var pick by remember { mutableStateOf<Int?>(plan?.firstCaseId) }
    val list = cases.filter { it.latitude != null && (q.isBlank() || (it.customerName ?: "").contains(q, true) || (it.accountNo ?: "").contains(q)) }.take(40)
    AlertDialog(onDismissRequest = onDismiss, title = { Text("Make today's plan") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Which case will you visit first? (optional) The plan is built around it.", fontSize = 12.5.sp, color = Muted)
                OutlinedTextField(q, { q = it }, label = { Text("Search case") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                LazyColumn(Modifier.heightIn(max = 300.dp)) {
                    item {
                        Row(Modifier.fillMaxWidth().clickable { pick = null }.padding(8.dp)) {
                            Text((if (pick == null) "● " else "○ ") + "Let the app choose", fontSize = 13.sp)
                        }
                    }
                    items(list) { c ->
                        Row(Modifier.fillMaxWidth().clickable { pick = c.id }.padding(8.dp)) {
                            Text((if (pick == c.id) "● " else "○ ") + (c.customerName ?: "Case #${c.id}") + " · " + (c.bank ?: ""), fontSize = 13.sp)
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = { onGo(pick) }) { Text("Build plan") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } })
}

@Composable
private fun AddCaseDialog(cases: List<Case>, plan: RoutePlanResp?, onDismiss: () -> Unit, onAdd: (Int) -> Unit) {
    var q by remember { mutableStateOf("") }
    val inPlan = plan?.stops?.filter { it.status != "removed" }?.map { it.caseId }?.toSet() ?: emptySet()
    val list = cases.filter { it.id !in inPlan && (q.isBlank() || (it.customerName ?: "").contains(q, true) || (it.accountNo ?: "").contains(q) || (it.address ?: "").contains(q, true)) }.take(50)
    AlertDialog(onDismissRequest = onDismiss, title = { Text("Add a case to today's plan") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(q, { q = it }, label = { Text("Name / account / area") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                LazyColumn(Modifier.heightIn(max = 320.dp)) {
                    items(list) { c ->
                        Column(Modifier.fillMaxWidth().clickable { onAdd(c.id) }.padding(8.dp)) {
                            Text(c.customerName ?: "Case #${c.id}", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                            Text(listOfNotNull(c.bank, c.address).joinToString(" · ") + if (c.latitude == null) " · no pin" else "",
                                color = Muted, fontSize = 11.5.sp, maxLines = 1)
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Close") } })
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun RemoveDialog(st: PlanStop, reasons: List<String>, onDismiss: () -> Unit, onRemove: (String) -> Unit) {
    var r by remember { mutableStateOf("") }
    AlertDialog(onDismissRequest = onDismiss, title = { Text("Remove ${st.customer ?: "case"}?") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (st.required) Text("This stop is required (${WHY[st.reason] ?: st.reason}) — pick a reason.", color = Bad, fontSize = 12.sp)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    reasons.forEach { x -> FilterChip(selected = r == x, onClick = { r = x }, label = { Text(x, fontSize = 11.sp) }) }
                }
            }
        },
        confirmButton = { TextButton(enabled = !st.required || r.isNotBlank(), onClick = { onRemove(r) }) { Text("Remove") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Keep") } })
}


/** Other open cases near a planned stop (or near me) that aren't in today's plan — tap + to add. */
@Composable
private fun NearbyDialog(title: String, caseId: Int?, here: Pair<Double, Double>?, onDismiss: () -> Unit,
                         onOpen: (Int) -> Unit, onAdd: (Int) -> Unit) {
    var found by remember { mutableStateOf<List<`in`.recoveriq.app.data.NearbyCase>?>(null) }
    var radius by remember { mutableStateOf(1.0) }
    var added by remember { mutableStateOf(setOf<Int>()) }
    LaunchedEffect(radius) {
        found = null
        found = runCatching { Api.service.routePlanNearby(caseId, here?.first, here?.second, radius).items }.getOrDefault(emptyList())
    }
    AlertDialog(onDismissRequest = onDismiss, title = { Text("Other cases $title") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf(0.5, 1.0, 2.0, 3.0).forEach { r ->
                        FilterChip(selected = radius == r, onClick = { radius = r }, label = { Text("${if (r < 1) "500 m" else "${r.toInt()} km"}", fontSize = 11.sp) })
                    }
                }
                val list = found
                when {
                    list == null -> CircularProgressIndicator(Modifier.size(22.dp))
                    list.isEmpty() -> Text("No other open cases within this distance.", color = MutedDim, fontSize = 12.sp)
                    else -> LazyColumn(Modifier.heightIn(max = 340.dp)) {
                        items(list) { n ->
                            Row(Modifier.fillMaxWidth().padding(vertical = 5.dp), verticalAlignment = Alignment.CenterVertically) {
                                Column(Modifier.weight(1f).clickable { onOpen(n.caseId) }) {
                                    Text((if (n.ptp) "★ " else "") + (n.customer ?: "Case #${n.caseId}"), fontWeight = FontWeight.SemiBold, fontSize = 13.sp, color = TextDark)
                                    Text(listOfNotNull("${n.distanceKm} km", n.bank, inr(n.pending),
                                        n.highValue?.let { "💰 High $it" }, if (n.rough) "rough pin" else null).joinToString(" · "),
                                        color = Muted, fontSize = 11.sp)
                                }
                                if (n.caseId in added) Text("✓ Added", color = Good, fontSize = 12.sp)
                                else OutlinedButton(onClick = { added = added + n.caseId; onAdd(n.caseId) }) { Text("+ Add", fontSize = 12.sp) }
                            }
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Done") } })
}
