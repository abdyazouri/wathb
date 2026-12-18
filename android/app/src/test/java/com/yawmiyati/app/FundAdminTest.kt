package com.yawmiyati.app

import com.google.gson.JsonParser
import com.google.gson.reflect.TypeToken
import com.yawmiyati.app.data.admin.DailyRules
import com.yawmiyati.app.data.admin.DirectDonationRules
import com.yawmiyati.app.data.admin.DonationRules
import com.yawmiyati.app.data.admin.FundCheckRules
import com.yawmiyati.app.data.admin.FundLabels
import com.yawmiyati.app.data.admin.FundProgrammeRules
import com.yawmiyati.app.data.admin.FundSection
import com.yawmiyati.app.data.admin.FundSettingsRules
import com.yawmiyati.app.data.admin.FundTone
import com.yawmiyati.app.data.admin.FundWeekLabels
import com.yawmiyati.app.data.admin.NewCampaignRules
import com.yawmiyati.app.data.admin.OutboxRules
import com.yawmiyati.app.data.admin.PoolRules
import com.yawmiyati.app.data.admin.SimulateDonationRules
import com.yawmiyati.app.data.admin.TransferRoute
import com.yawmiyati.app.data.admin.TransferRules
import com.yawmiyati.app.data.api.BusinessDayInfo
import com.yawmiyati.app.data.api.CheckPreview
import com.yawmiyati.app.data.api.CheckRecord
import com.yawmiyati.app.data.api.CheckRunRequest
import com.yawmiyati.app.data.api.DailyGroup
import com.yawmiyati.app.data.api.DailyPayRequest
import com.yawmiyati.app.data.api.DecodingException
import com.yawmiyati.app.data.api.DirectDonationOptions
import com.yawmiyati.app.data.api.FundCampaign
import com.yawmiyati.app.data.api.FundDonation
import com.yawmiyati.app.data.api.FundOutboxEmail
import com.yawmiyati.app.data.api.FundPools
import com.yawmiyati.app.data.api.FundProgrammeStatus
import com.yawmiyati.app.data.api.FundSettingsData
import com.yawmiyati.app.data.api.FundTransfer
import com.yawmiyati.app.data.api.FundWeek
import com.yawmiyati.app.data.api.FundWeekDetail
import com.yawmiyati.app.data.api.OutboxSending
import com.yawmiyati.app.data.api.TestEmailResult
import com.yawmiyati.app.data.api.TolerantJson
import com.yawmiyati.app.viewmodels.AdminTool
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.time.LocalDate

/**
 * «صندوق وَثْب» (admin): the JSON of backend fund/admin_api.py, as it writes it, and the rules of its screens (as iOS
 * FundViews.swift, FundWeeklyViews.swift and DailyPaymentsView.swift).
 */
class FundAdminTest {
    private val gson = TolerantJson.gson

    private fun ils(a: Long) = """{"amount": $a, "display": "${a / 100} ₪"}"""
    private fun foreign(a: Long, c: String = "USD") = """{"amount": $a, "currency": "$c", "display": "${a / 100}.00 $c"}"""

    private inline fun <reified T> read(json: String): T = gson.fromJson(json, object : TypeToken<T>() {}.type)

    private fun assertMissing(path: String, block: () -> Unit) {
        try {
            block()
            fail("read without $path")
        } catch (e: DecodingException) {
            assertTrue(e.path, e.path.contains(path))
        }
    }

    // ── campaign_json, donation_json ──

    private val campaignJson = """{"id": 1, "title_ar": "وَثْب: الدفعة الأولى", "title_en": "Wathb: first batch", "kind": "PILOT",
        "kind_display": "تجريبية", "status": "LIVE", "status_display": "جارية", "chuffed_url": "",
        "chuffed_campaign_id": "", "currency": "USD", "display_target": ${foreign(500_000)}, "start_date": null,
        "end_date": null, "donations_count": 3, "raised": ${foreign(7_500)}}"""

    /** donation_json as the server writes it; [extra] overrides keys. */
    private fun donation(extra: Map<String, String> = emptyMap(), drop: Set<String> = emptySet()): String {
        val fields = linkedMapOf(
            "id" to "7", "campaign_id" to "0", "campaign" to "\"تبرع مباشر\"", "chuffed_donation_id" to "null",
            "source" to "\"DIRECT\"", "source_display" to "\"مباشر\"", "direct" to "true",
            "wallet_reference" to "\"TX-55\"", "fee" to ils(500), "recorded_by" to "\"+970599000000\"",
            "reversed" to "false", "reversed_at" to "null", "reversal_reason" to "\"\"", "used" to ils(0),
            "can_reverse" to "true", "amount" to foreign(10_000, "ILS"), "converted" to "null",
            "donated_at" to "\"2026-12-18T09:30:00+02:00\"",
            "donor" to """{"email": "d@example.com", "first_name": "", "language": "ar"}""",
            "category" to "\"\"", "category_display" to "\"\"", "category_source" to "\"\"", "state" to "\"UNASSIGNED\"",
            "transfer_id" to "4", "ils_received" to ils(10_000), "has_reference" to "true",
            "reference_issued_at" to "\"2026-12-18T09:31:00+02:00\"",
        )
        fields.putAll(extra)
        drop.forEach { fields.remove(it) }
        return "{" + fields.entries.joinToString(", ") { (k, v) -> "\"$k\": $v" } + "}"
    }

    @Test fun `a campaign decodes, the start date is optional`() {
        val c = read<List<FundCampaign>>("[$campaignJson]").single()
        assertEquals("Wathb: first batch", c.titleEn)
        assertEquals(500_000L, c.displayTarget.amount)
        assertEquals("USD", c.displayTarget.currency)
        assertNull(c.startDate)
        assertEquals("تجريبية · ٣ تبرعًا · جُمع 75.00 USD من 5000.00 USD", FundLabels.campaignLine(c))
        assertEquals(FundTone.PRIMARY, FundLabels.campaignStatus(c.status))
        assertEquals(FundTone.MUTED, FundLabels.campaignStatus("CLOSED"))
        assertEquals(FundTone.AMBER, FundLabels.campaignStatus("DRAFT"))
    }

    @Test fun `a direct donation decodes, and an older server's without the direct fields`() {
        val d = read<FundDonation>(donation())
        assertTrue(d.isDirect)
        assertEquals(500L, d.fee!!.amount)
        assertEquals(10_000L, d.ilsReceived!!.amount)
        assertEquals("d@example.com", FundLabels.donorName(d))  // no first name: the email
        assertEquals("بلا فئة", FundLabels.categoryLine(d))

        val old = read<FundDonation>(donation(
            extra = mapOf("campaign_id" to "2", "source" to "\"CHUFFED\"", "state" to "\"IN_TRANSIT\"", "ils_received" to "null",
                "transfer_id" to "null", "amount" to foreign(2_500)),
            drop = setOf("direct", "wallet_reference", "fee", "reversed", "reversal_reason", "can_reverse", "used")
        ))
        assertFalse(old.isDirect)
        assertFalse(old.isReversed)
        assertNull(old.canReverse)
        assertNull(old.ilsReceived)
        assertEquals("في الطريق" to FundTone.AMBER, FundLabels.donationBadge(old))
    }

    @Test fun `a donation's amount or state is never defaulted`() {
        assertMissing("\$.amount") { read<FundDonation>(donation(drop = setOf("amount"))) }
        assertMissing("\$.state") { read<FundDonation>(donation(drop = setOf("state"))) }
        assertMissing("\$.has_reference") { read<FundDonation>(donation(extra = mapOf("has_reference" to "null"))) }
    }

    @Test fun `what a donation's page offers`() {
        val direct = read<FundDonation>(donation())
        assertFalse(DonationRules.inPool(direct))
        assertTrue(DonationRules.showsSaveCategory(direct))
        assertFalse(DonationRules.canSaveCategory(direct, ""))
        assertTrue(DonationRules.canSaveCategory(direct, "CONSTRUCTION"))
        assertTrue(DonationRules.showsNewReference(direct))
        assertTrue(DonationRules.showsReverse(direct))
        assertFalse(DonationRules.showsUsedNote(direct))
        assertEquals(listOf("المتبرّع", "البريد", "المبلغ", "الواصل بالشيكل", "الحالة", "المصدر", "رقم التحويل", "رسوم وَثْب", "التاريخ"),
            DonationRules.details(direct).map { it.first })

        val used = read<FundDonation>(donation(extra = mapOf("can_reverse" to "false", "state" to "\"RECEIVED\"",
            "category" to "\"CONSTRUCTION\"")))
        assertTrue(DonationRules.inPool(used))
        assertTrue(DonationRules.categoryLocked(used))
        assertFalse(DonationRules.showsSaveCategory(used))
        assertFalse(DonationRules.showsReverse(used))
        assertTrue(DonationRules.showsUsedNote(used))

        val reversed = read<FundDonation>(donation(extra = mapOf("reversed" to "true", "can_reverse" to "false",
            "reversal_reason" to "\"خطأ في المبلغ\"")))
        assertEquals("أُلغي بقيد عكسي" to FundTone.MUTED, FundLabels.donationBadge(reversed))
        assertTrue(DonationRules.categoryLocked(reversed))
        assertFalse(DonationRules.showsNewReference(reversed))
        assertFalse(DonationRules.showsReverse(reversed))
        assertFalse(DonationRules.showsUsedNote(reversed))
        assertEquals("أُلغي بقيد عكسي: خطأ في المبلغ. بقي في السجل، ورقمه المرجعي متوقف.", DonationRules.reversedNote(reversed))
        assertNull(DonationRules.reversedNote(direct))

        // A Chuffed donation (an older server: can_reverse absent) offers no reversal and no note.
        val chuffed = read<FundDonation>(donation(drop = setOf("direct", "can_reverse")))
        assertFalse(DonationRules.showsReverse(chuffed))
        assertFalse(DonationRules.showsUsedNote(chuffed))
    }

    @Test fun `the donation states and the list's chips`() {
        assertEquals("وصل" to FundTone.PRIMARY, FundLabels.state("RECEIVED"))
        assertEquals("وصل، بلا فئة" to FundTone.SECONDARY, FundLabels.state("UNASSIGNED"))
        assertEquals(listOf(null, "in_transit", "received", "unassigned"), FundLabels.donationFilters.map { it.first })
        assertEquals(listOf("الحملات", "التبرعات"), listOf(FundSection.CAMPAIGNS.title, FundSection.DONATIONS.title))
        assertEquals(listOf("فحص الأربعاء", "الدفع اليومي", "الحملات", "التبرعات", "التحويلات", "الأوعية", "البريد الصادر", "الإعدادات"),
            FundSection.entries.map { it.title })
        assertTrue(AdminTool.FUND in AdminTool.entries)
    }

    // ── forms ──

    @Test fun `a new campaign`() {
        assertFalse(NewCampaignRules.canCreate("حملة", " "))
        assertTrue(NewCampaignRules.canCreate("حملة", "Campaign"))
        val r = NewCampaignRules.request(" حملة ", " Campaign ", "MAIN", "GBP", "١٢٥٠٫٥", " https://chuffed.org/x ")!!
        assertEquals(125_050L, r.displayTarget)
        assertEquals("حملة", r.titleAr)
        assertEquals("https://chuffed.org/x", r.chuffedUrl)
        assertEquals(0L, NewCampaignRules.request("ع", "E", "PILOT", "USD", "", "")!!.displayTarget)
        assertNull(NewCampaignRules.request("ع", "E", "PILOT", "USD", "abc", ""))
        assertEquals("""{"title_ar":"ع","title_en":"E","kind":"PILOT","currency":"USD","display_target":0,"chuffed_url":""}""",
            gson.toJson(NewCampaignRules.request("ع", "E", "PILOT", "USD", "", "")))
    }

    @Test fun `a direct donation's form`() {
        assertFalse(DirectDonationRules.ready("0", "a@b.c", "TX", false, ""))
        assertFalse(DirectDonationRules.ready("100", "ab.c", "TX", false, ""))
        assertFalse(DirectDonationRules.ready("100", "a@b.c", " ", false, ""))
        assertTrue(DirectDonationRules.ready("100", "a@b.c", "TX", false, ""))
        assertFalse(DirectDonationRules.ready("100", "a@b.c", "TX", true, ""))
        assertTrue(DirectDonationRules.ready("100", "a@b.c", "TX", true, "30"))
        assertEquals(0L, DirectDonationRules.fee(" "))
        assertEquals(250L, DirectDonationRules.fee("٢٫٥"))
        assertNull(DirectDonationRules.fee("x"))
        assertEquals(listOf("USD", "GBP", "EUR", "AUD", "CAD"), DirectDonationRules.originalCurrencies)

        val plain = DirectDonationRules.request("100", LocalDate.of(2026, 12, 18), " A@B.C ", " سارة ", "", " TX-1 ",
            false, "30", "USD", 0)!!
        val json = JsonParser.parseString(gson.toJson(plain)).asJsonObject
        assertEquals(setOf("ils_received", "received_on", "email", "first_name", "category", "wallet_reference", "fee"), json.keySet())
        assertEquals("a@b.c", json["email"].asString)
        assertEquals(10_000L, json["ils_received"].asLong)
        assertEquals("2026-12-18", json["received_on"].asString)

        val withOriginal = DirectDonationRules.request("100", LocalDate.of(2026, 12, 18), "a@b.c", "", "CONSTRUCTION", "TX",
            true, "30", "EUR", 150)!!
        assertEquals(3_000L, withOriginal.originalAmount)
        assertEquals("EUR", withOriginal.originalCurrency)
        assertEquals(150L, withOriginal.fee)
        val options = read<DirectDonationOptions>("""{"categories": [{"value": "CONSTRUCTION", "label": "بناء وترميم"}]}""")
        assertEquals("CONSTRUCTION", options.categories.single().value)
    }

    @Test fun `simulating a donation, the demo service only`() {
        assertFalse(SimulateDonationRules.canSend("donor@example.com", "0"))
        assertFalse(SimulateDonationRules.canSend("donor", "25"))
        assertTrue(SimulateDonationRules.canSend("donor@example.com", "25"))
        val r = SimulateDonationRules.request("Donor@Example.com", "", "25", "USD", "")!!
        assertEquals(2_500L, r.amount)
        assertEquals("donor@example.com", r.email)
    }

    // ── transfers ──

    @Test fun `the crypto amount is kept as text`() {
        assertEquals("1250.5", TransferRoute.cryptoAmount("1,250.5"))
        assertEquals("1250.5", TransferRoute.cryptoAmount("١٢٥٠٫٥"))
        assertEquals("", TransferRoute.cryptoAmount("  "))
        assertNull(TransferRoute.cryptoAmount("0"))
        assertNull(TransferRoute.cryptoAmount("0.00"))
        assertNull(TransferRoute.cryptoAmount("1."))
        assertNull(TransferRoute.cryptoAmount(".5"))
        assertNull(TransferRoute.cryptoAmount("1.2.3"))
        assertNull(TransferRoute.cryptoAmount("-5"))
        assertNull(TransferRoute.cryptoAmount("1".repeat(41)))
        assertEquals(Result.success(null), TransferRoute.agorot(""))
        assertEquals(Result.success(365L), TransferRoute.agorot("٣٫٦٥"))
        assertTrue(TransferRoute.agorot("x").isFailure)
        assertEquals("1250.5 USDT", TransferRoute.cryptoText("1250.5", "USDT"))
        assertEquals("٣٫٦٥ ₪ لكل USD", TransferRoute.rateText("٣٫٦٥ ₪", "USD"))
        assertEquals("٣٫٦٥ ₪ لكل وحدة من عملة الحملة", TransferRoute.rateText("٣٫٦٥ ₪", ""))
    }

    @Test fun `recording a transfer`() {
        assertFalse(TransferRules.canRecord("100", "B1", all = false, selected = emptySet()))
        assertFalse(TransferRules.canRecord("0", "B1", all = true, selected = emptySet()))
        assertFalse(TransferRules.canRecord("100", "", all = true, selected = emptySet()))
        assertTrue(TransferRules.canRecord("100", "B1", all = false, selected = setOf(3)))
        val day = LocalDate.of(2026, 12, 18)

        val all = TransferRules.request(day, "3650", " B1 ", true, setOf(9), "", "", "", "", "", "").getOrThrow()
        assertEquals("""{"received_on":"2026-12-18","ils_received":365000,"bank_reference":"B1","all_in_transit":true}""",
            gson.toJson(all))

        val some = TransferRules.request(day, "3650", "B1", false, setOf(9, 3), " 0xabc ", "USDT", "1,000", "3.65", "", "R-7")
            .getOrThrow()
        assertEquals(listOf(3, 9), some.donationIds)
        assertNull(some.allInTransit)
        assertEquals("0xabc", some.cryptoTransactionId)
        assertEquals("1000", some.cryptoAmount)
        assertEquals(365L, some.brokerRateAgorot)
        assertNull(some.brokerFeeAgorot)
        assertEquals("R-7", some.brokerReceiptReference)

        assertEquals(TransferRoute.CRYPTO_ERROR,
            TransferRules.request(day, "1", "B", true, emptySet(), "", "", "abc", "", "", "").exceptionOrNull()?.message)
        assertEquals(TransferRoute.BROKER_ERROR,
            TransferRules.request(day, "1", "B", true, emptySet(), "", "", "", "", "fee", "").exceptionOrNull()?.message)
    }

    @Test fun `a transfer decodes with and without the crypto route`() {
        val list = read<List<FundTransfer>>("""[
            {"id": 4, "received_on": "2026-12-10", "ils_received": ${ils(365_000)}, "bank_reference": "B1",
             "donations_count": 3, "donation_ids": [1, 2, 3], "created_at": "2026-12-10T10:00:00+02:00", "direct": false,
             "currency": "USD", "crypto_transaction_id": "0xabc", "crypto_asset": "USDT", "crypto_amount": "1000",
             "broker_rate": ${ils(365)}, "broker_fee": null, "broker_receipt_reference": ""},
            {"id": 3, "received_on": "2026-12-01", "ils_received": ${ils(10_000)}, "bank_reference": "TX-55",
             "donations_count": 1, "direct": true},
            {"id": 2, "received_on": "2026-11-20", "ils_received": ${ils(50_000)}, "bank_reference": "B0", "donations_count": 2}
        ]""")
        val (route, direct, old) = list
        assertTrue(route.hasRoute)
        assertEquals(listOf("الحوالة: B1", "٣ تبرعًا", "عبر عملة مشفّرة وصرّاف"), TransferRules.rowLines(route))
        assertEquals("المبلغ المشفّر" to "1000 USDT", TransferRules.routeAmount(route))
        assertEquals(listOf("سعر الصرّاف"), TransferRules.routeBroker(route).map { it.first })
        assertEquals(listOf("تبرع مباشر إلى المحفظة: TX-55"), TransferRules.rowLines(direct))
        assertEquals("رقم التحويل إلى المحفظة", TransferRules.referenceLabel(direct))
        assertFalse(old.hasRoute)
        assertNull(TransferRules.routeAmount(old))
        assertEquals("رقم الحوالة", TransferRules.referenceLabel(old))
        assertMissing("\$.ils_received") {
            read<FundTransfer>("""{"id": 1, "received_on": "2026-12-01", "bank_reference": "B", "donations_count": 1}""")
        }
    }

    // ── pools, outbox, settings ──

    private val poolsJson = """{"categories": [{"category": "CONSTRUCTION", "label": "بناء وترميم", "balance": ${ils(120_000)},
          "entries": [{"id": 9, "kind": "RESERVE", "kind_display": "حجز لأسبوع", "amount": ${ils(-40_000)}, "donation_id": null,
                       "programme_id": 5, "programme": "برنامج الشتاء", "week_start": "2026-12-05", "note": "",
                       "created_at": "2026-12-02T12:00:00+02:00"},
                      {"id": 8, "kind": "DONATION", "kind_display": "تبرع", "amount": ${ils(160_000)}, "donation_id": 7,
                       "programme_id": null, "programme": null, "week_start": null, "note": "", "created_at": "2026-12-01T12:00:00+02:00"}]}],
        "unassigned": ${ils(10_000)}, "unassigned_count": 1, "in_transit": {"count": 2, "by_currency": [${foreign(2_500)}, ${foreign(1_000, "GBP")}]},
        "fees": ${ils(5_000)}, "fee_percent": 5,
        "shortfalls": [{"id": 1, "programme": "برنامج الشتاء", "week_start": "2026-11-28", "amount": ${ils(4_000)}}]}"""

    @Test fun `the pools decode, and their lines`() {
        val p = read<FundPools>(poolsJson)
        assertEquals("١ تبرعًا وصل", PoolRules.unassignedSub(p))
        assertEquals("٢ تبرعًا", PoolRules.inTransitValue(p))
        assertEquals("25.00 USD · 10.00 GBP", PoolRules.inTransitSub(p))
        assertEquals("رسوم وَثْب المعلنة (٥٪)", PoolRules.feesLabel(p))
        assertEquals("عجز: «برنامج الشتاء» لأسبوع السبت ٢٨ نوفمبر ٢٠٢٦ ينقصه 40 ₪ (يوم وُثّق بعد التسوية والوعاء لا يكفي).",
            PoolRules.shortfall(p.shortfalls.single()))
        val (reserve, gift) = p.categories.single().entries
        assertEquals("برنامج الشتاء · أسبوع السبت ٥ ديسمبر ٢٠٢٦", PoolRules.entryProgramme(reserve))
        assertTrue(PoolRules.entryNegative(reserve))
        assertNull(PoolRules.entryProgramme(gift))
        assertFalse(PoolRules.entryNegative(gift))
        assertMissing("\$.fees") { read<FundPools>(poolsJson.replace(""""fees": ${ils(5_000)},""", "")) }
    }

    @Test fun `the outbox decodes, with and without its sending fields`() {
        val list = read<List<FundOutboxEmail>>("""[
            {"id": 3, "to_email": "d@example.com", "subject": "Thank you", "body": "…", "kind": "thanks", "donation_id": 7,
             "created_at": "2026-12-18T09:31:00+02:00", "status": "FAILED", "status_display": "تعذّر الإرسال", "attempts": 5,
             "sent_at": null, "last_error": "رفض المزوّد العنوان.", "can_resend": true},
            {"id": 2, "to_email": "d@example.com", "subject": "Thank you", "body": "…", "kind": "thanks", "donation_id": 6,
             "created_at": "2026-12-17T09:31:00+02:00", "status": "SENT", "status_display": "أُرسلت", "attempts": 1,
             "sent_at": "2026-12-17T09:32:00+02:00", "last_error": "", "can_resend": false},
            {"id": 1, "to_email": "d@example.com", "subject": "Thank you", "body": "…", "kind": "thanks",
             "created_at": "2026-12-16T09:31:00+02:00"}
        ]""")
        val (failed, sent, old) = list
        assertEquals(FundTone.ERROR, OutboxRules.tone(failed.status))
        assertEquals("المحاولات: ٥ من ٥", OutboxRules.attemptsLine(failed))
        assertTrue(OutboxRules.showsResend(failed))
        assertNull(OutboxRules.statusNote(failed))
        assertEquals("رفض المزوّد العنوان.", OutboxRules.resendMessage(failed))
        assertEquals("أُرسلت في ١٧ ديسمبر ٢٠٢٦. الرقم المرجعي محجوب هنا، ووصل المتبرّع كاملًا.", OutboxRules.statusNote(sent))
        assertEquals("أُرسلت", OutboxRules.resendMessage(sent))
        assertFalse(OutboxRules.showsResend(sent))
        assertNull(old.status)
        assertNull(OutboxRules.attemptsLine(old))
        assertFalse(OutboxRules.showsResend(old))
        assertEquals(FundTone.AMBER, OutboxRules.tone(null))
        val pending = failed.copy(status = "PENDING", attempts = 0)
        assertEquals("لم تُرسل بعد.", OutboxRules.statusNote(pending))
        assertEquals("لم تُرسل بعد، وتُعاد المحاولة تلقائيًا (خمس محاولات في الأكثر).", OutboxRules.statusNote(pending.copy(attempts = 2)))

        val stopped = read<OutboxSending>("""{"sending": false, "problem": "اضبط FUND_EMAIL_API_KEY."}""")
        assertEquals("اضبط FUND_EMAIL_API_KEY.", OutboxRules.banner(stopped))
        assertNull(OutboxRules.banner(read<OutboxSending>("""{"sending": true, "problem": ""}""")))
        assertNull(OutboxRules.banner(null))
        val test = read<TestEmailResult>("""{"ok": true, "message": "قبل المزوّد الرسالة.", "provider_answer": "202 Accepted"}""")
        assertTrue(test.ok)
        assertEquals("202 Accepted", test.providerAnswer)
    }

    @Test fun `the fund settings`() {
        val s = read<FundSettingsData>("""{"fee_percent": 5, "fallback_hours": 72, "estimated_rate_agorot": 365,
            "check_weekday": 2, "check_time": "12:00", "priority_after_checks": 3}""")
        assertEquals(FundSettingsData(5, 72, 365), s)
        assertEquals("""{"fee_percent":5,"fallback_hours":72,"estimated_rate_agorot":365}""", gson.toJson(s))
        assertMissing("\$.fee_percent") { read<FundSettingsData>("""{"fallback_hours": 72, "estimated_rate_agorot": 0}""") }
        assertEquals(365, FundSettingsRules.agorot("٣٦٥"))
        assertEquals(100_000, FundSettingsRules.agorot("999999"))
        assertEquals(100_000, FundSettingsRules.agorot("1234567"))  // six digits at most, then the limit
        assertEquals(0, FundSettingsRules.agorot(""))
        assertEquals("٣٫٦٥ ₪ لكل وحدة (مثل الدولار). لسطر «أيام العمل» في رسالة الشكر، إلى أن يصل أول تحويل بعملة الحملة فيُستعمل سعره الفعلي.",
            FundSettingsRules.rateNote(365))
        assertTrue(FundSettingsRules.rateNote(0).startsWith("صفر: لا يظهر السطر قبل أول تحويل. "))
        assertEquals("رسوم وَثْب المعلنة: ٥٪", FundSettingsRules.feeLine(5))
        assertEquals(0..50, FundSettingsRules.FEE_RANGE)
        assertEquals(1..168, FundSettingsRules.FALLBACK_RANGE)
    }

    // ── the weekly check ──

    @Test fun `saturdays`() {
        assertEquals(LocalDate.of(2026, 12, 12), FundWeekLabels.saturdayOnOrBefore(LocalDate.of(2026, 12, 12)))  // a Saturday
        assertEquals(LocalDate.of(2026, 12, 12), FundWeekLabels.saturdayOnOrBefore(LocalDate.of(2026, 12, 13)))  // Sunday
        assertEquals(LocalDate.of(2026, 12, 12), FundWeekLabels.saturdayOnOrBefore(LocalDate.of(2026, 12, 18)))  // Friday
        assertEquals("السبت ٢٨ نوفمبر ٢٠٢٦", FundWeekLabels.saturday("2026-11-28"))
    }

    @Test fun `the check's preview and history decode`() {
        val p = read<CheckPreview>("""{"target_week": "2026-12-19", "last_check_moment": "2026-12-16T12:00:00+02:00",
            "can_run_now": false, "check_weekday": 2, "check_time": "12:00", "demo_mode": false,
            "categories": [{"category": "CONSTRUCTION", "category_display": "بناء وترميم", "balance": ${ils(120_000)},
              "note": "", "would_reserve": ${ils(96_000)}, "balance_after": ${ils(24_000)},
              "waiting": [{"programme_id": 5, "name": "برنامج الشتاء", "institution": "صندوق وَثْب", "quorum": ${ils(96_000)},
                           "checks_waited": 1, "coverage_percent": 125, "would_activate": true}]}]}""")
        assertFalse(p.canRunNow)
        assertEquals("يجري الفحص كل أربعاء الساعة ١٢:٠٠ بتوقيت غزة للأسبوع الذي يبدأ السبت ١٩ ديسمبر ٢٠٢٦.", FundCheckRules.intro(p))
        val w = p.categories.single().waiting.single()
        assertEquals("النصاب 960 ₪ · انتظر ١ فحصًا", FundCheckRules.waitingLine(w))
        assertEquals("التغطية ١٢٥٪", FundCheckRules.coverageLine(125))
        assertEquals("يجري الفحص للأسبوع الذي يبدأ السبت ١٢ ديسمبر ٢٠٢٦ (يُسمح بأسبوع مضى في العرض).",
            FundCheckRules.demoWeekLine(LocalDate.of(2026, 12, 16)))

        // The log's waiting programmes have no institution, coverage or would_activate.
        val history = read<List<CheckRecord>>("""[{"id": 2, "target_week": "2026-12-12", "trigger": "SCHEDULE",
            "trigger_display": "تلقائي", "run_at": "2026-12-09T12:00:05+02:00",
            "categories": [{"category": "CONSTRUCTION", "category_display": "بناء وترميم", "balance_before": ${ils(120_000)},
              "reserved": ${ils(96_000)}, "balance_after": ${ils(24_000)}, "note": "", "chosen": [5],
              "waiting": [{"programme_id": 5, "name": "برنامج الشتاء", "quorum": ${ils(96_000)}, "checks_waited": 0},
                          {"programme_id": 6, "name": "برنامج الربيع", "quorum": ${ils(50_000)}, "checks_waited": 2}]}]}]""")
        val r = history.single()
        val c = r.categories.single()
        assertNull(c.waiting[1].coveragePercent)
        assertEquals("بناء وترميم: حُجز 960 ₪ من 1200 ₪، وبقي 240 ₪", FundCheckRules.recordLine(c))
        assertEquals("فُعّل: برنامج الشتاء", FundCheckRules.activatedLine(c))
        assertEquals("لم يُفعَّل برنامج.", FundCheckRules.activatedLine(c.copy(chosen = emptyList())))
        assertEquals("جرى الفحص لأسبوع السبت ١٢ ديسمبر ٢٠٢٦: فُعّل ١ برنامج", FundCheckRules.ranMessage(r))
        assertEquals("""{}""", gson.toJson(CheckRunRequest(null)))
        assertEquals("""{"week_start":"2026-12-12"}""", gson.toJson(CheckRunRequest("2026-12-12")))
    }

    private fun weekJson(status: String = "ACTIVE") = """{"id": 11, "week_start": "2026-12-12", "week_end": "2026-12-18",
        "status": "$status", "status_display": "مفعّل", "reserved": ${ils(96_000)}, "held": ${ils(0)}, "due": ${ils(40_000)},
        "paid": ${ils(32_000)}, "released": ${ils(0)}, "settles_on": "2026-12-21"}"""

    @Test fun `a fund programme's status and its weeks`() {
        val s = read<FundProgrammeStatus>("""{"programme_id": 5, "state": "ACTIVE",
            "state_display": "مفعّل للأسبوع الذي يبدأ ١٢ ديسمبر ٢٠٢٦", "target_week": "2026-12-19", "quorum": ${ils(96_000)},
            "quorum_details": {"support_per_day": ${ils(4_000)}, "operating_days": 6, "worker_days": 24,
              "businesses": [{"business_id": 3, "name": "ورشة النور", "capacity": 4, "days": 6, "worker_days": 24}]},
            "checks_waited": 0, "category_balance": ${ils(24_000)}, "weeks": [${weekJson()}]}""")
        assertEquals("مفعّل للأسبوع الذي يبدأ السبت ١٢ ديسمبر ٢٠٢٦", FundProgrammeRules.stateLabel(s))
        assertEquals(FundTone.PRIMARY, FundProgrammeRules.stateTone(s))
        assertEquals("تسوية", FundProgrammeRules.stateLabel(s.copy(state = "SETTLING")))
        assertEquals("تجميع", FundProgrammeRules.stateLabel(s.copy(state = "COLLECTING")))
        assertEquals(FundTone.AMBER, FundProgrammeRules.stateTone(s.copy(state = "COLLECTING")))
        assertEquals("40 ₪ × ٢٤ يوم عمل", FundProgrammeRules.quorumFormula(s))
        assertEquals("ورشة النور: ٤ عمال × ٦ أيام = ٢٤", FundProgrammeRules.businessLine(s.quorumDetails.businesses.single()))
        assertEquals("محجوز 960 ₪ · مستحق 400 ₪ · مدفوع 320 ₪ · مُعاد 0 ₪", FundProgrammeRules.weekLine(s.weeks.single()))
        assertTrue(FundProgrammeRules.showsSection("FUND"))
        assertFalse(FundProgrammeRules.showsSection("INSTITUTION_DIRECT"))
        assertMissing("\$.paid") { read<FundWeek>(weekJson().replace(""""paid": ${ils(32_000)},""", "")) }
    }

    @Test fun `a fund week's statement`() {
        val w = read<FundWeekDetail>(weekJson().dropLast(1) + """, "programme_id": 5, "programme": "برنامج الشتاء",
            "lines": [{"id": "5-20261212-3", "statement_line_id": null, "business_id": 3, "business": "ورشة النور",
                       "verified_days": 8, "adjustment_days": 1, "amount_due": ${ils(36_000)}, "status": "DUE",
                       "payment": {"amount": ${ils(36_000)}, "reference": "P-1", "recorded_at": "2026-12-19T10:00:00+02:00",
                                   "business_status": "NOT_RECEIVED"}, "can_pay": false},
                      {"id": "5-20261212-4", "business_id": 4, "business": "مخبز", "verified_days": 2, "adjustment_days": 0,
                       "amount_due": ${ils(8_000)}, "status": "DUE", "payment": null, "can_pay": false}]}""")
        val (paid, open) = w.lines
        assertEquals("٨ يومًا موثّقًا + تسوية ١", FundProgrammeRules.daysLine(paid))
        assertEquals("دُفعت · الرقم P-1 · المنشأة لم تستلم", FundProgrammeRules.paymentLine(paid))
        assertEquals("٢ يومًا موثّقًا", FundProgrammeRules.daysLine(open))
        assertNull(FundProgrammeRules.paymentLine(open))
        assertTrue(FundProgrammeRules.showsSettle("ACTIVE", demoMode = true))
        assertFalse(FundProgrammeRules.showsSettle("ACTIVE", demoMode = false))
        assertFalse(FundProgrammeRules.showsSettle("SETTLED", demoMode = true))
        assertEquals("أسبوع السبت ١٢ ديسمبر ٢٠٢٦", FundProgrammeRules.weekTitle(w.weekStart))
    }

    // ── daily payments ──

    private val dailyJson = """[{"date": "2026-12-16", "days": [
        {"key": "5-3-2026-12-16", "programme": {"id": 5, "name": "برنامج الشتاء"},
         "business": {"id": 3, "name": "ورشة النور", "capacity": 4}, "date": "2026-12-16", "state": "READY",
         "state_display": "جاهز للدفع", "confirmed": 3, "counted": 3, "workers_total": 4, "rate": ${ils(4_000)},
         "amount": ${ils(12_000)}, "wallet": {"number": "0599123456", "provider": "PALPAY"}, "payment": null,
         "blocked_reason": null, "payer": "FUND",
         "workers": [{"assignment_id": "a1", "name": "محمد", "status": "CONFIRMED", "status_display": "أكّد",
                      "call": null, "reminder_sms": null},
                     {"assignment_id": "a2", "name": "", "status": "AWAITING_WORKER", "status_display": "ينتظر",
                      "call": {"name": "علي", "phone": "+970599111222"},
                      "reminder_sms": {"state": "SENT", "delivery_status": "FAILED", "display": "الرسالة النصية: لم تصل",
                                       "failed": true}}]},
        {"key": "5-4-2026-12-16", "programme": {"id": 5, "name": "برنامج الشتاء"},
         "business": {"id": 4, "name": "مخبز", "capacity": null}, "date": "2026-12-16", "state": "PAID",
         "state_display": "مدفوع", "confirmed": 2, "counted": 2, "workers_total": 2, "rate": ${ils(4_000)},
         "amount": ${ils(8_000)}, "wallet": null,
         "payment": {"id": 9, "reference": "P-9", "recorded_at": "2026-12-17T10:00:00+02:00", "business_status": "NOT_RECEIVED",
                     "business_status_display": "لم يصلني", "business_responded_at": null, "admin_resolved_at": null,
                     "admin_resolution_notes": ""},
         "blocked_reason": null, "workers": []}]}]"""

    @Test fun `the daily payments decode, and what each day offers`() {
        val groups = read<List<DailyGroup>>(dailyJson)
        val (ready, paid) = groups.single().days
        assertTrue(DailyRules.canPay(ready))
        assertEquals("120 ₪ (٣ × 40 ₪)", DailyRules.amountLine(ready))
        assertEquals("بال باي 0599123456", DailyRules.walletLine(ready.wallet!!))
        assertEquals(FundTone.PRIMARY, DailyRules.tone(ready.state))
        val (confirmed, waiting) = ready.workers
        assertFalse(DailyRules.canMarkAbsent(ready, confirmed))
        assertTrue(DailyRules.canMarkAbsent(ready, waiting))
        assertEquals("عامل", DailyRules.workerName(waiting))
        assertEquals("اتصل بالعامل: علي 0599111222", DailyRules.callLine(waiting.call!!))
        assertTrue(waiting.reminderSms!!.failed)
        assertNull(confirmed.reminderSms)

        assertFalse(DailyRules.canPay(paid))  // no wallet
        assertNull(paid.business.capacity)
        assertTrue(paid.payment!!.canResolve)
        assertEquals(FundTone.ERROR, DailyRules.answerTone("NOT_RECEIVED"))
        assertEquals(FundTone.SECONDARY, DailyRules.answerTone("PENDING"))
        assertEquals("80 ₪ · P-9", DailyRules.paidLine(paid, paid.payment!!))
        assertNull(DailyRules.resolvedLine(paid.payment!!))
        val resolved = paid.payment!!.copy(adminResolvedAt = "2026-12-18T09:00:00+02:00", adminResolutionNotes = "وصلت بعد تأخير")
        assertFalse(resolved.canResolve)
        assertEquals("تم الحل (١٨ ديسمبر ٢٠٢٦): وصلت بعد تأخير", DailyRules.resolvedLine(resolved))
        assertEquals("ورشة النور · ١٦ ديسمبر ٢٠٢٦", DailyRules.resolveSubtitle(ready))
        assertEquals("سُجّل دفع 120 ₪ لـورشة النور", DailyRules.paidMessage(ready))

        // Blocked over the week's reserve, or an older server's payment without an id.
        assertFalse(DailyRules.canPay(ready.copy(blockedReason = "يتجاوز المبلغ المحجوز لهذا الأسبوع")))
        assertFalse(BusinessDayInfo.Paid("P", "2026-12-17", "NOT_RECEIVED", "لم يصلني").canResolve)
        assertFalse(DailyRules.canMarkAbsent(paid, waiting))  // a paid day: no more absences
        assertEquals(FundTone.ERROR, DailyRules.tone("HELD"))
        assertEquals(FundTone.AMBER, DailyRules.tone("WAITING"))
    }

    @Test fun `a daily amount is never defaulted, and the pay request has the server's keys`() {
        assertMissing("\$.amount") {
            read<List<DailyGroup>>(dailyJson.replace(""""amount": ${ils(12_000)}, """, ""))
        }
        assertMissing("\$.rate") {
            read<List<DailyGroup>>(dailyJson.replace(""""rate": ${ils(4_000)},""", """"rate": null,"""))
        }
        val day = read<List<DailyGroup>>(dailyJson).single().days.first()
        assertEquals("""{"programme":5,"business":3,"date":"2026-12-16","reference":"P-1"}""",
            gson.toJson(DailyPayRequest(day.programme.id, day.business.id, day.date, "P-1")))
        assertEquals("جوال باي", FundLabels.paymentMethod("JAWWAL_PAY"))
        assertEquals("OTHER", FundLabels.paymentMethod("OTHER"))
    }
}
