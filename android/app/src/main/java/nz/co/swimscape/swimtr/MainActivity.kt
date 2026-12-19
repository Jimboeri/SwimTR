package nz.co.swimscape.swimtr

import android.content.Intent
import android.nfc.NfcAdapter
import android.nfc.Tag
import android.os.Bundle
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import java.util.concurrent.Executors
import nz.co.swimscape.swimtr.databinding.ActivityMainBinding

/**
 * The paired screen: which event this phone belongs to. Tagging arrives in P3-08;
 * for now it reads bands and shows the normalised UID. With no pairing it hands
 * over to [PairActivity].
 */
class MainActivity : AppCompatActivity(), NfcAdapter.ReaderCallback {
    private lateinit var binding: ActivityMainBinding
    private lateinit var feedback: ScanFeedback
    private lateinit var store: TokenStore
    private val api = DeviceApi()
    private val background = Executors.newSingleThreadExecutor()
    private var nfcAdapter: NfcAdapter? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = tokenStore(this)
        if (store.load() == null) {
            toPairing(null)
            return
        }
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        binding.version.text = AppInfo.versionLabel(
            BuildConfig.VERSION_NAME,
            BuildConfig.VERSION_CODE,
            BuildConfig.DEBUG,
        )
        binding.unpairButton.setOnClickListener { confirmUnpair() }
        feedback = ScanFeedback(this)
        nfcAdapter = NfcAdapter.getDefaultAdapter(this)
    }

    override fun onResume() {
        super.onResume()
        if (isFinishing) return
        val stored = store.load() ?: return toPairing(null)
        showPairing(stored.pairing.label, stored.pairing.event)
        checkWithServer(stored)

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
        background.shutdownNow()
        if (::feedback.isInitialized) feedback.release()
    }

    private fun showPairing(label: String, event: EventInfo) {
        binding.status.text = getString(R.string.paired_to, event.name)
        binding.help.text = getString(R.string.paired_details, label, stateLabel(event.state))
    }

    private fun stateLabel(state: String) = when (state) {
        "OPEN" -> getString(R.string.state_open)
        "RUNNING" -> getString(R.string.state_running)
        else -> state.lowercase()
    }

    /** REQ-SEC-04: a revoked or closed pairing goes back to the pairing screen. */
    private fun checkWithServer(stored: StoredPairing) {
        background.execute {
            val result = checkPairing(api, store, stored)
            runOnUiThread {
                if (isDestroyed) return@runOnUiThread
                when (result) {
                    is PairingCheck.Paired -> {
                        showPairing(stored.pairing.label, result.event)
                        binding.connection.setText(R.string.server_ok)
                    }
                    is PairingCheck.Unpaired -> toPairing(result.reason)
                    PairingCheck.Offline -> binding.connection.setText(R.string.server_offline)
                }
            }
        }
    }

    private fun confirmUnpair() {
        AlertDialog.Builder(this)
            .setTitle(R.string.unpair_title)
            .setMessage(R.string.unpair_message)
            .setPositiveButton(R.string.unpair) { _, _ ->
                store.clear()
                toPairing(null)
            }
            .setNegativeButton(android.R.string.cancel, null)
            .show()
    }

    private fun toPairing(message: String?) {
        startActivity(
            Intent(this, PairActivity::class.java)
                .putExtra(PairActivity.EXTRA_MESSAGE, message)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK),
        )
        finish()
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
