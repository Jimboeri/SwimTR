package nz.co.swimscape.swimtr.data

import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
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
class SwimDatabaseTest {
    private lateinit var db: SwimDatabase
    private val roster get() = db.roster()
    private val scans get() = db.scans()

    // Obviously fake people (CLAUDE.md: no real personal data in fixtures).
    private val ada = RosterEntry(entryId = 1, swimmerId = 11, firstName = "Test", lastName = "Swimmer-A", active = true)
    private val bob = RosterEntry(entryId = 2, swimmerId = 12, firstName = "Test", lastName = "Swimmer-B", active = false)

    @Before
    fun setUp() {
        db = Room.inMemoryDatabaseBuilder(ApplicationProvider.getApplicationContext(), SwimDatabase::class.java)
            .allowMainThreadQueries()
            .build()
    }

    @After
    fun tearDown() = db.close()

    private fun scan(uuid: String, time: Long, uid: String = "04A23B1C", sent: Boolean = false) =
        PendingScan(uuid, eventId = 3, tagUid = uid, action = ScanAction.TAG_IN, deviceTimeMs = time, sent = sent)

    @Test
    fun findByTagUid_givesTheOwner_includingInactive() {
        roster.replaceRoster(
            listOf(ada, bob),
            listOf(
                RosterBand("04A23B1C", 1, "17", "personal"),
                RosterBand("DEADBEEF", 1, "P3", "pool"),
                RosterBand("CAFEF00D", 2, "18", "personal"),
            ),
        )
        val owner = roster.findByTagUid("DEADBEEF")!!
        assertEquals(1, owner.entryId)
        assertEquals("Test Swimmer-A", owner.name)
        assertEquals("pool", owner.kind)
        assertFalse(roster.findByTagUid("CAFEF00D")!!.active)
    }

    @Test
    fun findByTagUid_unknownBand_isNull() {
        roster.replaceRoster(listOf(ada), listOf(RosterBand("04A23B1C", 1, "17", "personal")))
        assertNull(roster.findByTagUid("0000000000"))
    }

    @Test
    fun replaceRoster_dropsTheOldRoster() {
        roster.replaceRoster(listOf(ada, bob), listOf(RosterBand("04A23B1C", 1, "17", "personal")))
        roster.replaceRoster(listOf(bob), listOf(RosterBand("CAFEF00D", 2, "18", "personal")))

        assertEquals(listOf(bob), roster.entries())
        assertNull(roster.findByTagUid("04A23B1C"))
        assertEquals("Test Swimmer-B", roster.findByTagUid("CAFEF00D")!!.name)
    }

    @Test
    fun replaceRoster_badData_keepsTheOldRoster() {
        roster.replaceRoster(listOf(ada), listOf(RosterBand("04A23B1C", 1, "17", "personal")))
        try {
            // Band for an entry that isn't in the roster: the whole swap is rolled back.
            roster.replaceRoster(listOf(bob), listOf(RosterBand("CAFEF00D", 99, "18", "personal")))
        } catch (e: Exception) {
            // expected
        }
        assertEquals(listOf(ada), roster.entries())
        assertEquals(1, roster.findByTagUid("04A23B1C")!!.entryId)
    }

    @Test
    fun clearRoster_removesEverything() {
        roster.replaceRoster(listOf(ada), listOf(RosterBand("04A23B1C", 1, "17", "personal")))
        roster.clear()
        assertEquals(0, roster.countEntries())
        assertNull(roster.findByTagUid("04A23B1C"))
    }

    @Test
    fun addScan_thenUnsentAndCount() {
        assertTrue(scans.add(scan("uuid-1", 1_000)))
        assertEquals(1, scans.countUnsent())
        assertEquals(listOf(scan("uuid-1", 1_000)), scans.unsent())
    }

    @Test
    fun addScan_sameUuidTwice_isStoredOnce() {
        assertTrue(scans.add(scan("uuid-1", 1_000)))
        assertFalse(scans.add(scan("uuid-1", 2_000, uid = "DEADBEEF")))
        assertEquals(1, scans.countUnsent())
        assertEquals("04A23B1C", scans.get("uuid-1")!!.tagUid)
    }

    @Test
    fun unsent_isOldestFirst_andLimited() {
        scans.add(scan("c", 3_000))
        scans.add(scan("a", 1_000))
        scans.add(scan("b", 2_000))
        assertEquals(listOf("a", "b", "c"), scans.unsent().map { it.scanUuid })
        assertEquals(listOf("a", "b"), scans.unsent(limit = 2).map { it.scanUuid })
    }

    @Test
    fun markSent_removesFromUnsentButKeepsTheScan() {
        scans.add(scan("a", 1_000))
        scans.add(scan("b", 2_000))
        scans.add(scan("c", 3_000))

        assertEquals(2, scans.markSent(listOf("a", "c", "not-there")))

        assertEquals(listOf("b"), scans.unsent().map { it.scanUuid })
        assertEquals(1, scans.countUnsent())
        assertTrue(scans.get("a")!!.sent)
    }

    @Test
    fun phase_isOptional() {
        scans.add(scan("a", 1_000).copy(phase = 2))
        scans.add(scan("b", 2_000))
        assertEquals(listOf(2, null), scans.unsent().map { it.phase })
    }

    private val mo = RosterMember(swimmerId = 30, firstName = "Test", lastName = "Member-M")

    @Test
    fun findByTagUid_groupMemberNotEntered_isFoundAsNotEntered() {
        roster.replaceRoster(
            listOf(ada),
            listOf(RosterBand("04A23B1C", 1, "17", "personal")),
            listOf(mo),
            listOf(RosterMemberBand("0BADF00D", 30, "M1", "personal")),
        )
        val owner = roster.findByTagUid("0BADF00D")!!
        assertEquals("Test Member-M", owner.name)
        assertFalse(owner.entered)
        assertNull(owner.entryId)
        assertTrue(roster.findByTagUid("04A23B1C")!!.entered)
        assertEquals(1, roster.countMembers())
    }

    @Test
    fun findByTagUid_enteredWinsOverMember() {
        roster.replaceRoster(
            listOf(ada),
            listOf(RosterBand("04A23B1C", 1, "17", "personal")),
            listOf(mo),
            listOf(RosterMemberBand("04A23B1C", 30, "M1", "personal")),
        )
        assertEquals(1, roster.findByTagUid("04A23B1C")!!.entryId)
    }

    @Test
    fun replaceAndClear_includeMembers() {
        roster.replaceRoster(listOf(ada), emptyList(), listOf(mo), listOf(RosterMemberBand("0BADF00D", 30, "M1", "personal")))
        roster.replaceRoster(listOf(ada), emptyList())
        assertNull(roster.findByTagUid("0BADF00D"))
        assertEquals(0, roster.countMembers())

        roster.replaceRoster(listOf(ada), emptyList(), listOf(mo), listOf(RosterMemberBand("0BADF00D", 30, "M1", "personal")))
        roster.clear()
        assertEquals(0, roster.countMembers())
    }
}
