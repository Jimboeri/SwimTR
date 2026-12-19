package nz.co.swimscape.swimtr

import nz.co.swimscape.swimtr.data.BandOwner
import nz.co.swimscape.swimtr.data.ScanAction
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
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

    private fun owner(entered: Boolean) =
        BandOwner("0BADF00D", "M1", "personal", if (entered) 5 else null, "Test", "Member", true, entered)

    @Test
    fun bandOwnerFor_memberNotEntered_countsOnlyOnTagIn() {
        assertEquals(owner(false), bandOwnerFor(owner(false), TagMode.TAG_IN))
        assertNull(bandOwnerFor(owner(false), TagMode.TAG_OUT))
        assertNull(bandOwnerFor(owner(false), TagMode.COLLECT))
    }

    @Test
    fun bandOwnerFor_enteredSwimmer_countsInEveryMode() {
        for (mode in TagMode.entries) assertEquals(owner(true), bandOwnerFor(owner(true), mode))
        assertNull(bandOwnerFor(null, TagMode.TAG_IN))
    }
}
