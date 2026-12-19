package com.yawmiyati.app

import com.yawmiyati.app.data.admin.ReserveAdmin
import com.yawmiyati.app.data.api.ReferenceFeeRequest
import com.yawmiyati.app.data.api.ReservePayout
import com.yawmiyati.app.data.api.TolerantJson
import com.yawmiyati.app.data.payments.ServerLinks
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

/**
 * «الأجور المستحقة» with Jawwal Pay's transfer code (backend wages/payments/collect.py, action "jawwal_ussd"): by
 * business, a dial button per worker, the workers of a business one after another, and never a dial on the demo.
 */
class PayoutDialTest {
    private val gson = TolerantJson.gson

    private fun dial(code: String, demo: Boolean = false) =
        """{"key": "jawwal_ussd", "label": "حوّل عبر Jawwal Pay", "style": "primary", "confirm": "اطلب هذا الرمز",
           "url": ${if (demo) "null" else "\"tel:" + code.replace("#", "%23") + "\""}, "code": "$code",
           "note": ${if (demo) "\"الخدمة التجريبية: لا يُفتح الاتصال\"" else "null"}}"""

    private fun payout(id: Int, business: Int, status: String = "QUEUED", actions: String = "[]") = gson.fromJson(
        """{"id": $id, "status": "$status", "status_display": "س", "short_reason": "", "work_date": "2026-12-19",
            "programme": {"id": 1, "name": "ب"}, "business": {"id": $business, "name": "منشأة $business"},
            "worker": {"id": "$id", "name": "عامل $id"}, "wage": {"amount": 5000, "display": "50 ₪"},
            "business_share": {"amount": 3000, "display": "30 ₪"}, "support_share": {"amount": 2000, "display": "20 ₪"},
            "payee_wallet": "+97059911100$id", "payee_provider": "JAWWAL_PAY", "payee_provider_name": "Jawwal Pay",
            "due_at": "2026-12-19T16:00:00+00:00", "overdue": false, "actions": $actions, "wage_status": "DUE",
            "transfers": []}""", ReservePayout::class.java)

    private fun code(id: Int) = "*268*1*059911100$id*50#"
    private fun dialable(id: Int, business: Int) = payout(id, business, actions = "[${dial(code(id))}]")

    @Test fun `the dial action is drawn apart from the provider buttons`() {
        val p = dialable(1, 9)
        val action = ReserveAdmin.dialAction(p)!!
        assertEquals(code(1), action.code)
        assertEquals(ServerLinks.Target(ServerLinks.Kind.DIAL, "tel:*268*1*0599111001*50%23"), ServerLinks.target(action.url))
        assertEquals(emptyList<Any>(), ReserveAdmin.providerActions(p))  // never posted as a provider action
        assertNull(ReserveAdmin.dialAction(payout(2, 9)))
    }

    @Test fun `the demo sends the code as text and no url, so nothing can open the dialer`() {
        val action = ReserveAdmin.dialAction(payout(1, 9, actions = "[${dial(code(1), demo = true)}]"))!!
        assertEquals(code(1), action.code)
        assertNull(ServerLinks.target(action.url))
        assertEquals("الخدمة التجريبية: لا يُفتح الاتصال", action.note)
    }

    @Test fun `grouped by business in the server's order`() {
        val rows = listOf(dialable(1, 9), dialable(2, 4), payout(3, 9), dialable(4, 9))
        val groups = ReserveAdmin.groups(rows)
        assertEquals(listOf(9, 4), groups.map { it.business.id })
        assertEquals(listOf(1, 3, 4), groups[0].rows.map { it.id })
        assertEquals(listOf(1, 4), ReserveAdmin.dialQueue(groups[0]))  // only those the server sends a code for
        assertEquals("حوّل لعمّالها واحدًا بعد الآخر (٢)", ReserveAdmin.queueButton(2))
        assertEquals("العامل ١ من ٢", ReserveAdmin.queueProgress(0, 2))
    }

    @Test fun `the next one waits, and one recorded meanwhile is passed over`() {
        val queue = listOf(1, 4, 6)
        val rows = listOf(dialable(1, 9), payout(4, 9, status = "SENT"), dialable(6, 9))
        assertEquals(0, ReserveAdmin.nextInQueue(queue, 0, rows))
        assertEquals(2, ReserveAdmin.nextInQueue(queue, 1, rows))  // 4 was recorded: straight to 6
        assertEquals(3, ReserveAdmin.nextInQueue(queue, 3, rows))  // the end
    }

    @Test fun `a transfer by code is recorded with via, and the number may be left out`() {
        val body = gson.toJson(ReferenceFeeRequest("", 0, ReserveAdmin.USSD_VIA))
        assertEquals("""{"reference":"","fee":0,"via":"jawwal_ussd"}""", body)
        assertFalse(gson.toJson(ReferenceFeeRequest("TRX-1", 0)).contains("via"))  // the other transfers as before
    }
}
