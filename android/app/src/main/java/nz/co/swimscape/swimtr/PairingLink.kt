package nz.co.swimscape.swimtr

import java.net.URI
import java.net.URISyntaxException
import java.net.URLDecoder

/**
 * The link in an event's QR code (REQ-DEV-02), made by backend/events/pairing.py:
 *
 *     swimtr://pair?v=1&server=<base URL>&event=<event id>&secret=<pairing secret>
 *
 * Plain Kotlin (java.net, not android.net), so it can be unit-tested on the JVM.
 * The secret is never logged or shown; [toString] hides it.
 */
data class PairingLink(val server: String, val eventId: Int, val secret: String) {

    override fun toString() = "PairingLink(server=$server, eventId=$eventId, secret=***)"

    /** Why a scanned code can't be used, worded for staff. */
    class Invalid(message: String) : Exception(message)

    companion object {
        const val FORMAT_VERSION = 1

        /**
         * Parse a scanned QR text. Throws [Invalid] for anything that isn't a
         * SwimTR pairing link this app understands.
         * [allowHttp] permits a plain http:// server, for debug builds only.
         */
        fun parse(text: String, allowHttp: Boolean = false): PairingLink {
            val uri = try {
                URI(text.trim())
            } catch (e: URISyntaxException) {
                throw Invalid("This is not a SwimTR event code.")
            }
            if (!uri.scheme.equals("swimtr", ignoreCase = true) || uri.host != "pair") {
                throw Invalid("This is not a SwimTR event code.")
            }
            val params = query(uri.rawQuery)

            val version = params["v"] ?: throw Invalid("The event code is incomplete (no version).")
            if (version.toIntOrNull() != FORMAT_VERSION) {
                throw Invalid("This event code needs a newer version of SwimTR.")
            }
            val server = required(params, "server").trimEnd('/')
            val eventId = required(params, "event").toIntOrNull()?.takeIf { it > 0 }
                ?: throw Invalid("The event code has a bad event number.")
            val secret = required(params, "secret")

            checkServer(server, allowHttp)
            return PairingLink("$server/", eventId, secret)
        }

        private fun required(params: Map<String, String>, name: String): String =
            params[name]?.trim()?.takeIf { it.isNotEmpty() }
                ?: throw Invalid("The event code is incomplete (no $name).")

        private fun checkServer(server: String, allowHttp: Boolean) {
            val uri = try {
                URI(server)
            } catch (e: URISyntaxException) {
                throw Invalid("The event code has a bad server address.")
            }
            val scheme = uri.scheme?.lowercase()
            if (uri.host.isNullOrEmpty() || (scheme != "https" && scheme != "http")) {
                throw Invalid("The event code has a bad server address.")
            }
            if (scheme == "http" && !allowHttp) {
                throw Invalid("The event code's server is not secure (https is required).")
            }
        }

        /** First value of each name; values are percent-decoded. */
        private fun query(raw: String?): Map<String, String> {
            if (raw.isNullOrEmpty()) return emptyMap()
            val result = mutableMapOf<String, String>()
            for (pair in raw.split('&')) {
                if (pair.isEmpty()) continue
                val name = decode(pair.substringBefore('='))
                val value = decode(pair.substringAfter('=', ""))
                result.putIfAbsent(name, value)
            }
            return result
        }

        private fun decode(s: String): String = try {
            URLDecoder.decode(s, "UTF-8")
        } catch (e: IllegalArgumentException) {
            throw Invalid("This is not a SwimTR event code.")
        }
    }
}
