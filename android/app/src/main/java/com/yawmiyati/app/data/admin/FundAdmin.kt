package com.yawmiyati.app.data.admin

import com.yawmiyati.app.data.api.AbsentRequest
import com.yawmiyati.app.data.api.AdminFundApi
import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.BusinessDayInfo
import com.yawmiyati.app.data.api.CampaignCreateRequest
import com.yawmiyati.app.data.api.CategoryRequest
import com.yawmiyati.app.data.api.CheckPreview
import com.yawmiyati.app.data.api.CheckPreviewCategory
import com.yawmiyati.app.data.api.CheckLogCategory
import com.yawmiyati.app.data.api.CheckRecord
import com.yawmiyati.app.data.api.CheckRunRequest
import com.yawmiyati.app.data.api.CheckWaitingProgramme
import com.yawmiyati.app.data.api.DailyPayRequest
import com.yawmiyati.app.data.api.DailyWorker
import com.yawmiyati.app.data.api.DirectDonationRequest
import com.yawmiyati.app.data.api.FundCampaign
import com.yawmiyati.app.data.api.FundDonation
import com.yawmiyati.app.data.api.FundLine
import com.yawmiyati.app.data.api.FundOutboxEmail
import com.yawmiyati.app.data.api.FundPoolEntry
import com.yawmiyati.app.data.api.FundPools
import com.yawmiyati.app.data.api.FundProgrammeStatus
import com.yawmiyati.app.data.api.FundSettingsData
import com.yawmiyati.app.data.api.FundShortfall
import com.yawmiyati.app.data.api.FundTransfer
import com.yawmiyati.app.data.api.FundWeek
import com.yawmiyati.app.data.api.NotesRequest
import com.yawmiyati.app.data.api.QuorumBusiness
import com.yawmiyati.app.data.api.ReasonRequest
import com.yawmiyati.app.data.api.SimulateDonationRequest
import com.yawmiyati.app.data.api.StatusRequest
import com.yawmiyati.app.data.api.TestEmailRequest
import com.yawmiyati.app.data.api.TransferCreateRequest
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toArabicNumerals
import com.yawmiyati.app.ui.utils.toLocalPhone
import java.time.LocalDate

/** «صندوق وَثْب» for the admin: every request of iOS API+Fund.swift. */
class AdminFundRepository(private val api: AdminFundApi = ApiClient.adminFundApi) {
    suspend fun campaigns() = adminCall { api.campaigns() }
    suspend fun createCampaign(r: CampaignCreateRequest) = adminCall { api.createCampaign(r) }
    suspend fun setCampaignStatus(id: Int, status: String) = adminCall { api.setCampaignStatus(id, StatusRequest(status)) }

    suspend fun donations(state: String?) = adminCall { api.donations(state) }
    suspend fun setDonationCategory(id: Int, category: String) =
        adminCall { api.setDonationCategory(id, CategoryRequest(category)) }
    suspend fun newDonationReference(id: Int) = adminCall { api.newDonationReference(id) }
    suspend fun directDonationOptions() = adminCall { api.directDonationOptions() }
    suspend fun recordDirectDonation(r: DirectDonationRequest) = adminCall { api.recordDirectDonation(r) }
    suspend fun reverseDonation(id: Int, reason: String) = adminCall { api.reverseDonation(id, ReasonRequest(reason)) }
    suspend fun simulateDonation(r: SimulateDonationRequest) = adminCall { api.simulateDonation(r) }

    suspend fun transfers() = adminCall { api.transfers() }
    suspend fun recordTransfer(r: TransferCreateRequest) = adminCall { api.recordTransfer(r) }
    suspend fun pools() = adminCall { api.pools() }

    suspend fun outbox() = adminCall { api.outbox() }
    suspend fun outboxSending() = adminCall { api.outboxSending() }
    suspend fun resendOutboxEmail(id: Int) = adminCall { api.resendOutboxEmail(id) }
    suspend fun sendTestEmail(to: String) = adminCall { api.sendTestEmail(TestEmailRequest(to)) }

    suspend fun settings() = adminCall { api.settings() }
    suspend fun saveSettings(s: FundSettingsData) = adminCall { api.saveSettings(s) }

    suspend fun checkPreview() = adminCall { api.checkPreview() }
    suspend fun checkHistory() = adminCall { api.checkHistory() }
    suspend fun runCheck(weekStart: String?) = adminCall { api.runCheck(CheckRunRequest(weekStart)) }
    suspend fun programme(id: Int) = adminCall { api.programme(id) }
    suspend fun week(id: Int) = adminCall { api.week(id) }
    suspend fun settleWeekNow(id: Int) = adminCall { api.settleWeekNow(id) }

    suspend fun daily(programme: Int?) = adminCall { api.daily(programme) }
    /** The ready.csv bytes, read off the main thread. */
    suspend fun dailyReadyFile(programme: Int?): AdminResult<ByteArray> =
        when (val r = adminCall { api.dailyReadyFile(programme) }) {
            is AdminResult.Success -> try {
                AdminResult.Success(kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { r.data.use { it.bytes() } })
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                AdminResult.Error(adminNetworkMessage(e))
            }
            is AdminResult.Error -> r
        }
    suspend fun payBusinessDay(day: BusinessDayInfo, reference: String) =
        adminCall { api.payBusinessDay(DailyPayRequest(day.programme.id, day.business.id, day.date, reference)) }
    suspend fun markAbsent(assignment: String) = adminCall { api.markAbsent(AbsentRequest(assignment)) }
    suspend fun resolveDailyPayment(id: Int, notes: String) = adminCall { api.resolveDailyPayment(id, NotesRequest(notes)) }
}

/** The colour a label takes (iOS Brand.primary, amber, secondary, tertiary, muted, error). */
enum class FundTone { PRIMARY, AMBER, SECONDARY, TERTIARY, MUTED, ERROR }

/** The rows of «صندوق وَثْب» (iOS FundHubView), in its order. */
enum class FundSection(val title: String, val subtitle: String) {
    CHECK("فحص الأربعاء", "النصاب والأوعية، وأي البرامج تُفعَّل هذا الأسبوع"),
    DAILY("الدفع اليومي", "حصة كل منشأة عن كل يوم أكّد فيه عمالها استلام أجورهم"),
    CAMPAIGNS("الحملات", "حملات Chuffed وحالتها"),
    DONATIONS("التبرعات", "في الطريق، وصلت، بلا فئة"),
    TRANSFERS("التحويلات", "ما وصل إلى حساب الصندوق بالشيكل"),
    POOLS("الأوعية", "رصيد كل فئة وحركاته"),
    OUTBOX("البريد الصادر", "رسائل المتبرعين وحالتها، ورسالة تجريبية"),
    SETTINGS("الإعدادات", "رسوم وَثْب ومهلة الفئة"),
}

/** The labels of «صندوق وَثْب» (iOS FundLabels). */
object FundLabels {
    fun state(s: String): Pair<String, FundTone> = when (s) {
        "IN_TRANSIT" -> "في الطريق" to FundTone.AMBER
        "UNASSIGNED" -> "وصل، بلا فئة" to FundTone.SECONDARY
        else -> "وصل" to FundTone.PRIMARY
    }

    fun campaignStatus(s: String): FundTone = when (s) {
        "LIVE" -> FundTone.PRIMARY
        "CLOSED" -> FundTone.MUTED
        else -> FundTone.AMBER
    }

    val statuses = listOf("DRAFT" to "مسودة", "LIVE" to "جارية", "CLOSED" to "مغلقة")
    val currencies = listOf("USD", "GBP", "EUR", "AUD", "CAD", "ILS")
    val kinds = listOf("PILOT" to "تجريبية", "MAIN" to "رئيسية")

    /** The donations list's chips (value null: all). */
    val donationFilters: List<Pair<String?, String>> =
        listOf(null to "الكل", "in_transit" to "في الطريق", "received" to "وصلت", "unassigned" to "بلا فئة")

    /** «حوالة جوال باي»: the server's payment_method labels win (iOS ArabicFormat.paymentMethod). */
    fun paymentMethod(provider: String): String =
        AppRules.labels("payment_method", mapOf("JAWWAL_PAY" to "جوال باي", "PALPAY" to "بال باي",
            "BANK_OF_PALESTINE" to "بنك فلسطين"))[provider] ?: provider

    /** «تجريبية · ٣ تبرعًا · جُمع 75.00 USD من 5,000.00 USD» */
    fun campaignLine(c: FundCampaign) =
        "${c.kindDisplay} · ${c.donationsCount.toArabic()} تبرعًا · جُمع ${c.raised.display} من ${c.displayTarget.display}"

    fun donorName(d: FundDonation) = d.donor.firstName.ifEmpty { d.donor.email }

    /** The badge of a donation in the list: reversed, or its state. */
    fun donationBadge(d: FundDonation): Pair<String, FundTone> =
        if (d.isReversed) "أُلغي بقيد عكسي" to FundTone.MUTED else state(d.state)

    fun categoryLine(d: FundDonation) = d.categoryDisplay.ifEmpty { "بلا فئة" }
}

/** «حملة جديدة» (iOS NewCampaignSheet). */
object NewCampaignRules {
    const val TARGET_ERROR = "اكتب الهدف بالأرقام."

    fun canCreate(titleAr: String, titleEn: String) = titleAr.isNotBlank() && titleEn.isNotBlank()

    /** The request, or null when the target is not a number (blank is 0). */
    fun request(titleAr: String, titleEn: String, kind: String, currency: String, target: String, url: String): CampaignCreateRequest? {
        val minor = if (target.isBlank()) 0L else Shekels.agorot(target) ?: return null
        return CampaignCreateRequest(titleAr.trim(), titleEn.trim(), kind, currency, minor, url.trim())
    }
}

/** A donation's page (iOS DonationSheet): what it shows and which actions it offers. */
object DonationRules {
    const val REASON_ERROR = "اكتب سبب الإلغاء."
    const val IN_POOL_NOTE = "دخل التبرع وعاء فئته، فلا تتغيّر."
    const val NEW_REFERENCE_NOTE = "يُرسل إلى «البريد الصادر»، والرقم السابق يتوقف."
    const val REVERSE_NOTE = "لخطأ في التسجيل قبل أي استعمال: قيد يعكس ما دخل الوعاء، ولا يُحذف شيء. ثم سجّله صحيحًا."
    const val USED_NOTE = "استُعمل في الأجور، فلا يُعدّل ولا يُلغى."

    /** Received: it went into its category's pool, so the category no longer changes. */
    fun inPool(d: FundDonation) = d.state == "RECEIVED"

    fun categoryLocked(d: FundDonation) = inPool(d) || d.isReversed

    /** «حفظ الفئة»: neither reversed nor in its pool. */
    fun showsSaveCategory(d: FundDonation) = !d.isReversed && !inPool(d)

    fun canSaveCategory(d: FundDonation, category: String) = category.isNotEmpty() && category != d.category

    fun showsNewReference(d: FundDonation) = !d.isReversed

    /** «إلغاء بقيد عكسي»: a direct donation, not reversed, not used (the server says). */
    fun showsReverse(d: FundDonation) = d.isDirect && !d.isReversed && d.canReverse == true

    /** «استُعمل في الأجور» under a direct donation the server says can no longer be reversed. */
    fun showsUsedNote(d: FundDonation) = d.isDirect && !d.isReversed && d.canReverse == false

    fun reversedNote(d: FundDonation): String? =
        if (d.isReversed) "أُلغي بقيد عكسي: ${d.reversalReason.orEmpty()}. بقي في السجل، ورقمه المرجعي متوقف." else null

    /** The rows of the page, in order. */
    fun details(d: FundDonation): List<Pair<String, String>> = buildList {
        add("المتبرّع" to d.donor.firstName)
        add("البريد" to d.donor.email)
        add("المبلغ" to d.amount.display)
        d.converted?.let { add("بعملة الحملة" to it.display) }
        d.ilsReceived?.let { add("الواصل بالشيكل" to it.display) }
        add("الحالة" to FundLabels.state(d.state).first)
        add("المصدر" to d.sourceDisplay)
        if (d.isDirect) {
            d.walletReference?.takeIf { it.isNotEmpty() }?.let { add("رقم التحويل" to it) }
            d.fee?.let { add("رسوم وَثْب" to it.display) }
        }
        add("التاريخ" to formatArabicDate(d.donatedAt))
    }
}

/** «تسجيل تبرع مباشر» (iOS DirectDonationSheet). */
object DirectDonationRules {
    const val FEE_ERROR = "اكتب الرسوم رقمًا، أو اتركها."
    const val NO_PROGRAMMES = "لا برامج صندوق الآن: تنتظر الفئة اختيار المتبرّع."
    const val INTRO = "مال وصل إلى محفظة الصندوق دون Chuffed. يُسجَّل واصلًا فورًا، ويصل المتبرّع رسالة الشكر برقمه المرجعي."

    /** Every currency but the shekel. */
    val originalCurrencies = FundLabels.currencies.filter { it != "ILS" }

    fun ready(shekels: String, email: String, reference: String, withOriginal: Boolean, original: String) =
        (Shekels.agorot(shekels) ?: 0) > 0 && email.contains("@") && reference.isNotBlank() &&
            (!withOriginal || (Shekels.agorot(original) ?: 0) > 0)

    /** The fee in agorot (blank: none), or null when it is not an amount. */
    fun fee(text: String): Long? = if (text.isBlank()) 0 else Shekels.agorot(text)

    fun request(
        shekels: String, receivedOn: LocalDate, email: String, name: String, category: String, reference: String,
        withOriginal: Boolean, original: String, currency: String, fee: Long,
    ): DirectDonationRequest? {
        val agorot = Shekels.agorot(shekels) ?: return null
        return DirectDonationRequest(
            ilsReceived = agorot, receivedOn = receivedOn.toString(), email = email.trim().lowercase(),
            firstName = name.trim(), category = category, walletReference = reference.trim(),
            originalAmount = if (withOriginal) Shekels.agorot(original) else null,
            originalCurrency = if (withOriginal) currency else null, fee = fee,
        )
    }

    fun doneMessage(d: FundDonation) = "سُجّل تبرع مباشر ${d.ilsReceived?.display.orEmpty()}. رسالة الشكر في «البريد الصادر»."
}

/** «محاكاة تبرع»: the demo service only (iOS SimulateDonationSheet). */
object SimulateDonationRules {
    const val NOTE = "على الخادم التجريبي فقط: تبرع موقّع يمرّ بمعالج Chuffed الحقيقي."

    fun canSend(email: String, amount: String) = email.contains("@") && (Shekels.agorot(amount) ?: 0) > 0

    fun request(email: String, name: String, amount: String, currency: String, category: String): SimulateDonationRequest? {
        val minor = Shekels.agorot(amount)?.takeIf { it > 0 } ?: return null
        return SimulateDonationRequest(email.trim().lowercase(), name.trim(), minor, currency, category)
    }

    fun doneMessage(d: FundDonation) = "وصل تبرع ${d.amount.display}، وهو الآن في الطريق"
}

/** The optional crypto route of «تسجيل تحويل»: what is typed → what the server takes (iOS TransferRoute). */
object TransferRoute {
    const val CRYPTO_ERROR = "اكتب المبلغ المشفّر رقمًا موجبًا كما في التحويل، مثل 1250.5."
    const val BROKER_ERROR = "اكتب سعر الصرّاف ورسومه بالشيكل، مثل ٣٫٦٥."

    /**
     * The crypto amount as stated on the transfer: "1,250.5", «١٢٥٠٫٥» → "1250.5"; "" when empty; null when it is not
     * a positive decimal number. Kept as text: never a Double.
     */
    fun cryptoAmount(text: String): String? {
        val s = StringBuilder()
        for (c in text.trim()) {
            when {
                Character.isDigit(c) -> s.append(Character.getNumericValue(c))
                c == '.' || c == '٫' -> s.append('.')
                c == ',' || c == '٬' || c == ' ' -> continue
                else -> return null
            }
        }
        if (s.isEmpty()) return ""
        val parts = s.split(".")
        if (parts.size > 2 || parts.any { it.isEmpty() } || s.length > 40 || s.all { it == '0' || it == '.' }) return null
        return s.toString()
    }

    /** An optional amount in shekels → agorot: success(null) when empty, failure when it is not an amount. */
    fun agorot(text: String): Result<Long?> =
        if (text.isBlank()) Result.success(null)
        else Shekels.agorot(text)?.let { Result.success(it) } ?: Result.failure(IllegalArgumentException(text))

    /** Typed text, trimmed; null when empty (left out of the request). */
    fun text(typed: String): String? = if (typed.isBlank()) null else typed.trim()

    fun cryptoText(amount: String, asset: String) = if (asset.isEmpty()) amount else "$amount $asset"

    fun rateText(display: String, currency: String) =
        if (currency.isEmpty()) "$display لكل وحدة من عملة الحملة" else "$display لكل $currency"
}

/** «التحويلات» and «تسجيل تحويل» (iOS TransfersView, TransferDetailView, NewTransferSheet). */
object TransferRules {
    const val ROUTE_NOTE = "كله اختياري. رسوم الصرّاف تُقسم على التبرعات مثل المبلغ، ويرى كل متبرّع حصته منها في بوابته، ولا يرى رقم المعاملة ولا رقم الإيصال."
    const val SPLIT_NOTE = "يُقسم المبلغ على التبرعات حسب قيمتها بعملة الحملة، وتدخل التبرعات ذات الفئة أوعيتها."
    const val NO_ROUTE = "لم يُسجَّل مسار عملة مشفّرة لهذا التحويل."

    /** The lines under a transfer's amount in the list. */
    fun rowLines(t: FundTransfer): List<String> =
        if (t.direct == true) listOf("تبرع مباشر إلى المحفظة: ${t.bankReference}")
        else buildList {
            add("الحوالة: ${t.bankReference}")
            add("${t.donationsCount.toArabic()} تبرعًا")
            if (t.hasRoute) add("عبر عملة مشفّرة وصرّاف")
        }

    fun referenceLabel(t: FundTransfer) = if (t.direct == true) "رقم التحويل إلى المحفظة" else "رقم الحوالة"

    /** The crypto amount (with its asset), or the asset alone: the first row of the route, before the transaction ID. */
    fun routeAmount(t: FundTransfer): Pair<String, String>? {
        val amount = t.cryptoAmount
        val asset = t.cryptoAsset
        return when {
            !amount.isNullOrEmpty() -> "المبلغ المشفّر" to TransferRoute.cryptoText(amount, asset.orEmpty())
            !asset.isNullOrEmpty() -> "العملة المشفّرة" to asset
            else -> null
        }
    }

    /** The broker's rows, after the transaction ID. */
    fun routeBroker(t: FundTransfer): List<Pair<String, String>> = buildList {
        t.brokerRate?.let { add("سعر الصرّاف" to TransferRoute.rateText(it.display, t.currency.orEmpty())) }
        t.brokerFee?.let { add("رسوم الصرّاف" to it.display) }
        t.brokerReceiptReference?.takeIf { it.isNotEmpty() }?.let { add("رقم إيصال الصرّاف" to it) }
    }

    fun canRecord(shekels: String, bankReference: String, all: Boolean, selected: Set<Int>) =
        (Shekels.agorot(shekels) ?: 0) > 0 && bankReference.isNotBlank() && (all || selected.isNotEmpty())

    /** The request, or the error to show (the amount, crypto amount, broker rate and fee are checked in that order). */
    fun request(
        receivedOn: LocalDate, shekels: String, bankReference: String, all: Boolean, selected: Set<Int>,
        cryptoTransactionId: String, cryptoAsset: String, cryptoAmount: String, brokerRate: String, brokerFee: String,
        brokerReceipt: String,
    ): Result<TransferCreateRequest> {
        val agorot = Shekels.agorot(shekels) ?: return Result.failure(IllegalArgumentException(""))
        val amount = TransferRoute.cryptoAmount(cryptoAmount) ?: return Result.failure(IllegalArgumentException(TransferRoute.CRYPTO_ERROR))
        val rate = TransferRoute.agorot(brokerRate)
        val fee = TransferRoute.agorot(brokerFee)
        if (rate.isFailure || fee.isFailure) return Result.failure(IllegalArgumentException(TransferRoute.BROKER_ERROR))
        return Result.success(TransferCreateRequest(
            receivedOn = receivedOn.toString(), ilsReceived = agorot, bankReference = bankReference.trim(),
            donationIds = if (all) null else selected.sorted(), allInTransit = if (all) true else null,
            cryptoTransactionId = TransferRoute.text(cryptoTransactionId), cryptoAsset = TransferRoute.text(cryptoAsset),
            cryptoAmount = TransferRoute.text(amount), brokerRateAgorot = rate.getOrNull(), brokerFeeAgorot = fee.getOrNull(),
            brokerReceiptReference = TransferRoute.text(brokerReceipt),
        ))
    }

    fun doneMessage(t: FundTransfer) = "سُجّل تحويل ${t.ilsReceived.display} لـ${t.donationsCount.toArabic()} تبرعًا"

    fun inTransitLine(count: Int) = "في الطريق: ${count.toArabic()} تبرعًا"
}

/** «الأوعية» (iOS PoolsView, PoolEntriesView). */
object PoolRules {
    const val EMPTY = "لا رصيد في أي فئة بعد."

    fun unassignedSub(p: FundPools) = "${p.unassignedCount.toArabic()} تبرعًا وصل"
    fun inTransitValue(p: FundPools) = "${p.inTransit.count.toArabic()} تبرعًا"
    fun inTransitSub(p: FundPools) = p.inTransit.byCurrency.joinToString(" · ") { it.display }
    fun feesLabel(p: FundPools) = "رسوم وَثْب المعلنة (${p.feePercent.toArabic()}٪)"

    fun shortfall(a: FundShortfall) =
        "عجز: «${a.programme}» لأسبوع ${FundWeekLabels.saturday(a.weekStart)} ينقصه ${a.amount.display} (يوم وُثّق بعد التسوية والوعاء لا يكفي)."

    /** «برنامج الشتاء · أسبوع السبت ٥ ديسمبر ٢٠٢٦», or the programme alone; null without one. */
    fun entryProgramme(e: FundPoolEntry): String? =
        e.programme?.let { p -> e.weekStart?.let { "$p · أسبوع ${FundWeekLabels.saturday(it)}" } ?: p }

    fun entryNegative(e: FundPoolEntry) = e.amount.amount < 0
}

/** «البريد الصادر» (iOS OutboxView, OutboxEmailView, TestEmailSheet). */
object OutboxRules {
    const val NEVER_SENT = "لم تُرسل أي رسالة بعد: هذا ما سيصل المتبرّع."
    const val TEST_INTRO = "رسالة قصيرة بالإنجليزية والعربية، من عنوان الصندوق، إلى العنوان الذي تكتبه. لا تُحفظ."

    fun tone(status: String?): FundTone = when (status) {
        "SENT" -> FundTone.PRIMARY
        "FAILED" -> FundTone.ERROR
        else -> FundTone.AMBER
    }

    /** The banner on top of the list when nothing leaves the server, and why. */
    fun banner(sending: com.yawmiyati.app.data.api.OutboxSending?): String? =
        sending?.takeIf { !it.sending }?.problem

    fun attemptsLine(e: FundOutboxEmail): String? =
        e.attempts?.takeIf { it > 0 }?.let { "المحاولات: ${it.toArabic()} من ٥" }

    /** The note under the status: sent (and when), or not yet. */
    fun statusNote(e: FundOutboxEmail): String? = when {
        e.status == "SENT" && e.sentAt != null ->
            "أُرسلت في ${formatArabicDate(e.sentAt)}. الرقم المرجعي محجوب هنا، ووصل المتبرّع كاملًا."
        e.status == "PENDING" ->
            if ((e.attempts ?: 0) == 0) "لم تُرسل بعد." else "لم تُرسل بعد، وتُعاد المحاولة تلقائيًا (خمس محاولات في الأكثر)."
        else -> null
    }

    fun showsResend(e: FundOutboxEmail) = e.status != null && e.canResend == true

    fun resendMessage(e: FundOutboxEmail) = if (e.status == "SENT") "أُرسلت" else (e.lastError ?: "لم تُرسل بعد")
}

/** «إعدادات الصندوق» (iOS FundSettingsView). */
object FundSettingsRules {
    val FEE_RANGE = 0..50
    val FALLBACK_RANGE = 1..168
    const val RATE_LIMIT = 100_000
    const val FEE_NOTE = "تُخصم من حصة كل تبرع حين يدخل وعاءه، وتُسجّل في حساب الرسوم."
    const val FALLBACK_NOTE =
        "تُحسب من وقت التبرع. بعدها يأخذ التبرع بلا فئة فئته المقترحة، أو الفئة الأحوج إن لم يبقَ فيها برنامج، ويُبلَّغ المتبرّع."

    /** What the admin typed → agorot, at most 100000 (the server's limit). */
    fun agorot(text: String): Int {
        val digits = text.filter { Character.isDigit(it) }.map { Character.getNumericValue(it) }.joinToString("").take(6)
        return minOf(digits.toIntOrNull() ?: 0, RATE_LIMIT)
    }

    fun rateNote(agorot: Int): String {
        val use = "لسطر «أيام العمل» في رسالة الشكر، إلى أن يصل أول تحويل بعملة الحملة فيُستعمل سعره الفعلي."
        if (agorot <= 0) return "صفر: لا يظهر السطر قبل أول تحويل. $use"
        val shekels = "${agorot / 100}٫${(agorot % 100).toString().padStart(2, '0')}".toArabicNumerals()
        return "$shekels ₪ لكل وحدة (مثل الدولار). $use"
    }

    fun feeLine(percent: Int) = "رسوم وَثْب المعلنة: ${percent.toArabic()}٪"
    fun fallbackLine(hours: Int) = "مهلة الفئة (ساعات): ${hours.toArabic()}"
}

/** Saturdays: the fund's weeks start on one (iOS FundWeekLabels). */
object FundWeekLabels {
    /** "2026-11-28" → «السبت ٢٨ نوفمبر ٢٠٢٦» */
    fun saturday(iso: String) = "السبت ${formatArabicDate(iso)}"

    fun saturdayOnOrBefore(date: LocalDate): LocalDate = date.minusDays(((date.dayOfWeek.value + 1) % 7).toLong())
}

/** «فحص الأربعاء» (iOS FundCheckView). */
object FundCheckRules {
    const val NOTHING_WAITING = "لا برامج صندوق تنتظر هذا الأسبوع."
    const val NO_HISTORY = "لم يجرِ أي فحص بعد."
    const val NOT_YET = "يُشغَّل بعد موعد الفحص، إن لم يكن قد جرى."

    fun intro(p: CheckPreview) =
        "يجري الفحص كل أربعاء الساعة ${p.checkTime.toArabicNumerals()} بتوقيت غزة للأسبوع الذي يبدأ ${FundWeekLabels.saturday(p.targetWeek)}."

    fun demoWeekLine(picked: LocalDate) =
        "يجري الفحص للأسبوع الذي يبدأ ${FundWeekLabels.saturday(FundWeekLabels.saturdayOnOrBefore(picked).toString())} (يُسمح بأسبوع مضى في العرض)."

    fun balanceLine(c: CheckPreviewCategory) = "الرصيد ${c.balance.display}"

    fun waitingLine(w: CheckWaitingProgramme) = "النصاب ${w.quorum.display} · انتظر ${w.checksWaited.toArabic()} فحصًا"

    fun coverageLine(percent: Int) = "التغطية ${percent.toArabic()}٪"

    fun recordTitle(r: CheckRecord) = "أسبوع ${FundWeekLabels.saturday(r.targetWeek)}"

    fun recordLine(c: CheckLogCategory) =
        "${c.categoryDisplay}: حُجز ${c.reserved.display} من ${c.balanceBefore.display}، وبقي ${c.balanceAfter.display}"

    fun activatedLine(c: CheckLogCategory): String {
        val names = c.waiting.filter { it.programmeId in c.chosen }.map { it.name }
        return if (names.isEmpty()) "لم يُفعَّل برنامج." else "فُعّل: ${names.joinToString("، ")}"
    }

    fun ranMessage(r: CheckRecord): String {
        val activated = r.categories.sumOf { it.chosen.size }
        return "جرى الفحص لأسبوع ${FundWeekLabels.saturday(r.targetWeek)}: فُعّل ${activated.toArabic()} برنامج"
    }
}

/** «صندوق وَثْب» on a FUND programme's page and a programme week (iOS FundProgrammeSection, FundWeekView). */
object FundProgrammeRules {
    const val NO_WEEKS = "لم يُفعَّل البرنامج لأي أسبوع بعد."
    const val DAILY_NOTE = "حصة الصندوق تُصرف يوميًا لكل منشأة بعد أن يؤكد كل عمالها استلام أجورهم."
    const val NO_LINES = "لا أيام موثّقة في هذا الأسبوع بعد."
    const val SETTLE_NOTE = "على الخادم التجريبي فقط: تسوية الأسبوع وإعادة ما لم يُستحق إلى الوعاء."

    /** iOS FundProgrammeSection: shown on a programme whose funding path is the fund. */
    fun showsSection(fundingPath: String) = fundingPath == "FUND"

    fun stateLabel(s: FundProgrammeStatus): String = when (s.state) {
        "ACTIVE" -> {
            val week = s.weeks.firstOrNull { it.status == "ACTIVE" }?.weekStart ?: s.targetWeek
            "مفعّل للأسبوع الذي يبدأ ${FundWeekLabels.saturday(week)}"
        }
        "SETTLING" -> "تسوية"
        else -> "تجميع"
    }

    fun stateTone(s: FundProgrammeStatus) = if (s.state == "ACTIVE") FundTone.PRIMARY else FundTone.AMBER

    fun waitedLine(s: FundProgrammeStatus) = "انتظر ${s.checksWaited.toArabic()} فحصًا"
    fun quorumTitle(s: FundProgrammeStatus) = "النصاب لأسبوع ${FundWeekLabels.saturday(s.targetWeek)}"
    fun quorumFormula(s: FundProgrammeStatus) =
        "${s.quorumDetails.supportPerDay.display} × ${s.quorumDetails.workerDays.toArabic()} يوم عمل"
    fun businessLine(b: QuorumBusiness) =
        "${b.name}: ${b.capacity.toArabic()} عمال × ${b.days.toArabic()} أيام = ${b.workerDays.toArabic()}"
    fun balanceLine(s: FundProgrammeStatus) = "رصيد وعاء الفئة الآن ${s.categoryBalance.display}"

    fun weekTitle(weekStart: String) = "أسبوع ${FundWeekLabels.saturday(weekStart)}"
    fun weekTone(status: String) = if (status == "ACTIVE") FundTone.PRIMARY else FundTone.MUTED
    fun weekLine(w: FundWeek) =
        "محجوز ${w.reserved.display} · مستحق ${w.due.display} · مدفوع ${w.paid.display} · مُعاد ${w.released.display}"

    fun daysLine(l: FundLine) =
        "${l.verifiedDays.toArabic()} يومًا موثّقًا${if (l.adjustmentDays > 0) " + تسوية ${l.adjustmentDays.toArabic()}" else ""}"

    fun paymentLine(l: FundLine): String? = l.payment?.let { p ->
        val status = when (p.businessStatus) {
            "CONFIRMED" -> "أكّدت المنشأة الاستلام"
            "NOT_RECEIVED" -> "المنشأة لم تستلم"
            else -> "بانتظار تأكيد المنشأة"
        }
        "دُفعت · الرقم ${p.reference} · $status"
    }

    /** «إقفال الأسبوع الآن»: the demo service, an active week. */
    fun showsSettle(status: String, demoMode: Boolean) = demoMode && status == "ACTIVE"

    fun settledMessage(w: FundWeek) = "سُوّي الأسبوع: عاد ${w.released.display} إلى الوعاء"
}

/** «الدفع اليومي» (iOS DailyPaymentsView, DailyPaySheet). */
object DailyRules {
    const val EMPTY = "لا أيام عمل في أسابيع مفعّلة خلال الأسابيع الثلاثة الأخيرة."
    const val NO_WALLET = "لا محفظة استلام دعم لهذه المنشأة بعد: أضفها من صفحة المنشأة."
    const val HELD = "موقوف لشكوى مفتوحة على المنشأة حتى تُحل."
    const val FILE_NOTE = "ملف الأيام الجاهزة للدفع: المحفظة والجهة وعدد العمال المحسوبين والحصة، سطر لكل يوم."
    const val FILE_NAME = "wathb-fund-daily.csv"
    const val RESOLVE_MESSAGE = "المنشأة قالت «لم يصلني». اكتب ما اتُّفق عليه بعد الحديث مع الطرفين. الدفعة نفسها لا تتغيّر."
    const val PAY_NOTE = "حوّل المبلغ من محفظة وَثْب ثم سجّل رقم التحويل. تصل المنشأة رسالة بأن حصة الدعم وصلتها."

    fun tone(state: String): FundTone = when (state) {
        "READY" -> FundTone.PRIMARY
        "PAID" -> FundTone.MUTED
        "HELD" -> FundTone.ERROR
        else -> FundTone.AMBER
    }

    /** The business's answer to a support payment (iOS SupportPaymentsView.statusColor). */
    fun answerTone(status: String): FundTone = when (status) {
        "CONFIRMED" -> FundTone.PRIMARY
        "NOT_RECEIVED" -> FundTone.ERROR
        else -> FundTone.SECONDARY
    }

    fun amountLine(d: BusinessDayInfo) = "${d.amount.display} (${d.counted.toArabic()} × ${d.rate.display})"

    fun walletLine(w: BusinessDayInfo.Wallet) = "${FundLabels.paymentMethod(w.provider)} ${w.number}"

    /** «تسجيل الدفع»: a ready day with a wallet and nothing blocking it. */
    fun canPay(d: BusinessDayInfo) = d.wallet != null && d.blockedReason == null

    fun paidLine(d: BusinessDayInfo, p: BusinessDayInfo.Paid) = "${d.amount.display} · ${p.reference}"

    fun resolvedLine(p: BusinessDayInfo.Paid): String? =
        p.adminResolvedAt?.let { "تم الحل (${formatArabicDate(it)}): ${p.adminResolutionNotes.orEmpty()}" }

    fun workerName(w: DailyWorker) = w.name.ifEmpty { "عامل" }

    fun callLine(c: DailyWorker.Call) = "اتصل بالعامل: ${c.name} ${c.phone.toLocalPhone()}"

    /** «غائب (على قول المنشأة)»: before the day is paid, for a worker who has not confirmed. */
    fun canMarkAbsent(d: BusinessDayInfo, w: DailyWorker) =
        d.payment == null && w.status in setOf("AWAITING_WORKER", "NOT_DECLARED")

    fun absentMessage(w: DailyWorker) =
        "على قول المنشأة: «${w.name}» لم يحضر. لا يُحسب ولا يوقف اليوم، ويُبلَّغ ويمكنه الاعتراض."

    fun resolveSubtitle(d: BusinessDayInfo) = "${d.business.name} · ${formatArabicDate(d.date)}"

    fun payTitle(d: BusinessDayInfo) = "${d.business.name}: ${d.amount.display}"
    fun payDay(d: BusinessDayInfo) = "عن يوم ${formatArabicDate(d.date)}"
    fun paidMessage(d: BusinessDayInfo) = "سُجّل دفع ${d.amount.display} لـ${d.business.name}"
}
