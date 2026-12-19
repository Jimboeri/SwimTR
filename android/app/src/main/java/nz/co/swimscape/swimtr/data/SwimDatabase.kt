package nz.co.swimscape.swimtr.data

import android.content.Context
import androidx.room.AutoMigration
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase

/**
 * The phone's own copy of the roster and the scans waiting to send (CLAUDE.md:
 * Room + WorkManager; the app must work with no signal). Not backed up (manifest).
 * Change the schema only with a version bump and a migration: unsent scans must
 * survive an app update.
 */
@Database(
    entities = [
        RosterEntry::class,
        RosterBand::class,
        RosterMember::class,
        RosterMemberBand::class,
        PendingScan::class,
    ],
    // 2: group members not entered (P3-07b). New tables only; unsent scans are kept.
    version = 2,
    exportSchema = true,
    autoMigrations = [AutoMigration(from = 1, to = 2)],
)
abstract class SwimDatabase : RoomDatabase() {
    abstract fun roster(): RosterDao
    abstract fun scans(): ScanDao

    companion object {
        @Volatile
        private var instance: SwimDatabase? = null

        fun get(context: Context): SwimDatabase = instance ?: synchronized(this) {
            instance ?: Room.databaseBuilder(context.applicationContext, SwimDatabase::class.java, "swimtr.db")
                .build()
                .also { instance = it }
        }
    }
}
