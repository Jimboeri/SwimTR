package nz.co.swimscape.swimtr

import android.content.Context
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager

/** Sound and vibration on every tap (REQ-TAG-02). Good and problem reads feel different. */
class ScanFeedback(context: Context) {
    private val tones = ToneGenerator(AudioManager.STREAM_NOTIFICATION, ToneGenerator.MAX_VOLUME)

    private val vibrator: Vibrator =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            (context.getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as VibratorManager).defaultVibrator
        } else {
            @Suppress("DEPRECATION")
            context.getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
        }

    /** One short beep and buzz. */
    fun ok() {
        tones.startTone(ToneGenerator.TONE_PROP_BEEP, 150)
        vibrator.vibrate(VibrationEffect.createOneShot(120, VibrationEffect.DEFAULT_AMPLITUDE))
    }

    /** A low double tone and a double buzz: something needs a look. */
    fun problem() {
        tones.startTone(ToneGenerator.TONE_PROP_NACK, 400)
        vibrator.vibrate(VibrationEffect.createWaveform(longArrayOf(0, 150, 100, 150), -1))
    }

    /** A short tick when staff switch mode, so a change by mistake is noticed. */
    fun modeChanged() {
        vibrator.vibrate(VibrationEffect.createOneShot(40, VibrationEffect.DEFAULT_AMPLITUDE))
    }

    fun release() = tones.release()
}
