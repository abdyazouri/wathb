package com.yawmiyati.app.ui.screens.admin.tools

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDirection

/** A Latin text (a code, a path, a number) kept in its left-to-right order. */
internal fun TextStyle.ltr(): TextStyle = copy(textDirection = TextDirection.Ltr)

/** A whole line of Latin text, left to right and on the left (iOS: LTR, aligned to the trailing edge). */
@Composable
internal fun LtrLine(text: String, style: TextStyle, color: Color = Color.Unspecified) {
    Text(text, Modifier.fillMaxWidth(), style = style.copy(textDirection = TextDirection.Ltr, textAlign = TextAlign.Left),
        color = color)
}
