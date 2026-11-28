package com.yawmiyati.app.data.push

import android.content.Context
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import com.yawmiyati.app.YawmiyatiApp
import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.DeviceTokenRequest
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.coroutines.resume

/**
 * This device's push token, registered with the server while someone is signed in.
 * Every failure is silent: push is a convenience, never a reason for a screen to fail.
 * The token itself is never logged.
 */
object PushTokens {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    fun available(context: Context): Boolean = FirebaseApp.getApps(context).isNotEmpty()

    /** The current FCM token, or null (no Firebase config, no Play services, or a timeout). */
    suspend fun current(): String? {
        val ready = try { available(YawmiyatiApp.instance) } catch (_: Exception) { false }
        if (!ready) return null
        return withTimeoutOrNull(5_000) {
            suspendCancellableCoroutine { cont ->
                FirebaseMessaging.getInstance().token.addOnCompleteListener { task ->
                    cont.resume(if (task.isSuccessful) task.result else null)
                }
            }
        }
    }

    /** Registers (or refreshes) the token for the signed-in user; call after sign-in and on app start. */
    fun registerInBackground(token: String? = null) {
        val signedIn = try { YawmiyatiApp.instance.tokenManager.isLoggedIn() } catch (_: Exception) { false }
        if (!signedIn) return
        scope.launch {
            try {
                val value = token ?: current() ?: return@launch
                ApiClient.notificationsApi.registerDevice(DeviceTokenRequest(value, "ANDROID"))
            } catch (_: Exception) {
            }
        }
    }
}
