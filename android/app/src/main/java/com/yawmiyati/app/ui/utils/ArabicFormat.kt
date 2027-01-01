package com.yawmiyati.app.ui.utils

import java.util.Locale

private val WESTERN = charArrayOf('0', '1', '2', '3', '4', '5', '6', '7', '8', '9')
private val ARABIC  = charArrayOf('٠', '١', '٢', '٣', '٤', '٥', '٦', '٧', '٨', '٩')

fun String.toArabicNumerals(): String = buildString {
    for (c in this@toArabicNumerals) {
        val i = WESTERN.indexOf(c)
        append(if (i >= 0) ARABIC[i] else c)
    }
}

/**
 * The reverse of [toArabicNumerals]: Arabic-Indic (٠-٩) and Persian (۰-۹) digits become ASCII,
 * so whatever the keyboard types, the value kept and sent to the server is "0"-"9".
 */
fun String.toWesternDigits(): String = buildString {
    for (c in this@toWesternDigits) {
        append(
            when (c) {
                in '٠'..'٩' -> '0' + (c - '٠')
                in '۰'..'۹' -> '0' + (c - '۰')
                else -> c
            }
        )
    }
}

/** A whole number typed by the user, kept as ASCII digits only ("١٢a" → "12"). */
fun String.digitsOnly(): String = toWesternDigits().filter { it in '0'..'9' }

/** "YYYY-MM-DD" for the server, always in ASCII digits (String.format would follow the phone's locale). */
fun isoDate(year: Int, month: Int, day: Int): String =
    String.format(Locale.ROOT, "%04d-%02d-%02d", year, month, day)

/** "HH:MM" (24-hour) for the server, always in ASCII digits. */
fun isoTime(hour: Int, minute: Int): String = String.format(Locale.ROOT, "%02d:%02d", hour, minute)

fun Int.toArabic(): String = toString().toArabicNumerals()
fun Long.toArabic(): String = toString().toArabicNumerals()

private val MONTH_NAMES = listOf(
    "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
    "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"
)

/** Gaza's clock: the one calendar the app's dates are read in, whatever the phone or the server wrote. */
val GAZA: java.time.ZoneId = java.time.ZoneId.of("Asia/Gaza")

/**
 * "YYYY-MM-DD" of an ISO value, as a Gaza date: a plain date is kept as it is; a datetime with an offset
 * ("2026-12-31T22:37:00Z", "2027-01-01T00:37:00+02:00") is moved to Gaza time first, so a decision taken at
 * 00:37 on 1 January never reads as 31 December. A datetime without an offset is read by its own date.
 */
fun gazaDate(iso: String): String {
    if (iso.length <= 10 || !iso.contains('T')) return iso.take(10)
    return try {
        java.time.OffsetDateTime.parse(iso).atZoneSameInstant(GAZA).toLocalDate().toString()
    } catch (e: Exception) {
        iso.take(10)
    }
}

/** Accepts "YYYY-MM-DD" or a full ISO datetime and returns "١٦ أكتوبر ٢٠٢٦" (the Gaza date, see [gazaDate]). */
fun formatArabicDate(isoDate: String): String {
    return try {
        val datePart = gazaDate(isoDate)
        val parts = datePart.split("-")
        val year  = parts[0].toInt()
        val month = parts[1].toInt()
        val day   = parts[2].toInt()
        "${day.toArabic()} ${MONTH_NAMES[month - 1]} ${year.toArabic()}"
    } catch (e: Exception) {
        isoDate
    }
}

/**
 * A short span of days: "٥ – ١١ ديسمبر" in one month, "٢٨ نوفمبر – ٤ ديسمبر" across months,
 * full dates across years. Inputs are "YYYY-MM-DD" (or ISO datetimes).
 */
fun formatArabicDayRange(startIso: String, endIso: String): String {
    return try {
        val (sy, sm, sd) = startIso.take(10).split("-").map { it.toInt() }
        val (ey, em, ed) = endIso.take(10).split("-").map { it.toInt() }
        when {
            sy != ey -> "${formatArabicDate(startIso)} – ${formatArabicDate(endIso)}"
            sm != em -> "${sd.toArabic()} ${MONTH_NAMES[sm - 1]} – ${ed.toArabic()} ${MONTH_NAMES[em - 1]}"
            else -> "${sd.toArabic()} – ${ed.toArabic()} ${MONTH_NAMES[em - 1]}"
        }
    } catch (e: Exception) {
        "${formatArabicDate(startIso)} – ${formatArabicDate(endIso)}"
    }
}

/** 12-hour clock: "07:00:00" → "٧:٠٠ صباحًا", "13:30" → "١:٣٠ مساءً", "00:15" → "١٢:١٥ صباحًا". */
fun formatArabicTime(isoTime: String): String {
    return try {
        val (h, m) = isoTime.take(5).split(":").map { it.toInt() }
        val hour12 = if (h % 12 == 0) 12 else h % 12
        val period = if (h < 12) "صباحًا" else "مساءً"
        "${hour12.toArabic()}:${m.toString().padStart(2, '0').toArabicNumerals()} $period"
    } catch (e: Exception) {
        isoTime.take(5).toArabicNumerals()
    }
}

/** "٣ يناير": a day and its month, for a line that already says the year is this one. */
fun formatArabicDayMonth(isoDate: String): String {
    return try {
        val (_, month, day) = gazaDate(isoDate).split("-").map { it.toInt() }
        "${day.toArabic()} ${MONTH_NAMES[month - 1]}"
    } catch (e: Exception) {
        formatArabicDate(isoDate)
    }
}

/** "250 ILS" from server → "٢٥٠ ₪" */
fun String.toArabicAmountDisplay(): String = replace("ILS", "₪").toArabicNumerals()

private const val NBSP = '\u00A0'
// The app's font (Thmanyah Sans) has no glyph for «٬» (U+066C) or «٫» (U+066B): the system fallback drew them with a
// gap («٢ ,٠١٥»). The plain comma and point, which the font carries, sit tight between Arabic-Indic digits.
private const val ARABIC_THOUSANDS = ","
private const val ARABIC_DECIMAL = "."

/**
 * The app's one money formatter from agorot: "١,١٢٠ ₪", "١,٢٥٠.٥٠ ₪", "٨٠ ₪". Thousands are separated, whole amounts
 * carry no fraction, and the shekel sign is attached with a no-break space so it never wraps alone.
 */
fun Long.toShekels(): String {
    val sign = if (this < 0) "-" else ""
    val abs = kotlin.math.abs(this)
    val major = (abs / 100).toString().reversed().chunked(3).joinToString(ARABIC_THOUSANDS).reversed()
    val minor = abs % 100
    val number = if (minor == 0L) major else major + ARABIC_DECIMAL + minor.toString().padStart(2, '0')
    return sign + number.toArabicNumerals() + NBSP + "₪"
}

fun Int.toShekels(): String = toLong().toShekels()

/** Agorot rounded to the nearest whole shekel, then [toShekels]: "١٬٧٣٣ ₪" for an estimate. */
fun Long.toWholeShekels(): String = ((this + 50) / 100 * 100).toShekels()

/**
 * A value kept exactly as typed inside an Arabic sentence (a transaction number, a wallet's last digits): Latin
 * digits, left to right, isolated from the text around it (U+2066 … U+2069), so "TEST-1001" never becomes «١٠٠١-TEST».
 */
fun String.ltrIsolated(): String = if (isEmpty()) this else "\u2066$this\u2069"

/** wage_amount (minor units) → "٢٥٠ ₪ / يوم" */
fun formatArabicWage(minorUnits: Long, currency: String, basis: String): String {
    val major = (minorUnits / 100).toArabic()
    val sym = if (currency == "ILS") "₪" else currency
    val basisAr = when (basis) {
        "PER_DAY"  -> "/ يوم"
        "PER_HOUR" -> "/ ساعة"
        "PER_TASK" -> "/ مهمة"
        else       -> ""
    }
    return "$major $sym $basisAr"
}

/** "+970599123456" → "0599123456" (how people type and read Palestinian mobiles); null → "". */
fun String?.toLocalPhone(): String = when {
    this.isNullOrBlank() -> ""
    startsWith("+970") -> "0" + removePrefix("+970")
    startsWith("+972") -> "0" + removePrefix("+972")
    else -> this
}
