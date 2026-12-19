package com.yawmiyati.app

import com.google.gson.reflect.TypeToken
import com.yawmiyati.app.data.api.AnnouncementPreview
import com.yawmiyati.app.data.api.AnnouncementRecord
import com.yawmiyati.app.data.api.AnnouncementRequest
import com.yawmiyati.app.data.api.AnnouncementSent
import com.yawmiyati.app.data.api.DecodingException
import com.yawmiyati.app.data.api.TolerantJson
import com.yawmiyati.app.viewmodels.AdminJobLabels
import com.yawmiyati.app.viewmodels.AdminTool
import com.yawmiyati.app.viewmodels.AdminWorkerLabels
import com.yawmiyati.app.viewmodels.AnnouncementAudience
import com.yawmiyati.app.viewmodels.AnnouncementRules
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/** «أدوات الإدارة» (the rows, in the iOS order) and «إرسال إشعار» (its rules and the server's JSON). */
class AdminToolsTest {
    private val gson = TolerantJson.gson

    @Test fun `the hub lists every iOS row, in order, with its subtitle`() {
        assertEquals(
            listOf("المؤسسات والبرامج", "صندوق وَثْب", "القطاعات", "أخطاء قراءة الردود", "الرصيد المحجوز", "الاعتراضات",
                "المطابقة الأسبوعية", "مشاكل دفعات الدعم", "إرسال إشعار", "الرسائل النصية", "البلاغات", "حسابي"),
            AdminTool.entries.map { it.title }
        )
        assertEquals("نزاعات الأجور، والأجور المتأخرة", AdminTool.DISPUTES.subtitle)
        assertEquals("إشعار على جوالات المختبرين أو العمال أو المنشآت", AdminTool.ANNOUNCEMENT.subtitle)
        assertEquals("قطاعات فرص العمل: إضافة وتعديل وإيقاف", AdminTool.CATEGORIES.subtitle)
        assertEquals("الرصيد وتقارير التسليم، ورسالة تجريبية", AdminTool.SMS.subtitle)
        assertEquals("دفعات قالت المنشأة إنها لم تستلمها، وإغلاق بلاغاتها", AdminTool.SUPPORT_PAYMENT_ISSUES.subtitle)
    }

    @Test fun `the admin's words on a job and a worker`() {
        val job = gson.fromJson(
            """{"id": "j1", "title": "تحميل", "description": "", "business_name": "مخبز",
                "business_verification_status": "APPROVED", "location_city": "غزة", "location_address": "",
                "work_date": "2026-12-18", "start_time": "08:00:00", "end_time": "14:00:00", "num_workers_needed": 2,
                "required_skills": "", "wage_amount": 5000, "wage_currency": "ILS", "wage_basis": "DAILY",
                "wage_display": "٥٠ ₪", "payment_method": "JAWWAL_PAY", "attendance_requirements": "",
                "cancellation_policy": "", "additional_conditions": "", "status": "PUBLISHED", "is_funded": false,
                "published_at": null, "version": 1, "created_at": "2026-12-17T08:00:00+00:00",
                "support": {"supported": true, "text": "يدفعه وَثْب"}}""",
            com.yawmiyati.app.data.api.JobListingResponse::class.java
        )
        assertEquals("يدفعه وَثْب كاملًا من الرصيد المحجوز", AdminJobLabels.payment(job))
        assertEquals("عبر Jawwal Pay يوم العمل نفسه", AdminJobLabels.payment(job.copy(support = null)))
        assertEquals("تم توثيق العامل", AdminWorkerLabels.actionDone("verify"))
        assertEquals("تم إيقاف العامل", AdminWorkerLabels.actionDone("suspend"))
    }

    @Test fun `numbers typed in any digits and separators`() {
        val typed = "0599123456\n٠٥٩٩١١١٢٢٢، 0599333444 ,0599555666;"
        assertEquals(listOf("0599123456", "0599111222", "0599333444", "0599555666"),
            AnnouncementRules.phones(AnnouncementAudience.PHONES, typed))
        assertEquals(emptyList<String>(), AnnouncementRules.phones(AnnouncementAudience.WORKERS, typed))
        assertEquals(emptyList<String>(), AnnouncementRules.phones(AnnouncementAudience.PHONES, " \n ، "))
    }

    @Test fun `who receives it, the confirmation and the result`() {
        assertEquals("…", AnnouncementRules.recipientsText(null))
        assertEquals("شخص واحد", AnnouncementRules.recipientsText(1))
        assertEquals("١٢ شخص", AnnouncementRules.recipientsText(12))
        assertEquals("سيصل «نسخة جديدة» إلى ١٢ شخص (كل العمال). لا يمكن التراجع بعد الإرسال.",
            AnnouncementRules.confirmMessage(" نسخة جديدة ", 12, AnnouncementAudience.WORKERS))
        assertEquals("أُرسل الإشعار إلى شخص واحد", AnnouncementRules.sentMessage(1))
        assertEquals("أُرسل الإشعار إلى ٣ شخص", AnnouncementRules.sentMessage(3))
        assertEquals("٨٠/٨٠", AnnouncementRules.counter(80, AnnouncementRules.TITLE_LIMIT))
        assertEquals("حسابات الاختبار", AnnouncementAudience.label("TESTERS"))
        assertEquals("OTHER", AnnouncementAudience.label("OTHER"))
    }

    @Test fun `sending needs a title, a text and at least one recipient`() {
        assertTrue(AnnouncementRules.canSend("ع", "ن", 2, sending = false))
        assertFalse(AnnouncementRules.canSend(" ", "ن", 2, sending = false))
        assertFalse(AnnouncementRules.canSend("ع", "", 2, sending = false))
        assertFalse(AnnouncementRules.canSend("ع", "ن", 0, sending = false))
        assertFalse(AnnouncementRules.canSend("ع", "ن", null, sending = false))  // count still loading
        assertFalse(AnnouncementRules.canSend("ع", "ن", 2, sending = true))
    }

    @Test fun `the request has the server's keys`() {
        val json = gson.toJson(AnnouncementRequest("ع", "ن", "PHONES", listOf("0599123456"), preview = true))
        assertEquals("""{"title":"ع","body":"ن","audience":"PHONES","phones":["0599123456"],"preview":true}""", json)
    }

    @Test fun `the server's answers decode`() {
        // GET admin/announcements/ (notifications/announcements.py): sent_at is the audit event's timestamp.
        val history: List<AnnouncementRecord> = gson.fromJson(
            """[{"id": "17", "sent_at": "2026-12-18T09:30:00.123456+02:00", "title": "نسخة جديدة",
                "body": "حدّثوا التطبيق", "audience": "TESTERS", "recipients": 4},
               {"id": "16", "sent_at": "2026-12-17T09:30:00+02:00", "title": "", "audience": "PHONES", "recipients": 1}]""",
            object : TypeToken<List<AnnouncementRecord>>() {}.type
        )
        assertEquals("17", history[0].id)
        assertEquals(4, history[0].recipients)
        assertEquals("", history[1].body)  // absent: only shown
        val preview = gson.fromJson("""{"recipients": 2, "unknown_phones": ["0590000000"]}""", AnnouncementPreview::class.java)
        assertEquals(2, preview.recipients)
        assertEquals(listOf("0590000000"), preview.unknownPhones)
        val sent = gson.fromJson("""{"sent": 3, "unknown_phones": []}""", AnnouncementSent::class.java)
        assertEquals(3, sent.sent)
    }

    @Test fun `a count never defaults to zero`() {
        try {
            gson.fromJson("""{"unknown_phones": []}""", AnnouncementPreview::class.java)
            fail("read")
        } catch (e: DecodingException) {
            assertTrue(e.path, e.path.contains("\$.recipients"))
        }
    }
}
