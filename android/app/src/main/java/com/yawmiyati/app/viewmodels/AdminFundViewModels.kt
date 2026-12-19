package com.yawmiyati.app.viewmodels

import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.admin.AdminFundRepository
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.DailyRules
import com.yawmiyati.app.data.admin.FundCheckRules
import com.yawmiyati.app.data.admin.FundProgrammeRules
import com.yawmiyati.app.data.api.BusinessDayInfo
import com.yawmiyati.app.data.api.CheckPreview
import com.yawmiyati.app.data.api.CheckRecord
import com.yawmiyati.app.data.api.DailyGroup
import com.yawmiyati.app.data.api.DailyWorker
import com.yawmiyati.app.data.api.FundCampaign
import com.yawmiyati.app.data.api.FundDonation
import com.yawmiyati.app.data.api.FundOutboxEmail
import com.yawmiyati.app.data.api.FundPools
import com.yawmiyati.app.data.api.FundSettingsData
import com.yawmiyati.app.data.api.FundTransfer
import com.yawmiyati.app.data.api.FundWeekDetail
import com.yawmiyati.app.data.api.OutboxSending
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

/** «الحملات»: the campaigns and their status menu. */
class FundCampaignsViewModel(private val repository: AdminFundRepository = AdminFundRepository()) :
    AdminLoadViewModel<List<FundCampaign>>() {
    override suspend fun fetch() = repository.campaigns()

    fun setStatus(c: FundCampaign, status: String) {
        viewModelScope.launch {
            when (val r = repository.setCampaignStatus(c.id, status)) {
                is AdminResult.Success -> reload()
                is AdminResult.Error -> toast(r.message)
            }
        }
    }
}

/** «التبرعات»: by state (null: all), reloaded when the chip changes. */
class FundDonationsViewModel(private val repository: AdminFundRepository = AdminFundRepository()) :
    AdminLoadViewModel<List<FundDonation>>() {
    private val _filter = MutableStateFlow<String?>(null)
    val filter: StateFlow<String?> = _filter

    override suspend fun fetch() = repository.donations(_filter.value)

    fun setFilter(value: String?) {
        if (value == _filter.value) return
        _filter.value = value
        load()
    }
}

/** «التحويلات». */
class FundTransfersViewModel(private val repository: AdminFundRepository = AdminFundRepository()) :
    AdminLoadViewModel<List<FundTransfer>>() {
    override suspend fun fetch() = repository.transfers()
}

/** «الأوعية»: a later load error is dropped, as on iOS. */
class FundPoolsViewModel(private val repository: AdminFundRepository = AdminFundRepository()) :
    AdminLoadViewModel<FundPools>() {
    override val toastsLateErrors = false
    override suspend fun fetch() = repository.pools()
}

data class OutboxData(val emails: List<FundOutboxEmail>, val sending: OutboxSending?)

/** «البريد الصادر»: the emails, and whether anything leaves the server now (its error is ignored, as on iOS). */
class FundOutboxViewModel(private val repository: AdminFundRepository = AdminFundRepository()) :
    AdminLoadViewModel<OutboxData>() {
    override val toastsLateErrors = false

    override suspend fun fetch(): AdminResult<OutboxData> = coroutineScope {
        val sending = async { (repository.outboxSending() as? AdminResult.Success)?.data }
        when (val r = repository.outbox()) {
            is AdminResult.Success -> AdminResult.Success(OutboxData(r.data, sending.await()))
            is AdminResult.Error -> { sending.cancel(); r }
        }
    }
}

/** «إعدادات الصندوق». A later load error is dropped, as on iOS. */
class FundSettingsViewModel(private val repository: AdminFundRepository = AdminFundRepository()) :
    AdminLoadViewModel<FundSettingsData>() {
    override val toastsLateErrors = false
    override suspend fun fetch() = repository.settings()

    /** The saved settings, or the error to show under the form. */
    suspend fun save(settings: FundSettingsData): Pair<FundSettingsData?, String?> =
        when (val r = repository.saveSettings(settings)) {
            is AdminResult.Success -> { _state.value = Loadable.Ready(r.data); toast("حُفظت الإعدادات"); r.data to null }
            is AdminResult.Error -> null to r.message
        }
}

data class FundCheckData(val preview: CheckPreview, val history: List<CheckRecord>)

/** «فحص الأربعاء»: the preview and the past checks, and «تشغيل الفحص». */
class FundCheckViewModel(private val repository: AdminFundRepository = AdminFundRepository()) :
    AdminLoadViewModel<FundCheckData>() {
    private val _running = MutableStateFlow(false)
    val running: StateFlow<Boolean> = _running

    override suspend fun fetch(): AdminResult<FundCheckData> = coroutineScope {
        val p = async { repository.checkPreview() }
        val h = async { repository.checkHistory() }
        val preview = p.await()
        val history = h.await()
        when {
            preview is AdminResult.Error -> preview
            history is AdminResult.Error -> history
            else -> AdminResult.Success(
                FundCheckData((preview as AdminResult.Success).data, (history as AdminResult.Success).data)
            )
        }
    }

    /** [weekStart]: a Saturday, the demo service only. */
    fun run(weekStart: String?) {
        if (_running.value) return
        _running.value = true
        viewModelScope.launch {
            when (val r = repository.runCheck(weekStart)) {
                is AdminResult.Success -> { toast(FundCheckRules.ranMessage(r.data)); reload() }
                is AdminResult.Error -> toast(r.message)
            }
            _running.value = false
        }
    }
}

/** A programme week of the fund: its numbers, its statement, and on the demo service «إقفال الأسبوع الآن». */
class FundWeekViewModel(
    private val weekId: Int,
    private val repository: AdminFundRepository = AdminFundRepository(),
) : AdminLoadViewModel<FundWeekDetail>() {
    private val _settling = MutableStateFlow(false)
    val settling: StateFlow<Boolean> = _settling

    override suspend fun fetch() = repository.week(weekId)

    fun settle() {
        if (_settling.value) return
        _settling.value = true
        viewModelScope.launch {
            when (val r = repository.settleWeekNow(weekId)) {
                is AdminResult.Success -> { toast(FundProgrammeRules.settledMessage(r.data)); reload() }
                is AdminResult.Error -> toast(r.message)
            }
            _settling.value = false
        }
    }
}

/** «الدفع اليومي» (all FUND and «وَثْب يدفع عنكم» programmes, or one): pay, absent, «تم الحل», the ready file. */
class DailyPaymentsViewModel(
    private val programmeId: Int?,
    private val repository: AdminFundRepository = AdminFundRepository(),
) : AdminLoadViewModel<List<DailyGroup>>() {
    private val _downloading = MutableStateFlow(false)
    val downloading: StateFlow<Boolean> = _downloading

    override suspend fun fetch() = repository.daily(programmeId)

    fun markAbsent(w: DailyWorker) {
        viewModelScope.launch {
            when (val r = repository.markAbsent(w.assignmentId)) {
                is AdminResult.Success -> { toast("سُجّل غيابه، وأُبلغ"); reload() }
                is AdminResult.Error -> toast(r.message)
            }
        }
    }

    /** «تم الحل»: null when done, or the error to show in the dialog. */
    suspend fun resolve(d: BusinessDayInfo, notes: String): String? {
        val id = d.payment?.id ?: return null
        return perform({ repository.resolveDailyPayment(id, notes) }) { toast("سُجّل الحل"); reload() }
    }

    /** «تسجيل الدفع»: null when done, or the error to show on the form. */
    suspend fun pay(d: BusinessDayInfo, reference: String): String? =
        perform({ repository.payBusinessDay(d, reference.trim()) }) { toast(DailyRules.paidMessage(it)); reload() }

    /** The ready.csv bytes, or null (the error is a snackbar). */
    suspend fun download(): ByteArray? {
        if (_downloading.value) return null
        _downloading.value = true
        try {
            return when (val r = repository.dailyReadyFile(programmeId)) {
                is AdminResult.Success -> r.data
                is AdminResult.Error -> { toast(r.message); null }
            }
        } finally {
            _downloading.value = false
        }
    }

    fun failed(message: String) = toast(message)
}
