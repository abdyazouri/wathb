package com.yawmiyati.app.ui.theme

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.compositeOver
import androidx.compose.ui.graphics.luminance

/**
 * The text colour on [background]: dark ink (OnLight) on a light background, light ink (OnDark) on a dark one, whichever
 * contrasts more (WCAG ratio). A translucent background is judged as it shows over [behind]. For a background that is
 * not one of the theme's own colours (WathbGoldLight in the dark theme, say), where Material's contentColorFor falls
 * back to the ambient colour, near-white in the dark theme.
 */
fun inkOn(background: Color, behind: Color): Color {
    val shown = if (background.alpha < 1f) background.compositeOver(behind) else background
    return if (contrast(shown, OnLight) >= contrast(shown, OnDark)) OnLight else OnDark
}

/**
 * An icon's colour on [background]: the brand's [brand] colour while it stands out from it (WCAG 3:1 for icons), else the
 * ink that reads on it. On the admin rows' light-teal box that is the deep teal in the light theme and dark ink in the
 * dark theme, whose teal is too light for the box.
 */
fun iconTintOn(background: Color, brand: Color, behind: Color): Color =
    if (contrast(brand, background) >= 3f) brand else inkOn(background, behind)

private fun contrast(a: Color, b: Color): Float {
    val (la, lb) = a.luminance() to b.luminance()
    return (maxOf(la, lb) + 0.05f) / (minOf(la, lb) + 0.05f)
}
