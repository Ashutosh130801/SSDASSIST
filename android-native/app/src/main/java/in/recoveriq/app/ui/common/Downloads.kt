package `in`.recoveriq.app.ui.common

import android.content.Context
import android.content.Intent
import `in`.recoveriq.app.ui.AuthViewModel

/**
 * Download any server report (path relative to the API, query included — e.g.
 * "api/calls/ptp-tracker/export.xlsx?bank=ICICI") to the app cache and open it in the phone's
 * Excel / PDF viewer, falling back to the share sheet (WhatsApp, Drive, email…).
 */
suspend fun downloadAndOpen(ctx: Context, vm: AuthViewModel, path: String, fileName: String) {
    android.widget.Toast.makeText(ctx, "Preparing $fileName…", android.widget.Toast.LENGTH_SHORT).show()
    try {
        val safe = fileName.replace(Regex("[^\\w.\\-]+"), "_")
        val file = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
            val body = vm.repo.downloadFile(path)
            val f = java.io.File(ctx.cacheDir, safe)
            body.byteStream().use { input -> f.outputStream().use { out -> input.copyTo(out) } }
            f
        }
        val uri = androidx.core.content.FileProvider.getUriForFile(ctx, ctx.packageName + ".fileprovider", file)
        val mime = when {
            safe.endsWith(".pdf", true) -> "application/pdf"
            safe.endsWith(".csv", true) -> "text/csv"
            safe.endsWith(".zip", true) -> "application/zip"
            else -> "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        }
        val open = Intent(Intent.ACTION_VIEW).setDataAndType(uri, mime)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        try {
            ctx.startActivity(open)
        } catch (_: Exception) {
            val share = Intent(Intent.ACTION_SEND).setType(mime).putExtra(Intent.EXTRA_STREAM, uri)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            ctx.startActivity(Intent.createChooser(share, "Save / share $safe").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    } catch (e: Exception) {
        val detail = (e as? retrofit2.HttpException)?.response()?.errorBody()?.string()
            ?.let { Regex("\"detail\"\\s*:\\s*\"([^\"]+)\"").find(it)?.groupValues?.get(1) }
        android.widget.Toast.makeText(ctx, "Download failed: ${detail ?: e.message}", android.widget.Toast.LENGTH_LONG).show()
    }
}

/** Build "path?k=v&…" skipping blank values (URL-encoded). */
fun queryPath(base: String, vararg params: Pair<String, Any?>): String {
    val q = params.filter { (_, v) -> v != null && v.toString().isNotBlank() }
        .joinToString("&") { (k, v) -> k + "=" + java.net.URLEncoder.encode(v.toString(), "UTF-8") }
    return if (q.isEmpty()) base else "$base?$q"
}
