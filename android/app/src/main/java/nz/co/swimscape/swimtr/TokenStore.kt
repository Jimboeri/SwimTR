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
data class StoredPairing(val server: String, val pairing: Pairing)

/**
 * Keeps this phone's pairing (REQ-SEC-04). The device token is stored encrypted;
 * the event details are not secret. Anything unreadable counts as not paired,
 * so the phone asks to pair again rather than guessing.
 *
 * Plain Kotlin, no Android types, so it can be unit-tested on the JVM.
 */
class TokenStore(private val store: KeyValueStore, private val cipher: SecretCipher) {

    fun save(server: String, pairing: Pairing) {
        val token = Base64.getEncoder().encodeToString(cipher.encrypt(pairing.token.toByteArray()))
        store.replaceAll(
            mapOf(
                VERSION to "1",
                SERVER to server,
                TOKEN to token,
                DEVICE_ID to pairing.deviceId.toString(),
                LABEL to pairing.label,
            ) + eventValues(pairing.event),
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
            )
        } catch (e: Exception) {
            // Missing field, bad number, bad Base64 or a lost key: start again.
            store.clear()
            null
        }
    }

    /** Keep the event details the server last sent (name, state…). */
    fun updateEvent(event: EventInfo) {
        val current = load() ?: return
        save(current.server, current.pairing.copy(event = event))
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
    }
}

/** What the start-up token check found. */
sealed class PairingCheck {
    /** Still paired; the event details are fresh from the server. */
    data class Paired(val event: EventInfo) : PairingCheck()

    /** Revoked or event closed: the pairing has been cleared. */
    data class Unpaired(val reason: String) : PairingCheck()

    /** No answer. Stay paired: the app must work with no signal. */
    object Offline : PairingCheck()
}

/** Ask the server whether the stored token still works, and act on the answer. */
fun checkPairing(api: DeviceApi, store: TokenStore, stored: StoredPairing): PairingCheck =
    try {
        val info = api.device(stored.server, stored.pairing.token)
        store.updateEvent(info.event)
        PairingCheck.Paired(info.event)
    } catch (e: ApiException.NotPaired) {
        store.clear()
        PairingCheck.Unpaired(e.message ?: "")
    } catch (e: ApiException) {
        // Network trouble, a server error or a captive portal: don't unpair on a guess.
        PairingCheck.Offline
    }
