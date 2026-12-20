package nz.co.swimscape.swimtr

/** How a background sync went. */
enum class SyncOutcome {
    /** Roster refreshed and scans sent (or nothing to send). */
    SYNCED,

    /** The server couldn't be reached or answered badly. Everything is kept. */
    OFFLINE,

    /** The token no longer works: the phone must pair again. */
    UNPAIRED,
}

/**
 * When the next background sync runs (REQ-OFF-03/06). Each sync books the next one
 * (chained jobs, decided 2026-12-20, P3-10b), because Android won't repeat a job more
 * often than every 15 minutes.
 *
 * - Running: every minute, even when the last try failed, so the dashboard sees the
 *   phone and scans go as soon as the server answers (REQ-OFF-06).
 * - Open: every minute; after failures, back off 1, 2, 4, 8, then 15 minutes.
 * - Any other state: every 15 minutes, so the phone notices when the event opens.
 * - Unpaired: stop. Pairing again starts the chain.
 */
object SyncSchedule {
    const val INTERVAL_SECONDS = 60L
    const val SLOW_SECONDS = 15 * 60L
    private val BACKOFF_SECONDS = listOf(60L, 120L, 240L, 480L, SLOW_SECONDS)

    /**
     * Seconds until the next sync, or null to stop. [state] is the event state the
     * phone last heard (any case); [failures] counts offline syncs in a row, this one included.
     */
    fun nextDelaySeconds(outcome: SyncOutcome, state: String?, failures: Int): Long? {
        if (outcome == SyncOutcome.UNPAIRED) return null
        return when (state?.lowercase()) {
            RUNNING -> INTERVAL_SECONDS
            OPEN -> if (outcome == SyncOutcome.SYNCED) {
                INTERVAL_SECONDS
            } else {
                BACKOFF_SECONDS[(failures - 1).coerceIn(0, BACKOFF_SECONDS.lastIndex)]
            }
            else -> SLOW_SECONDS
        }
    }

    private const val OPEN = "open"
    private const val RUNNING = "running"
}
