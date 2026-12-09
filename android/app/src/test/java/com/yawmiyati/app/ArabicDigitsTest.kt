package com.yawmiyati.app

import com.yawmiyati.app.ui.utils.digitsOnly
import com.yawmiyati.app.ui.utils.isoDate
import com.yawmiyati.app.ui.utils.isoTime
import com.yawmiyati.app.ui.utils.toArabicNumerals
import com.yawmiyati.app.ui.utils.toWesternDigits
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import java.util.Locale

/** The job form shows Arabic-Indic digits; what it sends to the server stays ASCII. */
class ArabicDigitsTest {

    private lateinit var saved: Locale

    // A phone set to Arabic with Arabic-Indic numbers: String.format would write ٠-٩ here.
    @Before fun arabicPhone() { saved = Locale.getDefault(); Locale.setDefault(Locale.forLanguageTag("ar-PS-u-nu-arab")) }
    @After fun restore() = Locale.setDefault(saved)

    @Test fun `shown digits are Arabic-Indic`() = assertEquals("١٠", "10".toArabicNumerals())

    @Test fun `typed Arabic-Indic and Persian digits are kept as ASCII`() {
        assertEquals("2026-12-09", "٢٠٢٦-١٢-٠٩".toWesternDigits())
        assertEquals("45", "۴۵".toWesternDigits())
        assertEquals("abc", "abc".toWesternDigits())
    }

    @Test fun `workers count keeps only ASCII digits`() {
        assertEquals("12", "١٢".digitsOnly())
        assertEquals("305", "3٠5 x-".digitsOnly())
        assertEquals("", "".digitsOnly())
    }

    @Test fun `round trip shown and kept`() = assertEquals("0123456789", "0123456789".toArabicNumerals().toWesternDigits())

    @Test fun `date and time for the server are ASCII whatever the phone locale`() {
        assumeTrue("JVM formats this locale with Latin digits", "%d".format(1) != "1")
        assertEquals("2026-01-05", isoDate(2026, 1, 5))
        assertEquals("07:05", isoTime(7, 5))
        assertEquals("23:30", isoTime(23, 30))
    }
}
