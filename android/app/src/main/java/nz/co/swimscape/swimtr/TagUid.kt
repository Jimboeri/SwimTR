package nz.co.swimscape.swimtr

/**
 * Normalising NFC tag UIDs (CLAUDE.md Conventions), the same rules as
 * backend/registry/tag_uid.py: upper-case hex, no separators, 4 to 10 bytes.
 *
 * Plain Kotlin, no Android types, so it can be unit-tested on the JVM.
 */
object TagUid {
    const val MIN_BYTES = 4
    const val MAX_BYTES = 10

    private val separators = Regex("[\\s:\\-.]")
    private val hex = Regex("^[0-9A-F]+$")

    /** The UID a tag reports, as raw bytes. Null if the length is not 4 to 10 bytes. */
    fun fromBytes(id: ByteArray): String? {
        if (id.size !in MIN_BYTES..MAX_BYTES) return null
        return id.joinToString("") { "%02X".format(it.toInt() and 0xFF) }
    }

    /** A UID typed or pasted by a person, e.g. "04:a2:3b:1c". Null if it is not valid. */
    fun normalise(raw: String): String? {
        var value = separators.replace(raw, "").uppercase()
        if (value.startsWith("0X")) value = value.substring(2)
        if (value.isEmpty() || !hex.matches(value)) return null
        if (value.length % 2 != 0) return null
        if (value.length / 2 !in MIN_BYTES..MAX_BYTES) return null
        return value
    }
}
