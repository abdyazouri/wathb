package com.yawmiyati.app

import com.google.gson.JsonParser
import com.google.gson.reflect.TypeToken
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.admin.FundTone
import com.yawmiyati.app.data.admin.SmsRules
import com.yawmiyati.app.data.api.DecodingException
import com.yawmiyati.app.data.api.SmsConnectResult
import com.yawmiyati.app.data.api.SmsMessageInfo
import com.yawmiyati.app.data.api.SmsPreview
import com.yawmiyati.app.data.api.SmsResendRequest
import com.yawmiyati.app.data.api.SmsSummary
import com.yawmiyati.app.data.api.SmsTestResult
import com.yawmiyati.app.data.api.TolerantJson
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import retrofit2.Response

/** «الرسائل النصية» (admin): the JSON of backend sms/admin_api.py and the rules of iOS SmsView.swift / API+Sms.swift. */
class SmsAdminTest {
    private val gson = TolerantJson.gson

    private fun summary(phoneCodes: String? = """{"last_hour": 2, "last_24h": 40, "hourly_cap": 30, "daily_cap": 40}""",
                        credits: String = "\"152.5\"", creditsLow: Boolean = false) = """{
        "enabled": true, "problem": "", "configured": true, "sender": "Wathb", "wage_reminders": false,
        "low_credit_threshold": 200, "can_connect_webhook": false,
        ${if (phoneCodes != null) "\"phone_codes\": $phoneCodes," else ""}
        "account": {"credits": $credits, "credits_low": $creditsLow, "webhook_state": "paused",
                    "webhook_display": "متوقف مؤقتًا", "checked_at": null, "error": ""},
        "last_7_days": {
          "states": [{"state": "QUEUED", "display": "في الانتظار", "count": 0},
                     {"state": "SENT", "display": "أُرسلت", "count": 12},
                     {"state": "FAILED", "display": "تعذّر الإرسال", "count": 1}],
          "deliveries": [{"status": "DELIVERED", "display": "وصلت", "count": 9},
                         {"status": "EXPIRED", "display": "انتهت صلاحيتها", "count": 0}]}}"""

    private val messageJson = """{"id": 31, "phone": "+97059***4567", "purpose": "WAGE_REMINDER",
        "purpose_display": "تذكير بالأجر", "state": "UNKNOWN", "state_display": "غير مؤكدة", "delivery_status": "",
        "delivery_display": "", "attempts": 2, "last_error": "لم تردّ HotSMS.", "provider_code": "", "total_cost": null,
        "created_at": "2026-12-18T09:30:00+00:00", "sent_at": null, "delivery_reported_at": null,
        "can_resend": true, "resend_of": null}"""

    private fun read(json: String): SmsSummary = gson.fromJson(json, SmsSummary::class.java)

    @Test fun `the summary decodes, with phone codes or without them`() {
        val s = read(summary())
        assertTrue(s.enabled && s.configured)
        assertFalse(s.canConnectWebhook)
        assertEquals(200, s.lowCreditThreshold)
        assertEquals("paused", s.account.webhookState)
        assertNull(s.account.checkedAt)
        assertEquals(40, s.phoneCodes?.last24h)
        assertEquals(3, s.last7Days.states.size)
        assertNull(s.last7Days.deliveries[0].state)
        assertEquals("DELIVERED", s.last7Days.deliveries[0].status)
        assertNull(read(summary(phoneCodes = null)).phoneCodes)  // a server before it
    }

    @Test fun `a missing flag is an error, never a default`() {
        try {
            read(summary().replace("\"credits_low\": false,", ""))
            fail("read without credits_low")
        } catch (e: DecodingException) {
            assertTrue(e.path, e.path.contains("credits_low"))
        }
    }

    @Test fun `the credits card`() {
        val s = read(summary())
        assertEquals("١٥٢.٥", SmsRules.credits(s))
        assertEquals("—", SmsRules.credits(read(summary(credits = "\"\""))))
        assertEquals("أقل من ٢٠٠: اشحن الرصيد من بوابة HotSMS.", SmsRules.lowCreditLine(s))
        assertEquals("المرسل: Wathb", SmsRules.senderLine(s))
        assertEquals("تذكيرات الأجور بالرسائل النصية: متوقفة", SmsRules.remindersLine(s))
        val codes = s.phoneCodes!!
        assertTrue(SmsRules.codesFull(codes))  // 40 of 40 today
        assertFalse(SmsRules.codesFull(codes.copy(last24h = 39)))
        assertTrue(SmsRules.codesFull(codes.copy(last24h = 1, lastHour = 30)))
        assertEquals("رموز التحقق آخر ٢٤ ساعة: ٤٠ من ٤٠، وآخر ساعة: ٢ من ٣٠", SmsRules.codesLine(codes))
    }

    @Test fun `the counts of the last 7 days`() {
        val s = read(summary())
        assertEquals(listOf("أُرسلت: ١٢", "تعذّر الإرسال: ١"), SmsRules.shownCounts(s.last7Days.states).map(SmsRules::countBadge))
        assertEquals(listOf("وصلت: ٩"), SmsRules.shownCounts(s.last7Days.deliveries).map(SmsRules::countBadge))
        assertFalse(SmsRules.noneIn7Days(s))
        val none = read(summary().replace("\"count\": 12", "\"count\": 0").replace("\"count\": 1}", "\"count\": 0}"))
        assertTrue(SmsRules.noneIn7Days(none))
    }

    @Test fun `the colours of states, reports and the webhook`() {
        assertEquals(FundTone.PRIMARY, SmsRules.stateTone("SENT"))
        assertEquals(FundTone.ERROR, SmsRules.stateTone("FILTERED"))
        assertEquals(FundTone.AMBER, SmsRules.stateTone("UNKNOWN"))
        assertEquals(FundTone.MUTED, SmsRules.stateTone("QUEUED"))
        assertEquals(FundTone.ERROR, SmsRules.deliveryTone("REJECTED"))
        assertEquals(FundTone.AMBER, SmsRules.deliveryTone("PENDING"))
        assertEquals(FundTone.PRIMARY, SmsRules.webhookTone("active"))
        assertEquals(FundTone.ERROR, SmsRules.webhookTone("disabled"))
        assertEquals(FundTone.AMBER, SmsRules.webhookTone(""))
    }

    @Test fun `a message, its resend and what it says after`() {
        val list: List<SmsMessageInfo> = gson.fromJson("[$messageJson]", object : TypeToken<List<SmsMessageInfo>>() {}.type)
        val m = list.single()
        assertEquals(true, m.canResend)
        assertNull(m.resendOf)
        assertNull(m.sentAt)
        assertEquals("قد تصل الرسالة مرتين", SmsRules.resendTitle(m))
        assertEquals("أعد الإرسال رغم ذلك", SmsRules.resendButton(m))
        assertTrue(SmsRules.confirmUnknown(m))
        assertFalse(SmsRules.showsNoReport(m))
        val failed = m.copy(state = "FAILED")
        assertEquals("إعادة الإرسال؟", SmsRules.resendTitle(failed))
        assertEquals("إعادة الإرسال", SmsRules.resendButton(failed))
        assertEquals("تُرسل رسالة جديدة بالنص نفسه إلى الرقم نفسه، وتُحسب من الرصيد.", SmsRules.resendMessage(failed))
        assertFalse(SmsRules.confirmUnknown(failed))
        assertTrue(SmsRules.showsNoReport(m.copy(state = "SENT")))
        assertEquals("أُعيد الإرسال", SmsRules.resentMessage(m.copy(state = "SENT")))
        assertEquals("لم تردّ HotSMS.", SmsRules.resentMessage(m))
        assertEquals("غير مؤكدة", SmsRules.resentMessage(m.copy(lastError = "")))
        // An older server without can_resend / resend_of.
        val old = gson.fromJson(messageJson.replace("\"can_resend\": true, \"resend_of\": null", "\"attempts_left\": 0"),
            SmsMessageInfo::class.java)
        assertNull(old.canResend)
        assertEquals("""{"confirm_unknown":true}""", gson.toJson(SmsResendRequest(true)))
    }

    @Test fun `the test, connect and preview answers`() {
        val test = gson.fromJson("""{"ok": false, "message": "حجبت HotSMS الرسالة.", "sms": $messageJson}""",
            SmsTestResult::class.java)
        assertFalse(test.ok)
        assertEquals("حجبت HotSMS الرسالة.", test.message)
        val connect = gson.fromJson("""{"ok": true, "test_ok": true, "message": "رُبط الويب هوك.", "account": {}}""",
            SmsConnectResult::class.java)
        assertTrue(connect.testOk)
        val preview = gson.fromJson("""{"characters": 75, "segments": 2, "cost": "0.12", "can_send": true,
            "routing": null, "raw": {}}""", SmsPreview::class.java)
        assertEquals(75, preview.characters)
        assertEquals("٢", SmsRules.loose(preview.segments))
        assertEquals("0.12", SmsRules.loose(preview.cost))
        assertEquals("نعم", SmsRules.loose(preview.canSend))
        val sparse = gson.fromJson("""{"characters": 3, "segments": null}""", SmsPreview::class.java)
        assertEquals("—", SmsRules.loose(sparse.segments))
        assertEquals("—", SmsRules.loose(sparse.cost))
    }

    @Test fun `HotSMS's loose values`() {
        fun loose(json: String) = SmsRules.loose(JsonParser.parseString(json))
        assertEquals("١٢", loose("12"))
        assertEquals("٣", loose("3.0"))
        assertEquals("0.25", loose("0.25"))
        assertEquals("لا", loose("false"))
        assertEquals("abc", loose("\"abc\""))
        assertEquals("—", loose("{}"))
        assertEquals("—", loose("[1]"))
        assertEquals("—", SmsRules.loose(null))
    }

    @Test fun `the preview counts every mark and warns past one SMS`() {
        assertEquals(4, SmsRules.length("مَرْ"))
        assertEquals("٤ حرفًا", SmsRules.lengthLine("مَرْ"))
        assertEquals(70, SmsRules.ONE_SMS)
    }

    @Test fun `the resend is sent with confirm_unknown for UNKNOWN only`() = runBlocking {
        val sent = mutableListOf<Any?>()
        val repository = AdminToolsRepository(fakeToolsApi { method, args ->
            assertEquals("resendSms", method)
            sent.addAll(args)
            Response.success(gson.fromJson(messageJson, SmsMessageInfo::class.java))
        })
        assertTrue(repository.resendSms(31, confirmUnknown = true) is AdminResult.Success)
        assertEquals(listOf(31, SmsResendRequest(true)), sent)
    }
}
