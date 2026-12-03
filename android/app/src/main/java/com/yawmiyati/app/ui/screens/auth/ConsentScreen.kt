package com.yawmiyati.app.ui.screens.auth

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp

// Same text and version as backend accounts/consent.py and ios RegisterViews.swift (the server records the version).
const val CONSENT_VERSION = 2

const val PRIVACY_POLICY_URL = "https://wathb.quotefather.com/privacy"

private val CONSENT_TEXT = """
شروط الاستخدام وسياسة الخصوصية — وَثْب

باستخدامك لتطبيق وَثْب، فإنك توافق على ما يلي:

١. جمع البيانات
نجمع رقم هاتفك وبيانات ملفك الشخصي وسجل عملك على المنصة.

٢. استخدام البيانات
تُستخدم بياناتك لمطابقتك بأصحاب العمل، وإدارة المدفوعات، وتحسين الخدمة، وضمان سلامة المنصة.

٣. حماية بياناتك
لا نبيع بياناتك ولا نشاركها مع أطراف خارجية لأغراض تجارية.
حاضنتنا Tech for Palestine تطّلع، عبر لوحة متابعة للقراءة فقط، على أسماء المنشآت والعمال، وعناوين فرص العمل، وحالة العمل والأجور، دون أرقام الهواتف أو الهويات أو بيانات المحافظ أو أرقام العمليات أو نصوص الاعتراضات.

٤. حقوقك
يحق لك حذف حسابك وبياناتك في أي وقت من «حسابي ← حذف حسابي» في التطبيق، أو بالتواصل مع الدعم.

٥. التعديلات
قد نُحدِّث هذه الشروط ونُخطرك بأي تغييرات جوهرية.

بالمتابعة، تؤكد أنك قرأت هذه الشروط وتوافق عليها.
""".trimIndent()

/**
 * The consent: before registering, or for a signed-in account that has not accepted the current
 * version ([forExistingAccount]; then «رجوع» signs out). Nothing goes on without the 18+ box.
 */
@Composable
fun ConsentScreen(
    onAccepted: (consentVersion: Int) -> Unit,
    onBack: () -> Unit,
    forExistingAccount: Boolean = false,
    busy: Boolean = false,
    error: String? = null,
) {
    var checked by remember { mutableStateOf(false) }

    Scaffold { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(horizontal = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Top,
        ) {
            Spacer(Modifier.height(32.dp))

            Text(
                text = if (forExistingAccount) "تحديث الشروط وسياسة الخصوصية" else "الشروط والأحكام",
                style = MaterialTheme.typography.headlineMedium,
                fontWeight = FontWeight.Bold,
                color = MaterialTheme.colorScheme.primary,
            )

            if (forExistingAccount) {
                Spacer(Modifier.height(8.dp))
                Text(
                    text = "حدّثنا الشروط وسياسة الخصوصية. اقرأها ووافق عليها لتتابع استخدام وَثْب.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            Spacer(Modifier.height(16.dp))

            Column(
                modifier = Modifier
                    .weight(1f)
                    .verticalScroll(rememberScrollState())
            ) {
                Text(
                    text = CONSENT_TEXT,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Spacer(Modifier.height(16.dp))
            }

            Spacer(Modifier.height(16.dp))

            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Checkbox(
                    checked = checked,
                    onCheckedChange = { checked = it },
                    enabled = !busy,
                )
                Text(
                    text = ageAndPrivacyLabel(MaterialTheme.colorScheme.primary),
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier
                        .padding(start = 4.dp)
                        .clickable(enabled = !busy) { checked = !checked },
                )
            }

            if (error != null) {
                Spacer(Modifier.height(8.dp))
                Text(error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            }

            Spacer(Modifier.height(12.dp))

            Button(
                onClick = { onAccepted(CONSENT_VERSION) },
                enabled = checked && !busy,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(
                    if (forExistingAccount) "موافقة ومتابعة" else "أكمل التسجيل",
                    style = MaterialTheme.typography.labelLarge,
                )
            }

            Spacer(Modifier.height(8.dp))

            TextButton(onClick = onBack, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                Text(
                    if (forExistingAccount) "تسجيل الخروج" else "رجوع",
                    color = MaterialTheme.colorScheme.primary,
                )
            }

            Spacer(Modifier.height(24.dp))
        }
    }
}

/** «أؤكد أن عمري 18 سنة فأكثر، وأوافق على سياسة الخصوصية», the policy words a link to the website. */
private fun ageAndPrivacyLabel(linkColor: Color) = buildAnnotatedString {
    append("أؤكد أن عمري 18 سنة فأكثر، وأوافق على ")
    withLink(
        LinkAnnotation.Url(
            PRIVACY_POLICY_URL,
            TextLinkStyles(SpanStyle(color = linkColor, textDecoration = TextDecoration.Underline)),
        )
    ) { append("سياسة الخصوصية") }
}
