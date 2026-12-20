package nz.co.swimscape.swimtr

/** What the last background sync found, for the tagging screen. */
data class SyncState(val outcome: SyncOutcome?, val lastOkMs: Long?, val unpairedReason: String)

/** Keeps [SyncState] between syncs. On the phone: private SharedPreferences "sync". */
class SyncStatus(private val store: KeyValueStore) {

    fun load() = SyncState(
        outcome = store.get(OUTCOME)?.let { saved -> SyncOutcome.entries.firstOrNull { it.name == saved } },
        lastOkMs = store.get(LAST_OK)?.toLongOrNull(),
        unpairedReason = store.get(REASON).orEmpty(),
    )

    fun record(outcome: SyncOutcome, nowMs: Long, unpairedReason: String = "") {
        val lastOk = if (outcome == SyncOutcome.SYNCED) nowMs else load().lastOkMs
        store.replaceAll(
            buildMap {
                put(OUTCOME, outcome.name)
                lastOk?.let { put(LAST_OK, it.toString()) }
                if (unpairedReason.isNotEmpty()) put(REASON, unpairedReason)
            },
        )
    }

    private companion object {
        const val OUTCOME = "outcome"
        const val LAST_OK = "last_ok_ms"
        const val REASON = "unpaired_reason"
    }
}

/** What to do after a sync: wait [delaySeconds] (null: stop), with [failures] offline in a row. */
data class SyncPlan(val outcome: SyncOutcome, val delaySeconds: Long?, val failures: Int)

/**
 * One background sync (REQ-OFF-01/02/03): refresh the roster, which also checks the
 * token, then send the saved scans, or an empty batch so the server knows the phone is
 * there (REQ-OFF-06). Blocking: [SyncWorker] runs it on WorkManager's thread.
 */
class BackgroundSync(
    private val roster: RosterSync,
    private val scans: ScanSync,
    private val store: TokenStore,
    private val status: SyncStatus,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    /**
     * The quick sync after a tap (P3-10c): send the scans only, no roster call, and book
     * nothing. Failures are left to the minute chain, which also handles unpairing.
     */
    fun sendSoon(): SyncResult {
        val result = scans.syncOnce()
        if (result is SyncResult.Done) status.record(SyncOutcome.SYNCED, clock())
        return result
    }

    fun run(failuresBefore: Int): SyncPlan {
        var reason = ""
        val outcome = when (val refreshed = roster.refresh()) {
            is RosterRefresh.Unpaired -> SyncOutcome.UNPAIRED.also { reason = refreshed.reason }
            RosterRefresh.Offline -> SyncOutcome.OFFLINE
            // A 401 on the upload alone counts as offline: the next roster call clears the pairing.
            is RosterRefresh.Updated -> when (scans.syncOnce()) {
                is SyncResult.Done -> SyncOutcome.SYNCED
                else -> SyncOutcome.OFFLINE
            }
        }
        status.record(outcome, clock(), reason)
        val failures = if (outcome == SyncOutcome.OFFLINE) failuresBefore + 1 else 0
        val state = store.load()?.pairing?.event?.state
        return SyncPlan(outcome, SyncSchedule.nextDelaySeconds(outcome, state, failures), failures)
    }
}
