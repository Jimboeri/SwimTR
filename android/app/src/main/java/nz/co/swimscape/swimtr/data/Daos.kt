package nz.co.swimscape.swimtr.data

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction

/** Blocking calls: run them off the main thread. */
@Dao
abstract class RosterDao {

    /**
     * Who a tapped band belongs to, or null for an unknown band (REQ-TAG-04): an entered
     * swimmer, or a group member who isn't entered (REQ-TAG-07). Entered wins if both.
     */
    @Query(
        """SELECT b.tag_uid, b.label, b.kind, e.entry_id, e.first_name, e.last_name, e.active,
                  1 AS entered
           FROM roster_band b JOIN roster_entry e ON e.entry_id = b.entry_id
           WHERE b.tag_uid = :tagUid
           UNION ALL
           SELECT mb.tag_uid, mb.label, mb.kind, NULL AS entry_id, m.first_name, m.last_name,
                  1 AS active, 0 AS entered
           FROM roster_member_band mb JOIN roster_member m ON m.swimmer_id = mb.swimmer_id
           WHERE mb.tag_uid = :tagUid
           ORDER BY entered DESC
           LIMIT 1""",
    )
    abstract fun findByTagUid(tagUid: String): BandOwner?

    @Query("SELECT COUNT(*) FROM roster_member")
    abstract fun countMembers(): Int

    @Query("SELECT * FROM roster_entry ORDER BY last_name, first_name, entry_id")
    abstract fun entries(): List<RosterEntry>

    @Query("SELECT COUNT(*) FROM roster_entry")
    abstract fun countEntries(): Int

    /** Swap in a freshly downloaded roster in one go, so a lookup never sees half of it. */
    @Transaction
    open fun replaceRoster(
        entries: List<RosterEntry>,
        bands: List<RosterBand>,
        members: List<RosterMember> = emptyList(),
        memberBands: List<RosterMemberBand> = emptyList(),
    ) {
        clear()
        insertEntries(entries)
        insertBands(bands)
        insertMembers(members)
        insertMemberBands(memberBands)
    }

    @Transaction
    open fun clear() {
        clearBands()
        clearEntries()
        clearMemberBands()
        clearMembers()
    }

    @Insert
    protected abstract fun insertMembers(members: List<RosterMember>)

    @Insert
    protected abstract fun insertMemberBands(bands: List<RosterMemberBand>)

    @Query("DELETE FROM roster_member_band")
    protected abstract fun clearMemberBands()

    @Query("DELETE FROM roster_member")
    protected abstract fun clearMembers()

    @Insert
    protected abstract fun insertEntries(entries: List<RosterEntry>)

    @Insert
    protected abstract fun insertBands(bands: List<RosterBand>)

    @Query("DELETE FROM roster_band")
    protected abstract fun clearBands()

    @Query("DELETE FROM roster_entry")
    protected abstract fun clearEntries()
}

/** Blocking calls: run them off the main thread. */
@Dao
interface ScanDao {

    /** Save a scan. A scan with a UUID already saved is ignored; returns false then. */
    fun add(scan: PendingScan): Boolean = insert(scan) != -1L

    @Insert(onConflict = OnConflictStrategy.IGNORE)
    fun insert(scan: PendingScan): Long

    /** Scans still to send, oldest first. */
    @Query("SELECT * FROM pending_scan WHERE sent = 0 ORDER BY device_time_ms, scan_uuid LIMIT :limit")
    fun unsent(limit: Int = 100): List<PendingScan>

    /** Unsent scans of one event, oldest first: only these go with that event's token. */
    @Query(
        """SELECT * FROM pending_scan WHERE sent = 0 AND event_id = :eventId
           ORDER BY device_time_ms, scan_uuid LIMIT :limit""",
    )
    fun unsentFor(eventId: Int, limit: Int = 100): List<PendingScan>

    @Query("SELECT COUNT(*) FROM pending_scan WHERE sent = 0 AND event_id = :eventId")
    fun countUnsentFor(eventId: Int): Int

    /** After the server has accepted them (REQ-OFF-04 makes a resend harmless). */
    @Query("UPDATE pending_scan SET sent = 1 WHERE scan_uuid IN (:scanUuids)")
    fun markSent(scanUuids: List<String>): Int

    /** Shown on screen at all times (REQ-OFF-03) and sent as `waiting` (REQ-MON-05). */
    /**
     * Unsent scans from any event except [eventId] (P3-09d): they can no longer be sent.
     * Pass an id no event has (e.g. -1) when the phone isn't paired, to get them all.
     */
    @Query("SELECT * FROM pending_scan WHERE sent = 0 AND event_id != :eventId ORDER BY device_time_ms, scan_uuid")
    fun unsentNotFor(eventId: Int): List<PendingScan>

    /** Delete exactly these unsent scans, once staff have handed them over (P3-09d). */
    @Query("DELETE FROM pending_scan WHERE sent = 0 AND scan_uuid IN (:scanUuids)")
    fun deleteUnsent(scanUuids: List<String>): Int

    /** This phone has collected the band in this event already (sent or not). REQ-TAG-06. */
    @Query("SELECT COUNT(*) > 0 FROM pending_scan WHERE event_id = :eventId AND tag_uid = :tagUid AND action = 'collect'")
    fun collectedHere(eventId: Int, tagUid: String): Boolean

    @Query("SELECT COUNT(*) FROM pending_scan WHERE sent = 0")
    fun countUnsent(): Int

    @Query("SELECT * FROM pending_scan WHERE scan_uuid = :scanUuid")
    fun get(scanUuid: String): PendingScan?
}
