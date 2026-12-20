package nz.co.swimscape.swimtr

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SyncScheduleTest {
    private fun next(outcome: SyncOutcome, state: String?, failures: Int = 0) =
        SyncSchedule.nextDelaySeconds(outcome, state, failures)

    @Test
    fun req_off_06_running_syncsEveryMinute() {
        assertEquals(60L, next(SyncOutcome.SYNCED, "running"))
    }

    @Test
    fun req_off_06_running_keepsTryingEveryMinuteWhenOffline() {
        assertEquals(60L, next(SyncOutcome.OFFLINE, "running", failures = 1))
        assertEquals(60L, next(SyncOutcome.OFFLINE, "running", failures = 20))
    }

    @Test
    fun stateIsMatchedInAnyCase() {
        assertEquals(60L, next(SyncOutcome.OFFLINE, "RUNNING", failures = 9))
    }

    @Test
    fun open_syncsEveryMinute() {
        assertEquals(60L, next(SyncOutcome.SYNCED, "open"))
    }

    @Test
    fun req_off_03_open_backsOffWhenOffline() {
        val delays = (1..7).map { next(SyncOutcome.OFFLINE, "open", failures = it) }
        assertEquals(listOf(60L, 120L, 240L, 480L, 900L, 900L, 900L), delays)
    }

    @Test
    fun otherStates_checkEvery15Minutes() {
        assertEquals(900L, next(SyncOutcome.SYNCED, "draft"))
        assertEquals(900L, next(SyncOutcome.OFFLINE, null, failures = 1))
    }

    @Test
    fun unpaired_stops() {
        assertNull(next(SyncOutcome.UNPAIRED, "running"))
    }
}
