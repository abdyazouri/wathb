package com.yawmiyati.app

import com.google.gson.reflect.TypeToken
import com.yawmiyati.app.data.admin.PayoutButton
import com.yawmiyati.app.data.admin.ReserveAdmin
import com.yawmiyati.app.data.admin.ReserveSection
import com.yawmiyati.app.data.api.AccountBalance
import com.yawmiyati.app.data.api.CountRequest
import com.yawmiyati.app.data.api.DecodingException
import com.yawmiyati.app.data.api.RefundSentRequest
import com.yawmiyati.app.data.api.ReservePayout
import com.yawmiyati.app.data.api.ReserveReconciliation
import com.yawmiyati.app.data.api.ReserveRefundResponse
import com.yawmiyati.app.data.api.ReserveRules
import com.yawmiyati.app.data.api.ReserveTopUpRequest
import com.yawmiyati.app.data.api.ReserveTopUpResult
import com.yawmiyati.app.data.api.ReserveTopUps
import com.yawmiyati.app.data.api.ReserveWeekRow
import com.yawmiyati.app.data.api.ServerActionResult
import com.yawmiyati.app.data.api.TolerantJson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/** The admin's «الرصيد المحجوز»: the JSON of backend reserve/admin_api.py, and the rules of its screens (as iOS). */
class ReserveAdminTest {
    private val gson = TolerantJson.gson

    private fun m(a: Long) = """{"amount": $a, "display": "${a / 100} ₪"}"""

    /** payout_json, as the server writes it; [extra] adds keys (dispute_open, actions…), [drop] removes them. */
    private fun payout(status: String, extra: String = "", drop: List<String> = emptyList()): String {
        val fields = linkedMapOf(
            "id" to "7", "status" to "\"$status\"", "status_display" to "\"بانتظار التحويل\"", "short_reason" to "\"\"",
            "work_date" to "\"2026-12-19\"", "programme" to """{"id": 1, "name": "ب"}""",
            "business" to """{"id": 9, "name": "مخبز"}""", "worker" to """{"id": "5", "name": "أحمد"}""",
            "wage" to m(8500), "business_share" to m(5000), "support_share" to m(3500),
            "payee_wallet" to "\"+970599111222\"", "payee_provider" to "\"JAWWAL_PAY\"",
            "payee_provider_name" to "\"جوال باي\"", "due_at" to "\"2026-12-19T16:00:00+00:00\"", "overdue" to "false",
            "dispute_open" to "false", "actions" to "[]", "decision_note" to "\"\"", "wage_status" to "\"DUE\"",
            "transfers" to "[]",
        )
        drop.forEach { fields.remove(it) }
        val body = fields.entries.joinToString(", ") { (k, v) -> "\"$k\": $v" }
        return "{$body${if (extra.isNotEmpty()) ", $extra" else ""}}"
    }

    private fun readPayout(json: String) = gson.fromJson(json, ReservePayout::class.java)

    @Test fun `a payout decodes, with the provider buttons the server offers`() {
        val p = readPayout(payout("QUEUED", drop = listOf("actions")) .removeSuffix("}") +
            """, "actions": [{"key": "send_provider", "label": "حوّل عبر Jawwal Pay (معاينة)",
               "confirm": "معاينة: لن يُرسل شيء.", "style": "primary"}]}""")
        assertEquals(7, p.id)
        assertEquals(8500L, p.wage.amount)
        assertEquals("أحمد", p.worker.name)
        assertEquals("send_provider", ReserveAdmin.providerActions(p).single().key)
        assertEquals("معاينة: لن يُرسل شيء.", p.actions!!.single().confirm)
        assertEquals(PayoutButton.RECORD_SENT, ReserveAdmin.button(p))
    }

    @Test fun `an older payout without the optional keys still reads`() {
        val p = readPayout(payout("HELD", drop = listOf("dispute_open", "actions", "decision_note")))
        assertNull(p.disputeOpen)
        assertNull(p.actions)
        assertNull(p.decisionNote)
        assertEquals(emptyList<Any>(), ReserveAdmin.providerActions(p))
        assertEquals(PayoutButton.DECIDE, ReserveAdmin.button(p))  // no open dispute known
    }

    @Test fun `a payout's money never defaults`() {
        try {
            readPayout(payout("QUEUED", drop = listOf("wage")))
            fail("read")
        } catch (e: DecodingException) {
            assertTrue(e.path, e.path.contains("\$.wage"))
        }
    }

    @Test fun `which button a payout offers, and why it waits`() {
        val sent = readPayout(payout("SENT", extra = """"x": 1""").replace("\"wage_status\": \"DUE\"", "\"wage_status\": \"DECLARED\""))
        assertEquals(PayoutButton.NOT_ARRIVED, ReserveAdmin.button(sent))
        val confirmed = readPayout(payout("SENT").replace("\"wage_status\": \"DUE\"", "\"wage_status\": \"VERIFIED_PAID\""))
        assertNull(ReserveAdmin.button(confirmed))  // the worker confirmed it
        val disputed = readPayout(payout("HELD").replace("\"dispute_open\": false", "\"dispute_open\": true"))
        assertNull(ReserveAdmin.button(disputed))
        assertEquals("على هذا اليوم اعتراض مفتوح: لا تحويل حتى يُحسم.", ReserveAdmin.waitingLine(disputed))
        assertEquals("حُسم الاعتراض: قرّر الدفع أو التحرير.", ReserveAdmin.waitingLine(readPayout(payout("HELD"))))
        val short = readPayout(payout("SHORT").replace("\"short_reason\": \"\"", "\"short_reason\": \"support\""))
        assertNull(ReserveAdmin.button(short))
        assertEquals("لا يكفيه دعم البرنامج لهذا الأسبوع بعد.", ReserveAdmin.waitingLine(short))
        assertEquals("لا يكفيه رصيد المنشأة المحجوز بعد.", ReserveAdmin.waitingLine(readPayout(payout("SHORT"))))
        assertNull(ReserveAdmin.waitingLine(readPayout(payout("QUEUED"))))
        assertEquals("يُحوَّل قبل ١٩ ديسمبر ٢٠٢٦، ٦:٠٠ مساءً", ReserveAdmin.dueLine(readPayout(payout("QUEUED"))))
        val late = readPayout(payout("QUEUED").replace("\"overdue\": false", "\"overdue\": true"))
        assertEquals("فات موعده: ١٩ ديسمبر ٢٠٢٦، ٦:٠٠ مساءً", ReserveAdmin.dueLine(late))
        assertNull(ReserveAdmin.dueLine(sent))
        assertEquals("عاد إلى قائمة التحويل", ReserveAdmin.decisionToast("pay"))
        assertEquals("حُرّر المبلغ", ReserveAdmin.decisionToast("release"))
    }

    @Test fun `a transfer line, sent or failed`() {
        val p = readPayout(payout("QUEUED", drop = listOf("transfers")) .removeSuffix("}") +
            """, "transfers": [{"reference": "TX1", "fee": ${m(0)}, "sent_at": "2026-12-19T10:00:00+00:00",
               "failed": true, "failed_reason": "رقم خاطئ"}]}""")
        assertEquals("✗ TX1 · ١٩ ديسمبر ٢٠٢٦، ١٢:٠٠ مساءً · رقم خاطئ", ReserveAdmin.transferLine(p.transfers.single()))
    }

    @Test fun `the rules, with and without batch buttons`() {
        val on = gson.fromJson("""{"rules": {"payout_fee_bearer": "wathb"},
            "texts": {"payout_fee_note": "رسوم التحويل على حساب وَثْب التشغيلي، ويصل العامل الأجر كاملًا."},
            "payout_batch_actions": [{"key": "send_all", "label": "حوّل كل المستحق عبر Jawwal Pay (معاينة)",
              "confirm": "معاينة: لن يُرسل شيء.", "style": "primary"}]}""", ReserveRules::class.java)
        assertEquals("send_all", ReserveAdmin.batchActions(sentTab = false, rules = on).single().key)
        assertEquals(emptyList<Any>(), ReserveAdmin.batchActions(sentTab = true, rules = on))  // not on «حُوِّلت»
        val off = gson.fromJson("""{"rules": {}, "texts": {}}""", ReserveRules::class.java)
        assertNull(off.payoutBatchActions)
        assertEquals(emptyList<Any>(), ReserveAdmin.batchActions(false, off))
        assertEquals(emptyList<Any>(), ReserveAdmin.batchActions(false, null))  // not loaded yet
        val none = gson.fromJson("""{"rules": {}, "texts": {}, "payout_batch_actions": []}""", ReserveRules::class.java)
        assertEquals(emptyList<Any>(), ReserveAdmin.batchActions(false, none))
        assertEquals("أُرسلت الدفعة إلى المزوّد.",
            gson.fromJson("""{"message": "أُرسلت الدفعة إلى المزوّد."}""", ServerActionResult::class.java).message)
        assertEquals("لا أجور بانتظار التحويل.", ReserveAdmin.emptyPayouts(false))
        assertEquals("لا أجور محوَّلة بعد.", ReserveAdmin.emptyPayouts(true))
    }

    @Test fun `top-ups and claims decode`() {
        val topup = """{"id": 3, "business": {"id": 9, "name": "مخبز"}, "programme": {"id": 1, "name": "ب"},
            "amount_sent": ${m(26000)}, "fee": ${m(200)}, "amount_credited": ${m(25800)}, "received_on": "2026-12-16",
            "reference": "TX9", "source_wallet": "0599000111", "source_provider": "JAWWAL_PAY", "voided": false,
            "void_reason": ""}"""
        val data = gson.fromJson("""{"claims": [{"id": 2, "business": {"id": 9, "name": "مخبز"},
            "programme": {"id": 1, "name": "ب"}, "amount": ${m(26000)}, "reference": "TX9",
            "source_wallet": "0599000111", "status": "OPEN", "created_at": "2026-12-16T08:00:00+00:00"}],
            "topups": [$topup]}""", ReserveTopUps::class.java)
        assertEquals(26000L, data.claims.single().amount.amount)
        assertEquals(25800L, data.topups.single().amountCredited.amount)
        val result = gson.fromJson("""{"topup": $topup, "account": {"id": 1}}""", ReserveTopUpResult::class.java)
        assertEquals(3, result.topup.id)
    }

    @Test fun `requests carry the server's keys`() {
        val withClaim = gson.toJson(ReserveTopUpRequest(9, 1, 26000, 0, "2026-12-16", "TX9", "0599000111", "JAWWAL_PAY", 2))
        assertTrue(withClaim, withClaim.contains("\"amount_sent\":26000") && withClaim.contains("\"claim\":2") &&
            withClaim.contains("\"received_on\":\"2026-12-16\"") && withClaim.contains("\"source_wallet\""))
        val noClaim = gson.toJson(ReserveTopUpRequest(9, 1, 26000, 0, "2026-12-16", "TX9", "0599000111", "JAWWAL_PAY"))
        assertTrue(noClaim, !noClaim.contains("claim"))
        assertEquals("""{"reference":"R1","fee":250,"destination_wallet":"0599"}""",
            gson.toJson(RefundSentRequest("R1", 250, "0599")))
        assertEquals("""{"reference":"R1","fee":0}""", gson.toJson(RefundSentRequest("R1", 0, null)))
        assertEquals("""{"balances":[{"account":1,"balance":100}],"note":""}""",
            gson.toJson(CountRequest(listOf(AccountBalance(1, 100)), "")))
    }

    @Test fun `admin refunds decode with their business and programme`() {
        val rows: List<ReserveRefundResponse> = gson.fromJson("""[{"id": 4, "amount": ${m(10000)}, "fee": ${m(0)},
            "status": "DUE", "status_display": "مستحقة", "reason": "leaving", "due_by": "2026-12-22T16:00:00+00:00",
            "destination_wallet": "", "destination_provider": "", "reference": "", "sent_at": null, "overdue": false,
            "business": {"id": 9, "name": "مخبز"}, "programme": {"id": 1, "name": "ب"}}]""",
            object : TypeToken<List<ReserveRefundResponse>>() {}.type)
        assertEquals("مخبز", rows.single().business!!.name)
        assertEquals("غادرت البرنامج", ReserveAdmin.refundReason(rows.single().reason))
        assertEquals("بطلبها", ReserveAdmin.refundReason("requested"))
        assertEquals("جوال باي", ReserveAdmin.paymentMethod("JAWWAL_PAY"))
        assertEquals("X", ReserveAdmin.paymentMethod("X"))
    }

    @Test fun `weeks decode, and the top-up form's pairs come from their seats`() {
        fun seat(id: Int, business: Int, status: String, replacement: Boolean = false) = """{"id": $id, "week_id": 2,
            "programme": {"id": 1, "name": "ب"}, "first_day": "2026-12-19", "last_day": "2026-12-24", "work_days": 6,
            "capacity": 2, "share": ${m(36000)}, "requested": ${m(26000)}, "committed": ${m(0)}, "used": ${m(0)},
            "status": "$status", "status_display": "بانتظار التحويل", "deadline": "2026-12-16T16:00:00+00:00",
            "week_status": "REQUESTED", "replacement": $replacement, "business": {"id": $business, "name": "م$business"}}"""
        fun week(id: Int, seats: List<String>) = """{"id": $id, "programme": {"id": 1, "name": "ب"},
            "first_day": "2026-12-19", "last_day": "2026-12-24", "work_days": 6, "status": "REQUESTED",
            "status_display": "طُلب", "deadline": "2026-12-16T16:00:00+00:00",
            "replacement_deadline": "2026-12-17T16:00:00+00:00", "closes_at": "2026-12-25T16:00:00+00:00",
            "support_reserved": ${m(50000)}, "support_used": ${m(0)}, "seats": [${seats.joinToString(",")}]}"""
        val weeks: List<ReserveWeekRow> = gson.fromJson(
            "[${week(2, listOf(seat(4, 9, "INVITED"), seat(5, 10, "FUNDED", replacement = true)))}, ${week(1, listOf(seat(3, 9, "FUNDED")))}]",
            object : TypeToken<List<ReserveWeekRow>>() {}.type
        )
        val pairs = ReserveAdmin.topUpPairs(weeks)
        assertEquals(listOf(9 to 1, 10 to 1), pairs.map { it.first.id to it.second.id })  // each pair once
        assertEquals("• م9 — بانتظار التحويل · الحصة ٣٦٠ ₪ · باقٍ ٢٦٠ ₪", ReserveAdmin.seatLine(weeks[0].seats[0]))
        assertEquals("• م10 — بانتظار التحويل · الحصة ٣٦٠ ₪ · بديلة", ReserveAdmin.seatLine(weeks[0].seats[1]))
        assertEquals("١٩ ديسمبر ٢٠٢٦ – ٢٤ ديسمبر ٢٠٢٦ · ٦ أيام عمل", ReserveAdmin.weekDaysLine(weeks[0]))
    }

    private val reconciliation = """{"holdings": {"fund": ${m(100000)}, "fund_fees": ${m(0)},
        "wathb_programmes": ${m(0)}, "reserved_balances": ${m(26000)}, "operating": ${m(5000)}, "total": ${m(131000)}},
        "due": {"reconcile_weeks": [{"id": 1, "programme": "ب", "closed_at": "2026-12-12T16:00:00+00:00",
          "overdue": false}], "payouts_overdue": 2, "payouts_short": 0, "refunds_overdue": 1},
        "accounts": [{"id": 1, "name": "المحفظة التجارية", "kind": "MERCHANT_WALLET", "kind_display": "محفظة تجارية",
          "last4": "", "active": true, "last_balance": null, "last_as_of": null},
          {"id": 2, "name": "بنك فلسطين", "kind": "BANK", "kind_display": "بنك", "last4": "1234", "active": true,
          "last_balance": ${m(5000)}, "last_as_of": "2026-12-12T18:00:00+00:00"}],
        "counts": [{"id": 1, "as_of": "2026-12-12T18:00:00+00:00", "app_total": ${m(131000)},
          "snapshot_total": ${m(130000)}, "difference": ${m(-1000)}, "matches": false, "breakdown": {},
          "note": "", "snapshots": [{"account": "بنك فلسطين", "balance": ${m(5000)}}]}]}"""

    @Test fun `the reconciliation decodes and shows its parts and notes`() {
        val r = gson.fromJson(reconciliation, ReserveReconciliation::class.java)
        assertNull(r.accounts[0].lastBalance)
        assertEquals(5000L, r.accounts[1].lastBalance!!.amount)
        assertEquals(131000L, r.holding("total")!!.amount)
        assertEquals(
            listOf("صندوق وَثْب", "برامج «وَثْب يدفع عنكم»", "الأرصدة المحجوزة للمنشآت", "مال وَثْب التشغيلي"),
            ReserveAdmin.visibleParts(r).map { it.first }  // «رسوم الصندوق» hidden at zero
        )
        assertEquals(
            listOf("أُغلق ١ أسبوع منذ آخر عدّ. المطابقة خلال ٢٤ ساعة." to false, "٢ أجر فات موعد تحويله." to true,
                "١ إعادة فات موعدها." to true),
            ReserveAdmin.dueNotes(r.due, "المطابقة خلال ٢٤ ساعة.")
        )
        val late = gson.fromJson(reconciliation.replace("\"overdue\": false}]", "\"overdue\": true}]"),
            ReserveReconciliation::class.java)
        assertEquals("فات موعد المطابقة بعد إغلاق ١ أسبوع. احفظ عدًّا جديدًا." to true, ReserveAdmin.dueNotes(late.due, "").first())
        assertEquals("بنك فلسطين (…1234)", ReserveAdmin.accountLabel(r.accounts[1]))
        assertEquals("المحفظة التجارية", ReserveAdmin.accountLabel(r.accounts[0]))
        assertEquals("فرق -١٠ ₪", ReserveAdmin.countBadge(r.counts[0]))
        assertEquals("حُفظ العدّ: فرق -١٠ ₪", ReserveAdmin.countToast(r.counts[0]))
    }

    @Test fun `a count needs every account's balance`() {
        val r = gson.fromJson(reconciliation, ReserveReconciliation::class.java)
        assertNull(ReserveAdmin.countBalances(r.accounts, mapOf(1 to "100")))
        assertNull(ReserveAdmin.countBalances(r.accounts, mapOf(1 to "100", 2 to "abc")))
        assertEquals(listOf(AccountBalance(1, 10000), AccountBalance(2, 5050)),
            ReserveAdmin.countBalances(r.accounts, mapOf(1 to "١٠٠", 2 to "50.5")))
    }

    @Test fun `amounts and wallets as typed`() {
        assertEquals(4000L, ReserveAdmin.agorot("40"))
        assertEquals(4000L, ReserveAdmin.agorot("٤٠"))
        assertEquals(1250L, ReserveAdmin.agorot("12.5"))
        assertEquals(1250L, ReserveAdmin.agorot("١٢٫٥٠"))
        assertEquals(100000L, ReserveAdmin.agorot("1,000"))
        assertEquals(0L, ReserveAdmin.agorot("0"))
        assertNull(ReserveAdmin.agorot(""))
        assertNull(ReserveAdmin.agorot("1.234"))
        assertNull(ReserveAdmin.agorot("1.2.3"))
        assertNull(ReserveAdmin.agorot("12a"))
        assertEquals(0L, ReserveAdmin.fee("  "))
        assertNull(ReserveAdmin.fee("x"))
        assertEquals("0599123456", ReserveAdmin.wallet(" ٠٥٩٩-١٢٣ ٤٥٦ "))
        assertEquals("+970599123456", ReserveAdmin.wallet("+970599123456"))
    }

    @Test fun `the hub's rows in the iOS order`() {
        assertEquals(listOf("الأجور المستحقة", "تحويلات المنشآت", "الإعادات", "الأسابيع والمقاعد", "مطابقة الحسابات"),
            ReserveSection.entries.map { it.title })
        assertEquals("سجّل الوارد إلى المحفظة التجارية، وطابق «أعلمنا بتحويلك»", ReserveSection.TOPUPS.subtitle)
    }
}
