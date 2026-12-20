package nz.co.swimscape.swimtr

import android.content.Context
import androidx.work.Constraints
import androidx.work.Data
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequest
import androidx.work.WorkInfo
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit
import nz.co.swimscape.swimtr.data.SwimDatabase

/**
 * Background sync (REQ-OFF-03/06). Only one sync is ever booked, under [NAME]: each run
 * books the next one ([SyncSchedule]). It waits for a network, so with no signal it
 * simply runs when the signal comes back. WorkManager keeps the booking across
 * restarts and app updates.
 *
 * A tap also books a one-shot sync a few seconds later under [SOON] (P3-10c), so a scan
 * reaches the server within about 10 seconds when there is a signal. It only sends
 * scans and books nothing after it; running alongside the chain is safe because the
 * server ignores a scan it already has.
 */
class SyncWorker(context: Context, params: WorkerParameters) : Worker(context, params) {

    override fun doWork(): Result {
        val context = applicationContext
        val store = tokenStore(context)
        val db = SwimDatabase.get(context)
        val sync = BackgroundSync(
            RosterSync(DeviceApi(), store, db.roster()),
            ScanSync(DeviceApi(), store, db.scans()),
            store,
            syncStatus(context),
        )
        if (inputData.getBoolean(KEY_ONE_SHOT, false)) {
            sync.sendSoon()
            return Result.success()
        }
        val plan = sync.run(inputData.getInt(KEY_FAILURES, 0))
        // Replaced by a "sync now" while running: that sync books the next one.
        if (!isStopped) plan.delaySeconds?.let { book(context, it, plan.failures, ExistingWorkPolicy.REPLACE) }
        return Result.success()
    }

    companion object {
        const val NAME = "sync"
        const val SOON = "sync-soon"
        const val SOON_SECONDS = 5L
        private const val KEY_FAILURES = "failures"
        private const val KEY_ONE_SHOT = "one_shot"

        /** Sync straight away (the screen opened, or a pairing started). */
        fun syncNow(context: Context) = book(context, 0, 0, ExistingWorkPolicy.REPLACE)

        /**
         * Make sure a sync is booked, without disturbing one already booked or running.
         * Used after each tap: a booked sync is at most a minute away while the event is
         * Running, and replacing a running upload on every tap could stop it ever finishing.
         */
        fun ensureBooked(context: Context) = book(context, 0, 0, ExistingWorkPolicy.KEEP)

        /**
         * After a tap: send the scans in a few seconds (P3-10c). Blocks briefly to look at
         * what is already booked, so call it off the main thread (the NFC thread is fine).
         */
        fun sendSoon(context: Context) {
            val manager = WorkManager.getInstance(context)
            val states = try {
                manager.getWorkInfosForUniqueWork(SOON).get().map { it.state }
            } catch (e: Exception) {
                emptyList()
            }
            val policy = soonPolicy(states) ?: return
            manager.enqueueUniqueWork(SOON, policy, request(SOON_SECONDS, 0, oneShot = true))
        }

        /**
         * Whether a tap needs a new one-shot sync, given the states of those already booked.
         * One still waiting (enqueued, or blocked behind a running one) will send this tap's
         * scan too, so a burst of taps shares it. One already uploading may have read its
         * batch before this scan was saved, so the new one is appended to run after it.
         */
        fun soonPolicy(states: List<WorkInfo.State>): ExistingWorkPolicy? = when {
            states.any { it == WorkInfo.State.ENQUEUED || it == WorkInfo.State.BLOCKED } -> null
            else -> ExistingWorkPolicy.APPEND_OR_REPLACE
        }

        /** Stop syncing (the phone was unpaired). */
        fun cancel(context: Context) {
            val manager = WorkManager.getInstance(context)
            manager.cancelUniqueWork(NAME)
            manager.cancelUniqueWork(SOON)
        }

        fun request(delaySeconds: Long, failures: Int, oneShot: Boolean = false): OneTimeWorkRequest =
            OneTimeWorkRequest.Builder(SyncWorker::class.java)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setInitialDelay(delaySeconds, TimeUnit.SECONDS)
                .setInputData(
                    Data.Builder().putInt(KEY_FAILURES, failures).putBoolean(KEY_ONE_SHOT, oneShot).build(),
                )
                .build()

        private fun book(context: Context, delaySeconds: Long, failures: Int, policy: ExistingWorkPolicy) {
            WorkManager.getInstance(context).enqueueUniqueWork(NAME, policy, request(delaySeconds, failures))
        }
    }
}

/** The one SyncStatus the screen and the worker share. */
fun syncStatus(context: Context) = SyncStatus(PrefsStore(context.applicationContext, "sync"))
