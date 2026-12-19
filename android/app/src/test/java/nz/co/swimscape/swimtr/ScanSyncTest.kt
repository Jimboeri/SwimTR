package nz.co.swimscape.swimtr

import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import nz.co.swimscape.swimtr.data.PendingScan
import nz.co.swimscape.swimtr.data.SwimDatabase
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)
class ScanSyncTest {
    private val web = MockWebServer()
    private lateinit var db: SwimDatabase
    private val store = TokenStore(FakeStore(), FakeCipher())
    private val event = EventInfo(3, "Test swim", "2026-12-20", "", "single_tag_in", "running")

    @Before
    fun setUp() {
        web.start()
        db = Room.inMemoryDatabaseBuilder(ApplicationProvider.getApplicationContext(), SwimDatabase::class.java)
            .allowMainThreadQueries()
            .build()
        store.save(web.url("/").toString(), Pairing("fake-token", 7, "Exit 1", event))
    }

    @After
    fun tearDown() {
        db.close()
        web.shutdown()
    }

    private fun sync(batchSize: Int = 100) =
        ScanSync(DeviceApi(), store, db.scans(), clock = { 1_766_200_000_000 }, batchSize = batchSize)

    private fun saved(uuid: String, time: Long, eventId: Int = 3, phase: Int? = null) =
        PendingScan(uuid, eventId, "04A23B1C", "in", time, phase).also { db.scans().add(it) }

    private fun reply(vararg results: Pair<String, String>) = MockResponse().setBody(
        JSONObject()
            .put("server_time", "2025-12-20T03:06:40+00:00")
            .put("clock_offset_ms", 0)
            .put(
                "results",
                org.json.JSONArray(
                    results.map { (uuid, result) ->
                        JSONObject().put("scan_uuid", uuid).put("result", result).put("outcome", "matched")
                    },
                ),
            ).toString(),
    )

    @Test
    fun success_sendsScansAndMarksThemSent() {
        saved("a", 1_766_199_990_000, phase = 2)
        saved("b", 1_766_199_995_000)
        web.enqueue(reply("a" to "stored", "b" to "stored"))

        assertEquals(SyncResult.Done(sent = 2, waiting = 0), sync().syncOnce())

        val request = web.takeRequest()
        assertEquals("/api/v1/scans/", request.path)
        assertEquals("Device fake-token", request.getHeader("Authorization"))
        val body = JSONObject(request.body.readUtf8())
        assertEquals("2025-12-20T03:06:40Z", body.getString("device_now"))
        assertEquals(0, body.getInt("waiting"))
        val first = body.getJSONArray("scans").getJSONObject(0)
        assertEquals("a", first.getString("scan_uuid"))
        assertEquals("04A23B1C", first.getString("tag_uid"))
        assertEquals("in", first.getString("action"))
        assertEquals("2025-12-20T03:06:30Z", first.getString("device_time"))
        assertEquals(2, first.getInt("phase"))
        assertEquals(0, db.scans().countUnsent())
    }

    @Test
    fun serverError_marksNothing() {
        saved("a", 1_000)
        web.enqueue(MockResponse().setResponseCode(500))
        assertEquals(SyncResult.Offline, sync().syncOnce())
        assertEquals(1, db.scans().countUnsent())
    }

    @Test
    fun noSignal_marksNothing() {
        saved("a", 1_000)
        web.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AT_START))
        assertEquals(SyncResult.Offline, sync().syncOnce())
        assertEquals(1, db.scans().countUnsent())
    }

    @Test
    fun duplicateResend_isMarkedSent() {
        saved("a", 1_000)
        web.enqueue(reply("a" to "duplicate"))
        assertEquals(SyncResult.Done(1, 0), sync().syncOnce())
        assertEquals(0, db.scans().countUnsent())
    }

    @Test
    fun rejectedScan_staysUnsent_andSyncStops() {
        saved("bad", 1_000)
        saved("good", 2_000)
        web.enqueue(reply("bad" to "rejected", "good" to "stored"))

        assertEquals(SyncResult.Done(sent = 1, waiting = 1), sync().syncOnce())
        assertEquals(listOf("bad"), db.scans().unsent().map { it.scanUuid })
        assertEquals(1, web.requestCount)
    }

    @Test
    fun nothingToSend_sendsAHeartbeat() {
        web.enqueue(reply())
        assertEquals(SyncResult.Done(0, 0), sync().syncOnce())
        assertEquals(0, JSONObject(web.takeRequest().body.readUtf8()).getJSONArray("scans").length())
    }

    @Test
    fun manyScans_goInBatches_withWaitingCount() {
        saved("a", 1_000)
        saved("b", 2_000)
        saved("c", 3_000)
        web.enqueue(reply("a" to "stored", "b" to "stored"))
        web.enqueue(reply("c" to "stored"))

        assertEquals(SyncResult.Done(3, 0), sync(batchSize = 2).syncOnce())
        assertEquals(1, JSONObject(web.takeRequest().body.readUtf8()).getInt("waiting"))
        assertEquals(0, JSONObject(web.takeRequest().body.readUtf8()).getInt("waiting"))
    }

    @Test
    fun revoked_keepsTheScans() {
        saved("a", 1_000)
        web.enqueue(MockResponse().setResponseCode(401).setBody("""{"detail": "This device has been revoked."}"""))
        assertEquals(SyncResult.Unpaired("This device has been revoked."), sync().syncOnce())
        assertEquals(1, db.scans().countUnsent())
    }

    @Test
    fun otherEventsScans_areNotSent() {
        saved("old", 1_000, eventId = 2)
        saved("now", 2_000)
        web.enqueue(reply("now" to "stored"))

        assertEquals(SyncResult.Done(1, 0), sync().syncOnce())
        val sent = JSONObject(web.takeRequest().body.readUtf8()).getJSONArray("scans")
        assertEquals(1, sent.length())
        assertEquals(listOf("old"), db.scans().unsent().map { it.scanUuid })
    }
}
