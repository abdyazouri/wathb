package com.yawmiyati.app.viewmodels

import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.admin.AdminFundRepository
import com.yawmiyati.app.data.admin.AdminProgrammesRepository
import com.yawmiyati.app.data.admin.FundProgrammeRules
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.ProgrammeDetailRules
import com.yawmiyati.app.data.admin.ProgrammeFlags
import com.yawmiyati.app.data.admin.WathbMoneyRules
import com.yawmiyati.app.data.api.DemoClockState
import com.yawmiyati.app.data.api.FundProgrammeStatus
import com.yawmiyati.app.data.api.InstitutionDetail
import com.yawmiyati.app.data.api.InstitutionMember
import com.yawmiyati.app.data.api.InstitutionRow
import com.yawmiyati.app.data.api.MemberCreateRequest
import com.yawmiyati.app.data.api.MemberLink
import com.yawmiyati.app.data.api.MoneyEntryRequest
import com.yawmiyati.app.data.api.ProgrammeInfo
import com.yawmiyati.app.data.api.ProgrammeMembership
import com.yawmiyati.app.data.api.ProgrammeSummary
import com.yawmiyati.app.data.api.WathbMoney
import com.yawmiyati.app.ui.utils.toArabic
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

/** «المؤسسات»: the institutions and «مؤسسة جديدة». */
class InstitutionsViewModel(private val repository: AdminProgrammesRepository = AdminProgrammesRepository()) :
    AdminLoadViewModel<List<InstitutionRow>>() {
    override suspend fun fetch() = repository.institutions()

    suspend fun create(name: String, kind: String): String? =
        perform({ repository.createInstitution(name.trim(), kind) }) { toast("أُنشئت «${it.name}»"); reload() }
}

/** An institution: its members (with «عضو جديد» and «رابط جديد») and its programmes. */
class InstitutionDetailViewModel(
    private val id: Int,
    private val repository: AdminProgrammesRepository = AdminProgrammesRepository(),
) : AdminLoadViewModel<InstitutionDetail>() {
    override suspend fun fetch() = repository.institution(id)

    /** The new member's one-time link, or the error to show on the form. */
    suspend fun createMember(name: String, email: String, role: String): Pair<MemberLink?, String?> =
        when (val r = repository.createMember(id, MemberCreateRequest(name.trim(), email.trim().lowercase(), role, "ar"))) {
            is AdminResult.Success -> { reload(); r.data to null }
            is AdminResult.Error -> null to r.message
        }

    /** A fresh link (the earlier one stops working); an error is a snackbar. */
    suspend fun newLink(member: InstitutionMember): MemberLink? =
        when (val r = repository.newMemberLink(id, member.id)) {
            is AdminResult.Success -> r.data
            is AdminResult.Error -> { toast(r.message); null }
        }
}

/** «البرامج»: every programme. */
class ProgrammesViewModel(private val repository: AdminProgrammesRepository = AdminProgrammesRepository()) :
    AdminLoadViewModel<List<ProgrammeInfo>>() {
    override suspend fun fetch() = repository.programmes()
}

data class ProgrammeDetailData(val programme: ProgrammeInfo, val summary: ProgrammeSummary)

/** The dialog open on «رصيد البرنامج». */
sealed interface MoneyDialog {
    data class Entry(val incoming: Boolean) : MoneyDialog
    data object Keep : MoneyDialog
    data object Carry : MoneyDialog
    data object Cancel : MoneyDialog
    data class Void(val entry: WathbMoney.Entry) : MoneyDialog
}

/**
 * A programme: details, participating businesses, the summary, and on a «وَثْب يدفع عنكم» programme its balance (and,
 * on the demo service, the reserve clock). The balance reloads with the page; an action from a dialog returns null on
 * success (with its snackbar), or the error to show in the dialog.
 */
class ProgrammeDetailViewModel(
    private val id: Int,
    private val repository: AdminProgrammesRepository = AdminProgrammesRepository(),
    private val fundRepository: AdminFundRepository = AdminFundRepository(),
) : AdminLoadViewModel<ProgrammeDetailData>() {
    private val _fund = MutableStateFlow<Loadable<FundProgrammeStatus>>(Loadable.Loading)
    /** «صندوق وَثْب» on a FUND programme (iOS FundProgrammeSection). */
    val fund: StateFlow<Loadable<FundProgrammeStatus>> = _fund
    private val _money = MutableStateFlow<Loadable<WathbMoney>>(Loadable.Loading)
    val money: StateFlow<Loadable<WathbMoney>> = _money
    private val _demo = MutableStateFlow<Loadable<DemoClockState>?>(null)
    val demo: StateFlow<Loadable<DemoClockState>?> = _demo
    private val _moneyDialog = MutableStateFlow<MoneyDialog?>(null)
    val moneyDialog: StateFlow<MoneyDialog?> = _moneyDialog
    private val _busy = MutableStateFlow(false)
    /** «محاكاة أسبوع» or a demo clock move is running. */
    val busy: StateFlow<Boolean> = _busy

    private val programme: ProgrammeInfo? get() = (state.value as? Loadable.Ready)?.data?.programme

    override suspend fun fetch(): AdminResult<ProgrammeDetailData> = coroutineScope {
        val p = async { repository.programme(id) }
        val s = async { repository.programmeSummary(id) }
        val programme = p.await()
        val summary = s.await()
        when {
            programme is AdminResult.Error -> programme
            summary is AdminResult.Error -> summary
            else -> AdminResult.Success(
                ProgrammeDetailData((programme as AdminResult.Success).data, (summary as AdminResult.Success).data)
            )
        }
    }

    /** The page, then its balance (each load, as iOS reloadToken) and, once, the demo clock. */
    fun refresh() {
        viewModelScope.launch {
            reload()
            val p = programme ?: return@launch
            if (FundProgrammeRules.showsSection(p.fundingPath)) loadFund()
            if (ProgrammeDetailRules.showsMoney(p)) loadMoney()
            if (ProgrammeDetailRules.showsDemoClock(p, ProgrammeFlags.demoMode.value) && _demo.value == null) loadDemo()
        }
    }

    fun openMoneyDialog(dialog: MoneyDialog?) { _moneyDialog.value = dialog }

    fun retryMoney() { viewModelScope.launch { loadMoney() } }
    fun retryFund() { viewModelScope.launch { _fund.value = Loadable.Loading; loadFund() } }

    /** A later error leaves what was shown (iOS keeps the section). */
    private suspend fun loadFund() {
        when (val r = fundRepository.programme(id)) {
            is AdminResult.Success -> _fund.value = Loadable.Ready(r.data)
            is AdminResult.Error -> if (_fund.value !is Loadable.Ready) _fund.value = Loadable.Failed(r.message)
        }
    }
    fun retryDemo() { viewModelScope.launch { loadDemo() } }

    private suspend fun loadMoney() {
        when (val r = repository.wathbMoney(id)) {
            is AdminResult.Success -> _money.value = Loadable.Ready(r.data)
            is AdminResult.Error ->
                if (_money.value !is Loadable.Ready) _money.value = Loadable.Failed(r.message) else toast(r.message)
        }
    }

    private suspend fun loadDemo() {
        _demo.value = when (val r = repository.demoClock(id)) {
            is AdminResult.Success -> Loadable.Ready(r.data)
            is AdminResult.Error -> Loadable.Failed(r.message)
        }
    }

    // ── businesses ──

    fun endParticipation(m: ProgrammeMembership) {
        viewModelScope.launch {
            when (val r = repository.endParticipation(id, m.id)) {
                is AdminResult.Success -> toast("انتهت مشاركة «${m.name}»")
                is AdminResult.Error -> toast(r.message)
            }
            refresh()
        }
    }

    /** «إلغاء البرنامج قبل بدايته» (any programme): «أُلغي البرنامج», then the page (and its balance) again. */
    suspend fun cancelBeforeStart(note: String): String? =
        perform({ repository.cancelProgrammeBeforeStart(id, note) }) { toast(ProgrammeDetailRules.CANCELLED_TOAST); refresh() }

    suspend fun consent(m: ProgrammeMembership, withdraw: Boolean, note: String): String? =
        if (withdraw) perform({ repository.withdrawPayoutConsent(id, m.id, note) }) { toast("سُحبت الموافقة"); refresh() }
        else perform({ repository.recordPayoutConsent(id, m.id, note) }) { toast("سُجّلت الموافقة"); refresh() }

    fun simulateWeek() {
        if (_busy.value) return
        _busy.value = true
        viewModelScope.launch {
            when (val r = repository.simulateWeek(id)) {
                is AdminResult.Success -> {
                    toast("أُضيف الأسبوع ${r.data.weekNumber.toArabic()}: ${r.data.daysCreated.toArabic()} يومًا مُقرًّا")
                    refresh()
                }
                is AdminResult.Error -> toast(r.message)
            }
            _busy.value = false
        }
    }

    // ── «رصيد البرنامج» ──

    private suspend fun money(call: suspend () -> AdminResult<WathbMoney>, done: String): String? =
        perform(call) { _money.value = Loadable.Ready(it); toast(done) }

    suspend fun recordEntry(incoming: Boolean, r: MoneyEntryRequest): String? = money(
        { if (incoming) repository.recordIncoming(id, r) else repository.recordReturn(id, r) },
        WathbMoneyRules.entryToast(incoming)
    )

    suspend fun keepForNext(note: String) = money({ repository.keepForNext(id, note) }, "سُجّل الطلب")
    suspend fun carry(to: Int, amount: Long) = money({ repository.carry(id, to, amount) }, "نُقل المبلغ، وأُبلغت المؤسسة")
    suspend fun cancel(note: String) = money({ repository.cancelProgramme(id, note) }, "أُلغي البرنامج")
    suspend fun voidEntry(entry: WathbMoney.Entry, reason: String) =
        money({ repository.voidMoneyEntry(id, entry.id, reason) }, "أُلغي القيد")

    /** The programmes the rest can move to (none when the list does not load, as iOS). */
    suspend fun carryTargets(): List<ProgrammeInfo> {
        val p = programme ?: return emptyList()
        val all = (repository.programmes() as? AdminResult.Success)?.data.orEmpty()
        return WathbMoneyRules.carryTargets(p, all)
    }

    // ── the demo reserve clock ──

    fun moveDemoClock() {
        if (_busy.value) return
        _busy.value = true
        viewModelScope.launch {
            when (val r = repository.moveDemoClock(id)) {
                is AdminResult.Success -> {
                    _demo.value = Loadable.Ready(r.data)
                    toast("تم: ${r.data.label.orEmpty()}")
                    loadMoney()  // iOS onMoved: the balance follows the clock
                }
                is AdminResult.Error -> toast(r.message)
            }
            _busy.value = false
        }
    }
}
