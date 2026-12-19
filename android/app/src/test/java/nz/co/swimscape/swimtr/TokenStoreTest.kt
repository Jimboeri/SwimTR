package nz.co.swimscape.swimtr

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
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
        store.updateEvent(event.copy(state = "RUNNING", name = "Renamed swim"), currentPhase = 2)
        val loaded = store.load()!!
        assertEquals(2, loaded.currentPhase)
        assertEquals("fake-token-abc", loaded.pairing.token)
        assertEquals("RUNNING", loaded.pairing.event.state)
        assertEquals("Renamed swim", loaded.pairing.event.name)
    }

    @Test
    fun phase_isOptional() {
        store.save(server, pairing)
        assertNull(store.load()!!.currentPhase)
        store.updateEvent(event, currentPhase = 1)
        store.updateEvent(event, currentPhase = null)
        assertNull(store.load()!!.currentPhase)
    }

    @Test
    fun clear_unpairs() {
        store.save(server, pairing)
        store.clear()
        assertNull(store.load())
    }
}
