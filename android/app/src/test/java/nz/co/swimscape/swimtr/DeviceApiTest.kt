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
