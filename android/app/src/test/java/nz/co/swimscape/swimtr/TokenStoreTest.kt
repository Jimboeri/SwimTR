package nz.co.swimscape.swimtr

import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class FakeStore : KeyValueStore {
    val values = mutableMapOf<String, String>()
    override fun get(key: String) = values[key]
    override fun replaceAll(values: Map<String, String>) {
        this.values.clear()
        this.values.putAll(values)
    }
    override fun clear() = values.clear()
}

/** Reversible but visibly not plain text; can be told to fail like a lost key. */
class FakeCipher : SecretCipher {
    var broken = false
    override fun encrypt(plain: ByteArray) = byteArrayOf(42) + plain.map { (it.toInt() xor 0x5A).toByte() }
    override fun decrypt(blob: ByteArray): ByteArray {
        check(!broken && blob.firstOrNull() == 42.toByte()) { "cannot decrypt" }
        return blob.drop(1).map { (it.toInt() xor 0x5A).toByte() }.toByteArray()
    }
}

class TokenStoreTest {
    private val kv = FakeStore()
    private val cipher = FakeCipher()
    private val store = TokenStore(kv, cipher)
    private val event = EventInfo(12, "Test swim", "2026-12-20", "Test beach", "MASS", "OPEN")
    private val pairing = Pairing("fake-token-abc", 7, "Exit 1", event)
    private val server = "https://swimtr.example.org/"

    @Test
    fun empty_isNotPaired() {
        assertNull(store.load())
    }

    @Test
    fun save_thenLoad_givesTheSamePairing() {
        store.save(server, pairing)
        assertEquals(StoredPairing(server, pairing), store.load())
    }

    @Test
    fun token_isNotStoredInPlainText() {
        store.save(server, pairing)
        assertFalse(kv.values.values.any { it.contains("fake-token-abc") })
    }

    @Test
    fun lostKey_countsAsNotPairedAndClears() {
        store.save(server, pairing)
        cipher.broken = true
        assertNull(store.load())
        assertTrue(kv.values.isEmpty())
    }

    @Test
    fun damagedData_countsAsNotPaired() {
        store.save(server, pairing)
        kv.values["device_id"] = "seven"
        assertNull(store.load())

        store.save(server, pairing)
        kv.values.remove("event_name")
        assertNull(store.load())

        store.save(server, pairing)
        kv.values["token"] = "not base64!"
        assertNull(store.load())
    }

    @Test
    fun updateEvent_keepsTokenAndChangesEvent() {
        store.save(server, pairing)
        store.updateEvent(event.copy(state = "RUNNING", name = "Renamed swim"))
        val loaded = store.load()!!
        assertEquals("fake-token-abc", loaded.pairing.token)
        assertEquals("RUNNING", loaded.pairing.event.state)
        assertEquals("Renamed swim", loaded.pairing.event.name)
    }

    @Test
    fun clear_unpairs() {
        store.save(server, pairing)
        store.clear()
        assertNull(store.load())
    }
}

class CheckPairingTest {
    private val web = MockWebServer().apply { start() }
    private val store = TokenStore(FakeStore(), FakeCipher())
    private val api = DeviceApi()
    private val event = EventInfo(12, "Test swim", "2026-12-20", "", "MASS", "OPEN")
    private val stored = StoredPairing(web.url("/").toString(), Pairing("fake-token", 7, "Exit 1", event))

    init {
        store.save(stored.server, stored.pairing)
    }

    @After
    fun tearDown() = web.shutdown()

    @Test
    fun stillPaired_refreshesEventDetails() {
        web.enqueue(
            MockResponse().setBody(
                """{"device_id": 7, "label": "Exit 1", "event": {"id": 12, "name": "Test swim",
                   "date": "2026-12-20", "site": "", "mode": "MASS", "state": "RUNNING"}}""",
            ),
        )
        val result = checkPairing(api, store, stored)

        assertEquals(PairingCheck.Paired(event.copy(state = "RUNNING")), result)
        assertEquals("Device fake-token", web.takeRequest().getHeader("Authorization"))
        assertEquals("RUNNING", store.load()!!.pairing.event.state)
    }

    @Test
    fun revoked_clearsPairing() {
        web.enqueue(MockResponse().setResponseCode(401).setBody("""{"detail": "This device has been revoked."}"""))
        val result = checkPairing(api, store, stored)

        assertEquals(PairingCheck.Unpaired("This device has been revoked."), result)
        assertNull(store.load())
    }

    @Test
    fun eventClosed_clearsPairing() {
        web.enqueue(MockResponse().setResponseCode(401).setBody("""{"detail": "This event is closed."}"""))
        assertTrue(checkPairing(api, store, stored) is PairingCheck.Unpaired)
        assertNull(store.load())
    }

    @Test
    fun noSignal_staysPaired() {
        web.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AT_START))
        assertEquals(PairingCheck.Offline, checkPairing(api, store, stored))
        assertNotNull(store.load())
    }

    @Test
    fun serverErrorOrCaptivePortal_staysPaired() {
        web.enqueue(MockResponse().setResponseCode(500))
        assertEquals(PairingCheck.Offline, checkPairing(api, store, stored))
        web.enqueue(MockResponse().setBody("<html>Sign in to Wi-Fi</html>"))
        assertEquals(PairingCheck.Offline, checkPairing(api, store, stored))
        assertNotNull(store.load())
    }
}
