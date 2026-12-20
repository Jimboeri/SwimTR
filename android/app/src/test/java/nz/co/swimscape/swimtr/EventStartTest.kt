package nz.co.swimscape.swimtr

import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test

class StartChoiceTest {
    private fun event(mode: String, state: String) = EventInfo(3, "Test swim", "2026-12-20", "", mode, state)

    @Test
    fun req_evt_06_massStart_open_offersStartEvent() {
        assertEquals(StartChoice.Event(massStart = true), StartChoice.forEvent(event("single_auto", "open"), null))
    }

    @Test
    fun req_evt_06_multiLeg_open_offersStartEvent() {
        assertEquals(StartChoice.Event(massStart = false), StartChoice.forEvent(event("multi_leg", "open"), null))
    }

    @Test
    fun req_evt_06_multiLeg_running_offersTheNextPhase() {
        val choice = StartChoice.forEvent(event("multi_leg", "running"), 2)
        assertEquals(StartChoice.Phase(current = 2, next = 3), choice)
        assertEquals("start_phase", choice!!.action)
        assertEquals(2, choice.expectedPhase)
    }

    @Test
    fun noStartButton_forTagInEvents_runningSingleLeg_orOtherStates() {
        assertNull(StartChoice.forEvent(event("single_tag_in", "open"), null))
        assertNull(StartChoice.forEvent(event("single_auto", "running"), null))
        assertNull(StartChoice.forEvent(event("multi_leg", "draft"), null))
        assertNull(StartChoice.forEvent(event("multi_leg", "closed"), 4))
    }

    @Test
    fun stateAndModeAreMatchedInAnyCase() {
        assertEquals(StartChoice.Event(massStart = true), StartChoice.forEvent(event("SINGLE_AUTO", "OPEN"), null))
    }
}

class EventStarterTest {
    private val web = MockWebServer()
    private val store = TokenStore(FakeStore(), FakeCipher())
    private val open = EventInfo(3, "Test swim", "2026-12-20", "", "multi_leg", "open")

    @Before
    fun setUp() {
        web.start()
        store.save(web.url("/").toString(), Pairing("fake-token", 7, "Exit 1", open), currentPhase = null)
    }

    @After
    fun tearDown() = web.shutdown()

    private fun starter() = EventStarter(DeviceApi(), store)

    private fun state(state: String, phase: Int?, detail: String? = null) = JSONObject().apply {
        if (detail != null) put("detail", detail).put("code", "phase_moved_on")
        put(
            "event",
            JSONObject().put("id", 3).put("name", "Test swim").put("date", "2026-12-20").put("site", "")
                .put("mode", "multi_leg").put("state", state),
        )
        put("current_phase", phase ?: JSONObject.NULL)
    }.toString()

    @Test
    fun req_tag_05_startEvent_sendsTheActionAndSavesTheNewState() {
        web.enqueue(MockResponse().setBody(state("running", 1)))

        val outcome = starter().start(StartChoice.Event(massStart = false))

        assertEquals(StartOutcome.Started(open.copy(state = "running"), 1), outcome)
        val request = web.takeRequest()
        assertEquals("/api/v1/start/", request.path)
        assertEquals("Device fake-token", request.getHeader("Authorization"))
        val body = JSONObject(request.body.readUtf8())
        assertEquals("start_event", body.getString("action"))
        assertFalse(body.has("expected_phase"))
        assertEquals("running", store.load()!!.pairing.event.state)
        assertEquals(1, store.load()!!.currentPhase)
    }

    @Test
    fun req_tag_05_startPhase_sendsTheExpectedPhase() {
        web.enqueue(MockResponse().setBody(state("running", 3)))

        val outcome = starter().start(StartChoice.Phase(current = 2, next = 3))

        assertEquals(StartOutcome.Started(open.copy(state = "running"), 3), outcome)
        val body = JSONObject(web.takeRequest().body.readUtf8())
        assertEquals("start_phase", body.getString("action"))
        assertEquals(2, body.getInt("expected_phase"))
    }

    @Test
    fun req_tag_05_conflict_showsTheCurrentStateInsteadOfRetrying() {
        web.enqueue(
            MockResponse().setResponseCode(409).setBody(state("running", 3, detail = "Phase 3 is already current.")),
        )

        val outcome = starter().start(StartChoice.Phase(current = 2, next = 3))

        assertEquals(
            StartOutcome.AlreadyChanged("Phase 3 is already current.", open.copy(state = "running"), 3),
            outcome,
        )
        assertEquals(1, web.requestCount) // asked once, not retried
        assertEquals(3, store.load()!!.currentPhase) // the phone catches up
    }

    @Test
    fun noSignal_nothingStartedAndNothingChanged() {
        web.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AT_START))

        val outcome = starter().start(StartChoice.Event(massStart = false))

        assertEquals(StartOutcome.NotStarted(ApiException.Network(Exception()).message!!), outcome)
        assertEquals("open", store.load()!!.pairing.event.state)
    }

    @Test
    fun serverError_isNotStarted() {
        web.enqueue(MockResponse().setResponseCode(500))

        val outcome = starter().start(StartChoice.Event(massStart = false))

        assertEquals(true, outcome is StartOutcome.NotStarted)
    }

    @Test
    fun revoked_isUnpaired() {
        web.enqueue(MockResponse().setResponseCode(401).setBody("""{"detail": "This phone was revoked."}"""))

        assertEquals(StartOutcome.Unpaired("This phone was revoked."), starter().start(StartChoice.Event(false)))
    }
}
