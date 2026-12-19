package com.yawmiyati.app.data.admin

import com.google.gson.JsonElement
import com.yawmiyati.app.data.api.SmsCount
import com.yawmiyati.app.data.api.SmsMessageInfo
import com.yawmiyati.app.data.api.SmsPhoneCodes
import com.yawmiyati.app.data.api.SmsSummary
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toArabicNumerals
import java.math.BigDecimal

/**
 * «الرسائل النصية» (iOS SmsView.swift): SMS through HotSMS. The credits, the delivery-report webhook («ربط الويب هوك»),
 * a test SMS to the admin's own phone, a preview that sends nothing, and the last 50 messages. The words and rules,
 * apart from the screen.
 */
object SmsRules {
    const val NOT_CONFIGURED = "HOTSMS_API_TOKEN غير مضبوط."
    const val WEBHOOK_TITLE = "تقارير التسليم (الويب هوك)"
    const val NO_WEBHOOK = "بلا ويب هوك يعمل لا نعرف إن وصلت الرسائل."
    const val CONNECT_NEEDS = "يحتاج HOTSMS_API_TOKEN وHOTSMS_DLR_KEY وPUBLIC_BASE_URL بـ https على الخادم."
    const val NO_REPORT_YET = "لا تقرير تسليم بعد"
    const val RESENT_LABEL = "إعادة إرسال"

    const val TEST_TITLE = "رسالة تجريبية لرقمك؟"
    const val TEST_MESSAGE = "تصل رسالة قصيرة ثابتة إلى رقمك المسجّل في وَثْب، وتُحسب من رصيد HotSMS."
    const val CONNECT_TITLE = "ربط الويب هوك؟"
    const val CONNECT_MESSAGE = "يحفظ الخادم عنوان تقارير التسليم عند HotSMS ويطلب تقريرًا تجريبيًا. لا يمر المفتاح بالتطبيق."

    const val PREVIEW_TITLE = "معاينة بدون إرسال"
    const val PREVIEW_INTRO = "تسأل HotSMS عن عدد الأجزاء والتكلفة دون إرسال. الرسالة العربية الواحدة ٧٠ حرفًا."
    /** One Arabic SMS. */
    const val ONE_SMS = 70

    /** The colour of a sending state, of a delivery report, of the webhook's state (iOS SmsLabels). */
    fun stateTone(state: String): FundTone = when (state) {
        "SENT" -> FundTone.PRIMARY
        "FAILED", "FILTERED" -> FundTone.ERROR
        "UNKNOWN" -> FundTone.AMBER
        else -> FundTone.MUTED
    }

    fun deliveryTone(status: String): FundTone = when (status) {
        "DELIVERED" -> FundTone.PRIMARY
        "UNDELIVERED", "EXPIRED", "REJECTED" -> FundTone.ERROR
        else -> FundTone.AMBER
    }

    fun webhookTone(state: String): FundTone = when (state) {
        "active" -> FundTone.PRIMARY
        "paused", "disabled" -> FundTone.ERROR
        else -> FundTone.AMBER
    }

    // ── the credits card ──

    fun credits(s: SmsSummary) = if (s.account.credits.isEmpty()) "—" else s.account.credits.toArabicNumerals()

    fun lowCreditLine(s: SmsSummary) = "أقل من ${s.lowCreditThreshold.toArabic()}: اشحن الرصيد من بوابة HotSMS."

    fun senderLine(s: SmsSummary) = "المرسل: ${s.sender}"

    fun remindersLine(s: SmsSummary) =
        if (s.wageReminders) "تذكيرات الأجور بالرسائل النصية: تعمل" else "تذكيرات الأجور بالرسائل النصية: متوقفة"

    /** The phone codes have reached a cap (the line is then in red). */
    fun codesFull(c: SmsPhoneCodes) = c.last24h >= c.dailyCap || c.lastHour >= c.hourlyCap

    fun codesLine(c: SmsPhoneCodes) =
        "رموز التحقق آخر ٢٤ ساعة: ${c.last24h.toArabic()} من ${c.dailyCap.toArabic()}، وآخر ساعة: ${c.lastHour.toArabic()} من ${c.hourlyCap.toArabic()}"

    // ── «آخر ٧ أيام» ──

    fun shownCounts(counts: List<SmsCount>) = counts.filter { it.count > 0 }

    fun countBadge(c: SmsCount) = "${c.display}: ${c.count.toArabic()}"

    /** «لا رسائل.» when no state was counted. */
    fun noneIn7Days(s: SmsSummary) = s.last7Days.states.all { it.count == 0 }

    // ── a message ──

    /** «لا تقرير تسليم بعد»: a sent message with no delivery report yet (one with a report shows it as a badge). */
    fun showsNoReport(m: SmsMessageInfo) = m.deliveryStatus.isEmpty() && m.state == "SENT"

    fun resendTitle(m: SmsMessageInfo) = if (m.state == "UNKNOWN") "قد تصل الرسالة مرتين" else "إعادة الإرسال؟"

    fun resendButton(m: SmsMessageInfo) = if (m.state == "UNKNOWN") "أعد الإرسال رغم ذلك" else "إعادة الإرسال"

    fun resendMessage(m: SmsMessageInfo) =
        if (m.state == "UNKNOWN") "لا نعرف إن وصلت هذه الرسالة: ربما وصلت. إن أعدت إرسالها قد تصل مرتين، وتُحسب من الرصيد."
        else "تُرسل رسالة جديدة بالنص نفسه إلى الرقم نفسه، وتُحسب من الرصيد."

    /** UNKNOWN is resent only once the admin confirmed it may arrive twice. */
    fun confirmUnknown(m: SmsMessageInfo) = m.state == "UNKNOWN"

    /** The snackbar after a resend: sent, or why not. */
    fun resentMessage(new: SmsMessageInfo) =
        if (new.state == "SENT") "أُعيد الإرسال" else new.lastError.ifEmpty { new.stateDisplay }

    // ── «معاينة بدون إرسال» ──

    /** As the SMS counts it (UTF-16): every mark (fatha, shadda, sukun) is a character. */
    fun length(text: String) = text.length

    fun lengthLine(text: String) = "${length(text).toArabic()} حرفًا"

    /** HotSMS's value as iOS LooseValue shows it: a whole number in Arabic digits, a yes/no, a text, or «—». */
    fun loose(value: JsonElement?): String {
        if (value == null || value.isJsonNull || !value.isJsonPrimitive) return "—"
        val p = value.asJsonPrimitive
        return when {
            p.isBoolean -> if (p.asBoolean) "نعم" else "لا"
            p.isNumber -> {
                val n = runCatching { BigDecimal(p.asString) }.getOrNull() ?: return p.asString
                val whole = runCatching { n.longValueExact() }.getOrNull()
                whole?.toArabic() ?: n.toDouble().toString()
            }
            else -> p.asString
        }
    }
}
