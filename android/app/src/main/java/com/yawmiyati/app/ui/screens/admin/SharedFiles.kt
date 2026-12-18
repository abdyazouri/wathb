package com.yawmiyati.app.ui.screens.admin

import android.content.Context
import android.content.Intent
import androidx.core.content.FileProvider
import java.io.File

/**
 * The admin's CSV files («ملف الدفع», «المطابقة الأسبوعية»): written to the cache (never backed up, replaced by the next
 * download) and shared once through the FileProvider's share sheet.
 */
internal object SharedFiles {
    fun write(context: Context, name: String, bytes: ByteArray): File {
        val dir = File(context.cacheDir, "shared").apply { mkdirs() }
        return File(dir, name).apply { writeBytes(bytes) }
    }

    fun shareCsv(context: Context, file: File) {
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.files", file)
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "text/csv"
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(Intent.createChooser(send, "مشاركة الملف"))
    }
}
