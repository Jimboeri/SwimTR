package nz.co.swimscape.swimtr

import android.content.Context
import androidx.work.Constraints
import androidx.work.Data
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequest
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
 */
class SyncWorker(context: Context, params: WorkerParameters) : Worker(context, params) {

    override fun doWork(): Result {
        val context = applicationContext
        val store = tokenStore(context)
        val db = SwimDatabase.get(context)
        val plan = BackgroundSync(
            RosterSync(DeviceApi(), store, db.roster()),
            ScanSync(DeviceApi(), store, db.scans()),
            store,
            syncStatus(context),
        ).run(inputData.getInt(KEY_FAILURES, 0))
        // Replaced by a "sync now" while running: that sync books the next one.
        if (!isStopped) plan.delaySeconds?.let { book(context, it, plan.failures, ExistingWorkPolicy.REPLACE) }
        return Result.success()
    }

    companion object {
        const val NAME = "sync"
        private const val KEY_FAILURES = "failures"

        /** Sync straight away (the screen opened, or a pairing started). */
        fun syncNow(context: Context) = book(context, 0, 0, ExistingWorkPolicy.REPLACE)

        /**
         * Make sure a sync is booked, without disturbing one already booked or running.
         * Used after each tap: a booked sync is at most a minute away while the event is
         * Running, and replacing a running upload on every tap could stop it ever finishing.
         */
        fun ensureBooked(context: Context) = book(context, 0, 0, ExistingWorkPolicy.KEEP)

        /** Stop syncing (the phone was unpaired). */
        fun cancel(context: Context) {
            WorkManager.getInstance(context).cancelUniqueWork(NAME)
        }

        fun request(delaySeconds: Long, failures: Int): OneTimeWorkRequest =
            OneTimeWorkRequest.Builder(SyncWorker::class.java)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setInitialDelay(delaySeconds, TimeUnit.SECONDS)
                .setInputData(Data.Builder().putInt(KEY_FAILURES, failures).build())
                .build()

        private fun book(context: Context, delaySeconds: Long, failures: Int, policy: ExistingWorkPolicy) {
            WorkManager.getInstance(context).enqueueUniqueWork(NAME, policy, request(delaySeconds, failures))
        }
    }
}

/** The one SyncStatus the screen and the worker share. */
fun syncStatus(context: Context) = SyncStatus(PrefsStore(context.applicationContext, "sync"))
