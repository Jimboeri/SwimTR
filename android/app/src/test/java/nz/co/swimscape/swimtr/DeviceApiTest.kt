package nz.co.swimscape.swimtr

import java.util.concurrent.TimeUnit
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class DeviceApiTest {
    private lateinit var server: MockWebServer
    private val api = DeviceApi(
        OkHttpClient.Builder().callTimeout(5, TimeUnit.SECONDS).build(),
    )

    private val paired = """
        {"token": "fake-token", "device_id": 7, "label": "Exit 1",
         "event": {"id": 12, "name": "Test swim", "date": "2026-12-20", "site": "Test beach",
                   "mode": "MASS", "state": "OPEN"}}
    """.trimIndent()

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
    }

    @After
    fun tearDown() = server.shutdown()

    private fun link(path: String = "/") =
        PairingLink(server.url(path).toString(), eventId = 12, secret = "fake-secret")

    @Test
    fun pair_postsSecretAndReturnsTokenAndEvent() {
        server.enqueue(MockResponse().setResponseCode(201).setBody(paired))

        val result = api.pair(link(), "  Exit 1 ")

        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/api/v1/pair/", request.path)
        assertTrue(request.getHeader("Content-Type")!!.startsWith("application/json"))
        val sent = JSONObject(request.body.readUtf8())
        assertEquals(12, sent.getInt("event_id"))
        assertEquals("fake-secret", sent.getString("secret"))
        assertEquals("Exit 1", sent.getString("label"))

        assertEquals("fake-token", result.token)
        assertEquals(7, result.deviceId)
        assertEquals(EventInfo(12, "Test swim", "2026-12-20", "Test beach", "MASS", "OPEN"), result.event)
        assertFalse(result.toString().contains("fake-token"))
    }

    @Test
    fun pair_serverUnderAPath_keepsThePath() {
        server.enqueue(MockResponse().setResponseCode(201).setBody(paired))
        api.pair(link("/swim/"), "Exit 1")
        assertEquals("/swim/api/v1/pair/", server.takeRequest().path)
    }

    @Test
    fun pair_wrongSecret_isRefusedWithServerMessage() {
        server.enqueue(MockResponse().setResponseCode(403).setBody("""{"detail": "Event or pairing code not recognised."}"""))
        val e = assertThrows(ApiException.Refused::class.java) { api.pair(link(), "Exit 1") }
        assertEquals("Event or pairing code not recognised.", e.message)
    }

    @Test
    fun pair_eventNotOpen_isRefused() {
        server.enqueue(MockResponse().setResponseCode(403).setBody("""{"detail": "This event is not open for pairing."}"""))
        val e = assertThrows(ApiException.Refused::class.java) { api.pair(link(), "Exit 1") }
        assertEquals("This event is not open for pairing.", e.message)
    }

    @Test
    fun pair_validationError_isRefused() {
        server.enqueue(MockResponse().setResponseCode(400).setBody("""{"label": ["This field may not be blank."]}"""))
        assertThrows(ApiException.Refused::class.java) { api.pair(link(), "") }
    }

    @Test
    fun pair_serverError_isRefusedWithoutHtml() {
        server.enqueue(MockResponse().setResponseCode(500).setBody("<html>Server Error</html>"))
        val e = assertThrows(ApiException.Refused::class.java) { api.pair(link(), "Exit 1") }
        assertTrue(e.message!!.contains("500"))
    }

    @Test
    fun pair_notJson_isBadResponse() {
        server.enqueue(MockResponse().setResponseCode(201).setBody("<html>captive portal</html>"))
        assertThrows(ApiException.BadResponse::class.java) { api.pair(link(), "Exit 1") }
    }

    @Test
    fun pair_missingField_isBadResponse() {
        server.enqueue(MockResponse().setResponseCode(201).setBody("""{"device_id": 7}"""))
        assertThrows(ApiException.BadResponse::class.java) { api.pair(link(), "Exit 1") }
    }

    @Test
    fun pair_noConnection_isNetworkError() {
        server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AT_START))
        assertThrows(ApiException.Network::class.java) { api.pair(link(), "Exit 1") }
    }
}

class DeviceApiRosterTest {
    private val server = MockWebServer().apply { start() }
    private val api = DeviceApi()

    @After
    fun tearDown() = server.shutdown()

    @Test
    fun roster_parsesEntriesAndNormalisesBandIds() {
        server.enqueue(
            MockResponse().setBody(
                """{"event": {"id": 3, "name": "Test swim", "date": "2026-12-20", "site": "",
                   "mode": "single_auto", "state": "open"}, "current_phase": null,
                   "swimmers": [{"entry_id": 5, "swimmer_id": 8, "first_name": "Test",
                   "last_name": "Swimmer", "active": true,
                   "bands": [{"tag_uid": "04:a2:3b:1c", "label": "17", "kind": "personal"}]}]}""",
            ),
        )
        val roster = api.roster(server.url("/").toString(), "fake-token")

        assertEquals(null, roster.currentPhase)
        assertEquals(listOf(nz.co.swimscape.swimtr.data.RosterEntry(5, 8, "Test", "Swimmer", true)), roster.entries)
        assertEquals(listOf(nz.co.swimscape.swimtr.data.RosterBand("04A23B1C", 5, "17", "personal")), roster.bands)
    }

    @Test
    fun roster_parsesGroupMembersNotEntered() {
        server.enqueue(
            MockResponse().setBody(
                """{"event": {"id": 3, "name": "Test swim", "date": "2026-12-20", "site": "",
                   "mode": "single_auto", "state": "open"}, "current_phase": null, "swimmers": [],
                   "members": [{"swimmer_id": 9, "first_name": "Test", "last_name": "Member",
                   "bands": [{"tag_uid": "0badf00d", "label": "M1", "kind": "personal"}]}]}""",
            ),
        )
        val roster = api.roster(server.url("/").toString(), "fake-token")

        assertEquals(listOf(nz.co.swimscape.swimtr.data.RosterMember(9, "Test", "Member")), roster.members)
        assertEquals(
            listOf(nz.co.swimscape.swimtr.data.RosterMemberBand("0BADF00D", 9, "M1", "personal")),
            roster.memberBands,
        )
    }

    @Test
    fun roster_withoutMembersList_hasNoMembers() {
        server.enqueue(
            MockResponse().setBody(
                """{"event": {"id": 3, "name": "Test swim", "date": "2026-12-20", "site": "",
                   "mode": "single_auto", "state": "open"}, "current_phase": null, "swimmers": []}""",
            ),
        )
        assertEquals(emptyList<Any>(), api.roster(server.url("/").toString(), "t").members)
    }

    @Test
    fun roster_revokedToken_isNotPaired() {
        server.enqueue(MockResponse().setResponseCode(401).setBody("""{"detail": "Unknown device token."}"""))
        val e = assertThrows(ApiException.NotPaired::class.java) {
            api.roster(server.url("/").toString(), "fake-token")
        }
        assertEquals("Unknown device token.", e.message)
    }

    @Test
    fun roster_missingSwimmers_isBadResponse() {
        server.enqueue(MockResponse().setBody("""{"event": {}}"""))
        assertThrows(ApiException.BadResponse::class.java) { api.roster(server.url("/").toString(), "t") }
    }
}
