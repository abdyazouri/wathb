package com.yawmiyati.app

import com.google.gson.Gson
import com.yawmiyati.app.data.api.DailySupportResponse
import com.yawmiyati.app.data.programmes.DailySupportFormat
import org.junit.Assert.assertEquals
import org.junit.Test

/** «دفعات الدعم»: the daily card names who pays («وَثْب يدفع عنكم» or the fund). */
class DailySupportSourceTest {
    private fun day(extra: String) = Gson().fromJson(
        """{"id":"1-2-20261207","date":"2026-12-07","state":"PAID"$extra}""", DailySupportResponse::class.java)

    @Test
    fun `the title the server sends`() {
        assertEquals("دعم يومي من جمعية الأمل، يدفعه وَثْب",
            DailySupportFormat.title(day(""","source_display":"دعم يومي من جمعية الأمل، يدفعه وَثْب"""")))
    }

    @Test
    fun `an older server means the fund`() {
        assertEquals("دعم يومي من صندوق وَثْب", DailySupportFormat.title(day("")))
        assertEquals("دعم يومي من صندوق وَثْب", DailySupportFormat.title(day(""","source_display":""""")))
    }

    @Test
    fun `a closed day`() {
        assertEquals("أُغلقت بلا دعم", DailySupportFormat.state(day("").copy(state = "CLOSED")))
    }
}
