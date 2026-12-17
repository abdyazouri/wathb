package com.yawmiyati.app

import com.yawmiyati.app.viewmodels.JobDates
import com.yawmiyati.app.viewmodels.JobFormInput
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import java.time.ZoneOffset

/** The opportunity form: no past dates (the calendar and the submit). */
class JobFormRulesTest {
    private val today = LocalDate.of(2026, 12, 17)

    private fun input(date: String) = JobFormInput("ع", "و", "ع", "غزة", date, "08:00", "14:00", 1, 50, "PER_DAY")

    @Test fun `no past dates`() {
        assertEquals(JobDates.PAST, input("2026-12-16").dateError(today))
        assertNull(input("2026-12-17").dateError(today))
        val millis = { d: LocalDate -> d.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli() }
        assertFalse(JobDates.selectable(millis(today.minusDays(1)), today))
        assertTrue(JobDates.selectable(millis(today), today))
    }
}
