package nz.co.swimscape.swimtr

import nz.co.swimscape.swimtr.data.BandOwner
import nz.co.swimscape.swimtr.data.ScanAction

/** What a tap means right now (REQ-TAG-01). Each mode records one scan action. */
enum class TagMode(val action: String) {
    TAG_IN(ScanAction.TAG_IN),
    TAG_OUT(ScanAction.TAG_OUT),
    COLLECT(ScanAction.COLLECT),
}

/**
 * The phone's current mode. It starts in Tag in and is remembered across restarts,
 * so a phone posted at the exit stays on Tag out after the app is reopened.
 *
 * Plain Kotlin, no Android types, so it can be unit-tested on the JVM.
 */
class ModeState(private val store: KeyValueStore) {

    var mode: TagMode = load()
        private set

    /** Change mode. Returns true if it actually changed (so the screen can buzz). */
    fun select(next: TagMode): Boolean {
        if (next == mode) return false
        mode = next
        store.replaceAll(mapOf(KEY to next.name))
        return true
    }

    private fun load(): TagMode =
        store.get(KEY)?.let { saved -> TagMode.entries.firstOrNull { it.name == saved } } ?: TagMode.TAG_IN

    private companion object {
        const val KEY = "mode"
    }
}

/**
 * Who a tap counts as in [mode]. A group member who isn't entered counts only on a
 * tag-in, which enters them (REQ-TAG-07); in Tag out or Collect their band is an
 * unknown band for a person to check, as on the server.
 */
fun bandOwnerFor(owner: BandOwner?, mode: TagMode): BandOwner? =
    if (owner != null && !owner.entered && mode != TagMode.TAG_IN) null else owner
