package com.yawmiyati.app

import com.google.gson.reflect.TypeToken
import com.yawmiyati.app.data.admin.CategoryRules
import com.yawmiyati.app.data.api.CategoryBody
import com.yawmiyati.app.data.api.CategoryRow
import com.yawmiyati.app.data.api.DecodingException
import com.yawmiyati.app.data.api.TolerantJson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/** «القطاعات» (admin): the JSON of backend jobs/admin_categories.py and the rules of iOS CategoriesView.swift. */
class CategoriesAdminTest {
    private val gson = TolerantJson.gson

    /** category_json as the server writes it; [drop] leaves keys out. */
    private fun category(drop: Set<String> = emptySet(), extra: Map<String, String> = emptyMap()): String {
        val fields = linkedMapOf(
            "id" to "7", "code" to "\"CONSTRUCTION\"", "name_ar" to "\"البناء\"", "name_en" to "\"Construction\"",
            "keywords" to "\"building, رمل\"", "sort_order" to "30", "active" to "true",
            "usage" to """{"jobs": 4, "businesses": 2}""", "usage_display" to "\"4 فرص عمل، 2 منشآت\"",
            "can_delete" to "false", "can_stop" to "true",
        )
        fields.putAll(extra)
        drop.forEach { fields.remove(it) }
        return fields.entries.joinToString(", ", "{", "}") { "\"${it.key}\": ${it.value}" }
    }

    private fun read(json: String): CategoryRow = gson.fromJson(json, CategoryRow::class.java)

    @Test fun `a category decodes as the server writes it`() {
        val rows: List<CategoryRow> = gson.fromJson("[${category()}]", object : TypeToken<List<CategoryRow>>() {}.type)
        val c = rows.single()
        assertEquals(7, c.id)
        assertEquals("CONSTRUCTION", c.code)
        assertEquals("Construction", c.nameEn)
        assertEquals(30, c.sortOrder)
        assertTrue(c.active && c.canStop)
        assertFalse(c.canDelete)
    }

    @Test fun `an unused sector reads its empty usage, a missing flag is an error`() {
        val c = read(category(drop = setOf("usage_display"), extra = mapOf("usage" to "{}", "can_delete" to "true")))
        assertEquals("", c.usageDisplay)
        assertEquals("غير مستعمل بعد", CategoryRules.usageLine(c))
        for (key in listOf("can_delete", "can_stop", "active", "sort_order")) {
            try {
                read(category(drop = setOf(key)))
                fail("read without $key")
            } catch (e: DecodingException) {
                assertTrue(e.path, e.path.contains(key))
            }
        }
    }

    @Test fun `the card's lines and buttons`() {
        val c = read(category())
        assertEquals("مفعّل", CategoryRules.status(c))
        assertEquals("الترتيب ٣٠ · CONSTRUCTION", CategoryRules.orderLine(c))
        assertEquals("مستعمل في: 4 فرص عمل، 2 منشآت", CategoryRules.usageLine(c))
        assertEquals("إيقاف", CategoryRules.toggleLabel(c))
        val stopped = c.copy(active = false)
        assertEquals("موقوف", CategoryRules.status(stopped))
        assertEquals("إعادة التفعيل", CategoryRules.toggleLabel(stopped))
        assertEquals("أُوقف القطاع", CategoryRules.toggledMessage(false))
        assertEquals("أُعيد تفعيل القطاع", CategoryRules.toggledMessage(true))
        assertEquals("«البناء» لم يُستعمل في أي سجل، فيُحذف نهائيًا.", CategoryRules.deleteMessage(c))
        assertEquals("الرمز: CONSTRUCTION (لا يتغيّر)", CategoryRules.codeLine(c))
    }

    @Test fun `the form opens empty or with the sector, and needs both names`() {
        assertEquals(listOf("", "", "", ""), CategoryRules.initialFields(null))
        assertEquals(listOf("البناء", "Construction", "building, رمل", "30"), CategoryRules.initialFields(read(category())))
        assertTrue(CategoryRules.canSave("البناء", "Construction"))
        assertFalse(CategoryRules.canSave(" ", "Construction"))
        assertFalse(CategoryRules.canSave("البناء", ""))
    }

    @Test fun `the body sent is trimmed, the order in ASCII and left out when empty`() {
        val body = CategoryRules.body(" البناء ", "Construction\n", " ", "٤٥")
        assertEquals(CategoryBody("البناء", "Construction", "", 45), body)
        assertEquals("""{"name_ar":"البناء","name_en":"Construction","keywords":"","sort_order":45}""", gson.toJson(body))
        assertNull(CategoryRules.body("أ", "A", "", "").sortOrder)
        assertEquals("""{"name_ar":"أ","name_en":"A","keywords":""}""", gson.toJson(CategoryRules.body("أ", "A", "", "")))
        // Stop / reactivate sends only "active".
        assertEquals("""{"active":false}""", gson.toJson(CategoryBody(active = false)))
    }
}
