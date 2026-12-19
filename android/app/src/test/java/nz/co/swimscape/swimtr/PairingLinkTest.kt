package nz.co.swimscape.swimtr

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class PairingLinkTest {
    // As made by backend/events/pairing.py (urlencode): the server URL is percent-encoded.
    private val good = "swimtr://pair?v=1&server=https%3A%2F%2Fswimtr.example.org%2F&event=12&secret=fake-secret_123"

    private fun invalid(text: String, allowHttp: Boolean = false): String =
        assertThrows(PairingLink.Invalid::class.java) { PairingLink.parse(text, allowHttp) }.message!!

    @Test
    fun parse_goodLink() {
        val link = PairingLink.parse(good)
        assertEquals("https://swimtr.example.org/", link.server)
        assertEquals(12, link.eventId)
        assertEquals("fake-secret_123", link.secret)
    }

    @Test
    fun parse_serverWithoutTrailingSlashOrWithPath_endsWithOneSlash() {
        val noSlash = PairingLink.parse("swimtr://pair?v=1&server=https://swimtr.example.org&event=1&secret=s")
        assertEquals("https://swimtr.example.org/", noSlash.server)
        val path = PairingLink.parse("swimtr://pair?v=1&server=https%3A%2F%2Fexample.org%2Fswim%2F&event=1&secret=s")
        assertEquals("https://example.org/swim/", path.server)
    }

    @Test
    fun parse_fieldOrderAndSurroundingSpaceDoNotMatter() {
        val link = PairingLink.parse("  swimtr://pair?secret=s&event=3&server=https%3A%2F%2Fa.example&v=1\n")
        assertEquals(3, link.eventId)
    }

    @Test
    fun parse_otherCodes_areRejected() {
        for (text in listOf("", "hello", "https://swimtr.example.org/", "swimtr://other?v=1", "SWIMTR band 23")) {
            assertEquals(text, "This is not a SwimTR event code.", invalid(text))
        }
    }

    @Test
    fun parse_unknownOrMissingVersion_isRejected() {
        assertTrue(invalid(good.replace("v=1", "v=2")).contains("newer version"))
        assertTrue(invalid(good.replace("v=1", "v=x")).contains("newer version"))
        assertTrue(invalid(good.replace("v=1&", "")).contains("no version"))
    }

    @Test
    fun parse_missingOrBlankField_isRejected() {
        assertTrue(invalid(good.replace("&event=12", "")).contains("no event"))
        assertTrue(invalid(good.replace("secret=fake-secret_123", "secret=")).contains("no secret"))
        assertTrue(invalid(good.replace("server=https%3A%2F%2Fswimtr.example.org%2F", "server=%20")).contains("no server"))
    }

    @Test
    fun parse_badEventId_isRejected() {
        for (bad in listOf("abc", "0", "-4", "1.5")) {
            assertTrue(bad, invalid(good.replace("event=12", "event=$bad")).contains("bad event number"))
        }
    }

    @Test
    fun parse_badServer_isRejected() {
        for (bad in listOf("ftp%3A%2F%2Fexample.org", "example.org", "https%3A%2F%2F")) {
            assertTrue(bad, invalid(good.replace("https%3A%2F%2Fswimtr.example.org%2F", bad)).contains("bad server"))
        }
    }

    @Test
    fun parse_plainHttp_onlyWhenAllowed() {
        val http = good.replace("https", "http")
        assertTrue(invalid(http).contains("not secure"))
        assertEquals("http://swimtr.example.org/", PairingLink.parse(http, allowHttp = true).server)
    }

    @Test
    fun toString_hidesTheSecret() {
        assertFalse(PairingLink.parse(good).toString().contains("fake-secret_123"))
    }
}
