package nz.co.swimscape.swimtr

import nz.co.swimscape.swimtr.data.ScanAction
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ModeStateTest {
    private val store = FakeStore()

    @Test
    fun startsInTagIn() {
        assertEquals(TagMode.TAG_IN, ModeState(store).mode)
    }

    @Test
    fun select_changesMode_andSaysSo() {
        val state = ModeState(store)
        assertTrue(state.select(TagMode.TAG_OUT))
        assertEquals(TagMode.TAG_OUT, state.mode)
        assertFalse(state.select(TagMode.TAG_OUT))
    }

    @Test
    fun mode_isRememberedAcrossRestarts() {
        ModeState(store).select(TagMode.COLLECT)
        assertEquals(TagMode.COLLECT, ModeState(store).mode)
    }

    @Test
    fun unknownSavedMode_fallsBackToTagIn() {
        store.values["mode"] = "SWIM_FASTER"
        assertEquals(TagMode.TAG_IN, ModeState(store).mode)
    }

    @Test
    fun eachMode_recordsTheServerAction() {
        assertEquals(ScanAction.TAG_IN, TagMode.TAG_IN.action)
        assertEquals(ScanAction.TAG_OUT, TagMode.TAG_OUT.action)
        assertEquals(ScanAction.COLLECT, TagMode.COLLECT.action)
        assertEquals(listOf("in", "out", "collect"), TagMode.entries.map { it.action })
    }
}
