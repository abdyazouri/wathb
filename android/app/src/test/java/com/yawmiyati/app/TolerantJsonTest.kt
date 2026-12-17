package com.yawmiyati.app

import com.google.gson.JsonParseException
import com.yawmiyati.app.data.api.DecodingErrors
import com.yawmiyati.app.data.api.DisplayOnly
import com.yawmiyati.app.data.api.ReserveSummaryResponse
import com.yawmiyati.app.data.api.TolerantJson
import com.yawmiyati.app.data.api.WageObligationResponse
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/** A display-only text reads "" when missing, null or mistyped; money, IDs and states never get a default: the
 *  error names the key path. */
class TolerantJsonTest {
    private val gson = TolerantJson.gson
    private val wage = """"id": "w-1", "assignment": "a-1", "worker_phone": "+970599111222", "amount": 5000,
        "currency": "ILS", "amount_display": "٥٠ ₪", "due_date": "2026-12-19", "status": "DUE",
        "created_at": "2026-12-19T12:00:00Z""""

    private fun fails(json: String, path: String) {
        try {
            gson.fromJson(json, WageObligationResponse::class.java)
            fail("read: $json")
        } catch (e: com.yawmiyati.app.data.api.DecodingException) {
            assertTrue(e.path, e.path.contains(path))
        }
    }

    @Test fun `display-only texts read empty, declared defaults stand, new fields are ignored`() {
        val w = gson.fromJson("{$wage, \"job_title\": null, \"new_field\": 1}", WageObligationResponse::class.java)
        assertEquals("", w.jobTitle)                     // display-only
        assertEquals(emptyList<Any>(), w.declarations)   // declared default in the model
        assertNull(w.workerName)                         // optional
        assertEquals(5000L, w.amount)
        val mistyped = gson.fromJson("{$wage, \"job_title\": {\"x\": 1}}", WageObligationResponse::class.java)
        assertEquals("", mistyped.jobTitle)
    }

    @Test fun `money, ids and states never get a default`() {
        fails("{${wage.replace("\"amount\": 5000,", "")}, \"job_title\": \"ف\"}", "\$.amount")  // not a silent 0
        fails("{${wage.replace("\"amount\": 5000", "\"amount\": \"خمسون\"")}, \"job_title\": \"ف\"}", "\$.amount")
        fails("{${wage.replace("\"id\": \"w-1\",", "")}, \"job_title\": \"ف\"}", "\$.id")
        fails("{${wage.replace("\"status\": \"DUE\"", "\"status\": null")}, \"job_title\": \"ف\"}", "\$.status")
        fails("{${wage.replace("\"amount_display\": \"٥٠ ₪\",", "")}, \"job_title\": \"ف\"}", "\$.amount_display")
        fails("{$wage, \"job_title\": \"ف\", \"declarations\": null}", "\$.declarations")  // declared default: absent only
    }

    @Test fun `nested money fails with its path and the message reaches the screen`() {
        try {
            val m = """{"amount": 0, "display": "٠ ₪"}"""
            gson.fromJson("""{"enabled": true, "show": true, "merchant": {"wallet": "0599", "provider": "J"},
                "accounts": [{"id": 1, "programme": {"id": 1, "name": "ب"}, "free": {"display": "٥٠ ₪"},
                "committed": $m, "held": $m, "total": $m, "seats": [], "refunds": [], "entries": []}]}""",
                ReserveSummaryResponse::class.java)
            fail("read")
        } catch (e: com.yawmiyati.app.data.api.DecodingException) {
            assertTrue(e.path.contains("\$.amount"))
            assertEquals("${DecodingErrors.MESSAGE}\n${e.path}", DecodingErrors.adminMessage(e))
        }
    }

    @Test fun `workers and businesses see a code, admins and Debug builds the path`() {
        val path = "حقل ناقص: \$.amount (MoneyAmount)"
        val code = DecodingErrors.code(path)
        assertTrue(code.matches(Regex("A-[0-9A-F]{6}")))
        assertEquals(code, DecodingErrors.code(path))  // stable: a code a user sends matches the log
        assertEquals("${DecodingErrors.MESSAGE}\nرمز الخطأ: $code", DecodingErrors.text(path, false))
        assertFalse(DecodingErrors.text(path, false).contains("\$.amount"))
        assertEquals("${DecodingErrors.MESSAGE}\n$path", DecodingErrors.text(path, true))
        assertEquals("${DecodingErrors.MESSAGE}\n$path",
            DecodingErrors.adminMessage(com.yawmiyati.app.data.api.DecodingException(path)))
    }

    @Test fun `the flags that would skip a step are required even with a declared default`() {
        val user = """{"id": 1, "phone": "+970599", "role": "WORKER", "is_verified": true, "date_joined": "2026-01-01",
            "must_change_password": false, "consent_required": false, "phone_verified": true}"""
        gson.fromJson(user, com.yawmiyati.app.data.api.UserResponse::class.java)
        for (key in listOf("must_change_password", "consent_required", "phone_verified")) {
            try {
                gson.fromJson(user.replace("\"$key\"", "\"x_$key\""), com.yawmiyati.app.data.api.UserResponse::class.java)
                fail(key)
            } catch (e: com.yawmiyati.app.data.api.DecodingException) {
                assertTrue(e.path.contains(key))
            }
        }
        try {
            gson.fromJson("""{"min_supported_version_code": 0}""", com.yawmiyati.app.data.api.AppConfigResponse::class.java)
            fail("phone_verification_required")
        } catch (e: com.yawmiyati.app.data.api.DecodingException) {
            assertTrue(e.path.contains("phone_verification_required"))
        }
        // The safe side keeps its declared default: absent show hides the screen.
        val s = gson.fromJson("""{"enabled": true, "merchant": {"wallet": "0599", "provider": "J"}}""", ReserveSummaryResponse::class.java)
        assertFalse(s.show)
    }

    @Test fun `the display-only list`() {
        assertTrue(DisplayOnly.allows("jobTitle"))
        assertFalse(DisplayOnly.allows("deadline"))
        assertFalse(DisplayOnly.allows("returnDeadline"))
        assertTrue(DisplayOnly.allows("statusDisplay"))
        assertFalse(DisplayOnly.allows("amountDisplay"))
        assertFalse(DisplayOnly.allows("status"))
        assertFalse(DisplayOnly.allows("id"))
    }
}

/** An unreadable answer is reported once per code (and never from the tests: the reporter is on only after start). */
class ErrorReporterTest {
    @Test fun `off until the app starts`() {
        assertFalse(com.yawmiyati.app.data.api.ErrorReporter.enabled)
    }
}
