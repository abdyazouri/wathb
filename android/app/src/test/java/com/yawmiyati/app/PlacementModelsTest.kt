package com.yawmiyati.app

import com.yawmiyati.app.data.api.ApiErrors
import com.yawmiyati.app.data.api.AssignmentResponse
import com.yawmiyati.app.data.api.PeriodPayResponse
import com.yawmiyati.app.data.api.PlacementResponse
import com.yawmiyati.app.data.api.QualificationResponse
import com.yawmiyati.app.data.api.SeatAbsencesResponse
import com.yawmiyati.app.data.api.SeatResponse
import com.yawmiyati.app.data.api.TolerantJson
import com.yawmiyati.app.data.placements.PlacementErrors
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The server's JSON (backend placements, docs/API.md) parses into the app's models. */
class PlacementModelsTest {
    private val gson = TolerantJson.gson

    @Test fun `a placement parses with its terms, the monthly estimate and the worker's own application`() {
        val json = """{"id":5,"programme_id":7,"programme_name":"برنامج","business_id":3,"business_name":"مخبز النور","title":"مساعد مخبز",
            "description":"","speciality":null,"speciality_display":"","category":"FOOD","location_address":"شارع","location_city":"غزة",
            "start_date":"2027-01-03","end_date":"2027-03-31","working_weekdays":[6,0,1,2,3],"start_time":"08:00:00","end_time":"15:00:00",
            "daily_hours":"7.00","daily_wage":8000,"daily_wage_display":"80 ILS","monthly_estimate":{"amount":173333,"display":"1733 ILS","label":"تقدير شهري"},
            "seat_count":2,"seats_held":1,"status":"PUBLISHED","status_display":"منشورة","pay_period":"MONTH","pay_grace_days":3,
            "kind_display":"فرصة عمل ممتدة","my_application":{"id":11,"placement_id":5,"status":"PENDING","status_display":"قيد الانتظار","cover_note":"","applied_at":"2026-12-30T10:00:00Z","seat_id":null},"my_seat":null}"""
        val p = gson.fromJson(json, PlacementResponse::class.java)
        assertEquals(5, p.id)
        assertEquals(listOf(6, 0, 1, 2, 3), p.workingWeekdays)
        assertEquals(8000L, p.dailyWage)
        assertEquals("تقدير شهري", p.monthlyEstimate?.label)
        assertEquals("1733 ILS", p.monthlyEstimate?.display)
        assertEquals("PENDING", p.myApplication?.status)
        assertNull(p.mySeat)
        assertEquals("فرصة عمل ممتدة", p.kindDisplay)
    }

    @Test fun `a seat parses with its calendar of days and their states`() {
        val json = """{"id":21,"placement_id":5,"placement_title":"مساعد مخبز","worker_id":"w1","worker_name":"عامل","status":"ACTIVE","status_display":"نشط",
            "offered_at":"2026-12-30T10:00:00Z","accepted_at":"2026-12-31T10:00:00Z","ended_at":null,"end_reason":"",
            "terms_snapshot":{"daily_wage":8000,"start_date":"2027-01-03","end_date":"2027-03-31"},"payee_wallet_last4":"1234","payee_wallet_provider":"JAWWAL_PAY",
            "days_generated":3,"days_absent":1,"days_excused":0,
            "days":[{"work_date":"2027-01-03","job_id":"j1","assignment_id":"a1","assignment_status":"COMPLETED","state":"RECORDED","state_display":"مسجَّل","wage_due_date":"2027-02-03","absence":null},
                    {"work_date":"2027-01-04","job_id":"j2","assignment_id":"a2","assignment_status":"CANCELLED","state":"ABSENT","state_display":"غائب","wage_due_date":null,
                     "absence":{"id":9,"seat_id":21,"work_date":"2027-01-04","excused":false,"excuse_kind":null,"excuse_kind_display":"","excuse_note":""}},
                    {"work_date":"2027-01-05","job_id":"j3","assignment_id":"a3","assignment_status":"ACCEPTED","state":"UPCOMING","state_display":"قادم","wage_due_date":null,"absence":null}]}"""
        val s = gson.fromJson(json, SeatResponse::class.java)
        assertEquals("ACTIVE", s.status)
        assertEquals(3, s.days?.size)
        assertEquals("RECORDED", s.days!![0].state)
        assertEquals("مسجَّل", s.days!![0].stateDisplay)
        assertEquals(9, s.days!![1].absence?.id)
        assertFalse(s.days!![1].absence!!.excused)
        assertEquals(8000.0, (s.termsSnapshot!!["daily_wage"] as Number).toDouble(), 0.0)
        assertEquals("1234", s.payeeWalletLast4)
    }

    @Test fun `the seat's absences parse with the streak and the termination requests`() {
        val json = """{"seat_id":21,"status":"ACTIVE","absences":[{"id":9,"seat_id":21,"work_date":"2027-01-04","excused":true,"excuse_kind":"SICK","excuse_kind_display":"مرض","excuse_note":"زكام"}],
            "unexcused_streak":["2027-01-06","2027-01-07","2027-01-10"],"absence_threshold_days":3,"may_request_termination":true,"end_reason":"",
            "termination_requests":[{"id":2,"seat_id":21,"status":"PENDING","status_display":"قيد النظر","reason":"","absent_days":["2027-01-06","2027-01-07","2027-01-10"],"created_at":"2027-01-10T15:00:00Z","decided_at":null,"decision_note":""}]}"""
        val a = gson.fromJson(json, SeatAbsencesResponse::class.java)
        assertTrue(a.mayRequestTermination)
        assertEquals(3, a.unexcusedStreak.size)
        assertEquals("مرض", a.absences[0].excuseKindDisplay)
        assertEquals("PENDING", a.terminationRequests[0].status)
    }

    @Test fun `a period pay parses with its days and extension request, and its helpers follow the status`() {
        val json = """{"id":31,"seat_id":21,"placement_id":5,"placement_title":"مساعد مخبز","business_name":"مخبز النور","worker_id":"w1",
            "period_start":"2027-01-01","period_end":"2027-01-31","period_display":"يناير ٢٠٢٧","days_count":20,"total_amount":160000,"total_amount_display":"1600 ILS",
            "due_date":"2027-02-03","effective_due_date":"2027-02-10","status":"DUE","status_display":"مستحق","declared_at":null,"transaction_reference":"",
            "late_since":null,"payee_wallet_last4":"1234","payee_wallet_provider":"JAWWAL_PAY","late_message":"","report_hint":"",
            "days":[{"work_date":"2027-01-03","wage_id":"wg1","amount":8000,"amount_display":"80 ILS","wage_status":"PENDING","wage_status_display":"معلّق","proof_level":"RECORDED","dispute":null}],
            "extension_request":{"id":4,"period_pay_id":31,"reason_kind":"BANK_DELAY","reason_display":"تأخر البنك","technical":false,"note":"","from_due_date":"2027-02-03",
              "requested_until":"2027-02-10","days_requested":7,"status":"APPROVED","status_display":"مقبول","decider":"INSTITUTION","decider_display":"المؤسسة",
              "decided_as":"PROGRAMME_MANAGER","decided_as_display":"مدير البرنامج","decided_at":"2027-02-01T09:00:00Z","decision_note":"","effective_due_date":"2027-02-10","max_extension_days":14}}"""
        val pp = gson.fromJson(json, PeriodPayResponse::class.java)
        assertEquals("2027-02-10", pp.effectiveDueDate)
        assertEquals("wg1", pp.days?.first()?.wageId)
        assertEquals("APPROVED", pp.extensionRequest?.status)
        assertEquals(7, pp.extensionRequest?.daysRequested)
        assertTrue(pp.payable)
        assertFalse(pp.canAskExtension)  // a request already exists
        assertFalse(pp.awaitsWorker)
        assertFalse(pp.isLate)
        val late = pp.copy(status = "LATE", extensionRequest = null)
        assertTrue(late.isLate); assertTrue(late.payable); assertFalse(late.canAskExtension)  // too late to ask
        val open = pp.copy(status = "OPEN", extensionRequest = null)
        assertFalse(open.canAskExtension); assertFalse(open.payable)  // a running period: not yet closed, nothing to extend
        assertTrue(pp.copy(status = "DUE", extensionRequest = null).canAskExtension)
        assertTrue(pp.copy(status = "AWAITING_ACK").awaitsWorker)
    }

    @Test fun `the qualification parses with the two consents and their texts, and documents off`() {
        val json = """{"education_level":"DIPLOMA","education_level_display":"دبلوم","speciality":"NURSING","speciality_display":"تمريض","graduation_year":2020,
            "years_experience":3,"syndicate_name":"","syndicate_number":"","reference_name":"","reference_phone":"","documents_enabled":false,"document":null,
            "consents":{"DOCUMENT_UPLOAD":{"given":false,"recorded_at":null,"text_version":1,"text":"نص موافقة رفع المستند"},
                        "CANDIDATE_VISIBILITY":{"given":true,"recorded_at":"2026-12-30T10:00:00Z","text_version":1,"text":"نص موافقة الظهور"}},
            "trust":{"declared":true,"document_checked":[],"proven_by_work_days":12,"labels":{"DECLARED":"مصرَّح به","DOCUMENT_CHECKED":"موثّق بمستند","PROVEN_BY_WORK":"مثبت بالعمل"}},
            "lists":{"education_level":[{"value":"NONE","label":"بلا"},{"value":"DIPLOMA","label":"دبلوم"}],"speciality":[{"value":"NURSING","label":"تمريض"}]}}"""
        val q = gson.fromJson(json, QualificationResponse::class.java)
        assertEquals("DIPLOMA", q.educationLevel)
        assertEquals(2020, q.graduationYear)
        assertFalse(q.documentsEnabled)
        assertEquals(2, q.consents.size)
        assertTrue(q.consents["CANDIDATE_VISIBILITY"]!!.given)
        assertEquals("نص موافقة رفع المستند", q.consents["DOCUMENT_UPLOAD"]!!.text)
        assertEquals(12, q.trust?.provenByWorkDays)
        assertEquals(2, q.lists["education_level"]?.size)
        // No national ID anywhere in the shape.
        assertFalse(json.contains("national_id"))
    }

    @Test fun `an assignment parses placement_seat_id and completion_label, absent on older servers`() {
        val on = gson.fromJson("""{"id":"a1","job":"j1","job_title":"يوم","worker_phone":"+970599000001","business_name":"b","status":"ACCEPTED",
            "cancellation_reason":"","placement_seat_id":21,"completion_label":"أتممت يوم عملي"}""", AssignmentResponse::class.java)
        assertEquals(21, on.placementSeatId)
        assertEquals("أتممت يوم عملي", on.completionLabel)
        val off = gson.fromJson("""{"id":"a1","job":"j1","job_title":"يوم","worker_phone":"+970599000001","business_name":"b","status":"ACCEPTED","cancellation_reason":""}""",
            AssignmentResponse::class.java)
        assertNull(off.placementSeatId)
        assertNull(off.completionLabel)
    }

    @Test fun `the placement_period error reads as plain Arabic, never a raw code`() {
        val body = """{"error":"placement_period","detail":"هذا يوم من فرصة عمل ممتدة: أجره يُدفع عن الفترة كلها."}"""
        assertEquals("placement_period", PlacementErrors.code(body))
        assertEquals(PlacementErrors.PERIOD_ONLY, PlacementErrors.message(body))
        // The shared parser (used by the day screens) keeps the server's own Arabic sentence…
        assertEquals("هذا يوم من فرصة عمل ممتدة: أجره يُدفع عن الفترة كلها.", ApiErrors.message(body))
        // …and words it itself when the server sent only the code.
        assertEquals(PlacementErrors.PERIOD_ONLY, ApiErrors.message("""{"error":"placement_period"}"""))
        assertFalse(ApiErrors.message("""{"error":"placement_period"}""").contains("placement_period"))
        assertNull(PlacementErrors.code("not json"))
    }
}
