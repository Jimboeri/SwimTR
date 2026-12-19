package nz.co.swimscape.swimtr

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TagUidTest {
    private fun bytes(vararg values: Int) = ByteArray(values.size) { values[it].toByte() }

    @Test
    fun fromBytes_sevenByteUid_isUpperHexWithoutSeparators() {
        val uid = TagUid.fromBytes(bytes(0x04, 0xA2, 0x3B, 0x1C, 0x7F, 0x00, 0x80))
        assertEquals("04A23B1C7F0080", uid)
    }

    @Test
    fun fromBytes_fourAndTenByteUids_areAccepted() {
        assertEquals("DEADBEEF", TagUid.fromBytes(bytes(0xDE, 0xAD, 0xBE, 0xEF)))
        assertEquals(20, TagUid.fromBytes(ByteArray(10) { 0x11 })!!.length)
    }

    @Test
    fun fromBytes_wrongLength_isRejected() {
        assertNull(TagUid.fromBytes(ByteArray(0)))
        assertNull(TagUid.fromBytes(ByteArray(3)))
        assertNull(TagUid.fromBytes(ByteArray(11)))
    }

    @Test
    fun normalise_acceptsCommonWrittenForms() {
        for (raw in listOf("04:a2:3b:1c", "04-A2-3B-1C", "04 a2 3b 1c", "04.a2.3b.1c", "0x04A23B1C", " 04a23b1c\n")) {
            assertEquals(raw, "04A23B1C", TagUid.normalise(raw))
        }
    }

    @Test
    fun normalise_rejectsBadInput() {
        for (raw in listOf("", "zz:11:22:33", "04A23B1", "04A2", "11".repeat(11))) {
            assertNull(raw, TagUid.normalise(raw))
        }
    }

    @Test
    fun normalise_agreesWithFromBytes() {
        val id = bytes(0x04, 0x01, 0xFF, 0x10, 0x20, 0x30, 0x40)
        val shown = id.joinToString(":") { "%02x".format(it.toInt() and 0xFF) }
        assertEquals(TagUid.fromBytes(id), TagUid.normalise(shown))
    }
}
