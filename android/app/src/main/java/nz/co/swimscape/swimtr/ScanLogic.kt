package nz.co.swimscape.swimtr

import java.util.UUID
import nz.co.swimscape.swimtr.data.BandOwner
import nz.co.swimscape.swimtr.data.PendingScan

/** What happened on a tap, for the screen (REQ-TAG-02). */
data class TapResult(
    val kind: Kind,
    /** The swimmer's name, if the band belongs to someone on this phone. */
    val name: String? = null,
    val bandLabel: String? = null,
    val tagUid: String? = null,
    /** The swimmer was marked "did not start" but has just tapped. */
    val markedDidNotStart: Boolean = false,
    /** The scan couldn't be saved on the phone: it isn't recorded (REQ-OFF-02). */
    val notSaved: Boolean = false,
) {
    enum class Kind {
        TAGGED_IN,
        /** Tag-in by a group member who wasn't entered: the server enters them (REQ-TAG-07). */
        TAGGED_IN_ADDED,
        TAGGED_OUT,
        COLLECTED,
        /** Collect mode, personal band: the swimmer keeps it; nothing is collected. */
        PERSONAL_NOT_COLLECTED,
        /** Collect mode, a band this phone has already collected in this event. */
        ALREADY_COLLECTED,
        UNKNOWN_BAND,
        UNREADABLE,
    }

    /** Large text: the swimmer's name, or what went wrong. */
    val headline: String
        get() = name ?: when (kind) {
            Kind.UNREADABLE -> "Unreadable band"
            Kind.ALREADY_COLLECTED -> "Band already collected"
            else -> "Unknown band"
        }

    /** The action, under the name. */
    val action: String
        get() = if (notSaved) "NOT SAVED · tap again" else when (kind) {
            Kind.TAGGED_IN -> "Tagged in"
            Kind.TAGGED_IN_ADDED -> "Tagged in · added to the event"
            Kind.TAGGED_OUT -> "Tagged out"
            Kind.COLLECTED -> (bandLabel?.let { "Collected: band $it" } ?: "Band collected") + " · out of the water"
            Kind.ALREADY_COLLECTED -> "Already collected on this phone"
            Kind.PERSONAL_NOT_COLLECTED -> "Personal band: they keep it · out of the water"
            Kind.UNKNOWN_BAND -> "Recorded for the organizer to check"
            Kind.UNREADABLE -> "Not recorded. Tap again."
        } + if (markedDidNotStart) " · was marked did not start" else ""

    /** Small text: band label and tag UID. */
    val detail: String
        get() = listOfNotNull(bandLabel?.let { "Band $it" }, tagUid).joinToString(" · ")

    /** A normal beep, or the problem sound so staff look at the screen. */
    val good: Boolean
        get() = !notSaved && !markedDidNotStart && kind in GOOD

    private companion object {
        val GOOD = setOf(
            Kind.TAGGED_IN,
            Kind.TAGGED_IN_ADDED,
            Kind.TAGGED_OUT,
            Kind.COLLECTED,
            Kind.ALREADY_COLLECTED,
            Kind.PERSONAL_NOT_COLLECTED, // counts as out (P2-07c)
        )
    }
}

/** A tap: the scan to save first (REQ-OFF-02), if any, and what to show. */
data class Tap(val scan: PendingScan?, val result: TapResult)

/**
 * Turns a tap into a scan and a result (REQ-TAG-02/03/04/07). Plain Kotlin, no Android
 * types: the clock and UUID maker can be replaced in tests.
 */
class ScanLogic(
    private val clock: () -> Long = System::currentTimeMillis,
    private val newUuid: () -> String = { UUID.randomUUID().toString() },
) {
    /**
     * [tagUid]: normalised UID, or null if the band's ID couldn't be read (wrong length).
     * [owner]: the roster lookup for that UID, before the mode is applied.
     * [phase]: the phone's current phase in a multi-leg event, if any.
     * [collectedBefore]: this phone already has a collect scan for the band in this event.
     */
    fun tap(
        tagUid: String?,
        mode: TagMode,
        owner: BandOwner?,
        eventId: Int,
        phase: Int?,
        collectedBefore: Boolean = false,
    ): Tap {
        if (tagUid == null) return Tap(null, TapResult(TapResult.Kind.UNREADABLE))

        // Every readable tap is recorded, even an unknown band (REQ-TAG-04): the
        // organizer sees it, and the server may know the band better than this phone.
        val scan = PendingScan(
            scanUuid = newUuid(),
            eventId = eventId,
            tagUid = tagUid,
            action = mode.action,
            deviceTimeMs = clock(),
            phase = phase,
        )
        val who = bandOwnerFor(owner, mode)
        // Collected already: once the roster refreshes, the band is no longer on this
        // phone, so say what happened rather than "unknown band" (REQ-TAG-06). The
        // repeat is still recorded; the server ignores it.
        if (mode == TagMode.COLLECT && collectedBefore && who?.kind != "personal") {
            return Tap(
                scan,
                TapResult(TapResult.Kind.ALREADY_COLLECTED, name = who?.name, bandLabel = who?.label, tagUid = tagUid),
            )
        }
        if (who == null) return Tap(scan, TapResult(TapResult.Kind.UNKNOWN_BAND, tagUid = tagUid))

        val kind = when (mode) {
            TagMode.TAG_IN -> if (who.entered) TapResult.Kind.TAGGED_IN else TapResult.Kind.TAGGED_IN_ADDED
            TagMode.TAG_OUT -> TapResult.Kind.TAGGED_OUT
            TagMode.COLLECT ->
                if (who.kind == "pool") TapResult.Kind.COLLECTED else TapResult.Kind.PERSONAL_NOT_COLLECTED
        }
        return Tap(
            scan,
            TapResult(
                kind = kind,
                name = who.name,
                bandLabel = who.label,
                tagUid = tagUid,
                markedDidNotStart = !who.active && mode != TagMode.COLLECT,
            ),
        )
    }
}
