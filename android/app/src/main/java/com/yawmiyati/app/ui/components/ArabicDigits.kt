package com.yawmiyati.app.ui.components

import android.content.res.Configuration
import androidx.compose.material3.LocalTextStyle
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.RememberObserver
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.OffsetMapping
import androidx.compose.ui.text.input.TransformedText
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.unit.LayoutDirection
import com.yawmiyati.app.ui.utils.toArabicNumerals
import java.util.Locale

/** Arabic (Palestine) with Arabic-Indic digits (٠١٢٣٤٥٦٧٨٩), whatever language or numbers the phone is set to. */
val ARABIC_DIGITS_LOCALE: Locale = Locale.forLanguageTag("ar-PS-u-nu-arab")

/**
 * Shows the ASCII digits a field holds as Arabic-Indic digits. One character for one character,
 * so the cursor needs no mapping; the field's value (what is sent to the server) stays ASCII.
 */
object ArabicDigitsTransformation : VisualTransformation {
    override fun filter(text: AnnotatedString): TransformedText =
        TransformedText(AnnotatedString(text.text.toArabicNumerals()), OffsetMapping.Identity)
}

/**
 * Material's date and time pickers write their numbers (days, years, clock face, hour and minute)
 * with the JVM default locale and their headline with the configuration's locale, so on a phone
 * set to English, or to Arabic with Western digits, they show 0-9. Inside [content] both are
 * [ARABIC_DIGITS_LOCALE]; the default locale is put back when [content] leaves the screen.
 * Values read from the picker states are numbers, so nothing sent to the server changes.
 */
@Composable
fun ArabicDigitsPicker(content: @Composable () -> Unit) {
    // Set during composition (not in an effect) so the very first frame already uses it.
    remember { DefaultLocaleOverride(ARABIC_DIGITS_LOCALE) }
    val base = LocalConfiguration.current
    val configuration = remember(base) { Configuration(base).apply { setLocale(ARABIC_DIGITS_LOCALE) } }
    CompositionLocalProvider(LocalConfiguration provides configuration) { content() }
}

private class DefaultLocaleOverride(private val locale: Locale) : RememberObserver {
    private val previous: Locale = Locale.getDefault()

    init { Locale.setDefault(locale) }

    private fun restore() {
        // Only undo our own change (the system may have set a new language meanwhile).
        if (Locale.getDefault() == locale) Locale.setDefault(previous)
    }

    override fun onRemembered() {}
    override fun onForgotten() = restore()
    override fun onAbandoned() = restore()
}

/**
 * For a field holding a Latin code or number (e.g. a Jawwal Pay transaction number): the text keeps
 * its own left-to-right order but stays on the screen's start side (the right in Arabic), from the
 * empty field to the last character, while typing and after the keyboard closes. Without it the
 * field follows its first strong letter: on the right while empty or holding only digits, jumping
 * to the left once a Latin letter is typed.
 */
@Composable
fun latinFieldTextStyle(): TextStyle {
    val align = if (LocalLayoutDirection.current == LayoutDirection.Rtl) TextAlign.Right else TextAlign.Left
    return LocalTextStyle.current.merge(TextStyle(textDirection = TextDirection.Ltr, textAlign = align))
}
