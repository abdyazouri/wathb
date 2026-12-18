package com.yawmiyati.app.viewmodels

import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.admin.SmsRules
import com.yawmiyati.app.data.api.SmsMessageInfo
import com.yawmiyati.app.data.api.SmsSummary
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

/** What the last «رسالة تجريبية لرقمي» or «ربط الويب هوك» said, and whether it went well. */
data class SmsResult(val text: String, val ok: Boolean)

/**
 * «الرسائل النصية»: the summary (credits, webhook, counts) then the last messages, and the actions on them. As iOS,
 * once the summary is shown a failed reload keeps it silently; the messages keep their last list when they fail.
 */
class AdminSmsViewModel(private val repository: AdminToolsRepository = AdminToolsRepository()) :
    AdminLoadViewModel<SmsSummary>() {
    private val _messages = MutableStateFlow<List<SmsMessageInfo>?>(null)
    val messages: StateFlow<List<SmsMessageInfo>?> = _messages
    /** "test", "resend" or "connect" while one runs (every action waits for it). */
    private val _busy = MutableStateFlow<String?>(null)
    val busy: StateFlow<String?> = _busy
    private val _result = MutableStateFlow<SmsResult?>(null)
    val result: StateFlow<SmsResult?> = _result

    override val toastsLateErrors = false

    override suspend fun fetch(): AdminResult<SmsSummary> {
        val r = repository.smsSummary()
        if (r is AdminResult.Success) _state.value = Loadable.Ready(r.data)  // shown while the messages load
        _messages.value = (repository.smsMessages() as? AdminResult.Success)?.data ?: _messages.value ?: emptyList()
        return r
    }

    private fun run(key: String, clearResult: Boolean, action: suspend () -> Unit) {
        if (_busy.value != null) return
        _busy.value = key
        if (clearResult) _result.value = null
        viewModelScope.launch {
            try {
                action()
                reload()
            } finally {
                _busy.value = null
            }
        }
    }

    fun sendTest() = run("test", clearResult = true) {
        _result.value = when (val r = repository.sendTestSms()) {
            is AdminResult.Success -> SmsResult(r.data.message, r.data.ok)
            is AdminResult.Error -> SmsResult(r.message, false)
        }
    }

    fun resend(m: SmsMessageInfo) = run("resend", clearResult = false) {
        when (val r = repository.resendSms(m.id, SmsRules.confirmUnknown(m))) {
            is AdminResult.Success -> toast(SmsRules.resentMessage(r.data))
            is AdminResult.Error -> toast(r.message)
        }
    }

    fun connect() = run("connect", clearResult = true) {
        _result.value = when (val r = repository.connectSmsWebhook()) {
            is AdminResult.Success -> SmsResult(r.data.message, r.data.testOk)
            is AdminResult.Error -> SmsResult(r.message, false)
        }
    }
}
