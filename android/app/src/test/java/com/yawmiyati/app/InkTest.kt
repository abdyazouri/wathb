package com.yawmiyati.app

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import com.yawmiyati.app.ui.theme.ErrorRed
import com.yawmiyati.app.ui.theme.ErrorRedContainer
import com.yawmiyati.app.ui.theme.Neutral50
import com.yawmiyati.app.ui.theme.Neutral900
import com.yawmiyati.app.ui.theme.OnDark
import com.yawmiyati.app.ui.theme.OnLight
import com.yawmiyati.app.ui.theme.WathbDeepTeal
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.theme.WathbTeal
import com.yawmiyati.app.ui.theme.WathbTealLight
import com.yawmiyati.app.ui.theme.iconTintOn
import com.yawmiyati.app.ui.theme.inkOn
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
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

    @Test fun `the admin rows' icon on its light-teal box, in both themes`() {
        // AdminToolRow: the box is WathbTealLight; the dark theme's primary (WathbTeal) barely differed from it.
        for ((_, surface) in themes) assertEquals(OnLight, inkOn(WathbTealLight, surface))
        assertTrue(contrastRatio(OnLight, WathbTealLight) > 4.5f)
        assertTrue(contrastRatio(WathbTeal, WathbTealLight) < 3f)
    }

    @Test fun `the admin rows' icon keeps the brand teal in the light theme`() {
        // Theme.kt: primary is WathbDeepTeal in the light scheme and WathbTeal in the dark one.
        assertEquals(WathbDeepTeal, iconTintOn(WathbTealLight, WathbDeepTeal, themes.getValue("light")))
        assertEquals(OnLight, iconTintOn(WathbTealLight, WathbTeal, themes.getValue("dark")))
        assertTrue(contrastRatio(WathbDeepTeal, WathbTealLight) >= 3f)
    }

    private fun contrastRatio(a: Color, b: Color): Float {
        val (la, lb) = a.luminance() to b.luminance()
        return (maxOf(la, lb) + 0.05f) / (minOf(la, lb) + 0.05f)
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
