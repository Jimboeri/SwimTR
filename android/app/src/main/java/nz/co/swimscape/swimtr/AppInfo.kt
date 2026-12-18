package nz.co.swimscape.swimtr

/** Plain Kotlin, no Android types, so it can be unit-tested on the JVM. */
object AppInfo {
    /** The version shown on screen, e.g. "SwimTR 0.1.0 (build 1)" or "… debug". */
    fun versionLabel(name: String, code: Int, debug: Boolean): String {
        val label = "SwimTR $name (build $code)"
        return if (debug) "$label debug" else label
    }
}
