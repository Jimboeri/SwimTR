package nz.co.swimscape.swimtr

/** A start the phone can offer now (REQ-EVT-06). */
sealed class StartChoice(val action: String, val expectedPhase: Int?) {
    /** Open → Running. [massStart]: every entered swimmer is then in the water (REQ-EVT-02). */
    data class Event(val massStart: Boolean) : StartChoice("start_event", null)

    /** Multi-leg: start phase [next]; [current] is the phase the phone last heard. */
    data class Phase(val current: Int, val next: Int) : StartChoice("start_phase", current)

    companion object {
        /**
         * The Start button for this event, or null when there is none. Only mass start and
         * multi-leg events are started from a phone; a tag-in event is started on the dashboard.
         */
        fun forEvent(event: EventInfo, currentPhase: Int?): StartChoice? {
            val mode = event.mode.lowercase()
            return when (event.state.lowercase()) {
                "open" -> when (mode) {
                    MASS_START -> Event(massStart = true)
                    MULTI_LEG -> Event(massStart = false)
                    else -> null
                }
                "running" -> if (mode == MULTI_LEG) {
                    val current = currentPhase ?: 0
                    Phase(current, current + 1)
                } else {
                    null
                }
                else -> null
            }
        }

        private const val MASS_START = "single_auto"
        private const val MULTI_LEG = "multi_leg"
    }
}

/** What happened when staff pressed Start. */
sealed class StartOutcome {
    data class Started(val event: EventInfo, val currentPhase: Int?) : StartOutcome()

    /** Someone else got there first (409): the phone now shows the event as it is. */
    data class AlreadyChanged(val message: String, val event: EventInfo, val currentPhase: Int?) : StartOutcome()

    /** Nothing was started: no signal, or the server said no. Never retried by itself. */
    data class NotStarted(val message: String) : StartOutcome()

    /** The token no longer works. */
    data class Unpaired(val message: String) : StartOutcome()
}

/**
 * Start the event or phase straight away (REQ-TAG-05). The app has already asked for
 * confirmation. Online only and never queued: a start that runs minutes later could put
 * every swimmer in the water at the wrong time. Blocking: run it off the main thread.
 */
class EventStarter(private val api: DeviceApi, private val store: TokenStore) {

    fun start(choice: StartChoice): StartOutcome {
        val stored = store.load() ?: return StartOutcome.Unpaired("")
        return try {
            val reply = api.start(stored.server, stored.pairing.token, choice.action, choice.expectedPhase)
            // Either way the reply is the event as it is now: keep it, so the screen and
            // new scans catch up without waiting for the next sync.
            store.updateEvent(reply.event, reply.currentPhase)
            if (reply.started) {
                StartOutcome.Started(reply.event, reply.currentPhase)
            } else {
                StartOutcome.AlreadyChanged(reply.message, reply.event, reply.currentPhase)
            }
        } catch (e: ApiException.NotPaired) {
            StartOutcome.Unpaired(e.message ?: "")
        } catch (e: ApiException) {
            StartOutcome.NotStarted(e.message ?: "")
        }
    }
}
