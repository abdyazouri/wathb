package com.yawmiyati.app

import com.google.gson.reflect.TypeToken
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.admin.AppErrorRules
import com.yawmiyati.app.data.api.AppErrorRow
import com.yawmiyati.app.data.api.DecodingException
import com.yawmiyati.app.data.api.TolerantJson
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import retrofit2.Response

/** «أخطاء قراءة الردود» (admin): the JSON of backend audit/client_errors.py and the words of iOS AppErrorsView.swift. */
class AppErrorsAdminTest {
    private val gson = TolerantJson.gson

    private val json = """[{"id": 12, "code": "A-3F9A2C", "path": "${'$'}.wage.amount", "endpoint": "wages/12/",
        "platform": "android", "app_version": "1.4.0", "count": 3, "first_seen": "2026-12-17T08:00:00+00:00",
        "last_seen": "2026-12-18T09:30:00.123456+00:00"},
        {"id": 11, "code": "I-00AA11", "path": "", "endpoint": "", "platform": "ios", "app_version": "",
        "count": 1, "first_seen": "2026-12-01T08:00:00+00:00", "last_seen": "2026-12-01T08:00:00+00:00"}]"""

    private fun read(text: String): List<AppErrorRow> = gson.fromJson(text, object : TypeToken<List<AppErrorRow>>() {}.type)

    @Test fun `the list decodes as the server writes it`() {
        val rows = read(json)
        assertEquals(2, rows.size)
        assertEquals("A-3F9A2C", rows[0].code)
        assertEquals("\$.wage.amount", rows[0].path)
        assertEquals("1.4.0", rows[0].appVersion)
        assertEquals(3, rows[0].count)
        assertEquals(emptyList<AppErrorRow>(), read("[]"))
    }

    @Test fun `a missing count is an error, never zero`() {
        try {
            read("""[{"id": 1, "code": "A-1", "path": "", "endpoint": "", "platform": "ios", "app_version": "",
                "first_seen": "2026-12-01T08:00:00+00:00", "last_seen": "2026-12-01T08:00:00+00:00"}]""")
            fail("read without count")
        } catch (e: DecodingException) {
            assertTrue(e.path, e.path.contains("count"))
        }
    }

    @Test fun `the card's lines and the empty sentence`() {
        val (android, ios) = read(json)
        assertEquals("أندرويد", AppErrorRules.platform(android))
        assertEquals("آيفون", AppErrorRules.platform(ios))
        assertEquals("wages/12/ · نسخة 1.4.0", AppErrorRules.versionLine(android))
        assertTrue(AppErrorRules.countLine(android), AppErrorRules.countLine(android).startsWith("٣ مرة · آخرها "))
        assertEquals("لا أخطاء مسجّلة في آخر ٣٠ يومًا.", AppErrorRules.emptyMessage(" "))
        assertEquals("لا خطأ بهذا الرمز.", AppErrorRules.emptyMessage("A-3F"))
    }

    @Test fun `the code is sent trimmed, and not at all when blank`() = runBlocking {
        val asked = mutableListOf<String?>()
        val api = fakeToolsApi { method, args ->
            assertEquals("appErrors", method)
            asked += args[0] as String?
            Response.success(emptyList<AppErrorRow>())
        }
        val repository = AdminToolsRepository(api)
        assertTrue(repository.appErrors("  ") is AdminResult.Success)
        repository.appErrors(" a-3f ")
        assertNull(asked[0])
        assertEquals("a-3f", asked[1])
    }
}
