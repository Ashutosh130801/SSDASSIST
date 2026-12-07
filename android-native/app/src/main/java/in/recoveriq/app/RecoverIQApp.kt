package `in`.recoveriq.app

import android.app.Application
import `in`.recoveriq.app.data.Api
import `in`.recoveriq.app.data.Session
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

class RecoverIQApp : Application() {
    override fun onCreate() {
        super.onCreate()
        // Hydrate the in-memory JWT cache as early as possible so a service restarted by
        // the OS (before any UI) can already authenticate its pings.
        CoroutineScope(Dispatchers.IO).launch {
            val session = Session(applicationContext)
            Api.token = session.token()
            // ⏰ Keep the 08:00 field alarm armed for a signed-in field agent (survives app updates).
            if (session.user()?.isFieldAgent == true) runCatching {
                `in`.recoveriq.app.location.FieldAlarm.scheduleMorning(applicationContext)
            }
        }
    }
}
