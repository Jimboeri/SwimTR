package nz.co.swimscape.swimtr

import org.junit.Assert.assertEquals
import org.junit.Test

class AppInfoTest {
    @Test
    fun releaseLabel() {
        assertEquals("SwimTR 0.1.0 (build 1)", AppInfo.versionLabel("0.1.0", 1, debug = false))
    }

    @Test
    fun debugLabelSaysSo() {
        assertEquals("SwimTR 0.1.0 (build 1) debug", AppInfo.versionLabel("0.1.0", 1, debug = true))
    }
}
