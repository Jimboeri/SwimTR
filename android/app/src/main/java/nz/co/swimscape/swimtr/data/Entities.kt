package nz.co.swimscape.swimtr.data

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index
import androidx.room.PrimaryKey

/**
 * One swimmer entered in the paired event, from GET /api/v1/roster/ (REQ-OFF-01).
 * Names only: no email, emergency contact or birth details (REQ-PRV-02).
 */
@Entity(tableName = "roster_entry")
data class RosterEntry(
    @PrimaryKey @ColumnInfo(name = "entry_id") val entryId: Int,
    @ColumnInfo(name = "swimmer_id") val swimmerId: Int,
    @ColumnInfo(name = "first_name") val firstName: String,
    @ColumnInfo(name = "last_name") val lastName: String,
    /** False for a did-not-start swimmer; they are still recognised if they tap. */
    val active: Boolean,
)

/** A band that identifies an entry in this event: personal or handed-out loan band. */
@Entity(
    tableName = "roster_band",
    foreignKeys = [
        ForeignKey(
            entity = RosterEntry::class,
            parentColumns = ["entry_id"],
            childColumns = ["entry_id"],
            onDelete = ForeignKey.CASCADE,
        ),
    ],
    indices = [Index("entry_id")],
)
data class RosterBand(
    /** Normalised: upper-case hex, no separators (TagUid). One entry per tag in an event. */
    @PrimaryKey @ColumnInfo(name = "tag_uid") val tagUid: String,
    @ColumnInfo(name = "entry_id") val entryId: Int,
    val label: String,
    /** "personal" or "loan". */
    val kind: String,
)

/**
 * A member of the event's group who isn't entered (REQ-TAG-07). A tag-in with one of
 * their personal bands enters them; the server does it when the scan syncs.
 */
@Entity(tableName = "roster_member")
data class RosterMember(
    @PrimaryKey @ColumnInfo(name = "swimmer_id") val swimmerId: Int,
    @ColumnInfo(name = "first_name") val firstName: String,
    @ColumnInfo(name = "last_name") val lastName: String,
)

/** A personal band of a [RosterMember], from any issuing group (REQ-REG-06). */
@Entity(
    tableName = "roster_member_band",
    foreignKeys = [
        ForeignKey(
            entity = RosterMember::class,
            parentColumns = ["swimmer_id"],
            childColumns = ["swimmer_id"],
            onDelete = ForeignKey.CASCADE,
        ),
    ],
    indices = [Index("swimmer_id")],
)
data class RosterMemberBand(
    @PrimaryKey @ColumnInfo(name = "tag_uid") val tagUid: String,
    @ColumnInfo(name = "swimmer_id") val swimmerId: Int,
    val label: String,
    val kind: String,
)

/** What a scan means. Values match the server's TagEvent.Action. */
object ScanAction {
    const val TAG_IN = "in"
    const val TAG_OUT = "out"
    const val COLLECT = "collect"
}

/**
 * A scan saved on the phone before it is sent (REQ-OFF-02, REQ-TAG-03). Scans are
 * never edited or deleted here except to mark them sent: the server keeps the record.
 */
@Entity(tableName = "pending_scan", indices = [Index("sent", "device_time_ms")])
data class PendingScan(
    /** Made on the phone so a re-sent scan is stored once (REQ-OFF-04). */
    @PrimaryKey @ColumnInfo(name = "scan_uuid") val scanUuid: String,
    /** The event the phone was paired to when it scanned, so scans never mix events. */
    @ColumnInfo(name = "event_id") val eventId: Int,
    @ColumnInfo(name = "tag_uid") val tagUid: String,
    /** One of [ScanAction]. */
    val action: String,
    /** The phone's clock at the tap, UTC milliseconds since 1970. */
    @ColumnInfo(name = "device_time_ms") val deviceTimeMs: Long,
    /** Multi-leg events: the phase the phone was in, if any. */
    val phase: Int? = null,
    val sent: Boolean = false,
)

/** A roster lookup result: the band and who it belongs to. */
data class BandOwner(
    @ColumnInfo(name = "tag_uid") val tagUid: String,
    val label: String,
    val kind: String,
    /** Null for a group member who isn't entered yet ([entered] false). */
    @ColumnInfo(name = "entry_id") val entryId: Int?,
    @ColumnInfo(name = "first_name") val firstName: String,
    @ColumnInfo(name = "last_name") val lastName: String,
    val active: Boolean,
    /** False: a group member a tag-in would enter (REQ-TAG-07). */
    val entered: Boolean = true,
) {
    val name get() = "$firstName $lastName"
}
