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
        } catch (e: JsonParseException) {
            val m = e.message.orEmpty()
            assertTrue(m, m.startsWith(DecodingErrors.MESSAGE) && m.contains(path))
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
        } catch (e: JsonParseException) {
            assertTrue(e.message!!.contains("\$.amount"))
            assertEquals(e.message, DecodingErrors.adminMessage(e))
        }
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
