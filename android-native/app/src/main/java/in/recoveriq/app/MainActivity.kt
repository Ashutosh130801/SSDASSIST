package `in`.recoveriq.app

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.core.content.ContextCompat
import androidx.lifecycle.viewmodel.compose.viewModel
import `in`.recoveriq.app.ui.AuthState
import `in`.recoveriq.app.ui.AuthViewModel
import `in`.recoveriq.app.ui.nav.AppRoot
import `in`.recoveriq.app.ui.theme.AppBackground
import `in`.recoveriq.app.ui.theme.RecoverIQTheme
import androidx.compose.ui.Modifier

class MainActivity : ComponentActivity() {

    // Foreground location + notifications. Background ("Allow all the time") is requested
    // as a second step because Android requires foreground to be granted first.
    private val foregroundPerms = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { result ->
        val granted = result[Manifest.permission.ACCESS_FINE_LOCATION] == true ||
            result[Manifest.permission.ACCESS_COARSE_LOCATION] == true ||
            ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
        // Motion permission just granted → let the running tracker start using the sensors.
        if (result[Manifest.permission.ACTIVITY_RECOGNITION] == true) `in`.recoveriq.app.location.Motion.start(applicationContext)
        if (granted) requestBackgroundLocation()
    }

    private val backgroundPerm = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { /* result handled by the OS settings flow when needed */ }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            RecoverIQTheme {
                val vm: AuthViewModel = viewModel()
                val state by vm.state.collectAsState()
                Box(Modifier.fillMaxSize().background(AppBackground)) {
                    AppRoot(
                        vm = vm,
                        onNeedTrackingPermissions = { ensureLocationPermissions() },
                        onRequestBatteryExemption = { requestBatteryExemption() },
                    )
                }
                // Once a field agent is signed in, make sure permissions are in place.
                if (state is AuthState.LoggedIn && (state as AuthState.LoggedIn).user.isFieldAgent) {
                    // no-op here; the FieldAgent screen calls onNeedTrackingPermissions()
                }
            }
        }
    }

    fun ensureLocationPermissions() {
        val fine = ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION)
        if (fine != PackageManager.PERMISSION_GRANTED) {
            val perms = mutableListOf(
                Manifest.permission.ACCESS_FINE_LOCATION,
                Manifest.permission.ACCESS_COARSE_LOCATION,
            )
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                perms += Manifest.permission.POST_NOTIFICATIONS
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                perms += Manifest.permission.ACTIVITY_RECOGNITION    // motion sensors for smarter tracking
            }
            foregroundPerms.launch(perms.toTypedArray())
        } else {
            // Location already allowed (e.g. app updated) — still ask for the motion permission once.
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q &&
                ContextCompat.checkSelfPermission(this, Manifest.permission.ACTIVITY_RECOGNITION) != PackageManager.PERMISSION_GRANTED) {
                foregroundPerms.launch(arrayOf(Manifest.permission.ACTIVITY_RECOGNITION))
            } else requestBackgroundLocation()
        }
    }

    private fun requestBackgroundLocation() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val bg = ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_BACKGROUND_LOCATION)
            if (bg != PackageManager.PERMISSION_GRANTED) {
                backgroundPerm.launch(Manifest.permission.ACCESS_BACKGROUND_LOCATION)
            }
        }
    }

    fun requestBatteryExemption() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            val pm = getSystemService(android.os.PowerManager::class.java)
            if (!pm.isIgnoringBatteryOptimizations(packageName)) {
                runCatching {
                    startActivity(
                        Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS)
                            .setData(Uri.parse("package:$packageName"))
                    )
                }
            }
        }
    }
}
