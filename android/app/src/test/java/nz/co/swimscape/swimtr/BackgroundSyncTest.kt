package nz.co.swimscape.swimtr

import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.WorkInfo
import nz.co.swimscape.swimtr.data.PendingScan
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

@RunWith(RobolectricTestRunner::class)
class BackgroundSyncTest {
    private val web = MockWebServer()
    private lateinit var db: SwimDatabase
    private val store = TokenStore(FakeStore(), FakeCipher())
    private val statusStore = FakeStore()
    private val status = SyncStatus(statusStore)
    private val now = 1_766_200_000_000

    @Before
    fun setUp() {
        web.start()
        db = Room.inMemoryDatabaseBuilder(ApplicationProvider.getApplicationContext(), SwimDatabase::class.java)
            .allowMainThreadQueries()
            .build()
        val event = EventInfo(3, "Test swim", "2026-12-20", "", "single_tag_in", "open")
        store.save(web.url("/").toString(), Pairing("fake-token", 7, "Exit 1", event))
    }

    @After
    fun tearDown() {
        db.close()
        web.shutdown()
    }

    private fun sync() = BackgroundSync(
        RosterSync(DeviceApi(), store, db.roster()),
        ScanSync(DeviceApi(), store, db.scans(), clock = { now }),
        store,
        status,
        clock = { now },
    )

    private fun roster(state: String) = MockResponse().setBody(
        """{"event": {"id": 3, "name": "Test swim", "date": "2026-12-20", "site": "",
            "mode": "single_tag_in", "state": "$state"}, "current_phase": null, "swimmers": []}""",
    )

    private fun uploaded(vararg uuids: String) = MockResponse().setBody(
        JSONObject()
            .put("server_time", "2025-12-20T03:06:40+00:00")
            .put("clock_offset_ms", 0)
            .put(
                "results",
                org.json.JSONArray(uuids.map { JSONObject().put("scan_uuid", it).put("result", "stored") }),
            ).toString(),
    )

    @Test
    fun req_off_06_running_sendsAnEmptyBatchAndBooksTheNextInAMinute() {
        web.enqueue(roster("running"))
        web.enqueue(uploaded())

        val plan = sync().run(failuresBefore = 0)

        assertEquals(SyncPlan(SyncOutcome.SYNCED, 60L, 0), plan)
        assertEquals("/api/v1/roster/", web.takeRequest().path)
        val upload = web.takeRequest()
        assertEquals("/api/v1/scans/", upload.path)
        val body = JSONObject(upload.body.readUtf8())
        assertEquals(0, body.getJSONArray("scans").length())
        assertEquals(0, body.getInt("waiting"))
        assertEquals(SyncState(SyncOutcome.SYNCED, now, ""), status.load())
    }

    @Test
    fun req_off_03_savedScansAreSent() {
        db.scans().add(PendingScan("a", 3, "04A23B1C", "in", now - 5_000, null))
        web.enqueue(roster("running"))
        web.enqueue(uploaded("a"))

        sync().run(failuresBefore = 0)

        assertEquals(0, db.scans().countUnsent())
    }

    @Test
    fun req_off_03_offline_keepsScansCountsFailuresAndBacksOff() {
        db.scans().add(PendingScan("a", 3, "04A23B1C", "in", now - 5_000, null))
        status.record(SyncOutcome.SYNCED, now - 60_000)
        web.enqueue(MockResponse().setResponseCode(502))

        val plan = sync().run(failuresBefore = 2)

        // Third failure in a row while Open: wait 4 minutes.
        assertEquals(SyncPlan(SyncOutcome.OFFLINE, 240L, 3), plan)
        assertEquals(1, db.scans().countUnsent())
        assertEquals(1, web.requestCount) // no upload without a roster answer
        // The last good sync time is kept for the screen.
        assertEquals(SyncState(SyncOutcome.OFFLINE, now - 60_000, ""), status.load())
    }

    @Test
    fun uploadFailure_countsAsOffline() {
        web.enqueue(roster("running"))
        web.enqueue(MockResponse().setResponseCode(500))

        assertEquals(SyncPlan(SyncOutcome.OFFLINE, 60L, 1), sync().run(failuresBefore = 0))
    }

    @Test
    fun unpaired_stopsAndKeepsTheReasonForTheScreen() {
        db.scans().add(PendingScan("a", 3, "04A23B1C", "in", now - 5_000, null))
        web.enqueue(MockResponse().setResponseCode(401).setBody("""{"detail": "This event is closed."}"""))

        val plan = sync().run(failuresBefore = 0)

        assertEquals(SyncOutcome.UNPAIRED, plan.outcome)
        assertNull(plan.delaySeconds)
        assertNull(store.load())
        assertEquals(1, db.scans().countUnsent()) // scans stay (P3-09c)
        assertEquals(SyncOutcome.UNPAIRED, status.load().outcome)
    }

    @Test
    fun syncStatus_unreadableValuesCountAsNoSync() {
        statusStore.replaceAll(mapOf("outcome" to "SOMETHING_ELSE", "last_ok_ms" to "x"))

        assertEquals(SyncState(null, null, ""), status.load())
    }

    @Test
    fun req_off_03_sendSoon_sendsScansWithoutARosterCall() {
        db.scans().add(PendingScan("a", 3, "04A23B1C", "in", now - 2_000, null))
        web.enqueue(uploaded("a"))

        assertEquals(SyncResult.Done(sent = 1, waiting = 0), sync().sendSoon())

        assertEquals("/api/v1/scans/", web.takeRequest().path)
        assertEquals(1, web.requestCount)
        assertEquals(0, db.scans().countUnsent())
        assertEquals(SyncState(SyncOutcome.SYNCED, now, ""), status.load())
    }

    @Test
    fun sendSoon_offline_leavesTheStatusToTheMinuteSync() {
        status.record(SyncOutcome.SYNCED, now - 60_000)
        db.scans().add(PendingScan("a", 3, "04A23B1C", "in", now - 2_000, null))
        web.enqueue(MockResponse().setResponseCode(502))

        assertEquals(SyncResult.Offline, sync().sendSoon())

        assertEquals(1, db.scans().countUnsent())
        assertEquals(SyncState(SyncOutcome.SYNCED, now - 60_000, ""), status.load())
    }

    @Test
    fun req_off_03_soonPolicy_oneWaitingSyncServesABurstOfTaps() {
        assertEquals(ExistingWorkPolicy.APPEND_OR_REPLACE, SyncWorker.soonPolicy(emptyList()))
        assertNull(SyncWorker.soonPolicy(listOf(WorkInfo.State.ENQUEUED)))
        // Uploading now: book one to run after it, unless one is already waiting behind it.
        assertEquals(ExistingWorkPolicy.APPEND_OR_REPLACE, SyncWorker.soonPolicy(listOf(WorkInfo.State.RUNNING)))
        assertNull(SyncWorker.soonPolicy(listOf(WorkInfo.State.RUNNING, WorkInfo.State.BLOCKED)))
        assertEquals(ExistingWorkPolicy.APPEND_OR_REPLACE, SyncWorker.soonPolicy(listOf(WorkInfo.State.SUCCEEDED)))
    }

    @Test
    fun soonRequest_isAOneShotAFewSecondsLater() {
        val request = SyncWorker.request(SyncWorker.SOON_SECONDS, 0, oneShot = true)

        assertEquals(5_000L, request.workSpec.initialDelay)
        assertEquals(true, request.workSpec.input.getBoolean("one_shot", false))
        assertEquals(NetworkType.CONNECTED, request.workSpec.constraints.requiredNetworkType)
        assertEquals(false, SyncWorker.request(60, 0).workSpec.input.getBoolean("one_shot", true))
    }

    @Test
    fun workerRequest_waitsForANetworkAndCarriesTheFailureCount() {
        val request = SyncWorker.request(delaySeconds = 60, failures = 2)

        assertEquals(NetworkType.CONNECTED, request.workSpec.constraints.requiredNetworkType)
        assertEquals(60_000L, request.workSpec.initialDelay)
        assertEquals(2, request.workSpec.input.getInt("failures", -1))
    }
}
