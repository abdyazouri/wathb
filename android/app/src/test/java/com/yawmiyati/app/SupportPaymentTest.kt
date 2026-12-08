package com.yawmiyati.app

import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import com.yawmiyati.app.data.api.SupportPaymentResponse
import com.yawmiyati.app.data.programmes.SupportPaymentFormat
import com.yawmiyati.app.ui.utils.formatArabicDayRange
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** «دفعات الدعم»: the server's JSON and the text on each card. */
class SupportPaymentTest {
    private val gson = Gson()

    private val listJson = """
        [
          {"id": "12", "institution": "جمعية الأمل", "programme": "دعم التشغيل", "week_number": 3,
           "week_start": "2026-12-05", "week_end": "2026-12-11", "verified_days": 4, "amount": 8000,
           "amount_display": "٨٠ ₪", "reference": "TRX-55", "status": "PENDING",
           "status_display": "بانتظار تأكيدك", "recorded_at": "2026-12-12T09:30:00Z", "responded_at": null},
          {"id": "13", "institution": "جمعية الأمل", "programme": "دعم التشغيل", "week_number": 4,
           "week_start": "2026-11-28", "week_end": "2026-12-04", "verified_days": 5, "amount": 10050,
           "amount_display": "١٠٠٫٥ ₪", "reference": "TRX-56", "status": "CONFIRMED",
           "status_display": "أكّدت الاستلام", "recorded_at": "2026-12-05T08:00:00Z",
           "responded_at": "2026-12-05T10:00:00Z"}
        ]
    """.trimIndent()

    private fun parseList(json: String = listJson): List<SupportPaymentResponse> =
        gson.fromJson(json, object : TypeToken<List<SupportPaymentResponse>>() {}.type)

    @Test
    fun `list parses every field with snake_case names`() {
        val list = parseList()
        assertEquals(2, list.size)
        val p = list[0]
        assertEquals("12", p.id)
        assertEquals("جمعية الأمل", p.institution)
        assertEquals("دعم التشغيل", p.programme)
        assertEquals(3, p.weekNumber)
        assertEquals("2026-12-05", p.weekStart)
        assertEquals("2026-12-11", p.weekEnd)
        assertEquals(4, p.verifiedDays)
        assertEquals(8000L, p.amount)
        assertEquals("٨٠ ₪", p.amountDisplay)
        assertEquals("TRX-55", p.reference)
        assertEquals("PENDING", p.status)
        assertEquals("بانتظار تأكيدك", p.statusDisplay)
        assertEquals("2026-12-12T09:30:00Z", p.recordedAt)
        assertNull(p.respondedAt)
        assertTrue(p.isPending)

        assertEquals("CONFIRMED", list[1].status)
        assertEquals("2026-12-05T10:00:00Z", list[1].respondedAt)
        assertFalse(list[1].isPending)
    }

    @Test
    fun `confirm response parses as one updated payment`() {
        val json = """{"id": "12", "institution": "جمعية الأمل", "programme": "x", "week_number": 3,
            "week_start": "2026-12-05", "week_end": "2026-12-11", "verified_days": 4, "amount": 8000,
            "amount_display": "٨٠ ₪", "reference": "TRX-55", "status": "NOT_RECEIVED",
            "status_display": "قلت إنك لم تستلمها", "recorded_at": "2026-12-12T09:30:00Z",
            "responded_at": "2026-12-12T11:00:00Z"}"""
        val p = gson.fromJson(json, SupportPaymentResponse::class.java)
        assertEquals("NOT_RECEIVED", p.status)
        assertEquals("قلت إنك لم تستلمها", SupportPaymentFormat.status(p))
        assertFalse(p.isPending)
    }

    @Test
    fun `empty list parses as empty`() {
        assertTrue(parseList("[]").isEmpty())
    }

    @Test
    fun `week line uses Eastern Arabic digits and the month once within a month`() {
        val p = parseList()[0]
        assertEquals("الأسبوع ٣ · ٥ – ١١ ديسمبر", SupportPaymentFormat.weekLine(p))
    }

    @Test
    fun `week line names both months when the week crosses months`() {
        val p = parseList()[1]
        assertEquals("الأسبوع ٤ · ٢٨ نوفمبر – ٤ ديسمبر", SupportPaymentFormat.weekLine(p))
        assertEquals("٢٨ ديسمبر ٢٠٢٦ – ٣ يناير ٢٠٢٧", formatArabicDayRange("2026-12-28", "2027-01-03"))
    }

    @Test
    fun `amount, reference and status come from the server with fallbacks`() {
        val p = parseList()[0]
        assertEquals("٨٠ ₪", SupportPaymentFormat.amount(p))
        assertEquals("رقم المرجع: TRX-55", SupportPaymentFormat.reference(p))
        assertEquals("بانتظار تأكيدك", SupportPaymentFormat.status(p))

        val bare = p.copy(amountDisplay = null, reference = "", statusDisplay = null, status = "CONFIRMED", amount = 10050)
        assertEquals("١٠٠.٥٠ ₪", SupportPaymentFormat.amount(bare))
        assertNull(SupportPaymentFormat.reference(bare))
        assertEquals("أكّدت الاستلام", SupportPaymentFormat.status(bare))
        assertEquals("٨٠ ₪", SupportPaymentFormat.amount(bare.copy(amount = 8000)))
    }
}
