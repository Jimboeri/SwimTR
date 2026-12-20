package nz.co.swimscape.swimtr

import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import nz.co.swimscape.swimtr.data.BandOwner
import nz.co.swimscape.swimtr.data.PendingScan
import nz.co.swimscape.swimtr.data.ScanDao
import nz.co.swimscape.swimtr.data.SwimDatabase
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)
class TapRecorderTest {
    private lateinit var db: SwimDatabase
    private lateinit var recorder: TapRecorder
    private val owner = BandOwner("04A23B1C", "17", "personal", 5, "Test", "Swimmer", active = true)

    @Before
    fun setUp() {
        db = Room.inMemoryDatabaseBuilder(ApplicationProvider.getApplicationContext(), SwimDatabase::class.java)
            .allowMainThreadQueries()
            .build()
        recorder = TapRecorder(db.scans(), ScanLogic(clock = { 1_000 }))
    }

    @After
    fun tearDown() = db.close()

    @Test
    fun knownBand_isSavedBeforeItIsShown() {
        val tap = recorder.record("04A23B1C", TagMode.TAG_IN, owner, eventId = 3, phase = null)

        assertEquals(tap.scan, db.scans().get(tap.scan!!.scanUuid))
        assertEquals(1, db.scans().countUnsent())
        assertEquals("Tagged in", tap.result.action)
        assertTrue(tap.result.good)
    }

    @Test
    fun unknownBand_isSavedToo() {
        val tap = recorder.record("0BADF00D", TagMode.TAG_OUT, null, eventId = 3, phase = null)
        assertEquals("out", db.scans().get(tap.scan!!.scanUuid)!!.action)
        assertFalse(tap.result.good)
    }

    @Test
    fun req_tag_06_secondCollectOfABand_isAlreadyCollected() {
        val pool = owner.copy(tagUid = "DEADBEEF", label = "P3", kind = "pool")

        val first = recorder.record("DEADBEEF", TagMode.COLLECT, pool, eventId = 3, phase = null)
        val second = recorder.record("DEADBEEF", TagMode.COLLECT, null, eventId = 3, phase = null)
        val otherEvent = recorder.record("DEADBEEF", TagMode.COLLECT, pool, eventId = 4, phase = null)

        assertEquals(TapResult.Kind.COLLECTED, first.result.kind)
        assertEquals(TapResult.Kind.ALREADY_COLLECTED, second.result.kind)
        assertEquals(TapResult.Kind.COLLECTED, otherEvent.result.kind)
        assertEquals(3, db.scans().countUnsent()) // every tap is recorded
    }

    @Test
    fun unreadableBand_savesNothing() {
        val tap = recorder.record(null, TagMode.TAG_IN, null, eventId = 3, phase = null)
        assertNull(tap.scan)
        assertEquals(0, db.scans().countUnsent())
    }

    @Test
    fun saveFailure_isShownAsNotSaved() {
        val broken = object : ScanDao by db.scans() {
            override fun add(scan: PendingScan): Boolean = throw IllegalStateException("disk full")
        }
        val tap = TapRecorder(broken).record("04A23B1C", TagMode.TAG_IN, owner, eventId = 3, phase = null)

        assertNull(tap.scan)
        assertTrue(tap.result.notSaved)
        assertEquals("NOT SAVED · tap again", tap.result.action)
        assertFalse(tap.result.good)
        assertEquals("Test Swimmer", tap.result.headline)
    }
}
