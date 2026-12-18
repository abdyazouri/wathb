package com.yawmiyati.app

import androidx.compose.ui.graphics.Color
import com.yawmiyati.app.ui.theme.ErrorRed
import com.yawmiyati.app.ui.theme.ErrorRedContainer
import com.yawmiyati.app.ui.theme.Neutral50
import com.yawmiyati.app.ui.theme.Neutral900
import com.yawmiyati.app.ui.theme.OnDark
import com.yawmiyati.app.ui.theme.OnLight
import com.yawmiyati.app.ui.theme.WathbDeepTeal
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.theme.WathbTealLight
import com.yawmiyati.app.ui.theme.inkOn
import org.junit.Assert.assertEquals
import org.junit.Test

/** The admin's note boxes (NoteBox): their text reads on their background in both themes (ui/theme/Ink.kt). */
class InkTest {
    // What a note box sits on: colorScheme.surface of the light and the dark theme (Theme.kt).
    private val themes = mapOf("light" to Neutral50, "dark" to Neutral900)

    @Test fun `dark ink on the light note backgrounds, in both themes`() {
        // errorContainer is ErrorRedContainer in both schemes.
        for ((theme, surface) in themes) for (background in listOf(WathbGoldLight, WathbTealLight, ErrorRedContainer)) {
            assertEquals("$theme ${background.value}", OnLight, inkOn(background, surface))
        }
    }

    @Test fun `light ink on dark backgrounds`() {
        for ((_, surface) in themes) for (background in listOf(Neutral900, WathbDeepTeal, ErrorRed)) {
            assertEquals(OnDark, inkOn(background, surface))
        }
    }

    @Test fun `a translucent background is judged over the theme's surface`() {
        // fund «الأوعية»: error.copy(alpha = 0.12f), a pale red in the light theme and a dark one in the dark theme.
        val tint = ErrorRed.copy(alpha = 0.12f)
        assertEquals(OnLight, inkOn(tint, themes.getValue("light")))
        assertEquals(OnDark, inkOn(tint, themes.getValue("dark")))
        assertEquals(OnDark, inkOn(Color.Transparent, themes.getValue("dark")))
    }

    @Test fun `the conditional backgrounds keep a readable ink either way`() {
        // e.g. SmsScreen: if (r.ok) WathbTealLight else errorContainer; status SENT: WathbTealLight else WathbGoldLight.
        for ((_, surface) in themes) for (ok in listOf(true, false)) {
            assertEquals(OnLight, inkOn(if (ok) WathbTealLight else ErrorRedContainer, surface))
            assertEquals(OnLight, inkOn(if (ok) WathbTealLight else WathbGoldLight, surface))
        }
    }
}
