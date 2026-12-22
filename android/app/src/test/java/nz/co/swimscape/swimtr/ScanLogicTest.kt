package nz.co.swimscape.swimtr

import nz.co.swimscape.swimtr.TapResult.Kind
import nz.co.swimscape.swimtr.data.BandOwner
import nz.co.swimscape.swimtr.data.PendingScan
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ScanLogicTest {
    private var uuids = 0
    private val logic = ScanLogic(clock = { 1_700_000_000_000 }, newUuid = { "uuid-${++uuids}" })

    // Obviously fake people.
    private val personal = BandOwner("04A23B1C", "17", "personal", 5, "Test", "Swimmer", active = true)
    private val loan = personal.copy(tagUid = "DEADBEEF", label = "P3", kind = "loan")
    private val member = personal.copy(entryId = null, entered = false, label = "M1")

    private fun tap(mode: TagMode, owner: BandOwner?, uid: String? = owner?.tagUid ?: "0BADF00D", phase: Int? = null) =
        logic.tap(uid, mode, owner, eventId = 3, phase = phase)

    @Test
    fun knownBand_tagIn_buildsTheScanAndResult() {
        val t = tap(TagMode.TAG_IN, personal)

        assertEquals(PendingScan("uuid-1", 3, "04A23B1C", "in", 1_700_000_000_000, null, false), t.scan)
        assertEquals(Kind.TAGGED_IN, t.result.kind)
        assertEquals("Test Swimmer", t.result.headline)
        assertEquals("Tagged in", t.result.action)
        assertEquals("Band 17 · 04A23B1C", t.result.detail)
        assertTrue(t.result.good)
    }

    @Test
    fun eachMode_recordsItsAction() {
        assertEquals("in", tap(TagMode.TAG_IN, personal).scan!!.action)
        val out = tap(TagMode.TAG_OUT, personal)
        assertEquals("out", out.scan!!.action)
        assertEquals("Tagged out", out.result.action)
        val collect = tap(TagMode.COLLECT, loan)
        assertEquals("collect", collect.scan!!.action)
        assertEquals(Kind.COLLECTED, collect.result.kind)
        assertEquals("Collected: band P3 · out of the water", collect.result.action)
    }

    @Test
    fun req_tag_06_collect_showsTheNameLargeAndTheBandUnderIt() {
        val t = tap(TagMode.COLLECT, loan)
        assertEquals("Test Swimmer", t.result.headline)
        assertEquals("Collected: band P3 · out of the water", t.result.action)
        assertTrue(t.result.good)
    }

    @Test
    fun req_tag_06_collectedAgain_saysSoAndIsStillRecorded() {
        // Still on the phone's roster (not refreshed yet).
        val known = logic.tap("DEADBEEF", TagMode.COLLECT, loan, eventId = 3, phase = null, collectedBefore = true)
        assertEquals(Kind.ALREADY_COLLECTED, known.result.kind)
        assertEquals("Test Swimmer", known.result.headline)
        assertEquals("Already collected on this phone", known.result.action)
        assertEquals("collect", known.scan!!.action)
        assertTrue(known.result.good)

        // After a refresh the collected band is no longer on the roster.
        val gone = logic.tap("DEADBEEF", TagMode.COLLECT, null, eventId = 3, phase = null, collectedBefore = true)
        assertEquals(Kind.ALREADY_COLLECTED, gone.result.kind)
        assertEquals("Band already collected", gone.result.headline)
        assertEquals("DEADBEEF", gone.result.detail)
    }

    @Test
    fun collectedBefore_onlyMattersInCollectMode() {
        val t = logic.tap("DEADBEEF", TagMode.TAG_OUT, loan, eventId = 3, phase = null, collectedBefore = true)
        assertEquals(Kind.TAGGED_OUT, t.result.kind)
    }

    @Test
    fun collectedBefore_personalBandIsStillKept() {
        val t = logic.tap("04A23B1C", TagMode.COLLECT, personal, eventId = 3, phase = null, collectedBefore = true)
        assertEquals(Kind.PERSONAL_NOT_COLLECTED, t.result.kind)
    }

    @Test
    fun everyTap_getsItsOwnUuid() {
        assertEquals("uuid-1", tap(TagMode.TAG_IN, personal).scan!!.scanUuid)
        assertEquals("uuid-2", tap(TagMode.TAG_IN, personal).scan!!.scanUuid)
    }

    @Test
    fun unknownBand_isStillRecorded_withProblemSound() {
        val t = tap(TagMode.TAG_IN, null)

        assertEquals("0BADF00D", t.scan!!.tagUid)
        assertEquals(Kind.UNKNOWN_BAND, t.result.kind)
        assertEquals("Unknown band", t.result.headline)
        assertEquals("0BADF00D", t.result.detail)
        assertFalse(t.result.good)
    }

    @Test
    fun unreadableBand_isNotRecorded() {
        val t = tap(TagMode.TAG_IN, null, uid = null)
        assertNull(t.scan)
        assertEquals("Unreadable band", t.result.headline)
        assertFalse(t.result.good)
    }

    @Test
    fun phase_isRecorded() {
        assertEquals(2, tap(TagMode.TAG_IN, personal, phase = 2).scan!!.phase)
        assertNull(tap(TagMode.TAG_IN, personal).scan!!.phase)
    }

    @Test
    fun groupMemberNotEntered_tagIn_isAddedToTheEvent() {
        val t = tap(TagMode.TAG_IN, member)
        assertEquals(Kind.TAGGED_IN_ADDED, t.result.kind)
        assertEquals("Test Swimmer", t.result.headline)
        assertEquals("Tagged in · added to the event", t.result.action)
        assertTrue(t.result.good)
    }

    @Test
    fun groupMemberNotEntered_tagOutOrCollect_isUnknown() {
        for (mode in listOf(TagMode.TAG_OUT, TagMode.COLLECT)) {
            val t = tap(mode, member)
            assertEquals(mode.name, Kind.UNKNOWN_BAND, t.result.kind)
            assertEquals(mode.action, t.scan!!.action)
        }
    }

    @Test
    fun collect_personalBand_isNotCollected() {
        val t = tap(TagMode.COLLECT, personal)
        assertEquals(Kind.PERSONAL_NOT_COLLECTED, t.result.kind)
        assertEquals("Personal band: they keep it · out of the water", t.result.action)
        assertTrue(t.result.good) // counts as out (P2-07c): a normal beep
        assertEquals("collect", t.scan!!.action) // still recorded, as on the server
    }

    @Test
    fun markedDidNotStart_isWarned() {
        val t = tap(TagMode.TAG_IN, personal.copy(active = false))
        assertEquals(Kind.TAGGED_IN, t.result.kind)
        assertEquals("Tagged in · was marked did not start", t.result.action)
        assertFalse(t.result.good)
    }
}
