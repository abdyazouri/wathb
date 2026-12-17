package com.yawmiyati.app

import com.google.gson.Gson
import com.yawmiyati.app.data.api.ReserveSummaryResponse
import com.yawmiyati.app.data.api.WageObligationResponse
import com.yawmiyati.app.data.programmes.ReserveFormat
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** «الرصيد المحجوز»: the server's JSON, when the screen shows, the request with netting, and the times in Gaza. */
class ReserveTest {
    private val gson = Gson()

    private fun m(a: Long) = """{"amount": $a, "display": "${a / 100} ₪"}"""

    private fun seat(status: String, requested: Long) = """
        {"id": 4, "week_id": 2, "programme": {"id": 1, "name": "ب"}, "first_day": "2026-12-19",
         "last_day": "2026-12-24", "work_days": 6, "capacity": 2, "share": ${m(36000)},
         "requested": ${m(requested)}, "committed": ${m(0)}, "used": ${m(0)}, "status": "$status",
         "status_display": "بانتظار التحويل", "deadline": "2026-12-16T16:00:00+00:00",
         "week_status": "REQUESTED", "replacement": false}
    """

    private fun summary(show: Boolean, free: Long, seats: List<String>) = gson.fromJson("""
        {"enabled": $show, "show": $show, "merchant": {"wallet": "0599000777", "provider": "JAWWAL_PAY"},
         "texts": {"refund_note": "خلال ٣ أيام", "empty": "لا رصيد"}, "accounts": [
          {"id": 1, "programme": {"id": 1, "name": "ب"}, "business": {"id": 9, "name": "م"},
           "free": ${m(free)}, "committed": ${m(0)}, "held": ${m(0)}, "total": ${m(free)},
           "seats": [${seats.joinToString(",")}], "refunds": [], "entries": [],
           "refund_confirm": "يعيد وَثْب ${free / 100} ₪ خلال ٣ أيام."}]}
    """.trimIndent(), ReserveSummaryResponse::class.java)

    @Test fun `the request decodes with netting`() {
        val s = summary(true, 10_000, listOf(seat("INVITED", 26_000)))
        val open = ReserveFormat.openSeat(s.accounts[0])!!
        assertEquals(26_000L, ReserveFormat.stillToPay(open))  // share 360 ₪ − 100 ₪ free
        assertEquals("0599000777", s.merchant.wallet)
        assertTrue(ReserveFormat.visible(s))
    }

    @Test fun `the server decides the screen and its sentences`() {
        assertFalse(ReserveFormat.visible(summary(false, 0, emptyList())))  // hidden until the server says so
        val on = summary(true, 500, emptyList())
        assertTrue(ReserveFormat.visible(on))
        assertEquals("خلال ٣ أيام", on.text("refund_note"))
        assertEquals("", on.text("missing"))
        assertEquals("يعيد وَثْب 5 ₪ خلال ٣ أيام.", on.accounts[0].refundConfirm)
        assertNull(ReserveFormat.openSeat(summary(true, 0, listOf(seat("FUNDED", 0))).accounts[0]))
    }

    @Test fun `a wage paid by Wathb and an older server`() {
        val base = """"id": "w-1", "assignment": "a-1", "worker_phone": "+970599111222", "job_title": "ف",
            "amount": 5000, "currency": "ILS", "amount_display": "50 ₪", "due_date": "2026-12-19", "status": "DUE",
            "created_at": "2026-12-19T12:00:00Z", "declarations": []"""
        val wathb = gson.fromJson("{$base, \"paid_by_wathb\": true, \"payer_note\": \"يدفعه وَثْب\"}",
            WageObligationResponse::class.java)
        assertEquals(true, wathb.paidByWathb)
        assertEquals("يدفعه وَثْب", wathb.payerNote)
        assertNull(gson.fromJson("{$base}", WageObligationResponse::class.java).paidByWathb)
    }

    @Test fun `times in Gaza and amounts as typed`() {
        // 16:00 UTC on 16 December is 18:00 in Gaza (UTC+2 in winter).
        assertEquals("١٦ ديسمبر ٢٠٢٦، ٦:٠٠ مساءً", ReserveFormat.moment("2026-12-16T16:00:00+00:00"))
        assertEquals("260", ReserveFormat.plain(26_000))
        assertEquals("260.50", ReserveFormat.plain(26_050))
        assertEquals(26_050L, ReserveFormat.agorot("٢٦٠٫٥"))
        assertEquals(26_000L, ReserveFormat.agorot("260"))
        assertNull(ReserveFormat.agorot("abc"))
    }
}
