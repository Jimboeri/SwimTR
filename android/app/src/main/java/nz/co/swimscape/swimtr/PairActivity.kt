package nz.co.swimscape.swimtr

import android.content.Intent
import android.os.Bundle
import android.view.View
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.core.widget.doAfterTextChanged
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import java.util.concurrent.Executors
import nz.co.swimscape.swimtr.data.SwimDatabase
import nz.co.swimscape.swimtr.databinding.ActivityPairBinding

/**
 * Pair this phone to an event (REQ-DEV-02): scan the event QR in the app, or open
 * a swimtr://pair link from the phone's camera app. Then enter a name for the phone.
 */
class PairActivity : AppCompatActivity() {
    private lateinit var binding: ActivityPairBinding
    private lateinit var store: TokenStore
    private val api = DeviceApi()
    private val background = Executors.newSingleThreadExecutor()

    /** A link that arrived from the camera app, waiting for the phone's name. */
    private var pendingLink: PairingLink? = null
    private var busy = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge() // bar icons follow light or dark mode
        binding = ActivityPairBinding.inflate(layoutInflater)
        setContentView(binding.root)
        EdgeToEdge.pad(binding.root)
        store = tokenStore(this)

        intent.getStringExtra(EXTRA_MESSAGE)?.let { showError(it) }
        binding.label.doAfterTextChanged { updateButton() }
        binding.pairButton.setOnClickListener { onPairClicked() }
        handleLink(intent)
        updateButton()
        showStranded()
    }

    /** Scans from an earlier pairing that never reached the server stay on the phone (P3-09c). */
    private fun showStranded() {
        val db = SwimDatabase.get(this)
        val backlog = ScanBacklog(store, db.roster(), db.scans())
        binding.stranded.setOnClickListener {
            StrandedScansDialog(this, backlog, background) { showStranded() }.show()
        }
        background.execute {
            val stranded = backlog.count().stranded
            runOnUiThread {
                if (isDestroyed) return@runOnUiThread
                binding.stranded.visibility = if (stranded > 0) View.VISIBLE else View.GONE
                binding.stranded.text = resources.getQuantityString(R.plurals.unsent_stranded, stranded, stranded)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleLink(intent)
    }

    override fun onDestroy() {
        super.onDestroy()
        background.shutdownNow()
    }

    private fun handleLink(intent: Intent) {
        val text = intent.dataString ?: return
        store.load()?.let {
            showError(getString(R.string.pair_already, it.pairing.event.name))
            return
        }
        try {
            pendingLink = PairingLink.parse(text, allowHttp = BuildConfig.DEBUG)
            showStatus(getString(R.string.pair_link_ready))
        } catch (e: PairingLink.Invalid) {
            showError(e.message)
        }
        updateButton()
    }

    private fun label() = binding.label.text?.toString()?.trim().orEmpty()

    private fun updateButton() {
        binding.pairButton.isEnabled = !busy && label().isNotEmpty()
        binding.pairButton.setText(if (pendingLink != null) R.string.pair_now else R.string.pair_scan)
    }

    private fun onPairClicked() {
        pendingLink?.let { pair(it); return }
        val options = GmsBarcodeScannerOptions.Builder()
            .setBarcodeFormats(Barcode.FORMAT_QR_CODE)
            .build()
        GmsBarcodeScanning.getClient(this, options).startScan()
            .addOnSuccessListener { barcode ->
                try {
                    pair(PairingLink.parse(barcode.rawValue.orEmpty(), allowHttp = BuildConfig.DEBUG))
                } catch (e: PairingLink.Invalid) {
                    showError(e.message)
                }
            }
            .addOnFailureListener { showError(getString(R.string.pair_scanner_failed)) }
    }

    private fun pair(link: PairingLink) {
        val label = label()
        setBusy(true)
        showStatus(getString(R.string.pair_working))
        background.execute {
            val outcome: Result<Pairing> = try {
                val pairing = api.pair(link, label)
                store.save(link.server, pairing)
                // First roster download. If it fails the main screen tries again.
                RosterSync(api, store, SwimDatabase.get(this).roster()).refresh()
                Result.success(pairing)
            } catch (e: ApiException) {
                Result.failure(e)
            }
            runOnUiThread {
                if (isDestroyed) return@runOnUiThread
                setBusy(false)
                outcome.onSuccess {
                    startActivity(
                        Intent(this, MainActivity::class.java)
                            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK),
                    )
                    finish()
                }.onFailure {
                    pendingLink = null
                    updateButton()
                    showError(it.message)
                }
            }
        }
    }

    private fun setBusy(value: Boolean) {
        busy = value
        binding.progress.visibility = if (value) View.VISIBLE else View.GONE
        binding.label.isEnabled = !value
        updateButton()
    }

    private fun showStatus(text: String) {
        binding.message.setTextColor(binding.help.currentTextColor)
        binding.message.text = text
    }

    private fun showError(text: String?) {
        binding.message.setTextColor(getColor(R.color.error))
        binding.message.text = text ?: getString(R.string.pair_failed)
    }

    companion object {
        /** Why the phone was sent back to pairing (e.g. revoked). */
        const val EXTRA_MESSAGE = "message"
    }
}
