package nz.co.swimscape.swimtr.data

import androidx.room.testing.MigrationTestHelper
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** Unsent scans must survive every app update (SwimDatabase). */
@RunWith(RobolectricTestRunner::class)
class MigrationTest {
    @get:Rule
    val helper = MigrationTestHelper(InstrumentationRegistry.getInstrumentation(), SwimDatabase::class.java)

    @Test
    fun migrate1To2_keepsScansAndRoster() {
        helper.createDatabase(DB, 1).apply {
            execSQL(
                "INSERT INTO pending_scan (scan_uuid, event_id, tag_uid, action, device_time_ms, phase, sent) " +
                    "VALUES ('uuid-1', 3, '04A23B1C', 'in', 1000, NULL, 0)",
            )
            execSQL("INSERT INTO roster_entry VALUES (1, 11, 'Test', 'Swimmer-A', 1)")
            close()
        }

        val db = helper.runMigrationsAndValidate(DB, 2, true)

        db.query("SELECT scan_uuid, sent FROM pending_scan").use {
            assertEquals(1, it.count)
            it.moveToFirst()
            assertEquals("uuid-1", it.getString(0))
            assertEquals(0, it.getInt(1))
        }
        db.query("SELECT COUNT(*) FROM roster_entry").use { it.moveToFirst(); assertEquals(1, it.getInt(0)) }
        db.query("SELECT COUNT(*) FROM roster_member").use { it.moveToFirst(); assertEquals(0, it.getInt(0)) }
    }

    private companion object {
        const val DB = "migration-test.db"
    }
}
