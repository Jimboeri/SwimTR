package nz.co.swimscape.swimtr

import android.content.Intent
import android.nfc.NfcAdapter
import android.nfc.Tag
import android.os.Bundle
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import java.util.concurrent.Executors
import nz.co.swimscape.swimtr.data.SwimDatabase
import nz.co.swimscape.swimtr.databinding.ActivityMainBinding

/**
 * The paired screen: which event this phone belongs to. Tagging arrives in P3-08/09;
 * for now a tapped band shows its UID and who it belongs to in the downloaded roster.
 * With no pairing it hands over to [PairActivity].
 */
class MainActivity : AppCompatActivity(), NfcAdapter.ReaderCallback {
    private lateinit var binding: ActivityMainBinding
    private lateinit var feedback: ScanFeedback
    private lateinit var store: TokenStore
    private lateinit var db: SwimDatabase
    private lateinit var rosterSync: RosterSync
    private val background = Executors.newSingleThreadExecutor()
    private var nfcAdapter: NfcAdapter? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = tokenStore(this)
        db = SwimDatabase.get(this)
        rosterSync = RosterSync(DeviceApi(), store, db.roster())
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
        refreshRoster()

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

    private fun stateLabel(state: String) = when (state.lowercase()) {
        "open" -> getString(R.string.state_open)
        "running" -> getString(R.string.state_running)
        else -> state.lowercase()
    }

    /**
     * Fresh roster (REQ-OFF-01). This also checks the token: a revoked or closed
     * pairing goes back to the pairing screen (REQ-SEC-04).
     */
    private fun refreshRoster() {
        background.execute {
            val result = rosterSync.refresh()
            val swimmers = db.roster().countEntries()
            runOnUiThread {
                if (isDestroyed) return@runOnUiThread
                when (result) {
                    is RosterRefresh.Updated -> {
                        store.load()?.let { showPairing(it.pairing.label, result.event) }
                        binding.connection.setText(R.string.server_ok)
                    }
                    is RosterRefresh.Unpaired -> return@runOnUiThread toPairing(result.reason.ifEmpty { null })
                    RosterRefresh.Offline -> binding.connection.setText(R.string.server_offline)
                }
                binding.rosterCount.text = resources.getQuantityString(R.plurals.roster_count, swimmers, swimmers)
            }
        }
    }

    private fun confirmUnpair() {
        AlertDialog.Builder(this)
            .setTitle(R.string.unpair_title)
            .setMessage(R.string.unpair_message)
            .setPositiveButton(R.string.unpair) { _, _ ->
                store.clear()
                background.execute { db.roster().clear() }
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
        val owner = uid?.let { db.roster().findByTagUid(it) }
        runOnUiThread {
            when {
                uid == null -> {
                    feedback.problem()
                    binding.lastTag.text = getString(R.string.tag_unreadable, tag.id.size)
                }
                owner == null -> {
                    feedback.problem()
                    binding.lastTag.text = getString(R.string.tag_unknown, uid)
                }
                else -> {
                    feedback.ok()
                    binding.lastTag.text = getString(R.string.tag_owner, owner.name, owner.label, uid)
                }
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
