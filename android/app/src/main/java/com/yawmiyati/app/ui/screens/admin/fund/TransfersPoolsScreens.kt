package com.yawmiyati.app.ui.screens.admin.fund

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material.icons.filled.RadioButtonUnchecked
import androidx.compose.material3.Card
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.AdminFundRepository
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.FundLabels
import com.yawmiyati.app.data.admin.PoolRules
import com.yawmiyati.app.data.admin.TransferRules
import com.yawmiyati.app.data.api.FundDonation
import com.yawmiyati.app.data.api.FundPool
import com.yawmiyati.app.data.api.FundTransfer
import com.yawmiyati.app.ui.components.latinFieldTextStyle
import com.yawmiyati.app.ui.screens.admin.AdminBackBar
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.screens.admin.programmes.DateField
import com.yawmiyati.app.ui.screens.admin.programmes.FieldError
import com.yawmiyati.app.ui.screens.admin.programmes.gazaToday
import com.yawmiyati.app.ui.screens.admin.reserve.DetailLine
import com.yawmiyati.app.ui.screens.admin.reserve.EmptyLine
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.ui.screens.admin.reserve.SectionHeading
import com.yawmiyati.app.ui.screens.admin.reserve.ShekelField
import com.yawmiyati.app.ui.screens.admin.reserve.WakingLoading
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.viewmodels.FundPoolsViewModel
import com.yawmiyati.app.viewmodels.FundTransfersViewModel
import kotlinx.coroutines.launch

// ── «التحويلات» ──

@Composable
internal fun TransfersScreen(onBack: () -> Unit, onOpen: (FundRoute) -> Unit, viewModel: FundTransfersViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    ReserveScaffold(
        title = "التحويلات", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
        actions = {
            TextButton(onClick = { onOpen(FundRoute.NewTransfer()) }) {
                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.padding(end = 4.dp))
                Text("تسجيل تحويل")
            }
        }
    ) { list ->
        if (list.isEmpty()) item { EmptyLine("لا تحويلات بعد.") }
        items(list, key = { "transfer-${it.id}" }) { t -> TransferRow(t) { onOpen(FundRoute.Transfer(t)) } }
    }
}

@Composable
private fun TransferRow(t: FundTransfer, onClick: () -> Unit) {
    Card(onClick = onClick, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(t.ilsReceived.display, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
                Muted(formatArabicDate(t.receivedOn))
            }
            TransferRules.rowLines(t).forEachIndexed { i, line ->
                if (i == 0) Text(line, style = MaterialTheme.typography.bodyMedium) else Muted(line)
            }
        }
    }
}

@Composable
internal fun TransferDetailScreen(transfer: FundTransfer, onBack: () -> Unit) {
    Scaffold(topBar = { AdminBackBar("تحويل", onBack) }) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Text(transfer.ilsReceived.display, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold,
                color = MaterialTheme.colorScheme.primary)
            DetailLine("تاريخ الوصول", formatArabicDate(transfer.receivedOn))
            DetailLine("المبلغ الصافي الواصل", transfer.ilsReceived.display)
            DetailLine(TransferRules.referenceLabel(transfer), transfer.bankReference)
            if (transfer.direct != true) {
                DetailLine("التبرعات", transfer.donationsCount.toArabic())
                SectionHeading("مسار العملة المشفّرة")
                if (transfer.hasRoute) {
                    TransferRules.routeAmount(transfer)?.let { (l, v) -> DetailLine(l, v) }
                    transfer.cryptoTransactionId?.takeIf { it.isNotEmpty() }?.let { tx ->
                        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Muted("رقم المعاملة المشفّرة")
                            SelectionContainer {
                                Text(tx, style = MaterialTheme.typography.bodyMedium, fontFamily = FontFamily.Monospace)
                            }
                        }
                    }
                    TransferRules.routeBroker(transfer).forEach { (l, v) -> DetailLine(l, v) }
                } else {
                    NoteBox(TransferRules.NO_ROUTE, WathbGoldLight)
                }
            }
        }
    }
}

@Composable
internal fun NewTransferScreen(nonce: Long, onBack: () -> Unit, onDone: (String) -> Unit) {
    val repository = remember(nonce) { AdminFundRepository() }
    var date by remember(nonce) { mutableStateOf(gazaToday()) }
    var shekels by remember(nonce) { mutableStateOf("") }
    var bankReference by remember(nonce) { mutableStateOf("") }
    var routeOpen by remember(nonce) { mutableStateOf(false) }
    var cryptoTransactionId by remember(nonce) { mutableStateOf("") }
    var cryptoAsset by remember(nonce) { mutableStateOf("") }
    var cryptoAmount by remember(nonce) { mutableStateOf("") }
    var brokerRate by remember(nonce) { mutableStateOf("") }
    var brokerFee by remember(nonce) { mutableStateOf("") }
    var brokerReceipt by remember(nonce) { mutableStateOf("") }
    var all by remember(nonce) { mutableStateOf(true) }
    var inTransit by remember(nonce) { mutableStateOf<List<FundDonation>?>(null) }
    var selected by remember(nonce) { mutableStateOf(emptySet<Int>()) }
    var busy by remember(nonce) { mutableStateOf(false) }
    var error by remember(nonce) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(nonce) {
        inTransit = when (val r = repository.donations("in_transit")) {
            is AdminResult.Success -> r.data
            is AdminResult.Error -> { error = r.message; emptyList() }
        }
    }

    fun record() {
        val request = TransferRules.request(date, shekels, bankReference, all, selected, cryptoTransactionId, cryptoAsset,
            cryptoAmount, brokerRate, brokerFee, brokerReceipt)
        val body = request.getOrElse { e -> e.message?.takeIf { it.isNotEmpty() }?.let { error = it }; return }
        busy = true
        error = null
        scope.launch {
            when (val r = repository.recordTransfer(body)) {
                is AdminResult.Success -> onDone(TransferRules.doneMessage(r.data))
                is AdminResult.Error -> error = r.message
            }
            busy = false
        }
    }

    FundFormScreen("تسجيل تحويل", onBack, busy) {
        DateField("تاريخ الوصول", date, { date = it })
        ShekelField("المبلغ الصافي الواصل إلى المحفظة", shekels) { shekels = it }
        OutlinedTextField(bankReference, { bankReference = it }, label = { Text("رقم الحوالة في البنك") }, singleLine = true,
            textStyle = latinFieldTextStyle(), modifier = Modifier.fillMaxWidth())
        Row(
            Modifier.fillMaxWidth().clickable { routeOpen = !routeOpen }.padding(vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text("مسار العملة المشفّرة (اختياري)", Modifier.weight(1f), style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.Medium)
            Icon(if (routeOpen) Icons.Filled.ExpandLess else Icons.Filled.ExpandMore, contentDescription = null,
                tint = MaterialTheme.colorScheme.primary)
        }
        if (routeOpen) {
            OutlinedTextField(cryptoTransactionId, { cryptoTransactionId = it }, label = { Text("رقم المعاملة المشفّرة") },
                singleLine = true, textStyle = latinFieldTextStyle(), modifier = Modifier.fillMaxWidth())
            OutlinedTextField(cryptoAsset, { cryptoAsset = it }, label = { Text("رمز العملة المشفّرة (مثل USDT)") },
                singleLine = true, textStyle = latinFieldTextStyle(), modifier = Modifier.fillMaxWidth())
            OutlinedTextField(cryptoAmount, { cryptoAmount = it }, label = { Text("المبلغ المشفّر كما في التحويل") },
                singleLine = true, textStyle = latinFieldTextStyle(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), modifier = Modifier.fillMaxWidth())
            ShekelField("سعر الصرّاف لوحدة واحدة من عملة الحملة", brokerRate) { brokerRate = it }
            ShekelField("رسوم الصرّاف", brokerFee) { brokerFee = it }
            OutlinedTextField(brokerReceipt, { brokerReceipt = it }, label = { Text("رقم إيصال الصرّاف") },
                singleLine = true, textStyle = latinFieldTextStyle(), modifier = Modifier.fillMaxWidth())
            Muted(TransferRules.ROUTE_NOTE)
        }
        SwitchRow("كل التبرعات التي في الطريق", all) { all = it }
        val list = inTransit
        if (list != null) {
            Muted(TransferRules.inTransitLine(list.size))
            if (!all) {
                list.forEach { d ->
                    val on = d.id in selected
                    Card(onClick = { selected = if (on) selected - d.id else selected + d.id }, modifier = Modifier.fillMaxWidth()) {
                        Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Icon(if (on) Icons.Filled.CheckCircle else Icons.Filled.RadioButtonUnchecked, contentDescription = null,
                                tint = if (on) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant)
                            Text(FundLabels.donorName(d), Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                            Text(d.amount.display, style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                }
            }
        } else {
            Column(Modifier.heightIn(max = 140.dp)) { WakingLoading() }
        }
        Muted(TransferRules.SPLIT_NOTE)
        FieldError(error)
        FundButton("تسجيل التحويل", loading = busy,
            enabled = TransferRules.canRecord(shekels, bankReference, all, selected), onClick = ::record)
    }
}

// ── «الأوعية» ──

@Composable
internal fun PoolsScreen(onBack: () -> Unit, onOpen: (FundRoute) -> Unit, viewModel: FundPoolsViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    ReserveScaffold(
        title = "الأوعية", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
    ) { pools ->
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                FundTile("بلا فئة", pools.unassigned.display, PoolRules.unassignedSub(pools), Modifier.weight(1f))
                FundTile("في الطريق", PoolRules.inTransitValue(pools), PoolRules.inTransitSub(pools), Modifier.weight(1f))
            }
        }
        item { FundTile(PoolRules.feesLabel(pools), pools.fees.display, null, Modifier.fillMaxWidth()) }
        items(pools.shortfalls, key = { "shortfall-${it.id}" }) { a ->
            NoteBox(PoolRules.shortfall(a), MaterialTheme.colorScheme.error.copy(alpha = 0.12f))
        }
        item { SectionHeading("الأوعية حسب الفئة") }
        if (pools.categories.isEmpty()) item { NoteBox(PoolRules.EMPTY, WathbGoldLight) }
        items(pools.categories, key = { "pool-${it.category}" }) { pool ->
            Card(onClick = { onOpen(FundRoute.PoolEntries(pool)) }, modifier = Modifier.fillMaxWidth()) {
                Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(pool.label, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
                    Text(pool.balance.display, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.primary)
                    Icon(Icons.AutoMirrored.Filled.KeyboardArrowLeft, contentDescription = null,
                        tint = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
}

@Composable
internal fun PoolEntriesScreen(pool: FundPool, onBack: () -> Unit) {
    Scaffold(topBar = { AdminBackBar("${pool.label}: ${pool.balance.display}", onBack) }) { padding ->
        LazyColumn(
            Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            item { Spacer(Modifier.height(4.dp)) }
            if (pool.entries.isEmpty()) item { EmptyLine("لا حركات.") }
            items(pool.entries, key = { it.id }) { e ->
                Card(Modifier.fillMaxWidth()) {
                    Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Text(e.kindDisplay, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
                            PoolRules.entryProgramme(e)?.let { Muted(it) }
                            Muted(formatArabicDate(e.createdAt))
                        }
                        Text(e.amount.display, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold,
                            color = if (PoolRules.entryNegative(e)) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary)
                    }
                }
            }
            item { Spacer(Modifier.height(16.dp)) }
        }
    }
}
