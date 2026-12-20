package nz.co.swimscape.swimtr

import android.app.Activity
import android.content.Intent
import androidx.appcompat.app.AlertDialog
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.concurrent.Executor
import nz.co.swimscape.swimtr.data.PendingScan

/**
 * The text staff share with the organizer for scans that can no longer be sent
 * (REQ-OFF-02, P3-09d). Band IDs only: the phone no longer has the swimmer list, and
 * no names go into a message. Plain Kotlin, so it can be unit-tested on the JVM.
 */
object StrandedReport {
    private val TIME = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")

    fun text(scans: List<PendingScan>, zone: ZoneId): String = buildString {
        append("SwimTR scans that were never sent: ${scans.size}\n")
        append("Phone time, action, band ID, event\n\n")
        for (scan in scans) {
            val time = Instant.ofEpochMilli(scan.deviceTimeMs).atZone(zone).format(TIME)
            append("$time  ${action(scan.action)}  ${scan.tagUid}  event ${scan.eventId}\n")
        }
        append("\nThe server never received these taps. Check these swimmers and fix their status by review.")
    }

    private fun action(action: String) = when (action) {
        "in" -> "Tag in"
        "out" -> "Tag out"
        "collect" -> "Collect"
        else -> action
    }
}

/**
 * The dialog behind the red "never sent" line: the list, Share (Android's share
 * sheet) and Clear, which asks again before deleting. [onChanged] runs on the main
 * thread after a clear, to refresh the counts.
 */
class StrandedScansDialog(
    private val activity: Activity,
    private val backlog: ScanBacklog,
    private val background: Executor,
    private val onChanged: () -> Unit,
) {
    fun show() {
        background.execute {
            val scans = backlog.stranded()
            val text = StrandedReport.text(scans, ZoneId.systemDefault())
            activity.runOnUiThread {
                if (activity.isFinishing || activity.isDestroyed || scans.isEmpty()) return@runOnUiThread
                AlertDialog.Builder(activity)
                    .setTitle(activity.resources.getQuantityString(R.plurals.stranded_title, scans.size, scans.size))
                    .setMessage(text)
                    .setPositiveButton(R.string.stranded_share) { _, _ -> share(text) }
                    .setNeutralButton(R.string.stranded_clear) { _, _ -> confirmClear(scans) }
                    .setNegativeButton(R.string.stranded_close, null)
                    .show()
            }
        }
    }

    private fun share(text: String) {
        val send = Intent(Intent.ACTION_SEND)
            .setType("text/plain")
            .putExtra(Intent.EXTRA_SUBJECT, activity.getString(R.string.stranded_share_subject))
            .putExtra(Intent.EXTRA_TEXT, text)
        activity.startActivity(Intent.createChooser(send, activity.getString(R.string.stranded_share)))
    }

    /** Asked twice, so the only record of those taps can't go by one stray tap. */
    private fun confirmClear(scans: List<PendingScan>) {
        AlertDialog.Builder(activity)
            .setTitle(activity.resources.getQuantityString(R.plurals.stranded_clear_title, scans.size, scans.size))
            .setMessage(R.string.stranded_clear_message)
            .setPositiveButton(R.string.stranded_clear_confirm) { _, _ ->
                background.execute {
                    backlog.clearStranded(scans)
                    activity.runOnUiThread { if (!activity.isDestroyed) onChanged() }
                }
            }
            .setNegativeButton(android.R.string.cancel, null)
            .show()
    }
}
