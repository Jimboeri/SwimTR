package nz.co.swimscape.swimtr.data

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction

/** Blocking calls: run them off the main thread. */
@Dao
abstract class RosterDao {

    /** Who a tapped band belongs to, or null for an unknown band (REQ-TAG-04). */
    @Query(
        """SELECT b.tag_uid, b.label, b.kind, e.entry_id, e.first_name, e.last_name, e.active
           FROM roster_band b JOIN roster_entry e ON e.entry_id = b.entry_id
           WHERE b.tag_uid = :tagUid""",
    )
    abstract fun findByTagUid(tagUid: String): BandOwner?

    @Query("SELECT * FROM roster_entry ORDER BY last_name, first_name, entry_id")
    abstract fun entries(): List<RosterEntry>

    @Query("SELECT COUNT(*) FROM roster_entry")
    abstract fun countEntries(): Int

    /** Swap in a freshly downloaded roster in one go, so a lookup never sees half of it. */
    @Transaction
    open fun replaceRoster(entries: List<RosterEntry>, bands: List<RosterBand>) {
        clearBands()
        clearEntries()
        insertEntries(entries)
        insertBands(bands)
    }

    @Transaction
    open fun clear() {
        clearBands()
        clearEntries()
    }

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

    /** After the server has accepted them (REQ-OFF-04 makes a resend harmless). */
    @Query("UPDATE pending_scan SET sent = 1 WHERE scan_uuid IN (:scanUuids)")
    fun markSent(scanUuids: List<String>): Int

    /** Shown on screen at all times (REQ-OFF-03) and sent as `waiting` (REQ-MON-05). */
    @Query("SELECT COUNT(*) FROM pending_scan WHERE sent = 0")
    fun countUnsent(): Int

    @Query("SELECT * FROM pending_scan WHERE scan_uuid = :scanUuid")
    fun get(scanUuid: String): PendingScan?
}
