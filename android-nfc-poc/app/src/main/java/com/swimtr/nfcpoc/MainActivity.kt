package com.swimtr.nfcpoc

import android.app.PendingIntent
import android.content.Intent
import android.nfc.NfcAdapter
import android.nfc.Tag
import android.nfc.tech.NfcA
import android.nfc.tech.Ndef
import android.os.Build
import android.os.Bundle
import android.widget.Button
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity

class MainActivity : AppCompatActivity() {
    private lateinit var nfcAdapter: NfcAdapter
    private lateinit var statusText: TextView
    private lateinit var tagIdText: TextView
    private lateinit var modeText: TextView
    private lateinit var resultText: TextView
    private lateinit var toggleButton: Button

    private var isTagInMode = true

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        statusText = findViewById(R.id.statusText)
        tagIdText = findViewById(R.id.tagIdText)
        modeText = findViewById(R.id.modeText)
        resultText = findViewById(R.id.resultText)
        toggleButton = findViewById(R.id.toggleModeButton)

        nfcAdapter = NfcAdapter.getDefaultAdapter(this)
        updateMode()

        toggleButton.setOnClickListener {
            isTagInMode = !isTagInMode
            updateMode()
        }

        if (nfcAdapter == null) {
            statusText.text = "NFC unavailable"
            resultText.text = "This device does not support NFC."
            return
        }

        statusText.text = "Waiting for NFC tag"
        resultText.text = "Tap a bracelet to read its tag ID"
    }

    private fun updateMode() {
        val mode = if (isTagInMode) "Tag In" else "Tag Out"
        modeText.text = mode
        resultText.text = if (isTagInMode) "Ready to tag in" else "Ready to tag out"
    }

    override fun onResume() {
        super.onResume()
        if (nfcAdapter == null) return

        val intent = Intent(this, javaClass).apply {
            addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP)
        }
        val pendingIntent = PendingIntent.getActivity(
            this,
            0,
            intent,
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                PendingIntent.FLAG_MUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
            } else {
                PendingIntent.FLAG_UPDATE_CURRENT
            }
        )

        nfcAdapter.enableForegroundDispatch(this, pendingIntent, null, null)
    }

    override fun onPause() {
        super.onPause()
        if (nfcAdapter != null) {
            nfcAdapter.disableForegroundDispatch(this)
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (intent.action == NfcAdapter.ACTION_TAG_DISCOVERED || intent.action == NfcAdapter.ACTION_TECH_DISCOVERED) {
            val tag: Tag? = intent.getParcelableExtra(NfcAdapter.EXTRA_TAG)
            if (tag == null) {
                statusText.text = "Tag read failed"
                resultText.text = "No tag data found"
                return
            }

            val techList = tag.techList
            val tagId = tag.id.joinToString(separator = ":") { "%02X".format(it) }
            tagIdText.text = tagId

            val techSupport = when {
                techList.contains(NfcA::class.java.name) -> "NfcA supported"
                techList.contains(Ndef::class.java.name) -> "NDEF supported"
                else -> "Other NFC tech"
            }

            statusText.text = "Tag detected"
            resultText.text = if (isTagInMode) {
                "Tag In recorded for $tagId"
            } else {
                "Tag Out recorded for $tagId"
            }

            val details = "Detected tech: $techSupport | Tag ID: $tagId"
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                // no-op placeholder for future extension
            }
            println(details)
        }
    }
}
