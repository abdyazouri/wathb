package com.yawmiyati.app

import com.google.gson.reflect.TypeToken
import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.admin.BusinessProgrammeProfile
import com.yawmiyati.app.data.admin.ProgrammeDetailRules
import com.yawmiyati.app.data.admin.ProgrammeEdit
import com.yawmiyati.app.data.admin.ProgrammeField
import com.yawmiyati.app.data.admin.ProgrammeForm
import com.yawmiyati.app.data.admin.ProgrammeLabels
import com.yawmiyati.app.data.admin.ProgrammeStep
import com.yawmiyati.app.data.admin.Shekels
import com.yawmiyati.app.data.admin.WathbMoneyAction
import com.yawmiyati.app.data.admin.WathbMoneyRules
import com.yawmiyati.app.data.api.AdminBusinessProfile
import com.yawmiyati.app.data.api.AppConfigResponse
import com.yawmiyati.app.data.api.AppRulesPayload
import com.yawmiyati.app.data.api.DecodingException
import com.yawmiyati.app.data.api.DemoClockState
import com.yawmiyati.app.data.api.InstitutionDetail
import com.yawmiyati.app.data.api.InstitutionRef
import com.yawmiyati.app.data.api.InstitutionRow
import com.yawmiyati.app.data.api.LeaveRequest
import com.yawmiyati.app.data.api.MemberLink
import com.yawmiyati.app.data.api.MoneyEntryRequest
import com.yawmiyati.app.data.api.ProgrammeInfo
import com.yawmiyati.app.data.api.ProgrammeMembership
import com.yawmiyati.app.data.api.ProgrammePatchRequest
import com.yawmiyati.app.data.api.ProgrammeProfile
import com.yawmiyati.app.data.api.ProgrammeSummary
import com.yawmiyati.app.data.api.SuggestedBusiness
import com.yawmiyati.app.data.api.TolerantJson
import com.yawmiyati.app.data.api.WathbMoney
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.time.LocalDate

/**
 * «المؤسسات والبرامج» (admin): the JSON of backend programmes/admin_api.py, wathb_api.py and reserve/demo.py, and the
 * rules of its screens (as iOS ProgrammeFormModel, ProgrammeDetailView, WathbMoneyViews, BusinessProgrammeProfileSection).
 */
class ProgrammesAdminTest {
    private val gson = TolerantJson.gson

    @After fun forgetRules() = AppRules.set(null)

    private fun m(a: Long) = """{"amount": $a, "display": "${a / 100} ₪"}"""

    private val institutionJson =
        """{"id": 3, "name": "جمعية الأمل", "kind": "ASSOCIATION", "kind_display": "جمعية", "notes": ""}"""

    /** programme_json, as the server writes it; [extra] adds keys, [drop] removes them. */
    private fun programme(
        id: Int = 11, stage: String = "BEFORE_START", fundingPath: String = "INSTITUTION_INDIRECT", payer: String? = "INSTITUTION",
        institution: String = institutionJson, extra: String = "", drop: List<String> = emptyList(),
    ): String {
        val fields = linkedMapOf(
            "id" to "$id", "name" to "\"برنامج الشتاء\"", "institution" to institution,
            "funding_path" to "\"$fundingPath\"", "funding_path_display" to "\"المؤسسة، من تمويل مانح\"",
            "payer" to (payer?.let { "\"$it\"" } ?: "null"), "payer_display" to "\"المؤسسة تدفع بنفسها\"",
            "cancelled_on" to "null", "category" to "\"CONSTRUCTION\"", "category_display" to "\"بناء وترميم\"",
            "start_date" to "\"2027-01-02\"", "end_date" to "\"2027-01-29\"", "stage" to "\"$stage\"",
            "stage_display" to "\"قبل البدء\"", "reference_daily_wage" to m(8000), "support_per_day" to m(4000),
            "support_cap_per_day" to m(4000), "operating_days_per_week" to "6", "support_budget" to m(2_000_000),
            "eligibility" to "\"OPEN\"", "eligibility_display" to "\"مفتوح لكل عامل موثّق\"",
            "share_payment_method" to "\"تدفع المؤسسة حصتها لكل منشأة أسبوعيًا.\"", "worker_visibility" to "\"NAME\"",
            "mou_signed" to "false", "data_sharing_signed" to "false",
        )
        drop.forEach { fields.remove(it) }
        val body = fields.entries.joinToString(", ") { (k, v) -> "\"$k\": $v" }
        return "{$body${if (extra.isNotEmpty()) ", $extra" else ""}}"
    }

    private fun readProgramme(json: String) = gson.fromJson(json, ProgrammeInfo::class.java)

    // ── decoding ──

    @Test fun `institutions decode, the counts optional`() {
        val rows: List<InstitutionRow> = gson.fromJson(
            """[{"id": 3, "name": "جمعية الأمل", "kind": "ASSOCIATION", "kind_display": "جمعية", "notes": "",
                 "members_count": 2, "programmes_count": 1},
                {"id": 4, "name": "صندوق وَثْب", "kind": "WATHB_FUND", "kind_display": "صندوق وَثْب", "notes": ""}]""",
            object : TypeToken<List<InstitutionRow>>() {}.type
        )
        assertEquals(1, rows[0].programmesCount)
        assertNull(rows[1].programmesCount)
        assertEquals(InstitutionRef(4, "صندوق وَثْب", "WATHB_FUND", "صندوق وَثْب"), rows[1].ref)
    }

    @Test fun `an institution with its members and programmes decodes`() {
        val d = gson.fromJson(
            """{"id": 3, "name": "جمعية الأمل", "kind": "ASSOCIATION", "kind_display": "جمعية", "notes": "",
                "members": [{"id": 5, "name": "سارة", "email": "sara@example.org", "role": "FINANCE",
                             "role_display": "المالية", "language": "ar", "is_active": true, "has_password": false}],
                "programmes": [${programme(drop = listOf("payer", "payer_display", "cancelled_on"))}]}""",
            InstitutionDetail::class.java
        )
        assertEquals("sara@example.org", d.members.single().email)
        assertFalse(d.members.single().hasPassword)
        val p = d.programmes.single()
        assertNull(p.payer)  // an older server
        assertNull(p.businesses)  // the institution page sends none
        assertFalse(p.wathbPays)
    }

    @Test fun `the one-time link decodes`() {
        val link = gson.fromJson(
            """{"member": {"id": 5, "name": "سارة", "email": "sara@example.org", "role": "MANAGER", "role_display": "مدير البرنامج",
                "language": "ar", "is_active": true, "has_password": false},
                "set_password_link": "https://wathb.ps/org/set-password/abc/", "link_valid_hours": 48}""",
            MemberLink::class.java
        )
        assertEquals(48, link.linkValidHours)
        assertEquals("https://wathb.ps/org/set-password/abc/", link.setPasswordLink)
    }

    @Test fun `a programme with its businesses decodes, the wallet consent optional`() {
        val p = readProgramme(programme(payer = "WATHB", extra = """"businesses": [
            {"id": 1, "business_id": 9, "name": "مخبز", "joined_on": "2027-01-02", "left_on": null, "weekly_cap": 12,
             "capacity": 2, "payout_wallet_consent": {"at": "2027-01-03T10:00:00+02:00", "note": "وافق بالتلفون"}},
            {"id": 2, "business_id": 10, "name": "ورشة", "joined_on": "2027-01-02", "left_on": "2027-01-10",
             "weekly_cap": null, "capacity": null}]"""))
        assertTrue(p.wathbPays)
        assertEquals(2_000_000L, p.supportBudget.amount)
        val (a, b) = p.businesses!!
        assertEquals("وافق بالتلفون", a.payoutWalletConsent!!.note)
        assertNull(b.payoutWalletConsent)
        assertEquals("2027-01-10", b.leftOn)
        assertFalse(readProgramme(programme(payer = "WATHB", fundingPath = "FUND")).wathbPays)  // the fund pays
    }

    @Test fun `a programme's money never defaults`() {
        try {
            readProgramme(programme(drop = listOf("support_budget")))
            fail("read")
        } catch (e: DecodingException) {
            assertTrue(e.path, e.path.contains("\$.support_budget"))
        }
    }

    @Test fun `the summary decodes as the server writes it`() {
        val s = gson.fromJson(
            """{"programme_id": 11, "stage": "RUNNING", "week_number": 2, "weeks_total": 4,
                "days": {"total": 9, "verified": 6, "other_proof": 1, "other_by_proof": {"BUSINESS_ONLY": 1}, "pending": 2,
                         "awaiting_ack": 1, "open_dispute": 1},
                "wages_paid": ${m(48000)}, "workers": {"listed": 5, "worked": 3, "min_days": 1, "max_days": 3},
                "businesses": {"active": 2, "participating": 3}, "support_due": ${m(24000)}, "support_paid": ${m(12000)},
                "budget": {"amount": 2000000, "display": "20000 ₪", "used": ${m(24000)}, "percent": 1},
                "weeks": [{"number": 1, "start": "2027-01-02", "end": "2027-01-08", "verified_days": 4}],
                "attention": {"open_disputes": 1, "unpaid_lines": 0, "unconfirmed_payments": 0, "not_received": 0,
                              "awaiting_ack": 1, "budget_percent": 1}}""",
            ProgrammeSummary::class.java
        )
        assertEquals(6, s.days.verified)
        assertEquals(1, s.budget.percent)
        assertEquals(4, s.weeks.single().verifiedDays)
        assertEquals(24000L, s.supportDue.amount)
    }

    @Test fun `suggested businesses decode`() {
        val list: List<SuggestedBusiness> = gson.fromJson(
            """[{"id": 9, "name": "مخبز", "capacity": 2, "supported_days_30": 0, "is_test": true}]""",
            object : TypeToken<List<SuggestedBusiness>>() {}.type
        )
        assertEquals(SuggestedBusiness(9, "مخبز", 2, 0), list.single())
    }

    private fun money(
        overdue: Boolean = false, returnDue: Boolean = false, returnable: Long = 0, keep: String = "null",
        kept: Long = 0, fundedOn: String = "null", cancelledOn: String = "null",
    ) = """{"programme": {"id": 11, "name": "برنامج الشتاء", "institution": "جمعية الأمل"},
        "balance": {"budget": ${m(2_000_000)}, "incoming": ${m(2_000_000)}, "paid": ${m(24000)}, "returned": ${m(0)},
          "carried_out": ${m(0)}, "held": ${m(1_976_000)}, "open_days": ${m(8000)}, "held_for_disputes": ${m(0)},
          "returnable": ${m(returnable)}, "spend_cap": ${m(2_000_000)}, "kept_for_next": ${m(kept)}, "reserved_weeks": ${m(0)},
          "funded_on": $fundedOn, "cancelled_on": $cancelledOn, "last_day": "2027-01-29", "closes_on": "2027-02-05",
          "return_deadline": "2027-02-19", "return_due": $returnDue, "overdue": $overdue, "keep_for_next": $keep,
          "fee_line": "رسوم وَثْب بفاتورة منفصلة، ولا تُخصم من هذا الرصيد."},
        "entries": [{"id": 1, "kind": "INCOMING", "kind_display": "تحويل وارد", "amount": ${m(2_000_000)},
          "on_date": "2026-12-30", "reference": "TX-1", "note": "", "other_programme": null,
          "recorded_at": "2026-12-30T10:00:00+02:00", "voided": false, "voided_at": null, "void_reason": ""},
          {"id": 2, "kind": "CARRY_OUT", "kind_display": "نقل للبرنامج القادم", "amount": ${m(5000)},
          "on_date": "2027-02-01", "reference": "", "note": "بطلب المؤسسة", "other_programme": {"id": 12, "name": "برنامج الربيع"},
          "recorded_at": "2027-02-01T10:00:00+02:00", "voided": true, "voided_at": "2027-02-02", "void_reason": "خطأ"}],
        "payments": [{"id": 4, "work_date": "2027-01-04", "business": {"id": 9, "name": "مخبز"}, "workers": 2,
          "amount": ${m(8000)}, "reference": "JP-7", "business_status": "CONFIRMED",
          "business_status_display": "استلمت", "recorded_at": "2027-01-04T18:00:00+02:00"}]}"""

    private fun readMoney(json: String) = gson.fromJson(json, WathbMoney::class.java)

    @Test fun `the programme's balance decodes`() {
        val w = readMoney(money(fundedOn = "\"2026-12-30\""))
        assertEquals(1_976_000L, w.balance.held.amount)
        assertNull(w.balance.keepForNext)
        assertEquals("برنامج الربيع", w.entries[1].otherProgramme!!.name)
        assertTrue(w.entries[1].voided)
        assertEquals("JP-7", w.payments.single().reference)
        assertEquals("٣٠ ديسمبر ٢٠٢٦ · TX-1", WathbMoneyRules.entryLine(w.entries[0]))
        assertEquals("١ فبراير ٢٠٢٧ · برنامج الربيع · بطلب المؤسسة", WathbMoneyRules.entryLine(w.entries[1]))
        assertEquals("٨٠ ₪ · ٢ عمال · JP-7 · استلمت", WathbMoneyRules.paymentLine(w.payments.single()))
        assertNull(WathbMoneyRules.notFundedNote(w))
        assertEquals("لا يجري البرنامج حتى يغطي الوارد الميزانية (٢٠٠٠٠ ₪).", WathbMoneyRules.notFundedNote(readMoney(money())))
    }

    @Test fun `the banner says what is due back or kept`() {
        assertEquals("فات موعد الإعادة (١٩ فبراير ٢٠٢٧): أعِد ٥٠ ₪ إلى المؤسسة.",
            WathbMoneyRules.notice(readMoney(money(overdue = true, returnDue = true, returnable = 5000))))
        assertEquals("أعِد ٥٠ ₪ إلى المؤسسة قبل ١٩ فبراير ٢٠٢٧.",
            WathbMoneyRules.notice(readMoney(money(returnDue = true, returnable = 5000))))
        val keep = """{"at": "2027-02-01T10:00:00+02:00", "note": "بطلب كتابي"}"""
        assertEquals("٥٠ ₪ محجوز للبرنامج القادم بطلب المؤسسة: انقله أو أعِده.",
            WathbMoneyRules.notice(readMoney(money(keep = keep, kept = 5000))))
        assertNull(WathbMoneyRules.notice(readMoney(money(keep = keep, kept = 0))))
        assertNull(WathbMoneyRules.notice(readMoney(money())))
    }

    @Test fun `the balance's buttons follow what can go back and the stage`() {
        val before = readProgramme(programme(payer = "WATHB"))
        val running = readProgramme(programme(payer = "WATHB", stage = "RUNNING"))
        assertEquals(listOf(WathbMoneyAction.INCOMING, WathbMoneyAction.CANCEL),
            WathbMoneyRules.actions(before, readMoney(money()).balance))
        assertEquals(listOf(WathbMoneyAction.INCOMING, WathbMoneyAction.RETURN, WathbMoneyAction.CARRY, WathbMoneyAction.KEEP),
            WathbMoneyRules.actions(running, readMoney(money(returnable = 5000)).balance))
        val kept = readMoney(money(returnable = 5000, keep = """{"at": "2027-02-01", "note": "ن"}""", kept = 5000)).balance
        assertEquals(listOf(WathbMoneyAction.INCOMING, WathbMoneyAction.RETURN, WathbMoneyAction.CARRY),
            WathbMoneyRules.actions(running, kept))
        val cancelled = readMoney(money(cancelledOn = "\"2026-12-31\"")).balance
        assertEquals(listOf(WathbMoneyAction.INCOMING), WathbMoneyRules.actions(before, cancelled))
    }

    @Test fun `the balance's rows show only what says something`() {
        val rows = WathbMoneyRules.numbers(readMoney(money(fundedOn = "\"2026-12-30\"")).balance).map { it.first }
        assertEquals(listOf("الميزانية", "الوارد من المؤسسة", "المدفوع للمنشآت", "المُعاد", "في الرصيد الآن",
            "قد تكلّفه الأيام المفتوحة", "يمكن إعادته الآن", "مموَّل منذ", "آخر موعد للإعادة"), rows)
    }

    @Test fun `the rest moves only to the same institution's next Wathb-paid programme`() {
        val other = institutionJson.replace("\"id\": 3", "\"id\": 8")
        val all = listOf(
            readProgramme(programme(id = 11, payer = "WATHB")),
            readProgramme(programme(id = 12, payer = "WATHB")),  // yes
            readProgramme(programme(id = 13, payer = "INSTITUTION")),
            readProgramme(programme(id = 14, payer = "WATHB", stage = "ENDED")),
            readProgramme(programme(id = 15, payer = "WATHB", institution = other)),
            readProgramme(programme(id = 16, payer = "WATHB", drop = listOf("cancelled_on"), extra = "\"cancelled_on\": \"2027-01-01\"")),
        )
        assertEquals(listOf(12), WathbMoneyRules.carryTargets(all[0], all).map { it.id })
    }

    @Test fun `the demo clock decodes, before and after a move`() {
        val state = gson.fromJson(
            """{"programme": {"id": 11, "name": "ب"}, "now": "2027-01-02T08:00:00+02:00", "now_display": "٢ يناير، ٨:٠٠ ص",
                "enabled": true, "next": {"step": "request", "label": "طلب الحصص", "at": "2027-01-02T09:00:00+02:00",
                "at_display": "٢ يناير، ٩:٠٠ ص"}, "week": null}""",
            DemoClockState::class.java
        )
        assertEquals("طلب الحصص", state.next!!.label)
        assertNull(state.week)
        assertNull(state.label)
        val moved = gson.fromJson(
            """{"step": "close", "label": "إغلاق الأسبوع", "programme": {"id": 11, "name": "ب"}, "now_display": "٩ يناير",
                "next": null, "week": {"first_day": "2027-01-02", "last_day": "2027-01-08", "status": "CLOSED",
                "status_display": "مغلق", "seats": ["مخبز: مموّلة"], "payouts": ["حُوِّل: 2"], "refunds_due": 1,
                "jobs": []}}""",
            DemoClockState::class.java
        )
        assertEquals("إغلاق الأسبوع", moved.label)
        assertNull(moved.next)
        assertEquals(listOf("مخبز: مموّلة", "حُوِّل: 2"), moved.week!!.seats + moved.week!!.payouts)
    }

    @Test fun `the demo tools show only on the demo service`() {
        val wathb = readProgramme(programme(payer = "WATHB"))
        val institution = readProgramme(programme())
        assertTrue(ProgrammeDetailRules.showsDemoClock(wathb, demoMode = true))
        assertFalse(ProgrammeDetailRules.showsDemoClock(wathb, demoMode = false))
        assertFalse(ProgrammeDetailRules.showsDemoClock(institution, demoMode = true))
        assertFalse(ProgrammeDetailRules.showsSimulate(demoMode = false))
        // Production never sends demo_mode or wathb_pays_enabled from an older server: both stay off.
        val config = gson.fromJson("""{"min_supported_version_code": 1, "phone_verification_required": false,
            "wage_wallet_choice_enabled": false}""",
            AppConfigResponse::class.java)
        assertFalse(config.demoMode)
        assertFalse(config.wathbPaysEnabled)
        val demo = gson.fromJson("""{"min_supported_version_code": 1, "phone_verification_required": false,
            "wage_wallet_choice_enabled": false, "demo_mode": true, "wathb_pays_enabled": true}""", AppConfigResponse::class.java)
        assertTrue(demo.demoMode && demo.wathbPaysEnabled)
    }

    // ── the programme page ──

    @Test fun `a business's line and buttons`() {
        val p = readProgramme(programme(stage = "RUNNING"))
        val m = ProgrammeMembership(1, 9, "مخبز", "2027-01-02", null, 12, 2)
        assertEquals("منذ ٢ يناير ٢٠٢٧ · السقف الأسبوعي ١٢ يومًا · القدرة ٢ في اليوم", ProgrammeDetailRules.capLine(m))
        assertEquals("منذ ٢ يناير ٢٠٢٧", ProgrammeDetailRules.capLine(m.copy(weeklyCap = null, capacity = null)))
        assertTrue(ProgrammeDetailRules.canEnd(p, m))
        assertFalse(ProgrammeDetailRules.canEnd(p, m.copy(leftOn = "2027-01-10")))
        assertFalse(ProgrammeDetailRules.canEnd(readProgramme(programme(stage = "ENDED")), m))
        assertTrue(ProgrammeDetailRules.showsConsent(p))
        assertFalse(ProgrammeDetailRules.showsConsent(readProgramme(programme(fundingPath = "FUND"))))
        assertNull(ProgrammeDetailRules.consentLine(m))
        val consented = m.copy(payoutWalletConsent = com.yawmiyati.app.data.api.PayoutConsent("2027-01-03T10:00:00+02:00", "بالتلفون"))
        assertEquals("وافقت على مشاركة محفظة الدعم مع المؤسسة (٣ يناير ٢٠٢٧): بالتلفون", ProgrammeDetailRules.consentLine(consented))
        assertEquals("لن تظهر محفظة «مخبز» في ملف الدفع للمؤسسة بعد الآن.", ProgrammeDetailRules.consentMessage(m, true))
        assertEquals("أُنشئ «ب» مع ٣ منشآت", ProgrammeDetailRules.createdMessage("ب", 3))
        assertEquals("أُنشئ «ب»", ProgrammeDetailRules.createdMessage("ب", 0))
    }

    @Test fun `labels come from the server when it has them`() {
        assertEquals("جمعية", ProgrammeLabels.kind("ASSOCIATION"))
        assertEquals("NEW_KIND", ProgrammeLabels.kind("NEW_KIND"))
        assertEquals("—", ProgrammeLabels.kind(""))
        assertEquals("وَثْب يدفع عنكم", ProgrammeLabels.payer("WATHB"))
        assertEquals("جارٍ", ProgrammeLabels.stage("RUNNING"))
        assertEquals("بناء وترميم", ProgrammeLabels.category("CONSTRUCTION", "بناء وترميم"))  // before the rules load
        assertEquals(emptyList<Pair<String, String>>(), ProgrammeLabels.categories)
        AppRules.set(gson.fromJson(
            """{"version": 1, "labels": {"category": {"CONSTRUCTION": "البناء", "OLD": "قطاع موقوف"},
                "programme_stage": {"RUNNING": "يجري"}},
                "lists": {"category": [{"value": "CONSTRUCTION", "label": "البناء"}],
                          "institution_kind": [{"value": "NGO", "label": "منظمة"}]},
                "texts": {"wathb_cancel_admin": "نص الخادم"}}""",
            AppRulesPayload::class.java
        ))
        assertEquals(listOf("CONSTRUCTION" to "البناء"), ProgrammeLabels.categories)
        assertEquals("قطاع موقوف", ProgrammeLabels.category("OLD"))
        assertEquals("يجري", ProgrammeLabels.stage("RUNNING"))
        assertEquals(listOf("NGO" to "منظمة"), ProgrammeLabels.kinds)
        assertEquals("مدير البرنامج", ProgrammeLabels.role("MANAGER"))  // no server list: built in
        assertEquals("نص الخادم", AppRules.text("wathb_cancel_admin", WathbMoneyRules.CANCEL_TEXT))
    }

    // ── «إلغاء البرنامج قبل بدايته» ──

    @Test fun `can_cancel decodes, absent from an older server means no button`() {
        val older = readProgramme(programme())
        assertNull(older.canCancel)
        assertFalse(older.showsCancel)
        assertFalse(ProgrammeDetailRules.showsCancel(older))
        assertFalse(readProgramme(programme(extra = "\"can_cancel\": false")).showsCancel)
        val open = readProgramme(programme(fundingPath = "FUND", extra = "\"can_cancel\": true"))
        assertTrue(ProgrammeDetailRules.showsCancel(open))
        assertTrue(ProgrammeDetailRules.canChange(open))
        assertEquals(ProgrammeDetailRules.CANCEL_TEXT, ProgrammeDetailRules.cancelMessage(open))
        val wathb = readProgramme(programme(payer = "WATHB", extra = "\"can_cancel\": true"))
        assertEquals(WathbMoneyRules.CANCEL_TEXT, ProgrammeDetailRules.cancelMessage(wathb))  // the WATHB wording
    }

    @Test fun `one cancel button, the balance drops its own once the server sends can_cancel`() {
        val balance = readMoney(money()).balance
        val older = readProgramme(programme(payer = "WATHB"))
        assertTrue(WathbMoneyAction.CANCEL in WathbMoneyRules.actions(older, balance))
        val newer = readProgramme(programme(payer = "WATHB", extra = "\"can_cancel\": true"))
        assertEquals(listOf(WathbMoneyAction.INCOMING), WathbMoneyRules.actions(newer, balance))
    }

    @Test fun `a cancelled programme shows as cancelled and takes no change`() {
        val cancelled = readProgramme(programme(stage = "CANCELLED", drop = listOf("cancelled_on"),
            extra = "\"cancelled_on\": \"2026-12-18\", \"can_cancel\": false"))
        assertTrue(cancelled.isCancelled)
        assertFalse(cancelled.showsCancel)
        assertFalse(ProgrammeDetailRules.canChange(cancelled))
        assertFalse(ProgrammeDetailRules.canEnd(cancelled, ProgrammeMembership(1, 9, "مخبز", "2027-01-02", null, 12, 2)))
        assertEquals("أُلغي", ProgrammeLabels.stage("CANCELLED"))
    }

    @Test fun `the cancel request goes to the general endpoint with the note`() {
        assertEquals("""{"note":"ألغت الجهة البرنامج"}""",
            gson.toJson(com.yawmiyati.app.data.api.NoteRequest("ألغت الجهة البرنامج")))
        val method = com.yawmiyati.app.data.api.AdminProgrammesApi::class.java.methods
            .first { it.name == "cancelProgrammeBeforeStart" }
        assertEquals("admin/programmes/{id}/cancel/", method.getAnnotation(retrofit2.http.POST::class.java)?.value)
    }

    // ── «برنامج جديد» ──

    private val inst = InstitutionRef(3, "جمعية الأمل", "ASSOCIATION", "جمعية")
    private val fund = InstitutionRef(4, "صندوق وَثْب", "WATHB_FUND", "صندوق وَثْب")
    private val today = LocalDate.of(2026, 12, 18)

    private fun filled() = ProgrammeForm.new(today).withName(" برنامج الشتاء ").withInstitution(inst)
        .withCategory("CONSTRUCTION").withReferenceWage("80").withSupportPerDay("٤٠").withBudget("20,000")

    @Test fun `a new programme starts tomorrow for four weeks`() {
        val f = ProgrammeForm.new(today)
        assertEquals(LocalDate.of(2026, 12, 19), f.startDate)
        assertEquals(LocalDate.of(2027, 1, 15), f.endDate)
        assertEquals(6, f.operatingDays)
        assertEquals("INSTITUTION_INDIRECT", f.fundingPath)
    }

    @Test fun `each step's checks, in the iOS words`() {
        val empty = ProgrammeForm.new(today)
        assertEquals(mapOf(
            ProgrammeField.NAME to "اكتب اسم البرنامج.", ProgrammeField.INSTITUTION to "اختر المؤسسة.",
            ProgrammeField.CATEGORY to "اختر فئة فرص العمل.",
        ), empty.errors(ProgrammeStep.BASICS))
        assertEquals(mapOf(
            ProgrammeField.REFERENCE_WAGE to "اكتب الأجر اليومي المرجعي بالشيكل.",
            ProgrammeField.SUPPORT_PER_DAY to "اكتب حصة الدعم لليوم بالشيكل.",
            ProgrammeField.BUDGET to "اكتب الميزانية بالشيكل.",
        ), empty.errors(ProgrammeStep.MONEY))
        val f = filled()
        assertTrue(f.canContinue(ProgrammeStep.BASICS) && f.canContinue(ProgrammeStep.MONEY))
        assertEquals("حصة الدعم لليوم لا تزيد على الأجر اليومي المرجعي.",
            f.withSupportPerDay("90").errors(ProgrammeStep.MONEY)[ProgrammeField.SUPPORT_PER_DAY])
        assertEquals("حصة الدعم لليوم أكبر من صفر.", f.withSupportPerDay("0").errors(ProgrammeStep.MONEY)[ProgrammeField.SUPPORT_PER_DAY])
        assertEquals("الأجر اليومي المرجعي أكبر من صفر.", f.withReferenceWage("0").errors(ProgrammeStep.MONEY)[ProgrammeField.REFERENCE_WAGE])
        assertEquals("الميزانية يجب أن تكون أكبر من صفر.", f.withBudget("0").errors(ProgrammeStep.MONEY)[ProgrammeField.BUDGET])
        assertEquals("اكتب الأجر اليومي المرجعي بالشيكل.", f.withReferenceWage("12.345").errors(ProgrammeStep.MONEY)[ProgrammeField.REFERENCE_WAGE])
        assertEquals("تاريخ النهاية يجب أن يكون في تاريخ البداية أو بعده.",
            f.withEnd(f.startDate.minusDays(1)).errors(ProgrammeStep.MONEY)[ProgrammeField.END_DATE])
        assertTrue(f.withEnd(f.startDate).canContinue(ProgrammeStep.MONEY))  // one day is fine
    }

    @Test fun `errors show once the admin tried to leave the step, and the step holds`() {
        val f = ProgrammeForm.new(today)
        assertNull(f.shown(ProgrammeField.NAME))
        val tried = f.go(1)
        assertEquals(ProgrammeStep.BASICS, tried.step)
        assertEquals("اكتب اسم البرنامج.", tried.shown(ProgrammeField.NAME))
        val next = filled().go(1)
        assertEquals(ProgrammeStep.MONEY, next.step)
        assertNull(next.shown(ProgrammeField.BUDGET))  // not tried yet
        assertEquals(ProgrammeStep.BASICS, next.go(-1).step)
        assertEquals(ProgrammeStep.REVIEW, next.go(1).go(1).step)
        assertEquals(ProgrammeStep.REVIEW, next.go(1).go(1).go(1).step)
    }

    @Test fun `the Wathb Fund institution has only the fund path, which the institution pays`() {
        val f = filled().withPayer("WATHB").withInstitution(fund)
        assertEquals(listOf("FUND"), f.allowedFundingPaths)
        assertEquals("FUND", f.fundingPath)
        assertEquals("INSTITUTION", f.payer)
        assertNull(f.request!!.payer)
        val back = f.withInstitution(inst)
        assertEquals("INSTITUTION_INDIRECT", back.fundingPath)
        assertEquals("مسار صندوق وَثْب لمؤسسة صندوق وَثْب فقط.",
            filled().withFundingPath("FUND").errors(ProgrammeStep.BASICS)[ProgrammeField.FUNDING_PATH])
    }

    @Test fun `the request in agorot, with the payer only for «وَثْب يدفع عنكم»`() {
        val r = filled().request!!
        assertEquals("برنامج الشتاء", r.name)
        assertEquals(3, r.institution)
        assertEquals("2026-12-19", r.startDate)
        assertEquals(8000L, r.referenceDailyWage)
        assertEquals(4000L, r.supportPerDay)
        assertEquals(2_000_000L, r.supportBudget)
        assertNull(r.payer)
        assertFalse(gson.toJson(r).contains("payer"))  // left out: the institution pays itself
        val wathb = filled().withPayer("WATHB").request!!
        assertEquals("WATHB", wathb.payer)
        assertTrue(gson.toJson(wathb).contains("\"payer\":\"WATHB\""))
        assertTrue(gson.toJson(wathb).contains("\"support_budget\":2000000"))
        assertNull(ProgrammeForm.new(today).request)
    }

    @Test fun `the server's refusals land on their fields and send the form back`() {
        val review = filled().go(1).go(1).go(1)
        assertEquals(ProgrammeStep.REVIEW, review.step)
        val refused = review.applyServerErrors(
            """{"detail": "تحقق من البيانات.", "errors": {"support_budget": ["الميزانية أقل من يوم واحد."],
                "non_field_errors": ["x"]}, "invalid": ["start_date"]}"""
        )
        assertEquals(ProgrammeStep.MONEY, refused.step)
        assertEquals("الميزانية أقل من يوم واحد.", refused.shown(ProgrammeField.BUDGET))
        assertEquals("قيمة غير صالحة.", refused.shown(ProgrammeField.START_DATE))
        assertNull(refused.request)
        val edited = refused.withBudget("30000")
        assertNull(edited.shown(ProgrammeField.BUDGET))  // editing a field clears what the server said
        val basics = review.applyServerErrors("""{"detail": "تحقق من البيانات.", "missing": ["name"]}""")
        assertEquals(ProgrammeStep.BASICS, basics.step)
        assertEquals(review, review.applyServerErrors("not json"))
    }

    @Test fun `a suggestion's weekly cap and the choice kept across new suggestions`() {
        val f = filled().withOperatingDays(5).toggle(9).toggle(10)
        assertEquals(10, f.weeklyCap(2))
        val next = f.withSuggestions(listOf(SuggestedBusiness(9, "مخبز", 2, 0)))
        assertEquals(setOf(9), next.selected)
        assertEquals(setOf(10), f.toggle(9).selected)
        assertEquals("٨٠ ₪", Shekels.display(8000))
        assertEquals("١٢٫٥٠ ₪", Shekels.display(1250))
        assertEquals("—", Shekels.display(null))
    }

    // ── «تعديل البرنامج» ──

    @Test fun `editing sends only what changed`() {
        val p = readProgramme(programme())
        val same = ProgrammeEdit.patch(p, "برنامج الشتاء", "CONSTRUCTION", LocalDate.of(2027, 1, 2), LocalDate.of(2027, 1, 29),
            "80", "40", 6, "20000")!!
        assertTrue(same.isEmpty)
        val changed = ProgrammeEdit.patch(p, "برنامج الشتاء", "CONSTRUCTION", LocalDate.of(2027, 1, 2), LocalDate.of(2027, 2, 5),
            "80", "40", 6, "٢٥٠٠٠")!!
        assertEquals(ProgrammePatchRequest(endDate = "2027-02-05", supportBudget = 2_500_000), changed)
        assertEquals("""{"end_date":"2027-02-05","support_budget":2500000}""", gson.toJson(changed))
        assertNull(ProgrammeEdit.patch(p, "ب", "C", LocalDate.of(2027, 1, 2), LocalDate.of(2027, 1, 29), "ثمانون", "40", 6, "1"))
        assertTrue(ProgrammeEdit.started(readProgramme(programme(stage = "RUNNING"))))
        assertFalse(ProgrammeEdit.started(p))
    }

    @Test fun `a refusal names the locked fields`() {
        assertEquals("بدأ البرنامج: يمكن فقط تأخير تاريخ النهاية أو زيادة الميزانية.\nالحقول المقفلة: الاسم، تاريخ النهاية",
            ProgrammeEdit.refusal("بدأ البرنامج: يمكن فقط تأخير تاريخ النهاية أو زيادة الميزانية.",
                """{"detail": "…", "locked_fields": ["name", "end_date"]}"""))
        assertEquals("تحقق من البيانات.", ProgrammeEdit.refusal("تحقق من البيانات.", """{"detail": "تحقق من البيانات."}"""))
        assertEquals("خطأ", ProgrammeEdit.refusal("خطأ", null))
        assertEquals("payer", ProgrammeEdit.fieldLabel("payer"))
    }

    // ── requests ──

    @Test fun `the money requests have the server's keys`() {
        assertEquals("""{"amount":500000,"on_date":"2026-12-18","reference":"TX-1"}""",
            gson.toJson(MoneyEntryRequest(500000, "2026-12-18", "TX-1")))
        assertEquals("""{"amount":5000,"on_date":"2026-12-18","reference":"R","note":"ن"}""",
            gson.toJson(MoneyEntryRequest(5000, "2026-12-18", "R", "ن")))
        assertEquals("{}", gson.toJson(LeaveRequest()))  // the server ends it today
        assertTrue(WathbMoneyRules.canSaveEntry("٢٠٠", "TX"))
        assertFalse(WathbMoneyRules.canSaveEntry("0", "TX"))
        assertFalse(WathbMoneyRules.canSaveEntry("200", " "))
    }

    // ── the business's «البرنامج» section ──

    @Test fun `the business section reads the profile fields, absent on an older server`() {
        val b = gson.fromJson(
            """{"id": 9, "user_id": "u", "legal_name": "مخبز", "contact_name": "أحمد", "contact_phone": "+970599111222",
                "verification_status": "APPROVED", "category": "CONSTRUCTION", "capacity": 2, "public_name_consent": false,
                "support_wallet": "+970599000111", "support_wallet_provider": "PALPAY"}""",
            AdminBusinessProfile::class.java
        )
        assertEquals(2, b.capacity)
        assertEquals("PALPAY", b.supportWalletProvider)
        val old = gson.fromJson(
            """{"id": 9, "user_id": "u", "legal_name": "مخبز", "contact_name": "أحمد", "contact_phone": "+970599111222",
                "verification_status": "APPROVED"}""",
            AdminBusinessProfile::class.java
        )
        assertNull(old.capacity)
        assertNull(old.category)
        val saved = gson.fromJson(
            """{"id": 9, "name": "مخبز", "category": "", "capacity": null, "public_name_consent": true,
                "support_wallet": "", "support_wallet_provider": ""}""",
            ProgrammeProfile::class.java
        )
        assertNull(saved.capacity)
        assertEquals(true, saved.publicNameConsent)
    }

    @Test fun `capacity is 1 to 1000 or empty, and every key is sent`() {
        assertFalse(BusinessProgrammeProfile.capacityInvalid(""))
        assertFalse(BusinessProgrammeProfile.capacityInvalid("١٢"))
        assertTrue(BusinessProgrammeProfile.capacityInvalid("0"))
        assertTrue(BusinessProgrammeProfile.capacityInvalid("1001"))
        assertTrue(BusinessProgrammeProfile.capacityInvalid("ب"))
        assertEquals("""{"category":"","capacity":null,"public_name_consent":false,"support_wallet":"","support_wallet_provider":""}""",
            BusinessProgrammeProfile.request("", " ", false, "", "JAWWAL_PAY").json())
        assertEquals("""{"category":"CONSTRUCTION","capacity":12,"public_name_consent":true,"support_wallet":"+970599000111","support_wallet_provider":"PALPAY"}""",
            BusinessProgrammeProfile.request("CONSTRUCTION", "١٢", true, "+970 599 000 111", "PALPAY").json())
        assertEquals("أخرى", BusinessProgrammeProfile.PROVIDERS.toMap()["OTHER"])
    }
}
