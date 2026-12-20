package nz.co.swimscape.swimtr

import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import nz.co.swimscape.swimtr.data.PendingScan
import nz.co.swimscape.swimtr.data.RosterEntry
import nz.co.swimscape.swimtr.data.SwimDatabase
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** P3-09c: unpairing, revoking or re-pairing never loses a scan silently (REQ-OFF-02/03). */
@RunWith(RobolectricTestRunner::class)
class ScanBacklogTest {
    private val web = MockWebServer()
    private lateinit var db: SwimDatabase
    private val store = TokenStore(FakeStore(), FakeCipher())
    private lateinit var backlog: ScanBacklog

    private fun event(id: Int) = EventInfo(id, "Test swim $id", "2026-12-20", "", "single_tag_in", "running")

    @Before
    fun setUp() {
        web.start()
        db = Room.inMemoryDatabaseBuilder(ApplicationProvider.getApplicationContext(), SwimDatabase::class.java)
            .allowMainThreadQueries()
            .build()
        store.save(web.url("/").toString(), Pairing("fake-token", 7, "Exit 1", event(3)))
        backlog = ScanBacklog(store, db.roster(), db.scans())
    }

    @After
    fun tearDown() {
        db.close()
        web.shutdown()
    }

    private fun saved(uuid: String, eventId: Int = 3, sent: Boolean = false) {
        db.scans().add(PendingScan(uuid, eventId, "04A23B1C", "in", 1_766_199_990_000, null))
        if (sent) db.scans().markSent(listOf(uuid))
    }

    @Test
    fun count_waitingIsThisEventOnly_otherEventsAreStranded() {
        saved("a")
        saved("b")
        saved("c", sent = true)
        saved("old", eventId = 2)

        assertEquals(Backlog(waiting = 2, stranded = 1), backlog.count())
    }

    @Test
    fun req_off_02_unpair_keepsUnsentScansAndCountsThemAsStranded() {
        saved("a")
        saved("b")
        db.roster().replaceRoster(listOf(RosterEntry(1, 11, "Test", "Swimmer-A", true)), emptyList())

        backlog.unpair()

        assertNull(store.load())
        assertEquals(0, db.roster().countEntries())
        assertEquals(2, db.scans().countUnsent())
        assertEquals(Backlog(waiting = 0, stranded = 2), backlog.count())
    }

    @Test
    fun req_off_02_revoked_scansAreKeptAndShownAsNeverSent() {
        saved("a")
        web.enqueue(MockResponse().setResponseCode(401).setBody("""{"detail": "This phone was revoked."}"""))

        RosterSync(DeviceApi(), store, db.roster()).refresh()

        assertNull(store.load())
        assertEquals(Backlog(waiting = 0, stranded = 1), backlog.count())
    }

    @Test
    fun req_off_02_repairedToAnotherEvent_oldScansAreNotSentWithTheNewToken() {
        saved("old", eventId = 3)
        backlog.unpair()
        store.save(web.url("/").toString(), Pairing("new-token", 8, "Exit 1", event(4)))
        saved("new", eventId = 4)
        web.enqueue(
            MockResponse().setBody(
                JSONObject()
                    .put("server_time", "2025-12-20T03:06:40+00:00")
                    .put("clock_offset_ms", 0)
                    .put("results", org.json.JSONArray().put(JSONObject().put("scan_uuid", "new").put("result", "stored")))
                    .toString(),
            ),
        )

        ScanSync(DeviceApi(), store, db.scans()).syncOnce()

        val sent = JSONObject(web.takeRequest().body.readUtf8()).getJSONArray("scans")
        assertEquals(1, sent.length())
        assertEquals("new", sent.getJSONObject(0).getString("scan_uuid"))
        assertEquals(Backlog(waiting = 0, stranded = 1), backlog.count())
    }
}
