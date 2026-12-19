package com.yawmiyati.app

import com.yawmiyati.app.data.api.PaymentInfoResponse
import com.yawmiyati.app.data.api.TolerantJson
import com.yawmiyati.app.data.payments.ServerLinks
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** The server's payment card on «تحويل الأجر» (backend wages/payments/collect.py), read and opened like the iPhone. */
class ServerCardTest {

    private val info = """{"wage_id": "w1", "mode": "manual", "status": "DUE", "payable": true, "amount": 8500,
        "amount_display": "٨٥ ₪", "job_title": "عمل", "worker_name": "عامل", "worker_wallet": "+970599030002",
        "business_wallet": null, "needs_wallet": false, "attempt": null, "collect": %s}"""

    private val card = """{"title": "حوّل الأجر عبر Jawwal Pay", "status": null, "status_display": null,
        "lines": [{"label": "رمز التحويل", "value": "⁦*268*1*0599030002*85#⁩", "copy": "*268*1*0599030002*85#"},
                  {"label": "رقم محفظة العامل", "value": "0599030002", "copy": "0599030002"},
                  {"label": "المبلغ", "value": "٨٥ ₪", "copy": "85"}],
        "qr": null, "note": "يفتح الزر شاشة الاتصال", "button": {"label": "حوّل عبر Jawwal Pay",
        "url": "tel:*268*1*0599030002*85%23"}, "expires_at": null, "refresh_label": null}"""

    private fun read(collect: String) = TolerantJson.gson.fromJson(info.format(collect), PaymentInfoResponse::class.java)

    @Test fun readsTheCardInTheServersOrder() {
        val c = read(card).collect!!
        assertEquals(listOf("رمز التحويل", "رقم محفظة العامل", "المبلغ"), c.lines.map { it.label })
        assertEquals("*268*1*0599030002*85#", c.lines[0].copy)  // the full code, # and all, for the dialer
        assertEquals("tel:*268*1*0599030002*85%23", c.button!!.url)
        assertNull(c.qr)
    }

    @Test fun noCardFromAnOlderServerOrWhenOff() {
        assertNull(read("null").collect)
        assertNull(TolerantJson.gson.fromJson(info.replace(""", "collect": %s""", ""), PaymentInfoResponse::class.java).collect)
    }

    @Test fun theDemoCardHasNoButtonAndNothingToCopy() {
        val demo = card.replace(""""copy": "*268*1*0599030002*85#"""", """"copy": null""")
            .replace(Regex(""""button": \{[^}]*\}"""), """"button": null""")
        val c = read(demo).collect!!
        assertNull(c.button)
        assertNull(c.lines[0].copy)
    }

    @Test fun aTelLinkOpensTheDialerWithTheCodeWhole() {
        assertEquals(ServerLinks.Target(ServerLinks.Kind.DIAL, "tel:*268*1*0599030002*85%23"),
            ServerLinks.target("tel:*268*1*0599030002*85%23"))
        // A raw # would start a fragment and be dropped: it is escaped before the dialer sees it.
        assertEquals("tel:*268*1*0599030002*85%23", ServerLinks.target("tel:*268*1*0599030002*85#")!!.uri)
        assertEquals(ServerLinks.Kind.VIEW, ServerLinks.target("https://www.jawwalpay.ps/")!!.kind)
        assertNull(ServerLinks.target("intent://x"))
        assertNull(ServerLinks.target(null))
    }
}
