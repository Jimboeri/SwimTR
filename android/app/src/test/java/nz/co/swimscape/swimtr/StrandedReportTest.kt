package nz.co.swimscape.swimtr

import java.time.ZoneId
import nz.co.swimscape.swimtr.data.PendingScan
import org.junit.Assert.assertEquals
import org.junit.Test

class StrandedReportTest {
    private val auckland = ZoneId.of("Pacific/Auckland")

    @Test
    fun req_off_02_listsEachScanWithLocalTimeActionBandAndEvent() {
        val scans = listOf(
            // 2026-12-20 01:02:03 UTC = 14:02:03 in Auckland (summer time).
            PendingScan("a", 3, "04A23B1C", "in", 1_797_728_523_000, null),
            PendingScan("b", 3, "DEADBEEF", "out", 1_797_728_583_000, null),
            PendingScan("c", 2, "0BADF00D", "collect", 1_797_728_643_000, 2),
        )

        val text = StrandedReport.text(scans, auckland)

        assertEquals(
            """
            SwimTR scans that were never sent: 3
            Phone time, action, band ID, event

            2026-12-20 14:02:03  Tag in  04A23B1C  event 3
            2026-12-20 14:03:03  Tag out  DEADBEEF  event 3
            2026-12-20 14:04:03  Collect  0BADF00D  event 2

            The server never received these taps. Check these swimmers and fix their status by review.
            """.trimIndent(),
            text,
        )
    }

    @Test
    fun emptyList_saysSo() {
        assertEquals(true, StrandedReport.text(emptyList(), auckland).startsWith("SwimTR scans that were never sent: 0"))
    }
}
