package nz.co.swimscape.swimtr

import android.app.Activity
import android.view.View
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat

/**
 * From target SDK 35 every screen is drawn edge to edge, under the status bar, the
 * navigation bar and any camera cutout (P3-05b). Each screen calls `enableEdgeToEdge()`
 * so older Android versions look the same, and these helpers keep content clear of the bars.
 */
object EdgeToEdge {

    /**
     * Pad [view] by the system bars on the chosen sides, on top of its own padding.
     * The bottom also makes room for the keyboard.
     */
    fun pad(view: View, top: Boolean = true, bottom: Boolean = true, sides: Boolean = true) {
        val left = view.paddingLeft
        val right = view.paddingRight
        val start = view.paddingTop
        val end = view.paddingBottom
        ViewCompat.setOnApplyWindowInsetsListener(view) { v, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
            v.setPadding(
                left + if (sides) bars.left else 0,
                start + if (top) bars.top else 0,
                right + if (sides) bars.right else 0,
                end + if (bottom) maxOf(bars.bottom, ime.bottom) else 0,
            )
            insets
        }
    }

    /**
     * Dark or light status and navigation bar icons, so they show against what is drawn
     * under them. [lightStatus]/[lightNavigation]: true when the colour behind is light.
     */
    fun barIcons(activity: Activity, lightStatus: Boolean, lightNavigation: Boolean) {
        val controller = WindowCompat.getInsetsController(activity.window, activity.window.decorView)
        controller.isAppearanceLightStatusBars = lightStatus
        controller.isAppearanceLightNavigationBars = lightNavigation
    }
}
