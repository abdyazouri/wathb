package com.yawmiyati.app

import com.google.gson.reflect.TypeToken
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.admin.SupportPaymentIssueRules
import com.yawmiyati.app.data.api.DecodingException
import com.yawmiyati.app.data.api.NotesRequest
import com.yawmiyati.app.data.api.SupportPaymentIssue
import com.yawmiyati.app.data.api.SupportPaymentIssueResolved
import com.yawmiyati.app.data.api.TolerantJson
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import retrofit2.Response

/** «مشاكل دفعات الدعم» (admin): the JSON of backend programmes/api.py and the words of iOS SupportPaymentIssuesView. */
class SupportPaymentIssuesAdminTest {
    private val gson = TolerantJson.gson

    private val json = """[{"id": "7", "business": "مخبز الأمل", "institution": "جمعية الأمل", "programme": "دعم الأجور",
        "week_number": 2, "week_start": "2026-12-12", "week_end": "2026-12-18", "verified_days": 3, "amount": 7500,
        "amount_display": "75 ₪", "reference": "TRX-9", "status": "NOT_RECEIVED", "status_display": "قلت إنك لم تستلمها",
        "recorded_at": "2026-12-16T08:00:00+00:00", "responded_at": "2026-12-16T16:00:00+00:00", "resolved_at": null,
        "resolution_notes": ""},
        {"id": "5", "business": "ورشة", "institution": "جمعية", "programme": "", "week_number": 1,
        "week_start": "2026-12-05", "week_end": "2026-12-11", "amount": 2500, "amount_display": "25 ₪", "reference": "",
        "status": "NOT_RECEIVED", "recorded_at": "2026-12-09T08:00:00+00:00", "responded_at": "2026-12-09T10:00:00+00:00",
        "resolved_at": "2026-12-10T09:00:00+00:00", "resolution_notes": "وصلت متأخرة"},
        {"id": "4", "business": "متجر", "institution": "جمعية", "programme": null, "week_number": 1,
        "week_start": "2026-12-05", "week_end": "2026-12-11", "amount": 2500, "amount_display": "25 ₪", "reference": null,
        "status": "NOT_RECEIVED", "recorded_at": "2026-12-09T08:00:00+00:00", "responded_at": null,
        "resolved_at": "2026-12-12T09:00:00.123456+00:00", "resolution_notes": "حُوّلت ثانية"}]"""

    private fun read(text: String): List<SupportPaymentIssue> =
        gson.fromJson(text, object : TypeToken<List<SupportPaymentIssue>>() {}.type)

    @Test fun `the list decodes as the server writes it`() {
        val rows = read(json)
        assertEquals(listOf("7", "5", "4"), rows.map { it.id })
        assertEquals(7500L, rows[0].amount)
        assertTrue(rows[0].isOpen)
        assertEquals("وصلت متأخرة", rows[1].resolutionNotes)
        assertNull(rows[2].programme)
        assertEquals(emptyList<SupportPaymentIssue>(), read("[]"))
    }

    @Test fun `a missing amount is an error, never zero`() {
        try {
            read("""[{"id": "1", "business": "م", "institution": "ج", "week_number": 1, "week_start": "2026-12-05",
                "week_end": "2026-12-11", "amount_display": "25 ₪", "recorded_at": "2026-12-09T08:00:00+00:00"}]""")
            fail("read without amount")
        } catch (e: DecodingException) {
            assertTrue(e.path, e.path.contains("amount"))
        }
    }

    @Test fun `open reports first, then the latest closed`() {
        // The server may send the closed ones first (PostgreSQL sorts nulls last): the open one still leads.
        val (open, resolved) = SupportPaymentIssueRules.grouped(read(json).reversed())
        assertEquals(listOf("7"), open.map { it.id })
        assertEquals(listOf("4", "5"), resolved.map { it.id })
    }

    @Test fun `closing moves the row to the closed group, the payment unchanged`() {
        val after = SupportPaymentIssueRules.resolving(read(json), "7", "2026-12-18T09:00:00+00:00", " تواصلنا ")
        val (open, resolved) = SupportPaymentIssueRules.grouped(after)
        assertTrue(open.isEmpty())
        assertEquals(listOf("7", "4", "5"), resolved.map { it.id })
        assertEquals("تواصلنا", resolved[0].resolutionNotes)
        assertEquals(7500L, resolved[0].amount)
        assertEquals("TRX-9", resolved[0].reference)
    }

    @Test fun `the card's lines, as on iPhone`() {
        val (open, closed, noProgramme) = read(json)
        assertEquals("دعم الأجور · جمعية الأمل", SupportPaymentIssueRules.programmeLine(open))
        assertEquals("جمعية", SupportPaymentIssueRules.programmeLine(closed))
        assertEquals("جمعية", SupportPaymentIssueRules.programmeLine(noProgramme))
        assertEquals("٧٥ ₪", SupportPaymentIssueRules.amount(open))
        assertEquals("الأسبوع ٢ · ١٢ ديسمبر ٢٠٢٦ – ١٨ ديسمبر ٢٠٢٦", SupportPaymentIssueRules.weekLine(open))
        assertEquals("رقم المرجع: TRX-9", SupportPaymentIssueRules.referenceLine(open))
        assertNull(SupportPaymentIssueRules.referenceLine(closed))
        assertNull(SupportPaymentIssueRules.referenceLine(noProgramme))
        assertEquals("أبلغت المنشأة: ١٦ ديسمبر ٢٠٢٦، ٦:٠٠ مساءً", SupportPaymentIssueRules.reportedLine(open))
        assertEquals("أبلغت المنشأة: ٩ ديسمبر ٢٠٢٦، ١٠:٠٠ صباحًا", SupportPaymentIssueRules.reportedLine(noProgramme))
        assertEquals("أُغلق: ١٠ ديسمبر ٢٠٢٦، ١١:٠٠ صباحًا", SupportPaymentIssueRules.closedLine(closed))
        assertEquals("ملاحظة الإغلاق: وصلت متأخرة", SupportPaymentIssueRules.notesLine(closed))
        assertNull(SupportPaymentIssueRules.notesLine(open))
        assertEquals(listOf("مفتوح", "أُغلق"), listOf(SupportPaymentIssueRules.badge(open), SupportPaymentIssueRules.badge(closed)))
        assertEquals("مخبز الأمل — ٧٥ ₪", SupportPaymentIssueRules.confirmSubtitle(open))
        assertTrue(SupportPaymentIssueRules.CONFIRM_MESSAGE.contains("ولا يغيّر سجل الدفعة"))
    }

    @Test fun `closing sends the notes trimmed to the report's id`() = runBlocking {
        val asked = mutableListOf<Pair<Any?, Any?>>()
        val api = fakeToolsApi { method, args ->
            assertEquals("resolveSupportPaymentIssue", method)
            asked += args[0] to args[1]
            Response.success(SupportPaymentIssueResolved("7", "2026-12-18T09:00:00+00:00"))
        }
        val r = AdminToolsRepository(api).resolveSupportPaymentIssue("7", "  تواصلنا مع الطرفين ")
        assertTrue(r is AdminResult.Success)
        assertEquals("7" to NotesRequest("تواصلنا مع الطرفين"), asked.single())
        assertEquals("""{"notes":"تواصلنا مع الطرفين"}""", gson.toJson(NotesRequest("تواصلنا مع الطرفين")))
    }
}
