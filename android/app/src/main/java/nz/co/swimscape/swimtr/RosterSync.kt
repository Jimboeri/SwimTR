package nz.co.swimscape.swimtr

import nz.co.swimscape.swimtr.data.RosterDao

/** What a roster refresh found. */
sealed class RosterRefresh {
    /** Still paired; the roster and event details are fresh from the server. */
    data class Updated(val event: EventInfo, val currentPhase: Int?, val swimmers: Int) : RosterRefresh()

    /** Revoked or event closed: the pairing and roster have been cleared (REQ-SEC-04). */
    data class Unpaired(val reason: String) : RosterRefresh()

    /** No usable answer. Keep everything: the app must work with no signal (REQ-OFF-02). */
    object Offline : RosterRefresh()
}

/**
 * Download the event roster into the phone's database (REQ-OFF-01). The call also
 * proves the device token still works. Blocking: run it off the main thread.
 */
class RosterSync(private val api: DeviceApi, private val store: TokenStore, private val roster: RosterDao) {

    fun refresh(): RosterRefresh {
        val stored = store.load() ?: return RosterRefresh.Unpaired("")
        return try {
            val result = api.roster(stored.server, stored.pairing.token)
            roster.replaceRoster(result.entries, result.bands, result.members, result.memberBands)
            store.updateEvent(result.event, result.currentPhase)
            RosterRefresh.Updated(result.event, result.currentPhase, result.entries.size)
        } catch (e: ApiException.NotPaired) {
            // Names are no use once unpaired, so drop them. Unsent scans stay (P3-09c).
            store.clear()
            roster.clear()
            RosterRefresh.Unpaired(e.message ?: "")
        } catch (e: ApiException) {
            // Network trouble, a server error or a captive portal: keep the last roster.
            RosterRefresh.Offline
        }
    }
}
