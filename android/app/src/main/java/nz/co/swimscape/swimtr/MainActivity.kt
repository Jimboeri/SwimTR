package nz.co.swimscape.swimtr

import android.nfc.NfcAdapter
import android.nfc.Tag
import android.os.Bundle
import androidx.appcompat.app.AppCompatActivity
import nz.co.swimscape.swimtr.databinding.ActivityMainBinding

/**
 * Placeholder screen until pairing (P3-06) and tagging (P3-08) arrive.
 * It reads bands in reader mode and shows the normalised UID.
 */
class MainActivity : AppCompatActivity(), NfcAdapter.ReaderCallback {
    private lateinit var binding: ActivityMainBinding
    private lateinit var feedback: ScanFeedback
    private var nfcAdapter: NfcAdapter? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        binding.version.text = AppInfo.versionLabel(
            BuildConfig.VERSION_NAME,
            BuildConfig.VERSION_CODE,
            BuildConfig.DEBUG,
        )
        feedback = ScanFeedback(this)
        nfcAdapter = NfcAdapter.getDefaultAdapter(this)
    }

    override fun onResume() {
        super.onResume()
        val adapter = nfcAdapter
        when {
            adapter == null -> binding.nfcState.setText(R.string.nfc_missing)
            !adapter.isEnabled -> binding.nfcState.setText(R.string.nfc_off)
            else -> {
                binding.nfcState.setText(R.string.nfc_ready)
                // Reader mode: this screen gets every tap, with no system pop-up or sound.
                adapter.enableReaderMode(this, this, READER_FLAGS, null)
            }
        }
    }

    override fun onPause() {
        super.onPause()
        nfcAdapter?.disableReaderMode(this)
    }

    override fun onDestroy() {
        super.onDestroy()
        feedback.release()
    }

    /** Called on a background thread for each tap. */
    override fun onTagDiscovered(tag: Tag) {
        val uid = TagUid.fromBytes(tag.id)
        runOnUiThread {
            if (uid == null) {
                feedback.problem()
                binding.lastTag.text = getString(R.string.tag_unreadable, tag.id.size)
            } else {
                feedback.ok()
                binding.lastTag.text = getString(R.string.tag_read, uid)
            }
        }
    }

    private companion object {
        const val READER_FLAGS = NfcAdapter.FLAG_READER_NFC_A or
            NfcAdapter.FLAG_READER_NFC_B or
            NfcAdapter.FLAG_READER_NFC_F or
            NfcAdapter.FLAG_READER_NFC_V or
            NfcAdapter.FLAG_READER_SKIP_NDEF_CHECK or
            NfcAdapter.FLAG_READER_NO_PLATFORM_SOUNDS
    }
}
