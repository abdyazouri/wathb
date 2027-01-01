package com.yawmiyati.app

import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.formatArabicDayMonth
import com.yawmiyati.app.ui.utils.gazaDate
import com.yawmiyati.app.ui.utils.ltrIsolated
import com.yawmiyati.app.ui.utils.toShekels
import com.yawmiyati.app.ui.utils.toWholeShekels
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

/** The numbers and dates of the placement screens after the first hand run: amounts, references, Gaza dates. */
class PlacementFormatTest {
    private val nbsp = "\u00A0"

    // the separators are the plain comma and point: the app's font has no glyph for «٬» or «٫», and the fallback drew
    // «٢ ,٠١٥» with a gap; between Arabic-Indic digits the comma sits tight and keeps the number in one run
    @Test fun `amounts carry the thousands separator, no stray space, and no fraction when whole`() {
        assertEquals("١,١٢٠$nbsp₪", 112000L.toShekels())
        assertEquals("٢,٠١٥$nbsp₪", 201500L.toShekels())
        assertEquals("٨٠$nbsp₪", 8000L.toShekels())
        assertEquals("١,٢٥٠.٥٠$nbsp₪", 125050L.toShekels())
        assertEquals("١,٢٣٤,٥٦٧$nbsp₪", 123456700L.toShekels())
        assertEquals("٠$nbsp₪", 0L.toShekels())
        assertEquals("-٤٩.٩٩$nbsp₪", (-4999L).toShekels())
        assertEquals("٨٠$nbsp₪", 8000.toShekels())
        assertFalse(201500L.toShekels().contains(" "))  // no space inside the number
        assertFalse(201500L.toShekels().contains("\u066C"))
    }

    @Test fun `the monthly estimate is a whole number of shekels on one line`() {
        assertEquals("١,٧٣٣$nbsp₪", 173333L.toWholeShekels())  // 1733.33 → 1733
        assertEquals("٨٦٧$nbsp₪", 86667L.toWholeShekels())    // 866.67 → 867
        assertEquals("تقدير شهري للاطلاع: ١,٧٣٣$nbsp₪", "تقدير شهري للاطلاع: ${173333L.toWholeShekels()}")
    }

    @Test fun `a transaction reference is shown exactly as typed, isolated and left to right`() {
        assertEquals("\u2066TEST-1001\u2069", "TEST-1001".ltrIsolated())
        assertEquals("", "".ltrIsolated())
        val sentence = "سُجِّل الدفع برقم العملية ${"TEST-1001".ltrIsolated()}."
        assert(sentence.contains("TEST-1001"))  // Latin digits kept
        assert(!sentence.contains("١٠٠١"))
        assertEquals("\u2066•••• 1234\u2069", "•••• 1234".ltrIsolated())
    }

    @Test fun `a datetime is read as its Gaza date, never the UTC date`() {
        assertEquals("2027-01-01", gazaDate("2026-12-31T22:37:00Z"))          // 00:37 Gaza on 1 January
        assertEquals("2027-01-01", gazaDate("2027-01-01T00:37:00+02:00"))     // the server's own Gaza writing
        assertEquals("2026-12-31", gazaDate("2026-12-31T21:30:00Z"))          // 23:30 Gaza, still the 31st
        assertEquals("2027-01-01", gazaDate("2027-01-01"))                    // a plain date is kept
        assertEquals("2027-01-01", gazaDate("2027-01-01T00:30:00"))           // no offset: its own date
        assertEquals("١ يناير ٢٠٢٧", formatArabicDate("2026-12-31T22:37:00Z"))
        assertEquals("٣ يناير", formatArabicDayMonth("2027-01-03"))
    }
}
