package com.yawmiyati.app.ui.screens.admin

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.yawmiyati.app.data.admin.AdminProgrammesRepository
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.admin.BusinessProgrammeProfile
import com.yawmiyati.app.data.admin.ProgrammeLabels
import com.yawmiyati.app.data.api.AdminBusinessProfile
import com.yawmiyati.app.ui.components.latinFieldTextStyle
import com.yawmiyati.app.ui.screens.admin.reserve.MenuField
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import kotlinx.coroutines.launch

/**
 * «فئة المنشأة وقدرتها» on the admin business page: the category of its work opportunities and how many Wathb workers a
 * day it can take (programme suggestions and the weekly cap: capacity × operating days), its support wallet, and
 * whether donors may see its name.
 */
@Composable
internal fun BusinessProgrammeProfileSection(business: AdminBusinessProfile) {
    val repository = remember { AdminProgrammesRepository() }
    var category by remember(business.id) { mutableStateOf(business.category.orEmpty()) }
    var capacity by remember(business.id) { mutableStateOf(business.capacity?.toString().orEmpty()) }
    var publicName by remember(business.id) { mutableStateOf(business.publicNameConsent ?: false) }
    var wallet by remember(business.id) { mutableStateOf(business.supportWallet.orEmpty()) }
    var provider by remember(business.id) { mutableStateOf(business.supportWalletProvider ?: "JAWWAL_PAY") }
    var busy by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf<String?>(null) }
    var failed by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val rules by AppRules.current.collectAsState()  // the server's sectors
    LaunchedEffect(Unit) { if (rules == null) AppRules.refresh() }
    val capacityInvalid = BusinessProgrammeProfile.capacityInvalid(capacity)

    Column(Modifier.padding(top = 8.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("فئة المنشأة وقدرتها", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
        MenuField("الفئة", category, listOf("" to "بلا فئة") + ProgrammeLabels.categories, { category = it },
            placeholder = "اختر")
        OutlinedTextField(
            value = capacity, onValueChange = { capacity = it }, label = { Text("القدرة: عدد عمال وَثْب في اليوم") },
            singleLine = true, isError = capacityInvalid,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth()
        )
        if (capacityInvalid) {
            Text(BusinessProgrammeProfile.CAPACITY_ERROR, style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error)
        }
        Text("محفظة استلام الدعم", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold,
            modifier = Modifier.padding(top = 6.dp))
        OutlinedTextField(
            value = wallet, onValueChange = { wallet = it }, label = { Text("رقم المحفظة") }, singleLine = true,
            textStyle = latinFieldTextStyle(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
            modifier = Modifier.fillMaxWidth()
        )
        MenuField("المزوّد", provider, BusinessProgrammeProfile.PROVIDERS, { provider = it })
        Muted("يدفع صندوق وَثْب إليها حصة المنشأة يوميًا. للمشرف فقط: لا تظهر للمتبرعين ولا للمؤسسات ولا في التقارير.")
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("إظهار اسم المنشأة للمتبرعين", Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
            Switch(checked = publicName, onCheckedChange = { publicName = it })
        }
        Muted("بموافقة المنشأة فقط. بدونها تظهر في بوابة المتبرع «منشأة بناء وترميم ٢» مثلًا.")
        message?.let {
            Text(it, style = MaterialTheme.typography.bodyMedium,
                color = if (failed) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary)
        }
        Button(
            enabled = !busy && !capacityInvalid, modifier = Modifier.fillMaxWidth(),
            onClick = {
                busy = true
                message = null
                scope.launch {
                    val request = BusinessProgrammeProfile.request(category, capacity, publicName, wallet, provider)
                    when (val r = repository.setProgrammeProfile(business.id, request)) {
                        is AdminResult.Success -> {
                            val saved = r.data
                            category = saved.category
                            capacity = saved.capacity?.toString().orEmpty()
                            publicName = saved.publicNameConsent ?: publicName
                            wallet = saved.supportWallet ?: wallet
                            failed = false
                            message = "حُفظ"
                        }
                        is AdminResult.Error -> { failed = true; message = r.message }
                    }
                    busy = false
                }
            }
        ) {
            if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onPrimary)
            else Text("حفظ")
        }
    }
}
