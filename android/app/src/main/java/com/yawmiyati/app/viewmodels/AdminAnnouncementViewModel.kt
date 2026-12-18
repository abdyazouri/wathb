package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.admin.AdminRepository
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.api.AnnouncementPreview
import com.yawmiyati.app.data.api.AnnouncementRecord
import com.yawmiyati.app.data.api.AnnouncementRequest
import com.yawmiyati.app.ui.utils.toArabic
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

/** Who receives «إرسال إشعار» (same values and words as iOS AnnouncementAudience). */
enum class AnnouncementAudience(val value: String, val label: String, val detail: String) {
    TESTERS("TESTERS", "حسابات الاختبار", "حسابات مراجعة Google والمختبرين"),
    WORKERS("WORKERS", "كل العمال", "كل حسابات العمال"),
    BUSINESSES("BUSINESSES", "كل المنشآت", "كل حسابات المنشآت"),
    ALL("ALL", "الجميع", "كل العمال وكل المنشآت"),
    PHONES("PHONES", "أرقام محددة", "اكتب الأرقام، رقمًا في كل سطر");

    companion object {
        fun label(raw: String): String = entries.firstOrNull { it.value == raw }?.label ?: raw
    }
}

/** The rules of «إرسال إشعار» (iOS AdminAnnouncementView), kept apart from the screen. */
object AnnouncementRules {
    const val TITLE_LIMIT = 80
    const val BODY_LIMIT = 500

    private val SEPARATORS = Regex("[,،;\\s]+")

    /** The numbers typed for «أرقام محددة»: one per line (commas and spaces also separate them), ASCII digits. */
    fun phones(audience: AnnouncementAudience, text: String): List<String> {
        if (audience != AnnouncementAudience.PHONES) return emptyList()
        val western = text.map { c -> if (c in '٠'..'٩') '0' + (c - '٠') else c }.joinToString("")
        return western.split(SEPARATORS).map { it.trim() }.filter { it.isNotEmpty() }
    }

    /** «شخص واحد», «١٢ شخص», or «…» while the count loads. */
    fun recipientsText(recipients: Int?): String = when (recipients) {
        null -> "…"
        1 -> "شخص واحد"
        else -> "${recipients.toArabic()} شخص"
    }

    fun canSend(title: String, body: String, recipients: Int?, sending: Boolean): Boolean =
        title.isNotBlank() && body.isNotBlank() && (recipients ?: 0) > 0 && !sending

    fun confirmMessage(title: String, recipients: Int?, audience: AnnouncementAudience): String =
        "سيصل «${title.trim()}» إلى ${recipientsText(recipients)} (${audience.label}). لا يمكن التراجع بعد الإرسال."

    fun sentMessage(sent: Int): String =
        if (sent == 1) "أُرسل الإشعار إلى شخص واحد" else "أُرسل الإشعار إلى ${sent.toArabic()} شخص"

    fun counter(count: Int, limit: Int): String = "${count.toArabic()}/${limit.toArabic()}"
}

/**
 * «إرسال إشعار»: the admin writes a title and text, picks who receives it, sees how many will, and sends. Each
 * recipient gets it on their phone and in «الإشعارات».
 */
class AdminAnnouncementViewModel(
    private val repository: AdminRepository = AdminRepository()
) : ViewModel() {
    private val _title = MutableStateFlow("")
    val title: StateFlow<String> = _title
    private val _body = MutableStateFlow("")
    val body: StateFlow<String> = _body
    private val _audience = MutableStateFlow(AnnouncementAudience.TESTERS)
    val audience: StateFlow<AnnouncementAudience> = _audience
    private val _phonesText = MutableStateFlow("")
    val phonesText: StateFlow<String> = _phonesText

    private val _preview = MutableStateFlow<AnnouncementPreview?>(null)
    val preview: StateFlow<AnnouncementPreview?> = _preview
    private val _previewError = MutableStateFlow<String?>(null)
    val previewError: StateFlow<String?> = _previewError

    private val _history = MutableStateFlow<List<AnnouncementRecord>?>(null)
    val history: StateFlow<List<AnnouncementRecord>?> = _history

    private val _sending = MutableStateFlow(false)
    val sending: StateFlow<Boolean> = _sending
    private val _error = MutableStateFlow<String?>(null)
    val error: StateFlow<String?> = _error
    /** A message for the snackbar (null once shown). */
    private val _message = MutableStateFlow<String?>(null)
    val message: StateFlow<String?> = _message

    private var previewJob: Job? = null
    private var previewKey: String? = null

    init { refreshPreview() }

    fun setTitle(value: String) { _title.value = value.take(AnnouncementRules.TITLE_LIMIT) }
    fun setBody(value: String) { _body.value = value.take(AnnouncementRules.BODY_LIMIT) }
    fun setAudience(value: AnnouncementAudience) { _audience.value = value; refreshPreview() }
    fun setPhones(value: String) { _phonesText.value = value; refreshPreview() }
    fun messageShown() { _message.value = null }

    private fun phones() = AnnouncementRules.phones(_audience.value, _phonesText.value)

    private fun request() = AnnouncementRequest(
        title = _title.value.trim(), body = _body.value.trim(), audience = _audience.value.value,
        phones = phones(), preview = true
    )

    /** The count of recipients, again whenever the audience or the numbers change (after a pause while typing). */
    private fun refreshPreview() {
        val key = _audience.value.value + "|" + phones().joinToString(",")
        if (key == previewKey) return
        previewKey = key
        previewJob?.cancel()
        if (_audience.value == AnnouncementAudience.PHONES && phones().isEmpty()) {
            _preview.value = AnnouncementPreview(0, emptyList())
            _previewError.value = null
            return
        }
        _preview.value = null
        previewJob = viewModelScope.launch {
            delay(400)  // while typing numbers
            when (val r = repository.previewAnnouncement(request())) {
                is AdminResult.Success -> { _preview.value = r.data; _previewError.value = null }
                is AdminResult.Error -> _previewError.value = r.message
            }
        }
    }

    /** «آخر الإشعارات», each time the screen opens and after sending. */
    fun loadHistory() {
        viewModelScope.launch {
            _history.value = when (val r = repository.announcements()) {
                is AdminResult.Success -> r.data
                is AdminResult.Error -> _history.value ?: emptyList()
            }
        }
    }

    fun send() {
        if (_sending.value) return
        _sending.value = true
        _error.value = null
        viewModelScope.launch {
            try {
                when (val r = repository.sendAnnouncement(request())) {
                    is AdminResult.Success -> {
                        _message.value = AnnouncementRules.sentMessage(r.data.sent)
                        _title.value = ""
                        _body.value = ""
                        loadHistory()
                    }
                    is AdminResult.Error -> _error.value = r.message
                }
            } finally {
                _sending.value = false
            }
        }
    }
}
