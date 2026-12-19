package nz.co.swimscape.swimtr

import java.io.IOException
import java.util.concurrent.TimeUnit
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import org.json.JSONException
import org.json.JSONObject

/** The event a phone is paired to, as the server describes it. */
data class EventInfo(
    val id: Int,
    val name: String,
    val date: String,
    val site: String,
    val mode: String,
    val state: String,
)

/** Which event a paired phone belongs to, from GET /api/v1/device/. */
data class DeviceInfo(val deviceId: Int, val label: String, val event: EventInfo)

/** The result of pairing. The token is shown once by the server and must be kept secret. */
data class Pairing(val token: String, val deviceId: Int, val label: String, val event: EventInfo) {
    override fun toString() = "Pairing(token=***, deviceId=$deviceId, label=$label, event=$event)"
}

/** A device API call failed. [message] is worded for staff. */
sealed class ApiException(message: String, cause: Throwable? = null) : Exception(message, cause) {
    /** No answer: no signal, wrong address, server down. Worth retrying. */
    class Network(cause: Throwable) : ApiException("Can't reach the SwimTR server. Check the signal and try again.", cause)

    /** The server said no (wrong or old code, event not open). */
    class Refused(message: String) : ApiException(message)

    /** The device token no longer works: revoked, or the event closed (REQ-SEC-04). Pair again. */
    class NotPaired(message: String) : ApiException(message)

    /** The server answered with something this app doesn't understand. */
    class BadResponse(message: String) : ApiException(message)
}

/**
 * The SwimTR device API, version 1 (backend/tagging/api.py). Calls block, so run
 * them off the main thread. Roster and sync calls come in P3-07a/P3-09.
 */
class DeviceApi(private val client: OkHttpClient = defaultClient()) {

    /** Exchange the QR pairing secret for a device token (REQ-DEV-02). */
    fun pair(link: PairingLink, label: String): Pairing {
        val body = JSONObject()
            .put("event_id", link.eventId)
            .put("secret", link.secret)
            .put("label", label.trim())
            .toString()
            .toRequestBody(JSON)
        val url = link.server.toHttpUrl().resolve("api/v1/pair/")
            ?: throw ApiException.BadResponse("The event code has a bad server address.")
        val request = Request.Builder().url(url).post(body).build()

        val json = call(request)
        return parse {
            Pairing(
                token = json.getString("token"),
                deviceId = json.getInt("device_id"),
                label = json.getString("label"),
                event = event(json.getJSONObject("event")),
            )
        }
    }

    /**
     * Check a stored token still works and get the event's current details.
     * Throws [ApiException.NotPaired] if the token was revoked or the event closed.
     */
    fun device(server: String, token: String): DeviceInfo {
        val url = server.toHttpUrl().resolve("api/v1/device/")
            ?: throw ApiException.BadResponse("Bad server address.")
        val request = Request.Builder().url(url).header("Authorization", "Device $token").get().build()
        val json = call(request)
        return parse {
            DeviceInfo(
                deviceId = json.getInt("device_id"),
                label = json.getString("label"),
                event = event(json.getJSONObject("event")),
            )
        }
    }

    private fun event(json: JSONObject) = EventInfo(
        id = json.getInt("id"),
        name = json.getString("name"),
        date = json.getString("date"),
        site = json.optString("site", ""),
        mode = json.getString("mode"),
        state = json.getString("state"),
    )

    private fun <T> parse(block: () -> T): T = try {
        block()
    } catch (e: JSONException) {
        throw ApiException.BadResponse("The server's answer was not understood.")
    }

    private fun call(request: Request): JSONObject {
        val response = try {
            client.newCall(request).execute()
        } catch (e: IOException) {
            throw ApiException.Network(e)
        }
        response.use {
            val text = try {
                it.body?.string().orEmpty()
            } catch (e: IOException) {
                throw ApiException.Network(e)
            }
            if (!it.isSuccessful) throw refused(it, text)
            return try {
                JSONObject(text)
            } catch (e: JSONException) {
                throw ApiException.BadResponse("The server's answer was not understood.")
            }
        }
    }

    /** DRF errors look like {"detail": "..."} or {"field": ["..."]}. */
    private fun refused(response: Response, text: String): ApiException {
        val detail = try {
            JSONObject(text).optString("detail").takeIf { it.isNotBlank() }
        } catch (e: JSONException) {
            null
        }
        return when (response.code) {
            400 -> ApiException.Refused(detail ?: "The server rejected the request.")
            // 401 only comes from device token checks (tagging/authentication.py).
            401 -> ApiException.NotPaired(detail ?: "This phone is no longer paired to the event.")
            403 -> ApiException.Refused(detail ?: "The server refused this phone.")
            in 500..599 -> ApiException.Refused("The SwimTR server had a problem (${response.code}). Try again shortly.")
            else -> ApiException.BadResponse("Unexpected answer from the server (${response.code}).")
        }
    }

    companion object {
        private val JSON = "application/json; charset=utf-8".toMediaType()

        fun defaultClient(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .callTimeout(30, TimeUnit.SECONDS)
            .build()
    }
}
