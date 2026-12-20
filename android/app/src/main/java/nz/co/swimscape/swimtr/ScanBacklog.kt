package nz.co.swimscape.swimtr

import nz.co.swimscape.swimtr.data.PendingScan
import nz.co.swimscape.swimtr.data.RosterDao
import nz.co.swimscape.swimtr.data.ScanDao

/** Scans on the phone that the server hasn't got. */
data class Backlog(
    /** The paired event's scans: they will be sent (REQ-OFF-03). */
    val waiting: Int,
    /** Scans from an event the phone is no longer paired to: they can't be sent, but are kept. */
    val stranded: Int,
)

/**
 * Never lose a scan silently (REQ-OFF-02, P3-09c). Scans are only sent with their own
 * event's token ([ScanSync]), so once the phone is unpaired, revoked or the event is
 * closed, its unsent scans stay on the phone and are counted rather than deleted.
 * Blocking: run it off the main thread.
 */
class ScanBacklog(private val store: TokenStore, private val roster: RosterDao, private val scans: ScanDao) {

    fun count(): Backlog {
        val waiting = store.load()?.let { scans.countUnsentFor(it.pairing.event.id) } ?: 0
        return Backlog(waiting, scans.countUnsent() - waiting)
    }

    /** The scans that can no longer be sent, oldest first (P3-09d). */
    fun stranded(): List<PendingScan> =
        scans.unsentNotFor(store.load()?.pairing?.event?.id ?: NO_EVENT)

    /**
     * Delete [handedOver], the stranded scans staff have shared with the organizer.
     * Only those: a scan saved since the list was shown is kept. Returns how many.
     */
    fun clearStranded(handedOver: List<PendingScan>): Int {
        if (handedOver.isEmpty()) return 0
        val stillStranded = stranded().map { it.scanUuid }.toSet()
        return scans.deleteUnsent(handedOver.map { it.scanUuid }.filter { it in stillStranded })
    }

    /** Forget the pairing and the roster. Scans are kept, sent or not. */
    fun unpair() {
        store.clear()
        roster.clear()
    }
}

/** Event ids start at 1: this one means "not paired". */
private const val NO_EVENT = -1
