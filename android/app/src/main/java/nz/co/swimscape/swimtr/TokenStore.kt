package nz.co.swimscape.swimtr

import java.util.Base64

/** Where pairing details are kept. On the phone: private SharedPreferences. */
interface KeyValueStore {
    fun get(key: String): String?
    /** Replace everything with [values], saved before returning. */
    fun replaceAll(values: Map<String, String>)
    fun clear()
}

/** Encrypts the device token. On the phone: an Android Keystore key ([KeystoreCipher]). */
interface SecretCipher {
    fun encrypt(plain: ByteArray): ByteArray
    /** Throws if [blob] can't be decrypted (e.g. the key was lost). */
    fun decrypt(blob: ByteArray): ByteArray
}

/** A pairing as kept on the phone, with the server it belongs to. */
data class StoredPairing(
    val server: String,
    val pairing: Pairing,
    /** Multi-leg events: the phase running at the last roster download, if any. */
    val currentPhase: Int? = null,
)

/**
 * Keeps this phone's pairing (REQ-SEC-04). The device token is stored encrypted;
 * the event details are not secret. Anything unreadable counts as not paired,
 * so the phone asks to pair again rather than guessing.
 *
 * Plain Kotlin, no Android types, so it can be unit-tested on the JVM.
 */
class TokenStore(private val store: KeyValueStore, private val cipher: SecretCipher) {

    fun save(server: String, pairing: Pairing, currentPhase: Int? = null) {
        val token = Base64.getEncoder().encodeToString(cipher.encrypt(pairing.token.toByteArray()))
        store.replaceAll(
            mapOf(
                VERSION to "1",
                SERVER to server,
                TOKEN to token,
                DEVICE_ID to pairing.deviceId.toString(),
                LABEL to pairing.label,
            ) + eventValues(pairing.event) + phaseValue(currentPhase),
        )
    }

    /** The saved pairing, or null if there is none or it can't be read. */
    fun load(): StoredPairing? {
        if (store.get(VERSION) == null) return null
        return try {
            val blob = Base64.getDecoder().decode(required(TOKEN))
            val token = String(cipher.decrypt(blob))
            StoredPairing(
                server = required(SERVER),
                pairing = Pairing(
                    token = token,
                    deviceId = required(DEVICE_ID).toInt(),
                    label = required(LABEL),
                    event = EventInfo(
                        id = required(EVENT_ID).toInt(),
                        name = required(EVENT_NAME),
                        date = required(EVENT_DATE),
                        site = store.get(EVENT_SITE).orEmpty(),
                        mode = required(EVENT_MODE),
                        state = required(EVENT_STATE),
                    ),
                ),
                currentPhase = store.get(CURRENT_PHASE)?.toInt(),
            )
        } catch (e: Exception) {
            // Missing field, bad number, bad Base64 or a lost key: start again.
            store.clear()
            null
        }
    }

    /** Keep the event details and phase the server last sent (name, state…). */
    fun updateEvent(event: EventInfo, currentPhase: Int?) {
        val current = load() ?: return
        save(current.server, current.pairing.copy(event = event), currentPhase)
    }

    fun clear() = store.clear()

    private fun required(key: String) = store.get(key) ?: throw IllegalStateException("missing $key")

    private fun eventValues(event: EventInfo) = mapOf(
        EVENT_ID to event.id.toString(),
        EVENT_NAME to event.name,
        EVENT_DATE to event.date,
        EVENT_SITE to event.site,
        EVENT_MODE to event.mode,
        EVENT_STATE to event.state,
    )

    private fun phaseValue(phase: Int?) =
        if (phase == null) emptyMap() else mapOf(CURRENT_PHASE to phase.toString())

    private companion object {
        const val VERSION = "v"
        const val SERVER = "server"
        const val TOKEN = "token"
        const val DEVICE_ID = "device_id"
        const val LABEL = "label"
        const val EVENT_ID = "event_id"
        const val EVENT_NAME = "event_name"
        const val EVENT_DATE = "event_date"
        const val EVENT_SITE = "event_site"
        const val EVENT_MODE = "event_mode"
        const val EVENT_STATE = "event_state"
        const val CURRENT_PHASE = "current_phase"
    }
}
