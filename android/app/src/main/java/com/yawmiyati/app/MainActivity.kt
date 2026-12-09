package com.yawmiyati.app

import android.content.Intent
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Surface
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.fragment.app.FragmentActivity
import com.yawmiyati.app.data.push.PushRouting
import com.yawmiyati.app.data.push.PushTarget
import com.yawmiyati.app.navigation.YawmiyatiNavGraph
import com.yawmiyati.app.ui.screens.AppUpdateGate
import com.yawmiyati.app.ui.theme.YawmiyatiTheme

// FragmentActivity (a ComponentActivity) is required by BiometricPrompt.
class MainActivity : FragmentActivity() {
    /** A tapped push waiting to open its screen (after sign-in or the fingerprint lock if needed). */
    private val pendingPush = mutableStateOf<PushTarget?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (savedInstanceState == null) pendingPush.value = pushTarget(intent)
        setContent {
            YawmiyatiTheme {
                Surface(modifier = Modifier.fillMaxSize()) {
                    AppUpdateGate {
                        YawmiyatiNavGraph(
                            pendingPush = pendingPush.value,
                            onPushHandled = { pendingPush.value = null }
                        )
                    }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        pushTarget(intent)?.let { pendingPush.value = it }
    }

    /** A tapped push carries related_model (possibly empty) and, from newer servers, its type. */
    private fun pushTarget(intent: Intent?): PushTarget? {
        intent ?: return null
        val model = intent.getStringExtra(PushRouting.EXTRA_MODEL)
        val type = intent.getStringExtra(PushRouting.EXTRA_TYPE)
        if (model == null && type.isNullOrBlank()) return null
        return PushTarget(model.orEmpty(), intent.getStringExtra(PushRouting.EXTRA_ID).orEmpty(), type)
    }
}
