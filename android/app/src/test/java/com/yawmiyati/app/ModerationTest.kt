package com.yawmiyati.app

import com.google.gson.Gson
import com.google.gson.JsonObject
import com.google.gson.reflect.TypeToken
import com.yawmiyati.app.data.api.AdminReportResponse
import com.yawmiyati.app.data.api.BlockResponse
import com.yawmiyati.app.data.api.ReportRequest
import com.yawmiyati.app.data.api.ReportResolveRequest
import com.yawmiyati.app.data.api.ReportResponse
import com.yawmiyati.app.data.moderation.ReportAction
import com.yawmiyati.app.data.moderation.ReportRules
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Reports and blocks (Google Play user-generated content): the JSON, the reasons and the admin actions. */
class ModerationTest {
    private val gson = Gson()

    @Test
    fun `reasons are the server's five in order with their Arabic labels`() {
        assertEquals(
            listOf("OFFENSIVE", "FAKE_OR_SCAM", "TERMS_MISMATCH", "HARASSMENT", "OTHER"),
            ReportRules.REASONS.map { it.value }
        )
        assertEquals(
            listOf(
                "محتوى مسيء أو غير لائق",
                "فرصة وهمية أو احتيال",
                "شروط أو أجر يخالف ما اتُّفق عليه",
                "تحرّش أو سلوك مسيء",
                "أخرى",
            ),
            ReportRules.REASONS.map { it.label }
        )
    }

    @Test
    fun `a reason is required and the note is optional up to 500 characters`() {
        assertFalse(ReportRules.canSend(null, ""))
        assertFalse(ReportRules.canSend("SPAM", ""))
        assertTrue(ReportRules.canSend("OTHER", ""))
        assertTrue(ReportRules.canSend("OFFENSIVE", "ا".repeat(500)))
        assertFalse(ReportRules.canSend("OFFENSIVE", "ا".repeat(501)))
    }

    @Test
    fun `the note field stops at 500 characters`() {
        assertEquals(500, ReportRules.limitNote("x".repeat(800)).length)
        assertEquals("قصيرة", ReportRules.limitNote("قصيرة"))
    }

    @Test
    fun `worker report sends only job, reason and note`() {
        val json = gson.toJsonTree(ReportRequest(job = "j-1", reason = "FAKE_OR_SCAM", note = "لا يوجد عمل")).asJsonObject
        assertEquals(setOf("job", "reason", "note"), json.keySet())
        assertEquals("j-1", json["job"].asString)
    }

    @Test
    fun `business report sends application and the block choice`() {
        val json = gson.toJsonTree(ReportRequest(application = "a-1", reason = "HARASSMENT", block = true)).asJsonObject
        assertEquals(setOf("application", "reason", "note", "block"), json.keySet())
        assertTrue(json["block"].asBoolean)
        val notBlocked = gson.toJsonTree(ReportRequest(application = "a-1", reason = "OTHER", block = false)).asJsonObject
        assertFalse(notBlocked["block"].asBoolean)
    }

    @Test
    fun `report response carries the server's message`() {
        val r = gson.fromJson(
            """{"id":"r-1","blocked":true,"detail":"وصل بلاغك، وسيراجعه فريق وَثْب."}""",
            ReportResponse::class.java
        )
        assertTrue(r.blocked)
        assertEquals(ReportRules.RECEIVED, r.detail)
    }

    @Test
    fun `block list parses snake_case`() {
        val type = object : TypeToken<List<BlockResponse>>() {}.type
        val rows: List<BlockResponse> = gson.fromJson(
            """[{"id":"b-1","name":"مخبز الأمل","role":"BUSINESS","created_at":"2026-12-01T10:00:00Z"}]""", type
        )
        assertEquals("مخبز الأمل", rows.single().name)
        assertEquals("BUSINESS", rows.single().role)
        assertEquals("2026-12-01T10:00:00Z", rows.single().createdAt)
    }

    @Test
    fun `admin report row parses people, job and resolution`() {
        val body = """
            {"id":"r-1","status":"ACTIONED","status_display":"اتُّخذ إجراء","reason":"FAKE_OR_SCAM",
             "reason_display":"فرصة وهمية أو احتيال","note":"","target_type":"JOB","blocked":false,"is_test":true,
             "created_at":"2026-12-02T08:00:00Z",
             "reporter":{"user_id":"u-1","role":"WORKER","phone":"+970599000001","name":"أحمد","business_profile_id":null,
                         "worker_profile_id":7,"business_status":null,"is_verified":true,"is_active":true},
             "target":{"user_id":"u-2","role":"BUSINESS","phone":"+970599000002","name":"مخبز الأمل","business_profile_id":3,
                       "worker_profile_id":null,"business_status":"SUSPENDED","is_verified":false,"is_active":true},
             "job":{"id":"j-1","title":"تحميل بضائع","status":"CANCELLED","status_display":"ملغاة"},
             "resolution_action":"cancel_job","resolution_note":"فرصة وهمية","resolved_at":"2026-12-02T09:00:00Z"}
        """.trimIndent()
        val r = gson.fromJson(body, AdminReportResponse::class.java)
        assertEquals("JOB", r.targetType)
        assertEquals("فرصة وهمية أو احتيال", r.reasonDisplay)
        assertTrue(r.isTest)
        assertEquals(7, r.reporter?.workerProfileId)
        assertNull(r.reporter?.businessProfileId)
        assertEquals(3, r.target?.businessProfileId)
        assertEquals("SUSPENDED", r.target?.businessStatus)
        assertEquals("تحميل بضائع", r.job?.title)
        assertEquals(ReportAction.CANCEL_JOB, ReportAction.fromValue(r.resolutionAction))
    }

    @Test
    fun `resolve request body`() {
        val json: JsonObject = gson.toJsonTree(ReportResolveRequest("deactivate_worker", "تحرّش")).asJsonObject
        assertEquals("deactivate_worker", json["action"].asString)
        assertEquals("تحرّش", json["note"].asString)
    }

    @Test
    fun `open job report offers dismiss, cancel job and suspend business`() {
        assertEquals(
            listOf(ReportAction.DISMISS, ReportAction.CANCEL_JOB, ReportAction.SUSPEND_BUSINESS),
            ReportAction.offeredFor("OPEN", "JOB")
        )
    }

    @Test
    fun `open worker report offers dismiss and deactivate worker`() {
        assertEquals(listOf(ReportAction.DISMISS, ReportAction.DEACTIVATE_WORKER), ReportAction.offeredFor("OPEN", "WORKER"))
    }

    @Test
    fun `closed reports offer nothing`() {
        assertTrue(ReportAction.offeredFor("DISMISSED", "JOB").isEmpty())
        assertTrue(ReportAction.offeredFor("ACTIONED", "WORKER").isEmpty())
    }

    @Test
    fun `action values match the server`() {
        assertEquals(
            listOf("dismiss", "cancel_job", "suspend_business", "deactivate_worker"),
            ReportAction.entries.map { it.value }
        )
    }
}
