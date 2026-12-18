package nz.co.swimscape.swimtr

import android.os.Bundle
import androidx.appcompat.app.AppCompatActivity
import nz.co.swimscape.swimtr.databinding.ActivityMainBinding

/** Placeholder screen until pairing (P3-06) and tagging (P3-08) arrive. */
class MainActivity : AppCompatActivity() {
    private lateinit var binding: ActivityMainBinding

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        binding.version.text = AppInfo.versionLabel(
            BuildConfig.VERSION_NAME,
            BuildConfig.VERSION_CODE,
            BuildConfig.DEBUG,
        )
    }
}
