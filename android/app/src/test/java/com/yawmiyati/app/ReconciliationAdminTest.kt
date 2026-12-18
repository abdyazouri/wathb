package com.yawmiyati.app

import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.admin.ReconciliationRules
import com.yawmiyati.app.data.api.DecodingException
import com.yawmiyati.app.data.api.ReconciliationItem
import com.yawmiyati.app.data.api.ReconciliationReport
import com.yawmiyati.app.data.api.TolerantJson
import kotlinx.coroutines.runBlocking
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import retrofit2.Response
import java.time.LocalDate

/** «المطابقة الأسبوعية» (admin): the JSON of backend reporting/reconciliation.py and the rules of iOS ReconciliationView. */
class ReconciliationAdminTest {
    private val gson = TolerantJson.gson

    /** for_admin as the server writes it: every section, most empty. */
    private val json = """{"week_start": "2026-12-12", "week_end": "2026-12-18",
        "thresholds": {"wage_hours": 48, "support_days": 3},
        "counts": {"wages_unconfirmed": 1, "wages_disputed": 0, "duplicate_references": 1, "fund_unconfirmed": 0,
                   "fund_not_received": 0, "wathb_unconfirmed": 0, "wathb_not_received": 0,
                   "institution_unconfirmed": 0, "institution_not_received": 0, "programme_returns_due": 1},
        "sections": {
          "wages_unconfirmed": [{"section": "wages_unconfirmed", "id": "6f1c", "date": "2026-12-14",
             "business": {"id": 3, "name": "مخبز الأمل"}, "programme": "", "amount": 5000, "amount_display": "٥٠ ₪",
             "status": "DECLARED_PAID", "waiting_hours": 30, "reference": "JP-123", "detail": "Jawwal Pay",
             "worker_name": "أحمد"}],
          "wages_disputed": [],
          "duplicate_references": [{"section": "duplicate_references", "id": "JP-9", "date": null, "business": null,
             "programme": "", "amount": 0, "amount_display": null, "status": "3 uses", "waiting_hours": null,
             "reference": "JP-9", "detail": "wages"}],
          "programme_returns_due": [{"section": "programme_returns_due", "id": "4", "date": "2026-12-01",
             "business": null, "programme": "برنامج الشتاء", "amount": 125050, "amount_display": "١٬٢٥٠٫٥٠ ₪",
             "status": "overdue", "waiting_hours": 400, "reference": "", "detail": ""}]
        }}"""

    private fun report(text: String = json): ReconciliationReport = gson.fromJson(text, ReconciliationReport::class.java)

    @Test fun `the report decodes with its optional fields absent`() {
        val r = report()
        assertEquals("2026-12-12", r.weekStart)
        assertEquals(48, r.thresholds.wageHours)
        assertEquals(3, r.total)
        val dup = r.sections.getValue("duplicate_references").single()
        assertNull(dup.business)
        assertNull(dup.amountDisplay)
        assertNull(dup.waitingHours)
        assertNull(dup.workerName)  // absent
        assertEquals("مخبز الأمل", r.sections.getValue("wages_unconfirmed").single().business?.name)
    }

    @Test fun `an item without its amount is an error, never zero`() {
        try {
            gson.fromJson("""{"section": "wages_unconfirmed", "id": "1", "programme": "", "status": "",
                "reference": "", "detail": ""}""", ReconciliationItem::class.java)
            fail("read without amount")
        } catch (e: DecodingException) {
            assertTrue(e.path, e.path.contains("amount"))
        }
    }

    @Test fun `the sections shown, in order, with their headings`() {
        val r = report()
        assertEquals(listOf("wages_unconfirmed", "duplicate_references", "programme_returns_due"),
            ReconciliationRules.sections(r).map { it.first })
        assertEquals("أجور أُعلن دفعها ولم يؤكدها العامل (١)", ReconciliationRules.heading("wages_unconfirmed", 1))
        assertEquals("وَثْب يدفع عنكم: «لم يصلني»", ReconciliationRules.title("wathb_not_received"))
        assertEquals("new_key", ReconciliationRules.title("new_key"))
        assertEquals("الأجر غير المؤكد بعد ٤٨ ساعة، والدعم غير المؤكد بعد ٣ أيام.", ReconciliationRules.thresholdsLine(r))
        assertEquals(0, report(json.replace("\"wages_unconfirmed\": 1", "\"wages_unconfirmed\": 0")
            .replace("\"duplicate_references\": 1", "\"duplicate_references\": 0")
            .replace("\"programme_returns_due\": 1", "\"programme_returns_due\": 0")).total)
    }

    @Test fun `each item's line`() {
        val r = report()
        val wage = r.sections.getValue("wages_unconfirmed").single()
        assertTrue(ReconciliationRules.line(wage), ReconciliationRules.line(wage).endsWith(" · منذ ٣٠ ساعة · Jawwal Pay"))
        assertEquals("العامل: أحمد", ReconciliationRules.workerLine(wage))
        assertEquals("الرقم: JP-123", ReconciliationRules.referenceLine(wage))
        assertEquals("٥٠ ₪", ReconciliationRules.amount(wage))
        val dup = r.sections.getValue("duplicate_references").single()
        assertEquals("3 استعمالات", ReconciliationRules.line(dup))  // its detail is not shown
        assertEquals("", ReconciliationRules.amount(dup))
        val due = r.sections.getValue("programme_returns_due").single()
        assertTrue(ReconciliationRules.line(due), ReconciliationRules.line(due).endsWith(" · منذ ١٦ أيام · فات الموعد"))
        assertNull(ReconciliationRules.referenceLine(due))
        assertNull(ReconciliationRules.workerLine(due))
    }

    @Test fun `next stops at the current week`() {
        val today = LocalDate.of(2026, 12, 18)
        assertFalse(ReconciliationRules.canGoNext(today, today))
        assertTrue(ReconciliationRules.canGoNext(today.minusWeeks(1), today))
        assertFalse(ReconciliationRules.canGoNext(today.minusDays(6), today))
    }

    @Test fun `the CSV is asked for the same week and read as bytes`() = runBlocking {
        val bytes = "﻿section,item_id\n".toByteArray()
        val repository = AdminToolsRepository(fakeToolsApi { method, args ->
            assertEquals("reconciliationFile", method)
            assertEquals(listOf("2026-12-18"), args)
            Response.success(bytes.toResponseBody("text/csv".toMediaType()))
        })
        val r = repository.reconciliationFile("2026-12-18")
        assertArrayEquals(bytes, (r as AdminResult.Success).data)
    }
}
