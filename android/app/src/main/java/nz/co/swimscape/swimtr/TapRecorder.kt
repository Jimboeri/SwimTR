package nz.co.swimscape.swimtr

import nz.co.swimscape.swimtr.data.BandOwner
import nz.co.swimscape.swimtr.data.ScanDao

/**
 * Save first, then feedback (REQ-OFF-02): a tap is only shown as done once its scan is
 * on the phone. Blocking: run it off the main thread (the NFC callback thread is fine).
 */
class TapRecorder(private val scans: ScanDao, private val logic: ScanLogic = ScanLogic()) {

    fun record(tagUid: String?, mode: TagMode, owner: BandOwner?, eventId: Int, phase: Int?): Tap {
        // Checked before this tap is saved, so only an earlier collect counts.
        val collectedBefore = mode == TagMode.COLLECT && tagUid != null &&
            runCatching { scans.collectedHere(eventId, tagUid) }.getOrDefault(false)
        val tap = logic.tap(tagUid, mode, owner, eventId, phase, collectedBefore)
        val scan = tap.scan ?: return tap
        return try {
            scans.add(scan) // false only for a UUID already saved: it is on the phone
            tap
        } catch (e: Exception) {
            // Storage full or the database broken: say so loudly, never pretend.
            tap.copy(scan = null, result = tap.result.copy(notSaved = true))
        }
    }
}
