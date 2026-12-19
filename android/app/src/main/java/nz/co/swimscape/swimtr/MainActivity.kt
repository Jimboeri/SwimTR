package nz.co.swimscape.swimtr

import android.content.Intent
import android.nfc.NfcAdapter
import android.nfc.Tag
import android.os.Bundle
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import com.google.android.material.button.MaterialButton
import java.util.concurrent.Executors
import nz.co.swimscape.swimtr.data.SwimDatabase
import nz.co.swimscape.swimtr.databinding.ActivityMainBinding

/**
 * The tagging screen (REQ-TAG-01): the current mode in colour and words, big mode
 * buttons, the last tap and the event status. Recording scans arrives in P3-09; for
 * now a tapped band shows who it belongs to in the downloaded roster.
 * With no pairing it hands over to [PairActivity].
 */
class MainActivity : AppCompatActivity(), NfcAdapter.ReaderCallback {
    private lateinit var binding: ActivityMainBinding
    private lateinit var feedback: ScanFeedback
    private lateinit var store: TokenStore
    private lateinit var db: SwimDatabase
    private lateinit var rosterSync: RosterSync
    private lateinit var modeState: ModeState
    private lateinit var recorder: TapRecorder
    private lateinit var scanSync: ScanSync

    /** The pairing as last loaded, for the NFC thread (event id and phase). */
    @Volatile
    private var pairing: StoredPairing? = null
    private val background = Executors.newSingleThreadExecutor()
    private var nfcAdapter: NfcAdapter? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = tokenStore(this)
        db = SwimDatabase.get(this)
        rosterSync = RosterSync(DeviceApi(), store, db.roster())
        recorder = TapRecorder(db.scans())
        scanSync = ScanSync(DeviceApi(), store, db.scans())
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
        modeState = ModeState(PrefsStore(this, "tagging"))
        // Press and hold to change mode, so a wet hand can't change it by brushing a button.
        for ((button, mode) in listOf(
            binding.modeIn to TagMode.TAG_IN,
            binding.modeOut to TagMode.TAG_OUT,
            binding.modeCollect to TagMode.COLLECT,
        )) {
            button.setOnLongClickListener { selectMode(mode); true }
            button.setOnClickListener {
                if (modeState.mode != mode) {
                    Toast.makeText(this, R.string.mode_hold_hint, Toast.LENGTH_SHORT).show()
                }
            }
        }
        showMode()
        feedback = ScanFeedback(this)
        nfcAdapter = NfcAdapter.getDefaultAdapter(this)
    }

    override fun onResume() {
        super.onResume()
        if (isFinishing) return
        val stored = store.load() ?: return toPairing(null)
        pairing = stored
        showPairing(stored.pairing.label, stored.pairing.event)
        showMode()
        showUnsent()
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

    private fun selectMode(mode: TagMode) {
        if (modeState.select(mode)) {
            feedback.modeChanged()
            showResult(getString(R.string.tap_prompt), "", "")
            showMode()
        }
    }

    /** The whole top of the screen says which mode the phone is in (REQ-TAG-01). */
    private fun showMode() {
        val mode = modeState.mode
        val (strong, light, title, help) = when (mode) {
            TagMode.TAG_IN -> listOf(R.color.mode_in, R.color.mode_in_light, R.string.mode_in_title, R.string.mode_in_help)
            TagMode.TAG_OUT -> listOf(R.color.mode_out, R.color.mode_out_light, R.string.mode_out_title, R.string.mode_out_help)
            TagMode.COLLECT -> listOf(
                R.color.mode_collect, R.color.mode_collect_light,
                R.string.mode_collect_title, R.string.mode_collect_help,
            )
        }
        binding.modeBanner.setBackgroundColor(getColor(strong))
        binding.root.setBackgroundColor(getColor(light))
        binding.modeTitle.setText(title)
        binding.modeHelp.setText(help)
        binding.modeTitle.contentDescription = getString(R.string.mode_selected, getString(title))

        styleModeButton(binding.modeIn, TagMode.TAG_IN, R.color.mode_in)
        styleModeButton(binding.modeOut, TagMode.TAG_OUT, R.color.mode_out)
        styleModeButton(binding.modeCollect, TagMode.COLLECT, R.color.mode_collect)
    }

    /** The selected mode's button is filled in its colour; the others are outlined. */
    private fun styleModeButton(button: MaterialButton, mode: TagMode, color: Int) {
        val selected = modeState.mode == mode
        val modeColor = ContextCompat.getColorStateList(this, color)
        button.isSelected = selected
        button.backgroundTintList = if (selected) modeColor else ContextCompat.getColorStateList(this, android.R.color.white)
        button.setTextColor(if (selected) getColor(android.R.color.white) else getColor(color))
        button.strokeColor = modeColor
        button.strokeWidth = resources.getDimensionPixelSize(R.dimen.mode_button_stroke)
    }

    /** The swimmer's name (or the problem) large, the action under it, band and UID small. */
    private fun showResult(headline: String, action: String, detail: String, good: Boolean = true) {
        binding.result.text = headline
        binding.resultAction.text = action
        binding.resultAction.setTextColor(getColor(if (good) R.color.result_ok else R.color.error))
        binding.resultDetail.text = detail
    }

    private fun showUnsent() {
        background.execute {
            val count = db.scans().countUnsent()
            runOnUiThread { if (!isDestroyed) showUnsent(count) }
        }
    }

    private fun showUnsent(count: Int) {
        binding.unsent.text = resources.getQuantityString(R.plurals.unsent_count, count, count)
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
     * Fresh roster (REQ-OFF-01), then send the saved scans (REQ-OFF-02). The roster call
     * also checks the token: a revoked or closed pairing goes back to the pairing screen
     * (REQ-SEC-04). Runs when the screen opens; P3-10b adds background sync.
     */
    private fun refreshRoster() {
        background.execute {
            val result = rosterSync.refresh()
            if (result is RosterRefresh.Updated) scanSync.syncOnce()
            val swimmers = db.roster().countEntries()
            val waiting = db.scans().countUnsent()
            runOnUiThread {
                if (isDestroyed) return@runOnUiThread
                when (result) {
                    is RosterRefresh.Updated -> {
                        store.load()?.let {
                            pairing = it // fresh phase for new scans
                            showPairing(it.pairing.label, result.event)
                        }
                        binding.connection.setText(R.string.server_ok)
                    }
                    is RosterRefresh.Unpaired -> return@runOnUiThread toPairing(result.reason.ifEmpty { null })
                    RosterRefresh.Offline -> binding.connection.setText(R.string.server_offline)
                }
                binding.rosterCount.text = resources.getQuantityString(R.plurals.roster_count, swimmers, swimmers)
                showUnsent(waiting)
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

    /**
     * Called on the NFC thread for each tap. Save first, then feedback (REQ-OFF-02):
     * the result is only shown once the scan is on the phone.
     */
    override fun onTagDiscovered(tag: Tag) {
        val paired = pairing ?: return
        val uid = TagUid.fromBytes(tag.id)
        val tap = recorder.record(
            tagUid = uid,
            mode = modeState.mode,
            owner = uid?.let { db.roster().findByTagUid(it) },
            eventId = paired.pairing.event.id,
            phase = paired.currentPhase,
        )
        val waiting = db.scans().countUnsent()
        runOnUiThread {
            if (isDestroyed) return@runOnUiThread
            val result = tap.result
            if (result.good) feedback.ok() else feedback.problem()
            showResult(
                result.headline,
                result.action,
                if (uid == null) getString(R.string.tag_unreadable_detail, tag.id.size) else result.detail,
                result.good,
            )
            showUnsent(waiting)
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
