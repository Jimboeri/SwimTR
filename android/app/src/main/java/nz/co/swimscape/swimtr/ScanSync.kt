package nz.co.swimscape.swimtr

import nz.co.swimscape.swimtr.data.ScanDao

/** What a sync achieved. */
sealed class SyncResult {
    /** [sent]: scans the server now has; [waiting]: still on the phone (e.g. rejected). */
    data class Done(val sent: Int, val waiting: Int) : SyncResult()

    /** The token no longer works. Scans stay on the phone (P3-09c). */
    data class Unpaired(val reason: String) : SyncResult()

    /** No usable answer: nothing was marked sent. Try again later (REQ-OFF-03). */
    object Offline : SyncResult()
}

/**
 * Sends the scans saved on the phone (REQ-OFF-02/04). A scan is marked sent only when
 * the server's 2xx reply lists it as stored or a duplicate; anything else is sent again
 * next time, which is safe because the server ignores a UUID it already has.
 * Blocking: run it off the main thread.
 */
class ScanSync(
    private val api: DeviceApi,
    private val store: TokenStore,
    private val scans: ScanDao,
    private val clock: () -> Long = System::currentTimeMillis,
    private val batchSize: Int = 100,
) {
    fun syncOnce(): SyncResult {
        val stored = store.load() ?: return SyncResult.Unpaired("")
        val eventId = stored.pairing.event.id
        var sent = 0
        try {
            while (true) {
                // Only this event's scans: they go with this event's token.
                val batch = scans.unsentFor(eventId, batchSize)
                val waiting = scans.countUnsentFor(eventId) - batch.size
                val reply = api.uploadScans(stored.server, stored.pairing.token, clock(), batch, waiting)
                val accepted = reply.results
                    .filter { it.result == STORED || it.result == DUPLICATE }
                    .map { it.scanUuid }
                    .filter { uuid -> batch.any { it.scanUuid == uuid } }
                if (accepted.isNotEmpty()) scans.markSent(accepted)
                sent += accepted.size
                // Stop when everything has gone, or a batch made no progress (rejected
                // scans stay unsent, so the waiting count and dashboard stay honest).
                if (batch.size < batchSize || accepted.isEmpty()) break
            }
        } catch (e: ApiException.NotPaired) {
            return SyncResult.Unpaired(e.message ?: "")
        } catch (e: ApiException) {
            return if (sent > 0) SyncResult.Done(sent, scans.countUnsentFor(eventId)) else SyncResult.Offline
        }
        return SyncResult.Done(sent, scans.countUnsentFor(eventId))
    }

    private companion object {
        const val STORED = "stored"
        const val DUPLICATE = "duplicate"
    }
}
