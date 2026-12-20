package nz.co.swimscape.swimtr

import android.content.Intent
import android.nfc.NfcAdapter
import android.nfc.Tag
import android.os.Bundle
import android.text.format.DateFormat
import android.view.View
import android.widget.Toast
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatDelegate
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.work.WorkManager
import com.google.android.material.button.MaterialButton
import java.util.Date
import java.util.concurrent.Executors
import nz.co.swimscape.swimtr.data.SwimDatabase
import nz.co.swimscape.swimtr.databinding.ActivityMainBinding

/**
 * The tagging screen (REQ-TAG-01): the current mode in colour and words, big mode
 * buttons, the last tap, the event status and how many scans are waiting (REQ-OFF-03).
 * Syncing runs in the background ([SyncWorker]); this screen shows what it last found.
 * With no pairing it hands over to [PairActivity].
 */
class MainActivity : AppCompatActivity(), NfcAdapter.ReaderCallback {
    private lateinit var binding: ActivityMainBinding
    private lateinit var feedback: ScanFeedback
    private lateinit var store: TokenStore
    private lateinit var db: SwimDatabase
    private lateinit var modeState: ModeState
    private lateinit var recorder: TapRecorder
    private lateinit var syncStatus: SyncStatus
    private lateinit var backlog: ScanBacklog
    private lateinit var starter: EventStarter
    private lateinit var strandedDialog: StrandedScansDialog

    /** A start is on its way to the server: keep the button disabled until it answers. */
    private var starting = false

    /** The pairing as last loaded, for the NFC thread (event id and phase). */
    @Volatile
    private var pairing: StoredPairing? = null
    private val background = Executors.newSingleThreadExecutor()
    private var nfcAdapter: NfcAdapter? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        // The mode colours are light backgrounds made for dark text, and a light screen
        // reads best outdoors: this screen stays light even in dark mode (P3-05b).
        delegate.localNightMode = AppCompatDelegate.MODE_NIGHT_NO
        super.onCreate(savedInstanceState)
        store = tokenStore(this)
        db = SwimDatabase.get(this)
        recorder = TapRecorder(db.scans())
        syncStatus = syncStatus(this)
        backlog = ScanBacklog(store, db.roster(), db.scans())
        starter = EventStarter(DeviceApi(), store)
        strandedDialog = StrandedScansDialog(this, backlog, background) { showSync() }
        if (store.load() == null) {
            toPairing(null)
            return
        }
        enableEdgeToEdge()
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        // The mode colour runs up under the status bar (white icons); the rest of the
        // screen is a light mode colour (dark navigation icons).
        EdgeToEdge.pad(binding.modeBanner, top = true, bottom = false, sides = false)
        EdgeToEdge.pad(binding.root, top = false, bottom = true)
        EdgeToEdge.barIcons(this, lightStatus = false, lightNavigation = true)
        binding.version.text = AppInfo.versionLabel(
            BuildConfig.VERSION_NAME,
            BuildConfig.VERSION_CODE,
            BuildConfig.DEBUG,
        )
        binding.unpairButton.setOnClickListener { confirmUnpair() }
        // The "never sent" line opens the list to share (P3-09d); nothing happens without one.
        binding.unsent.setOnClickListener { strandedDialog.show() }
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
        // Each time a background sync finishes (or is booked), show what it found.
        val work = WorkManager.getInstance(this)
        for (name in listOf(SyncWorker.NAME, SyncWorker.SOON)) {
            work.getWorkInfosForUniqueWorkLiveData(name).observe(this) { showSync() }
        }
    }

    override fun onResume() {
        super.onResume()
        if (isFinishing) return
        val stored = store.load() ?: return toPairing(null)
        pairing = stored
        showPairing(stored.pairing.label, stored.pairing.event)
        showMode()
        showSync()
        SyncWorker.syncNow(this)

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

    /** This event's scans waiting to send; any left from an earlier event, which can't be sent. */
    private fun showUnsent(backlog: Backlog) {
        val waiting = resources.getQuantityString(R.plurals.unsent_count, backlog.waiting, backlog.waiting)
        binding.unsent.text = if (backlog.stranded == 0) {
            waiting
        } else {
            waiting + "\n" + resources.getQuantityString(R.plurals.unsent_stranded, backlog.stranded, backlog.stranded)
        }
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
     * Show what the last background sync found: event details, connection, roster size
     * and scans waiting. A revoked or closed pairing goes back to the pairing screen
     * (REQ-SEC-04).
     */
    private fun showSync() {
        background.execute {
            val stored = store.load()
            val state = syncStatus.load()
            val swimmers = db.roster().countEntries()
            val waiting = backlog.count()
            runOnUiThread {
                if (isDestroyed || isFinishing) return@runOnUiThread
                if (stored == null) return@runOnUiThread toPairing(state.unpairedReason.ifEmpty { null })
                pairing = stored // fresh phase for new scans
                showPairing(stored.pairing.label, stored.pairing.event)
                showStart(StartChoice.forEvent(stored.pairing.event, stored.currentPhase))
                showConnection(state)
                binding.rosterCount.text = resources.getQuantityString(R.plurals.roster_count, swimmers, swimmers)
                showUnsent(waiting)
            }
        }
    }

    private fun showConnection(state: SyncState) {
        val lastOk = state.lastOkMs?.let { DateFormat.getTimeFormat(this).format(Date(it)) }
        binding.connection.text = when {
            state.outcome == SyncOutcome.SYNCED && lastOk != null -> getString(R.string.server_ok, lastOk)
            state.outcome == SyncOutcome.OFFLINE && lastOk != null -> getString(R.string.server_offline_since, lastOk)
            state.outcome == SyncOutcome.OFFLINE -> getString(R.string.server_offline)
            else -> getString(R.string.server_checking)
        }
    }

    /** The Start button, when this event can be started from a phone now (REQ-EVT-06). */
    private fun showStart(choice: StartChoice?) {
        val button = binding.startButton
        if (starting) return
        if (choice == null) {
            button.visibility = View.GONE
            return
        }
        button.visibility = View.VISIBLE
        button.isEnabled = true
        button.text = when (choice) {
            is StartChoice.Event -> getString(R.string.start_event)
            is StartChoice.Phase -> getString(R.string.start_phase, choice.next)
        }
        button.setOnClickListener { confirmStart(choice) }
    }

    /** Always ask first, saying what will happen (REQ-TAG-05). */
    private fun confirmStart(choice: StartChoice) {
        val (title, message) = when (choice) {
            is StartChoice.Event -> if (choice.massStart) {
                getString(R.string.start_mass_title) to getString(R.string.start_mass_message)
            } else {
                getString(R.string.start_event_title) to getString(R.string.start_multi_message)
            }
            is StartChoice.Phase -> getString(R.string.start_phase_title, choice.next) to
                getString(R.string.start_phase_message, choice.current, choice.next)
        }
        AlertDialog.Builder(this)
            .setTitle(title)
            .setMessage(message)
            .setPositiveButton(R.string.start_confirm) { _, _ -> start(choice) }
            .setNegativeButton(android.R.string.cancel, null)
            .show()
    }

    /** Online only, straight away; never queued or retried by itself. */
    private fun start(choice: StartChoice) {
        starting = true
        binding.startButton.isEnabled = false
        binding.startButton.setText(R.string.start_working)
        background.execute {
            val outcome = starter.start(choice)
            runOnUiThread {
                starting = false
                if (isDestroyed || isFinishing) return@runOnUiThread
                when (outcome) {
                    is StartOutcome.Started -> {
                        feedback.ok()
                        val done = outcome.currentPhase?.takeIf { choice is StartChoice.Phase }
                            ?.let { getString(R.string.start_done_phase, it) }
                            ?: getString(R.string.start_done_event)
                        showResult(done, "", "")
                    }
                    is StartOutcome.AlreadyChanged -> showStartProblem(
                        R.string.start_changed_title,
                        getString(R.string.start_changed_message, outcome.message),
                    )
                    is StartOutcome.NotStarted -> showStartProblem(
                        R.string.start_failed_title,
                        getString(R.string.start_failed_message, outcome.message),
                    )
                    is StartOutcome.Unpaired -> {
                        SyncWorker.cancel(this)
                        background.execute {
                            backlog.unpair()
                            runOnUiThread { if (!isDestroyed) toPairing(outcome.message.ifEmpty { null }) }
                        }
                        return@runOnUiThread
                    }
                }
                showSync() // the event as the server now has it
            }
        }
    }

    private fun showStartProblem(title: Int, message: String) {
        feedback.problem()
        AlertDialog.Builder(this)
            .setTitle(title)
            .setMessage(message)
            .setPositiveButton(android.R.string.ok, null)
            .show()
    }

    /** Unpair, warning first if this event has scans the server hasn't got (P3-09c). */
    private fun confirmUnpair() {
        background.execute {
            val waiting = backlog.count().waiting
            runOnUiThread {
                if (isDestroyed || isFinishing) return@runOnUiThread
                if (waiting == 0) {
                    AlertDialog.Builder(this)
                        .setTitle(R.string.unpair_title)
                        .setMessage(R.string.unpair_message)
                        .setPositiveButton(R.string.unpair) { _, _ -> unpair() }
                        .setNegativeButton(android.R.string.cancel, null)
                        .show()
                } else {
                    AlertDialog.Builder(this)
                        .setTitle(resources.getQuantityString(R.plurals.unpair_waiting_title, waiting, waiting))
                        .setMessage(R.string.unpair_waiting_message)
                        .setPositiveButton(R.string.unpair_send_now) { _, _ -> SyncWorker.syncNow(this) }
                        .setNeutralButton(R.string.unpair_anyway) { _, _ -> confirmUnpairAnyway(waiting) }
                        .setNegativeButton(android.R.string.cancel, null)
                        .show()
                }
            }
        }
    }

    /** A second question, so unsent scans are never left behind by one stray tap. */
    private fun confirmUnpairAnyway(waiting: Int) {
        AlertDialog.Builder(this)
            .setTitle(resources.getQuantityString(R.plurals.unpair_anyway_title, waiting, waiting))
            .setMessage(R.string.unpair_anyway_message)
            .setPositiveButton(R.string.unpair) { _, _ -> unpair() }
            .setNegativeButton(android.R.string.cancel, null)
            .show()
    }

    /** Scans are kept on the phone, sent or not (REQ-OFF-02). */
    private fun unpair() {
        SyncWorker.cancel(this)
        background.execute {
            backlog.unpair()
            runOnUiThread { if (!isDestroyed) toPairing(null) }
        }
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
        val waiting = backlog.count()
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
        // Send it within seconds (P3-10c), and make sure the minute chain is booked.
        SyncWorker.sendSoon(this)
        SyncWorker.ensureBooked(this)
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
