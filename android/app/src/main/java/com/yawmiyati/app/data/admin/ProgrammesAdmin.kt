package com.yawmiyati.app.data.admin

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.yawmiyati.app.data.api.AdminProgrammesApi
import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.AppConfigResponse
import com.yawmiyati.app.data.api.AppRulesPayload
import com.yawmiyati.app.data.api.BusinessIdsRequest
import com.yawmiyati.app.data.api.CarryRequest
import com.yawmiyati.app.data.api.ConfigApi
import com.yawmiyati.app.data.api.DemoClockRequest
import com.yawmiyati.app.data.api.InstitutionCreateRequest
import com.yawmiyati.app.data.api.LeaveRequest
import com.yawmiyati.app.data.api.MemberCreateRequest
import com.yawmiyati.app.data.api.MoneyEntryRequest
import com.yawmiyati.app.data.api.NoteRequest
import com.yawmiyati.app.data.api.ProgrammeCreateRequest
import com.yawmiyati.app.data.api.ProgrammeInfo
import com.yawmiyati.app.data.api.ProgrammeMembership
import com.yawmiyati.app.data.api.ProgrammePatchRequest
import com.yawmiyati.app.data.api.ProgrammeProfileRequest
import com.yawmiyati.app.data.api.ReasonRequest
import com.yawmiyati.app.data.api.SimulateWeekRequest
import com.yawmiyati.app.data.api.WathbMoney
import com.yawmiyati.app.data.programmes.ReserveFormat
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toArabicNumerals
import com.yawmiyati.app.ui.utils.toWesternDigits
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.time.LocalDate

/** «المؤسسات والبرامج» for the admin: every request of iOS API+Programmes.swift and API+WathbMoney.swift. */
class AdminProgrammesRepository(private val api: AdminProgrammesApi = ApiClient.adminProgrammesApi) {
    suspend fun institutions() = adminCall { api.institutions() }
    suspend fun createInstitution(name: String, kind: String) =
        adminCall { api.createInstitution(InstitutionCreateRequest(name, kind)) }
    suspend fun institution(id: Int) = adminCall { api.institution(id) }
    suspend fun createMember(institution: Int, r: MemberCreateRequest) = adminCall { api.createMember(institution, r) }
    suspend fun newMemberLink(institution: Int, member: Int) = adminCall { api.newMemberLink(institution, member) }

    suspend fun programmes() = adminCall { api.programmes() }
    suspend fun programme(id: Int) = adminCall { api.programme(id) }
    suspend fun createProgramme(r: ProgrammeCreateRequest) = adminCall { api.createProgramme(r) }
    suspend fun updateProgramme(id: Int, r: ProgrammePatchRequest) = adminCall { api.updateProgramme(id, r) }
    suspend fun suggestedBusinesses(category: String, start: String, end: String) =
        adminCall { api.suggestedBusinesses(category, start, end) }
    suspend fun suggestedBusinesses(programme: Int) = adminCall { api.suggestedBusinesses(programme) }
    suspend fun addBusinesses(programme: Int, ids: List<Int>) = adminCall { api.addBusinesses(programme, BusinessIdsRequest(ids)) }
    suspend fun endParticipation(programme: Int, membership: Int) =
        adminCall { api.endParticipation(programme, membership, LeaveRequest()) }
    suspend fun recordPayoutConsent(programme: Int, membership: Int, note: String) =
        adminCall { api.recordPayoutConsent(programme, membership, NoteRequest(note)) }
    suspend fun withdrawPayoutConsent(programme: Int, membership: Int, note: String) =
        adminCall { api.withdrawPayoutConsent(programme, membership, NoteRequest(note)) }
    suspend fun programmeSummary(id: Int) = adminCall { api.programmeSummary(id) }
    suspend fun simulateWeek(programme: Int) = adminCall { api.simulateWeek(SimulateWeekRequest(programme)) }

    suspend fun wathbMoney(programme: Int) = adminCall { api.wathbMoney(programme) }
    suspend fun recordIncoming(programme: Int, r: MoneyEntryRequest) = adminCall { api.recordIncoming(programme, r) }
    suspend fun recordReturn(programme: Int, r: MoneyEntryRequest) = adminCall { api.recordReturn(programme, r) }
    suspend fun keepForNext(programme: Int, note: String) = adminCall { api.keepForNext(programme, NoteRequest(note)) }
    suspend fun carry(programme: Int, to: Int, amount: Long) = adminCall { api.carry(programme, CarryRequest(to, amount)) }
    suspend fun cancelProgramme(programme: Int, note: String) = adminCall { api.cancelProgramme(programme, NoteRequest(note)) }
    suspend fun cancelProgrammeBeforeStart(programme: Int, note: String) =
        adminCall { api.cancelProgrammeBeforeStart(programme, NoteRequest(note)) }
    suspend fun voidMoneyEntry(programme: Int, entry: Int, reason: String) =
        adminCall { api.voidMoneyEntry(programme, entry, ReasonRequest(reason)) }

    suspend fun demoClock(programme: Int) = adminCall { api.demoClock(programme) }
    suspend fun moveDemoClock(programme: Int) = adminCall { api.moveDemoClock(DemoClockRequest(programme)) }

    suspend fun setProgrammeProfile(business: Int, r: ProgrammeProfileRequest) =
        adminCall { api.setProgrammeProfile(business, r.body()) }
}

/**
 * What app/config/ turns on for the admin (iOS Session.demoMode, wathbPaysEnabled). Both stay off by default, also when
 * the config could not load: production never sends demo_mode, so the demo tools never show there.
 */
object ProgrammeFlags {
    private val _demoMode = MutableStateFlow(false)
    val demoMode: StateFlow<Boolean> = _demoMode
    private val _wathbPaysEnabled = MutableStateFlow(false)
    val wathbPaysEnabled: StateFlow<Boolean> = _wathbPaysEnabled

    fun apply(config: AppConfigResponse) {
        _demoMode.value = config.demoMode
        _wathbPaysEnabled.value = config.wathbPaysEnabled
    }
}

/**
 * The labels and lists the server decides (GET app/rules/, iOS AppRules): the server's value wins over the built-in
 * one, which stays only when the rules could not load. Loaded when «المؤسسات والبرامج» or a business opens; kept in
 * memory.
 */
object AppRules {
    private val _current = MutableStateFlow<AppRulesPayload?>(null)
    val current: StateFlow<AppRulesPayload?> = _current

    suspend fun refresh() {
        runCatching { ConfigApi.service.getRules() }.getOrNull()?.let { _current.value = it }
    }

    fun set(payload: AppRulesPayload?) { _current.value = payload }

    fun labels(kind: String, builtIn: Map<String, String>, rules: AppRulesPayload? = _current.value): Map<String, String> =
        builtIn + rules?.labels?.get(kind).orEmpty()

    fun options(kind: String, builtIn: List<Pair<String, String>>, rules: AppRulesPayload? = _current.value): List<Pair<String, String>> {
        val list = rules?.lists?.get(kind)
        return if (list.isNullOrEmpty()) builtIn else list.map { it.value to it.label }
    }

    fun text(key: String, builtIn: String, rules: AppRulesPayload? = _current.value): String =
        rules?.texts?.get(key)?.takeIf { it.isNotEmpty() } ?: builtIn
}

/** Arabic labels for «المؤسسات والبرامج» (server values → what the admin reads), iOS ProgrammeLabels. */
object ProgrammeLabels {
    /** The active sectors, from the server: never written here. */
    val categories: List<Pair<String, String>> get() = AppRules.options("category", emptyList())
    val kinds: List<Pair<String, String>>
        get() = AppRules.options("institution_kind", listOf(
            "ASSOCIATION" to "جمعية", "NGO" to "منظمة غير حكومية", "INTERNATIONAL" to "منظمة دولية",
            "WATHB_FUND" to "صندوق وَثْب", "OTHER" to "أخرى",
        ))
    val roles: List<Pair<String, String>>
        get() = AppRules.options("member_role", listOf(
            "MANAGER" to "مدير البرنامج", "ME" to "المتابعة والتقييم", "FINANCE" to "المالية",
        ))
    val fundingPaths: List<Pair<String, String>>
        get() = AppRules.options("funding_path", listOf(
            "FUND" to "صندوق وَثْب", "INSTITUTION_INDIRECT" to "المؤسسة، من تمويل مانح",
            "INSTITUTION_DIRECT" to "المؤسسة، من ميزانيتها",
        ))
    val payers: List<Pair<String, String>>
        get() = AppRules.options("payer", listOf("INSTITUTION" to "المؤسسة تدفع بنفسها", "WATHB" to "وَثْب يدفع عنكم"))

    /** Any sector's name, a stopped one too; before the rules load, the server's own display of it. */
    fun category(v: String, display: String? = null): String =
        AppRules.labels("category", emptyMap())[v] ?: display?.takeIf { it.isNotEmpty() } ?: v.ifEmpty { "—" }

    fun kind(v: String) = label(kinds, v)
    fun role(v: String) = label(roles, v)
    fun fundingPath(v: String) = label(fundingPaths, v)
    fun payer(v: String) = label(payers, v)

    /** The stage the API computes from the dates, or CANCELLED once cancelled before its start. */
    fun stage(v: String): String =
        AppRules.labels("programme_stage", mapOf("BEFORE_START" to "قبل البدء", "RUNNING" to "جارٍ", "ENDED" to "منتهٍ",
            "CANCELLED" to "أُلغي"))[v] ?: v

    private fun label(list: List<Pair<String, String>>, v: String) = list.firstOrNull { it.first == v }?.second ?: v.ifEmpty { "—" }
}

/** Amounts typed in shekels, sent in agorot (iOS Shekels). */
object Shekels {
    fun agorot(text: String): Long? = ReserveAdmin.agorot(text)

    /** agorot → "40" or "12.50", for editing. */
    fun text(agorot: Long): String = ReserveFormat.plain(agorot)

    /** «٤٠ ₪» or «١٢٫٥٠ ₪» (the review step's amounts); «—» when not an amount. */
    fun display(agorot: Long?): String =
        if (agorot == null) "—" else "${text(agorot).toArabicNumerals().replace(".", "٫")} ₪"
}

/** «برنامج جديد» in four steps: الأساس، المدة والمال، المنشآت، المراجعة (iOS ProgrammeFormModel). */
enum class ProgrammeStep(val title: String) {
    BASICS("الأساس"), MONEY("المدة والمال"), BUSINESSES("المنشآت"), REVIEW("المراجعة");
}

enum class ProgrammeField(val key: String, val step: ProgrammeStep) {
    NAME("name", ProgrammeStep.BASICS),
    INSTITUTION("institution", ProgrammeStep.BASICS),
    FUNDING_PATH("funding_path", ProgrammeStep.BASICS),
    PAYER("payer", ProgrammeStep.BASICS),
    CATEGORY("category", ProgrammeStep.BASICS),
    START_DATE("start_date", ProgrammeStep.MONEY),
    END_DATE("end_date", ProgrammeStep.MONEY),
    REFERENCE_WAGE("reference_daily_wage", ProgrammeStep.MONEY),
    SUPPORT_PER_DAY("support_per_day", ProgrammeStep.MONEY),
    OPERATING_DAYS("operating_days_per_week", ProgrammeStep.MONEY),
    BUDGET("support_budget", ProgrammeStep.MONEY);

    companion object {
        fun of(key: String) = entries.firstOrNull { it.key == key }
    }
}

/**
 * The «برنامج جديد» form. Amounts are typed in shekels and sent in agorot; the checks mirror the server's, and whatever
 * the server still refuses comes back per field. Editing a field clears what the server said about it.
 */
data class ProgrammeForm(
    val step: ProgrammeStep = ProgrammeStep.BASICS,
    val name: String = "",
    val institution: com.yawmiyati.app.data.api.InstitutionRef? = null,
    val fundingPath: String = "INSTITUTION_INDIRECT",
    /** Who pays the businesses: INSTITUTION, or WATHB («وَثْب يدفع عنكم», only with app/config wathb_pays_enabled). */
    val payer: String = "INSTITUTION",
    val category: String = "",
    val startDate: LocalDate,
    val endDate: LocalDate,
    val referenceWage: String = "",
    val supportPerDay: String = "",
    val operatingDays: Int = 6,
    val budget: String = "",
    val suggestions: List<com.yawmiyati.app.data.api.SuggestedBusiness> = emptyList(),
    val selected: Set<Int> = emptySet(),
    /** What the server refused, per field. */
    val serverErrors: Map<ProgrammeField, String> = emptyMap(),
    /** The steps the admin tried to leave: their errors show. */
    val tried: Set<ProgrammeStep> = emptySet(),
) {
    companion object {
        /** Starts tomorrow, four weeks long. */
        fun new(today: LocalDate): ProgrammeForm {
            val start = today.plusDays(1)
            return ProgrammeForm(startDate = start, endDate = start.plusDays(27))
        }
    }

    private fun clearing(vararg fields: ProgrammeField) = serverErrors - fields.toSet()

    fun withName(v: String) = copy(name = v, serverErrors = clearing(ProgrammeField.NAME))
    fun withInstitution(v: com.yawmiyati.app.data.api.InstitutionRef?): ProgrammeForm {
        val next = copy(institution = v, serverErrors = clearing(ProgrammeField.INSTITUTION))
        return if (next.fundingPath in next.allowedFundingPaths) next
        else next.withFundingPath(next.allowedFundingPaths.firstOrNull().orEmpty())
    }
    fun withFundingPath(v: String) = copy(
        fundingPath = v, payer = if (v == "FUND") "INSTITUTION" else payer,
        serverErrors = clearing(ProgrammeField.FUNDING_PATH)
    )
    fun withPayer(v: String) = copy(payer = v, serverErrors = clearing(ProgrammeField.PAYER))
    fun withCategory(v: String) = copy(category = v, serverErrors = clearing(ProgrammeField.CATEGORY))
    fun withStart(v: LocalDate) = copy(startDate = v, serverErrors = clearing(ProgrammeField.START_DATE, ProgrammeField.END_DATE))
    fun withEnd(v: LocalDate) = copy(endDate = v, serverErrors = clearing(ProgrammeField.START_DATE, ProgrammeField.END_DATE))
    fun withReferenceWage(v: String) =
        copy(referenceWage = v, serverErrors = clearing(ProgrammeField.REFERENCE_WAGE, ProgrammeField.SUPPORT_PER_DAY))
    fun withSupportPerDay(v: String) = copy(supportPerDay = v, serverErrors = clearing(ProgrammeField.SUPPORT_PER_DAY))
    fun withOperatingDays(v: Int) = copy(operatingDays = v, serverErrors = clearing(ProgrammeField.OPERATING_DAYS))
    fun withBudget(v: String) = copy(budget = v, serverErrors = clearing(ProgrammeField.BUDGET))
    fun toggle(id: Int) = copy(selected = if (id in selected) selected - id else selected + id)
    /** New suggestions keep only the chosen businesses still among them. */
    fun withSuggestions(list: List<com.yawmiyati.app.data.api.SuggestedBusiness>) =
        copy(suggestions = list, selected = selected.intersect(list.map { it.id }.toSet()))

    /** FUND only for the Wathb Fund institution, which has no other path. */
    val allowedFundingPaths: List<String>
        get() = if (institution?.kind == "WATHB_FUND") listOf("FUND") else listOf("INSTITUTION_INDIRECT", "INSTITUTION_DIRECT")

    val referenceWageAgorot: Long? get() = Shekels.agorot(referenceWage)
    val supportPerDayAgorot: Long? get() = Shekels.agorot(supportPerDay)
    val budgetAgorot: Long? get() = Shekels.agorot(budget)

    fun weeklyCap(capacity: Int) = capacity * operatingDays

    fun errors(step: ProgrammeStep): Map<ProgrammeField, String> {
        val e = linkedMapOf<ProgrammeField, String>()
        when (step) {
            ProgrammeStep.BASICS -> {
                if (name.isBlank()) e[ProgrammeField.NAME] = "اكتب اسم البرنامج."
                if (institution == null) e[ProgrammeField.INSTITUTION] = "اختر المؤسسة."
                if (institution != null && fundingPath !in allowedFundingPaths) {
                    e[ProgrammeField.FUNDING_PATH] = "مسار صندوق وَثْب لمؤسسة صندوق وَثْب فقط."
                }
                if (category.isEmpty()) e[ProgrammeField.CATEGORY] = "اختر فئة فرص العمل."
            }
            ProgrammeStep.MONEY -> {
                if (endDate < startDate) e[ProgrammeField.END_DATE] = "تاريخ النهاية يجب أن يكون في تاريخ البداية أو بعده."
                val wage = referenceWageAgorot
                if (wage == null) e[ProgrammeField.REFERENCE_WAGE] = "اكتب الأجر اليومي المرجعي بالشيكل."
                else if (wage == 0L) e[ProgrammeField.REFERENCE_WAGE] = "الأجر اليومي المرجعي أكبر من صفر."
                val support = supportPerDayAgorot
                if (support == null) e[ProgrammeField.SUPPORT_PER_DAY] = "اكتب حصة الدعم لليوم بالشيكل."
                else if (support == 0L) e[ProgrammeField.SUPPORT_PER_DAY] = "حصة الدعم لليوم أكبر من صفر."
                else if (wage != null && support > wage) {
                    e[ProgrammeField.SUPPORT_PER_DAY] = "حصة الدعم لليوم لا تزيد على الأجر اليومي المرجعي."
                }
                if (operatingDays !in 1..7) e[ProgrammeField.OPERATING_DAYS] = "أيام التشغيل من ١ إلى ٧."
                val b = budgetAgorot
                if (b == null) e[ProgrammeField.BUDGET] = "اكتب الميزانية بالشيكل."
                else if (b == 0L) e[ProgrammeField.BUDGET] = "الميزانية يجب أن تكون أكبر من صفر."
            }
            ProgrammeStep.BUSINESSES, ProgrammeStep.REVIEW -> {}
        }
        // The local check's message wins over the server's for the same field.
        serverErrors.filter { it.key.step == step }.forEach { (k, v) -> e.putIfAbsent(k, v) }
        return e
    }

    fun canContinue(step: ProgrammeStep) = errors(step).isEmpty()

    /** The first step that still has an error, or null when everything is ready to send. */
    val firstStepWithErrors: ProgrammeStep? get() = ProgrammeStep.entries.firstOrNull { errors(it).isNotEmpty() }

    /** A field's error, shown once the admin has tried to leave its step (or the server refused it). */
    fun shown(field: ProgrammeField): String? {
        if (step !in tried && field !in serverErrors) return null
        return errors(step)[field]
    }

    /** «التالي» (+1) or «السابق» (-1): forward only when the step has no error. */
    fun go(delta: Int): ProgrammeForm {
        var form = this
        if (delta > 0) {
            form = copy(tried = tried + step)
            if (!form.canContinue(step)) return form
        }
        val next = ProgrammeStep.entries.getOrNull(step.ordinal + delta) ?: return form
        return form.copy(step = next)
    }

    /** null while a step still has an error. */
    val request: ProgrammeCreateRequest?
        get() {
            if (firstStepWithErrors != null) return null
            val institution = institution ?: return null
            val wage = referenceWageAgorot ?: return null
            val support = supportPerDayAgorot ?: return null
            val budget = budgetAgorot ?: return null
            return ProgrammeCreateRequest(
                name = name.trim(), institution = institution.id, fundingPath = fundingPath, category = category,
                startDate = startDate.toString(), endDate = endDate.toString(), referenceDailyWage = wage,
                supportPerDay = support, operatingDaysPerWeek = operatingDays, supportBudget = budget,
                payer = if (payer == "WATHB" && fundingPath != "FUND") "WATHB" else null,
            )
        }

    /**
     * The server's {"errors": {field: [message]}} (or {"invalid": [...]}, {"missing": [...]}): shown on their fields,
     * and the form goes back to the first step with one.
     */
    fun applyServerErrors(body: String?): ProgrammeForm {
        val raw = runCatching { JsonParser.parseString(body.orEmpty()).asJsonObject }.getOrNull() ?: return this
        val mapped = linkedMapOf<ProgrammeField, String>()
        (raw["errors"] as? JsonObject)?.entrySet()?.forEach { (key, value) ->
            val field = ProgrammeField.of(key) ?: return@forEach
            mapped[field] = when {
                value.isJsonArray -> value.asJsonArray.firstOrNull()?.takeIf { it.isJsonPrimitive }?.asString
                value.isJsonPrimitive -> value.asString
                else -> null
            } ?: "قيمة غير صالحة."
        }
        for (name in listOf("invalid", "missing")) {
            val keys = raw[name]?.takeIf { it.isJsonArray }?.asJsonArray ?: continue
            for (k in keys) {
                val field = k.takeIf { it.isJsonPrimitive }?.asString?.let(ProgrammeField::of) ?: continue
                mapped.putIfAbsent(field, "قيمة غير صالحة.")
            }
        }
        val first = ProgrammeStep.entries.firstOrNull { s -> mapped.keys.any { it.step == s } }
        val step = first ?: step
        return copy(serverErrors = mapped, step = step, tried = tried + step)
    }
}

/**
 * «تعديل البرنامج»: before the start date every field; after it only a later end date and a higher budget (the others
 * are disabled). The server's refusal, with its locked fields, is shown as it comes.
 */
object ProgrammeEdit {
    const val AMOUNT_ERROR = "اكتب المبالغ بالشيكل، بأرقام فقط."
    const val STARTED_NOTE = "بدأ البرنامج: يمكن فقط تأخير تاريخ النهاية أو زيادة الميزانية."

    fun started(p: ProgrammeInfo) = p.stage != "BEFORE_START"

    /** Only what changed; null when an amount is not a number. */
    fun patch(
        p: ProgrammeInfo, name: String, category: String, start: LocalDate, end: LocalDate,
        referenceWage: String, supportPerDay: String, operatingDays: Int, budget: String,
    ): ProgrammePatchRequest? {
        val wage = Shekels.agorot(referenceWage) ?: return null
        val support = Shekels.agorot(supportPerDay) ?: return null
        val budgetAgorot = Shekels.agorot(budget) ?: return null
        return ProgrammePatchRequest(
            name = name.trim().takeIf { it != p.name },
            category = category.takeIf { it != p.category },
            startDate = start.toString().takeIf { it != p.startDate },
            endDate = end.toString().takeIf { it != p.endDate },
            referenceDailyWage = wage.takeIf { it != p.referenceDailyWage.amount },
            supportPerDay = support.takeIf { it != p.supportPerDay.amount },
            operatingDaysPerWeek = operatingDays.takeIf { it != p.operatingDaysPerWeek },
            supportBudget = budgetAgorot.takeIf { it != p.supportBudget.amount },
        )
    }

    fun fieldLabel(key: String): String = when (key) {
        "name" -> "الاسم"
        "category" -> "الفئة"
        "start_date" -> "تاريخ البداية"
        "end_date" -> "تاريخ النهاية"
        "reference_daily_wage" -> "الأجر المرجعي"
        "support_per_day" -> "حصة الدعم لليوم"
        "operating_days_per_week" -> "أيام التشغيل"
        "support_budget" -> "الميزانية"
        else -> key
    }

    /** The server's message, and the locked fields under it when it names them. */
    fun refusal(message: String, body: String?): String {
        val locked = runCatching {
            JsonParser.parseString(body.orEmpty()).asJsonObject["locked_fields"]?.asJsonArray?.map { fieldLabel(it.asString) }
        }.getOrNull().orEmpty()
        return if (locked.isEmpty()) message else "$message\nالحقول المقفلة: ${locked.joinToString("، ")}"
    }
}

/** A participating business's lines and buttons on the programme page (iOS ProgrammeDetailView). */
object ProgrammeDetailRules {
    fun capLine(m: ProgrammeMembership): String = buildList {
        add("منذ ${formatArabicDate(m.joinedOn)}")
        m.weeklyCap?.let { add("السقف الأسبوعي ${it.toArabic()} يومًا") }
        m.capacity?.let { add("القدرة ${it.toArabic()} في اليوم") }
    }.joinToString(" · ")

    /** «إنهاء المشاركة» while the business has not left and the programme has neither ended nor been cancelled. */
    fun canEnd(p: ProgrammeInfo, m: ProgrammeMembership) = m.leftOn == null && p.stage != "ENDED" && !p.isCancelled

    /** «تعديل» and «إضافة» منشآت: not on a cancelled programme. */
    fun canChange(p: ProgrammeInfo) = !p.isCancelled

    /** «إلغاء البرنامج قبل بدايته»: every programme type, only when the server says so (can_cancel). */
    fun showsCancel(p: ProgrammeInfo) = p.showsCancel

    const val CANCEL_TITLE = "إلغاء البرنامج قبل بدايته"
    const val CANCEL_TEXT = "لا تُدعم أي فرصة عمل فيه، وتنتهي مشاركة منشآته اليوم، ولا يدخل فحص الصندوق ولا خيارات المتبرعين."
    const val CANCELLED_TOAST = "أُلغي البرنامج"

    /** The WATHB wording for a «وَثْب يدفع عنكم» programme (its money goes back); the same rule without money otherwise. */
    fun cancelMessage(p: ProgrammeInfo): String =
        if (p.wathbPays) AppRules.text("wathb_cancel_admin", WathbMoneyRules.CANCEL_TEXT)
        else AppRules.text("programme_cancel_admin", CANCEL_TEXT)

    /** The institution's payments file (and so the wallet consent) exists only when the institution pays. */
    fun showsConsent(p: ProgrammeInfo) = p.fundingPath != "FUND"

    fun consentLine(m: ProgrammeMembership): String? = m.payoutWalletConsent?.let {
        "وافقت على مشاركة محفظة الدعم مع المؤسسة (${formatArabicDate(it.at)}): ${it.note}"
    }

    fun consentTitle(withdraw: Boolean) = if (withdraw) "سحب موافقة المحفظة" else "موافقة على مشاركة المحفظة"

    fun consentMessage(m: ProgrammeMembership, withdraw: Boolean) =
        if (withdraw) "لن تظهر محفظة «${m.name}» في ملف الدفع للمؤسسة بعد الآن."
        else "تظهر محفظة استلام الدعم لـ«${m.name}» في ملف الدفع لقسم المالية في المؤسسة. اكتب كيف وافقت المنشأة، مثل «وافق بالتلفون يوم كذا»."

    /** «رصيد البرنامج» on a «وَثْب يدفع عنكم» programme. */
    fun showsMoney(p: ProgrammeInfo) = p.wathbPays

    /** The demo reserve clock: a «وَثْب يدفع عنكم» programme on the demo service only (never against production). */
    fun showsDemoClock(p: ProgrammeInfo, demoMode: Boolean) = p.wathbPays && demoMode

    /** «محاكاة أسبوع (عرض)»: the demo service only. */
    fun showsSimulate(demoMode: Boolean) = demoMode

    fun createdMessage(name: String, added: Int) =
        "أُنشئ «$name»${if (added == 0) "" else " مع ${added.toArabic()} منشآت"}"

    fun addFailedMessage(name: String, error: String) =
        "أُنشئ «$name»، لكن تعذّرت إضافة المنشآت: $error أضفها من صفحة البرنامج."
}

/** An action on «رصيد البرنامج». */
enum class WathbMoneyAction(val label: String) {
    INCOMING("تسجيل تحويل وارد"),
    RETURN("تسجيل إعادة"),
    CARRY("نقل إلى البرنامج القادم"),
    KEEP("طلب إبقاء للبرنامج القادم"),
    CANCEL("إلغاء البرنامج قبل بدايته"),
}

/** The rules of «رصيد البرنامج» (iOS WathbMoneyViews.swift). */
object WathbMoneyRules {
    const val CARRY_EMPTY = "لا برنامج قادم لهذه المؤسسة يدفعه وَثْب بعد. أنشئه أولًا، أو سجّل طلب الإبقاء."
    const val CANCEL_TEXT = "لا تُدعم أي فرصة عمل فيه، ويُعاد كل ما وصل خلال ١٤ يومًا من اليوم."

    /** The banner on the programme page: the return deadline, or money held for the next programme. */
    fun notice(m: WathbMoney): String? {
        val b = m.balance
        val returnable = b.returnable.display.toArabicNumerals()
        return when {
            b.overdue -> "فات موعد الإعادة (${formatArabicDate(b.returnDeadline)}): أعِد $returnable إلى المؤسسة."
            b.returnDue -> "أعِد $returnable إلى المؤسسة قبل ${formatArabicDate(b.returnDeadline)}."
            b.keepForNext != null && b.keptForNext.amount > 0 ->
                "${b.keptForNext.display.toArabicNumerals()} محجوز للبرنامج القادم بطلب المؤسسة: انقله أو أعِده."
            else -> null
        }
    }

    /** «لا يجري البرنامج حتى يغطي الوارد الميزانية» until it is funded (or cancelled). */
    fun notFundedNote(m: WathbMoney): String? =
        if (m.balance.fundedOn == null && m.balance.cancelledOn == null)
            "لا يجري البرنامج حتى يغطي الوارد الميزانية (${m.balance.budget.display.toArabicNumerals()})."
        else null

    /** The numbers, in order: a row only when it says something. */
    fun numbers(b: WathbMoney.Balance): List<Pair<String, String>> = buildList {
        fun add(label: String, value: String) = add(label to value.toArabicNumerals())
        add("الميزانية", b.budget.display)
        add("الوارد من المؤسسة", b.incoming.display)
        add("المدفوع للمنشآت", b.paid.display)
        add("المُعاد", b.returned.display)
        if (b.carriedOut.amount > 0) add("المنقول للبرنامج القادم", b.carriedOut.display)
        add("في الرصيد الآن", b.held.display)
        add("قد تكلّفه الأيام المفتوحة", b.openDays.display)
        if (b.heldForDisputes.amount > 0) add("منه محجوز لاعتراضات", b.heldForDisputes.display)
        add("يمكن إعادته الآن", b.returnable.display)
        b.fundedOn?.let { add("مموَّل منذ", formatArabicDate(it)) }
        add("آخر موعد للإعادة", formatArabicDate(b.returnDeadline))
    }

    /** The buttons: a transfer in always; a return, a carry and a keep request while something can go back. */
    fun actions(p: ProgrammeInfo, b: WathbMoney.Balance): List<WathbMoneyAction> = buildList {
        add(WathbMoneyAction.INCOMING)
        if (b.returnable.amount > 0) {
            add(WathbMoneyAction.RETURN)
            add(WathbMoneyAction.CARRY)
            if (b.keepForNext == null) add(WathbMoneyAction.KEEP)
        }
        // A newer server sends can_cancel: the programme page shows the one «إلغاء البرنامج قبل بدايته» then.
        if (!p.showsCancel && p.stage == "BEFORE_START" && b.cancelledOn == null) add(WathbMoneyAction.CANCEL)
    }

    fun entryLine(e: WathbMoney.Entry): String =
        listOf(formatArabicDate(e.onDate), e.reference, e.otherProgramme?.name.orEmpty(), e.note)
            .filter { it.isNotEmpty() }.joinToString(" · ")

    fun paymentLine(p: WathbMoney.Payment) =
        "${p.amount.display.toArabicNumerals()} · ${p.workers.toArabic()} عمال · ${p.reference} · ${p.businessStatusDisplay}"

    /** The institution's next «وَثْب يدفع عنكم» programmes, not ended and not cancelled. */
    fun carryTargets(p: ProgrammeInfo, all: List<ProgrammeInfo>) = all.filter {
        it.id != p.id && it.institution.id == p.institution.id && it.wathbPays && it.stage != "ENDED" && it.cancelledOn == null
    }

    fun entryTitle(incoming: Boolean) = if (incoming) "تسجيل تحويل وارد" else "تسجيل إعادة إلى المؤسسة"
    fun entryToast(incoming: Boolean) = if (incoming) "سُجّل التحويل، وأُبلغت المؤسسة" else "سُجّلت الإعادة، وأُبلغت المؤسسة"

    /** A transfer in or a return can be saved with an amount above zero and a transfer number. */
    fun canSaveEntry(amount: String, reference: String) = (Shekels.agorot(amount) ?: 0) > 0 && reference.isNotBlank()
}

/** «فئة المنشأة وقدرتها» on the admin's business page (iOS BusinessProgrammeProfileSection). */
object BusinessProgrammeProfile {
    val PROVIDERS = listOf("JAWWAL_PAY" to "جوال باي", "PALPAY" to "بال باي", "BANK_OF_PALESTINE" to "بنك فلسطين", "OTHER" to "أخرى")
    const val CAPACITY_ERROR = "القدرة من ١ إلى ١٠٠٠، أو اتركها فارغة."

    fun capacityValue(text: String): Int? = text.toWesternDigits().trim().toIntOrNull()

    fun capacityInvalid(text: String) = text.isNotBlank() && (capacityValue(text) ?: 0) !in 1..1000

    fun request(category: String, capacity: String, publicName: Boolean, wallet: String, provider: String) =
        ProgrammeProfileRequest(
            category = category,
            capacity = if (capacity.isBlank()) null else capacityValue(capacity),
            publicNameConsent = publicName,
            supportWallet = ReserveAdmin.wallet(wallet),
            supportWalletProvider = if (wallet.isBlank()) "" else provider,
        )
}
