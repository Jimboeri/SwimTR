package nz.co.swimscape.swimtr

import java.io.IOException
import java.time.Instant
import nz.co.swimscape.swimtr.data.PendingScan
import nz.co.swimscape.swimtr.data.RosterBand
import nz.co.swimscape.swimtr.data.RosterEntry
import nz.co.swimscape.swimtr.data.RosterMember
import nz.co.swimscape.swimtr.data.RosterMemberBand
import java.util.concurrent.TimeUnit
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** The event a phone is paired to, as the server describes it. */
/** What the server said to a start: [started] false is a 409, with the event as it is now. */
data class StartReply(val started: Boolean, val message: String, val event: EventInfo, val currentPhase: Int?)

data class EventInfo(
    val id: Int,
    val name: String,
    val date: String,
    val site: String,
    val mode: String,
    val state: String,
)

/** The event roster (REQ-OFF-01): names and bands only, no contact details. */
data class Roster(
    val event: EventInfo,
    /** Multi-leg events: the phase now running, if any. */
    val currentPhase: Int?,
    val entries: List<RosterEntry>,
    val bands: List<RosterBand>,
    /** Group members not entered, and their personal bands (REQ-TAG-07). */
    val members: List<RosterMember> = emptyList(),
    val memberBands: List<RosterMemberBand> = emptyList(),
)

/** The server's answer for one uploaded scan: "stored", "duplicate" or "rejected". */
data class ScanReply(val scanUuid: String, val result: String, val outcome: String?, val error: String?)

/** The server's answer to a batch upload (REQ-OFF-04/05). */
data class UploadReply(val serverTime: String, val clockOffsetMs: Long, val results: List<ScanReply>)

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

    /** The event roster for this phone (REQ-OFF-01). */
    fun roster(server: String, token: String): Roster {
        val url = server.toHttpUrl().resolve("api/v1/roster/")
            ?: throw ApiException.BadResponse("Bad server address.")
        val request = Request.Builder().url(url).header("Authorization", "Device $token").get().build()
        val json = call(request)
        return parse {
            val entries = mutableListOf<RosterEntry>()
            val bands = mutableListOf<RosterBand>()
            val swimmers = json.getJSONArray("swimmers")
            for (i in 0 until swimmers.length()) {
                val s = swimmers.getJSONObject(i)
                val entryId = s.getInt("entry_id")
                entries += RosterEntry(
                    entryId = entryId,
                    swimmerId = s.getInt("swimmer_id"),
                    firstName = s.getString("first_name"),
                    lastName = s.getString("last_name"),
                    active = s.getBoolean("active"),
                )
                val owned = s.getJSONArray("bands")
                for (j in 0 until owned.length()) {
                    val b = owned.getJSONObject(j)
                    // The server stores UIDs normalised; anything else means a bad reply.
                    val uid = TagUid.normalise(b.getString("tag_uid"))
                        ?: throw ApiException.BadResponse("The swimmer list has a bad band ID.")
                    bands += RosterBand(uid, entryId, b.getString("label"), b.getString("kind"))
                }
            }
            // Group members not entered (P3-02a). Older servers don't send the list.
            val members = mutableListOf<RosterMember>()
            val memberBands = mutableListOf<RosterMemberBand>()
            val listed = json.optJSONArray("members")
            for (i in 0 until (listed?.length() ?: 0)) {
                val m = listed!!.getJSONObject(i)
                val swimmerId = m.getInt("swimmer_id")
                members += RosterMember(swimmerId, m.getString("first_name"), m.getString("last_name"))
                val owned = m.getJSONArray("bands")
                for (j in 0 until owned.length()) {
                    val b = owned.getJSONObject(j)
                    val uid = TagUid.normalise(b.getString("tag_uid"))
                        ?: throw ApiException.BadResponse("The swimmer list has a bad band ID.")
                    memberBands += RosterMemberBand(uid, swimmerId, b.getString("label"), b.getString("kind"))
                }
            }
            Roster(
                event = event(json.getJSONObject("event")),
                currentPhase = if (json.isNull("current_phase")) null else json.getInt("current_phase"),
                entries = entries,
                bands = bands,
                members = members,
                memberBands = memberBands,
            )
        }
    }

    /**
     * Send a batch of saved scans (REQ-OFF-02/04). [waiting] is how many scans the phone
     * still holds after this batch (REQ-MON-05). An empty batch is a heartbeat.
     */
    fun uploadScans(server: String, token: String, deviceNowMs: Long, scans: List<PendingScan>, waiting: Int): UploadReply {
        val url = server.toHttpUrl().resolve("api/v1/scans/")
            ?: throw ApiException.BadResponse("Bad server address.")
        val batch = JSONArray()
        for (scan in scans) {
            batch.put(
                JSONObject()
                    .put("scan_uuid", scan.scanUuid)
                    .put("tag_uid", scan.tagUid)
                    .put("action", scan.action)
                    .put("device_time", iso(scan.deviceTimeMs))
                    .put("phase", scan.phase ?: JSONObject.NULL),
            )
        }
        val body = JSONObject()
            .put("device_now", iso(deviceNowMs))
            .put("scans", batch)
            .put("waiting", waiting)
            .toString()
            .toRequestBody(JSON)
        val request = Request.Builder().url(url).header("Authorization", "Device $token").post(body).build()
        val json = call(request)
        return parse {
            val results = json.getJSONArray("results")
            UploadReply(
                serverTime = json.getString("server_time"),
                clockOffsetMs = json.getLong("clock_offset_ms"),
                results = (0 until results.length()).map { i ->
                    val r = results.getJSONObject(i)
                    ScanReply(
                        scanUuid = r.getString("scan_uuid"),
                        result = r.getString("result"),
                        outcome = r.optString("outcome").takeIf { it.isNotEmpty() },
                        error = r.optString("error").takeIf { it.isNotEmpty() },
                    )
                },
            )
        }
    }

    /**
     * Start the event or the next phase (REQ-EVT-06, REQ-TAG-05). Online only: never
     * queued. A 409 (already started, or the phase moved on) is not an error: the reply
     * carries the server's message and the event as it is now.
     */
    fun start(server: String, token: String, action: String, expectedPhase: Int?): StartReply {
        val url = server.toHttpUrl().resolve("api/v1/start/")
            ?: throw ApiException.BadResponse("Bad server address.")
        val json = JSONObject().put("action", action)
        if (expectedPhase != null) json.put("expected_phase", expectedPhase)
        val request = Request.Builder()
            .url(url)
            .header("Authorization", "Device $token")
            .post(json.toString().toRequestBody(JSON))
            .build()
        val (response, text) = execute(request)
        if (response.code != 409 && !response.isSuccessful) throw refused(response, text)
        return parse {
            val reply = JSONObject(text)
            StartReply(
                started = response.isSuccessful,
                message = reply.optString("detail"),
                event = event(reply.getJSONObject("event")),
                currentPhase = if (reply.isNull("current_phase")) null else reply.getInt("current_phase"),
            )
        }
    }

    private fun iso(epochMs: Long): String = Instant.ofEpochMilli(epochMs).toString()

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
        val (response, text) = execute(request)
        if (!response.isSuccessful) throw refused(response, text)
        return try {
            JSONObject(text)
        } catch (e: JSONException) {
            throw ApiException.BadResponse("The server's answer was not understood.")
        }
    }

    /** The response (already closed) and its body text. No answer at all is [ApiException.Network]. */
    private fun execute(request: Request): Pair<Response, String> {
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
            return it to text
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
