package nz.co.swimscape.swimtr

import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import nz.co.swimscape.swimtr.data.PendingScan
import nz.co.swimscape.swimtr.data.RosterBand
import nz.co.swimscape.swimtr.data.RosterEntry
import nz.co.swimscape.swimtr.data.ScanAction
import nz.co.swimscape.swimtr.data.SwimDatabase
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)
class RosterSyncTest {
    private val web = MockWebServer()
    private lateinit var db: SwimDatabase
    private val store = TokenStore(FakeStore(), FakeCipher())
    private lateinit var sync: RosterSync
    private val event = EventInfo(12, "Test swim", "2026-12-20", "", "multi_leg", "open")

    // Obviously fake people (CLAUDE.md: no real personal data in fixtures).
    private val roster = """
        {"event": {"id": 12, "name": "Test swim", "date": "2026-12-20", "site": "",
                   "mode": "multi_leg", "state": "running"},
         "current_phase": 2,
         "swimmers": [
           {"entry_id": 1, "swimmer_id": 11, "first_name": "Test", "last_name": "Swimmer-A",
            "active": true,
            "bands": [{"tag_uid": "04A23B1C", "label": "17", "kind": "personal"},
                      {"tag_uid": "DEADBEEF", "label": "P3", "kind": "loan"}]},
           {"entry_id": 2, "swimmer_id": 12, "first_name": "Test", "last_name": "Swimmer-B",
            "active": false, "bands": []}
         ],
         "members": [
           {"swimmer_id": 13, "first_name": "Test", "last_name": "Member-C",
            "bands": [{"tag_uid": "0BADF00D", "label": "M1", "kind": "personal"}]}
         ]}
    """.trimIndent()

    @Before
    fun setUp() {
        web.start()
        db = Room.inMemoryDatabaseBuilder(ApplicationProvider.getApplicationContext(), SwimDatabase::class.java)
            .allowMainThreadQueries()
            .build()
        store.save(web.url("/").toString(), Pairing("fake-token", 7, "Exit 1", event))
        sync = RosterSync(DeviceApi(), store, db.roster())
    }

    @After
    fun tearDown() {
        db.close()
        web.shutdown()
    }

    private fun oldRoster() = db.roster().replaceRoster(
        listOf(RosterEntry(9, 19, "Old", "Swimmer-Z", true)),
        listOf(RosterBand("CAFEF00D", 9, "99", "personal")),
    )

    @Test
    fun refresh_replacesTheRosterAndStoresEventState() {
        oldRoster()
        web.enqueue(MockResponse().setBody(roster))

        val result = sync.refresh()

        assertEquals(RosterRefresh.Updated(event.copy(state = "running"), 2, 2), result)
        val request = web.takeRequest()
        assertEquals("/api/v1/roster/", request.path)
        assertEquals("Device fake-token", request.getHeader("Authorization"))

        assertEquals(listOf("Swimmer-A", "Swimmer-B"), db.roster().entries().map { it.lastName })
        assertNull(db.roster().findByTagUid("CAFEF00D"))
        assertEquals("Test Swimmer-A", db.roster().findByTagUid("DEADBEEF")!!.name)
        val member = db.roster().findByTagUid("0BADF00D")!!
        assertEquals("Test Member-C", member.name)
        assertEquals(false, member.entered)

        val stored = store.load()!!
        assertEquals("running", stored.pairing.event.state)
        assertEquals(2, stored.currentPhase)
    }

    @Test
    fun refresh_emptyRoster_clearsTheOldOne() {
        oldRoster()
        web.enqueue(
            MockResponse().setBody(
                """{"event": {"id": 12, "name": "Test swim", "date": "2026-12-20", "site": "",
                   "mode": "multi_leg", "state": "open"}, "current_phase": null, "swimmers": []}""",
            ),
        )
        assertEquals(RosterRefresh.Updated(event, null, 0), sync.refresh())
        assertEquals(0, db.roster().countEntries())
        assertNull(store.load()!!.currentPhase)
    }

    @Test
    fun refresh_revoked_unpairsAndDropsRosterButKeepsUnsentScans() {
        oldRoster()
        db.scans().add(PendingScan("uuid-1", 12, "CAFEF00D", ScanAction.TAG_IN, 1_000))
        web.enqueue(MockResponse().setResponseCode(401).setBody("""{"detail": "This device has been revoked."}"""))

        assertEquals(RosterRefresh.Unpaired("This device has been revoked."), sync.refresh())
        assertNull(store.load())
        assertEquals(0, db.roster().countEntries())
        assertEquals(1, db.scans().countUnsent())
    }

    @Test
    fun refresh_eventClosed_unpairs() {
        web.enqueue(MockResponse().setResponseCode(401).setBody("""{"detail": "This event is closed."}"""))
        assertEquals(RosterRefresh.Unpaired("This event is closed."), sync.refresh())
        assertNull(store.load())
    }

    @Test
    fun refresh_noSignalOrServerError_keepsEverything() {
        oldRoster()
        web.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AT_START))
        assertEquals(RosterRefresh.Offline, sync.refresh())
        web.enqueue(MockResponse().setResponseCode(500))
        assertEquals(RosterRefresh.Offline, sync.refresh())
        web.enqueue(MockResponse().setBody("<html>Sign in to Wi-Fi</html>"))
        assertEquals(RosterRefresh.Offline, sync.refresh())

        assertNotNull(store.load())
        assertEquals(1, db.roster().countEntries())
    }

    @Test
    fun refresh_forbidden_keepsPairing() {
        // The server answers 401 for a revoked token or closed event. A 403 is not a
        // clear "unpaired", so the phone keeps its pairing and roster.
        oldRoster()
        web.enqueue(MockResponse().setResponseCode(403).setBody("""{"detail": "Forbidden."}"""))
        assertEquals(RosterRefresh.Offline, sync.refresh())
        assertNotNull(store.load())
        assertEquals(1, db.roster().countEntries())
    }

    @Test
    fun refresh_badBandId_keepsTheOldRoster() {
        oldRoster()
        web.enqueue(MockResponse().setBody(roster.replace("DEADBEEF", "not-hex")))
        assertEquals(RosterRefresh.Offline, sync.refresh())
        assertEquals(9, db.roster().findByTagUid("CAFEF00D")!!.entryId)
    }

    @Test
    fun refresh_notPaired_doesNothing() {
        store.clear()
        assertEquals(RosterRefresh.Unpaired(""), sync.refresh())
        assertEquals(0, web.requestCount)
    }
}
