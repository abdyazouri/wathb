package com.yawmiyati.app.ui.screens.admin.fund

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Campaign
import androidx.compose.material.icons.filled.Email
import androidx.compose.material.icons.filled.EventAvailable
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.Inbox
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.SwapHoriz
import androidx.compose.material.icons.filled.ViewTimeline
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.admin.FundSection
import com.yawmiyati.app.data.api.FundDonation
import com.yawmiyati.app.data.api.FundOutboxEmail
import com.yawmiyati.app.data.api.FundPool
import com.yawmiyati.app.data.api.FundTransfer
import com.yawmiyati.app.ui.screens.admin.AdminBackBar
import com.yawmiyati.app.ui.screens.admin.AdminToolRow

/** The screens of «صندوق وَثْب», opened above the tabs (iOS pushes them; its sheets are full screens here). */
sealed interface FundRoute {
    data object Hub : FundRoute
    data object Check : FundRoute
    /** «الدفع اليومي»: every programme the fund or Wathb pays day by day, or one ([programmeId]). */
    data class Daily(val programmeId: Int? = null) : FundRoute
    data object Campaigns : FundRoute
    data class NewCampaign(val nonce: Long = System.nanoTime()) : FundRoute
    data object Donations : FundRoute
    data class Donation(val donation: FundDonation) : FundRoute
    data class DirectDonation(val nonce: Long = System.nanoTime()) : FundRoute
    data class SimulateDonation(val nonce: Long = System.nanoTime()) : FundRoute
    data object Transfers : FundRoute
    data class Transfer(val transfer: FundTransfer) : FundRoute
    data class NewTransfer(val nonce: Long = System.nanoTime()) : FundRoute
    data object Pools : FundRoute
    data class PoolEntries(val pool: FundPool) : FundRoute
    data object Outbox : FundRoute
    data class OutboxEmail(val email: FundOutboxEmail) : FundRoute
    data class TestEmail(val nonce: Long = System.nanoTime()) : FundRoute
    data object Settings : FundRoute
    /** A programme week of the fund (from a FUND programme's page). */
    data class Week(val weekId: Int) : FundRoute
}

/** The screen of one [FundRoute]; [onDone] goes back and shows its message. */
@Composable
fun FundRouteScreen(
    route: FundRoute,
    onBack: () -> Unit,
    onOpen: (FundRoute) -> Unit,
    onDone: (String) -> Unit,
) = when (route) {
    FundRoute.Hub -> FundHubScreen(onBack, onOpen)
    FundRoute.Check -> FundCheckScreen(onBack)
    is FundRoute.Daily -> DailyPaymentsScreen(route.programmeId, onBack)
    FundRoute.Campaigns -> CampaignsScreen(onBack, onOpen)
    is FundRoute.NewCampaign -> NewCampaignScreen(route.nonce, onBack, onDone)
    FundRoute.Donations -> DonationsScreen(onBack, onOpen)
    is FundRoute.Donation -> DonationScreen(route.donation, onBack, onDone)
    is FundRoute.DirectDonation -> DirectDonationScreen(route.nonce, onBack, onDone)
    is FundRoute.SimulateDonation -> SimulateDonationScreen(route.nonce, onBack, onDone)
    FundRoute.Transfers -> TransfersScreen(onBack, onOpen)
    is FundRoute.Transfer -> TransferDetailScreen(route.transfer, onBack)
    is FundRoute.NewTransfer -> NewTransferScreen(route.nonce, onBack, onDone)
    FundRoute.Pools -> PoolsScreen(onBack, onOpen)
    is FundRoute.PoolEntries -> PoolEntriesScreen(route.pool, onBack)
    FundRoute.Outbox -> OutboxScreen(onBack, onOpen)
    is FundRoute.OutboxEmail -> OutboxEmailScreen(route.email, onBack)
    is FundRoute.TestEmail -> TestEmailScreen(route.nonce, onBack)
    FundRoute.Settings -> FundSettingsScreen(onBack)
    is FundRoute.Week -> FundWeekScreen(route.weekId, onBack, onOpen)
}

/**
 * «صندوق وَثْب»: the only place where Wathb holds money. Donations come from Chuffed, reach the fund's account in
 * transfers, and wait in a pool per category.
 */
@Composable
private fun FundHubScreen(onBack: () -> Unit, onOpen: (FundRoute) -> Unit) {
    LaunchedEffect(Unit) { AppRules.refresh() }  // the sectors (a donation's category) and the payment methods
    Scaffold(topBar = { AdminBackBar("صندوق وَثْب", onBack) }) { padding ->
        LazyColumn(
            modifier = Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            item { Spacer(Modifier.height(6.dp)) }
            items(FundSection.entries, key = { it.name }) { s ->
                AdminToolRow(s.title, s.subtitle, s.icon()) { onOpen(s.route()) }
            }
            item { Spacer(Modifier.height(16.dp)) }
        }
    }
}

private fun FundSection.route(): FundRoute = when (this) {
    FundSection.CHECK -> FundRoute.Check
    FundSection.DAILY -> FundRoute.Daily()
    FundSection.CAMPAIGNS -> FundRoute.Campaigns
    FundSection.DONATIONS -> FundRoute.Donations
    FundSection.TRANSFERS -> FundRoute.Transfers
    FundSection.POOLS -> FundRoute.Pools
    FundSection.OUTBOX -> FundRoute.Outbox
    FundSection.SETTINGS -> FundRoute.Settings
}

private fun FundSection.icon(): ImageVector = when (this) {
    FundSection.CHECK -> Icons.Filled.EventAvailable
    FundSection.DAILY -> Icons.Filled.ViewTimeline
    FundSection.CAMPAIGNS -> Icons.Filled.Campaign
    FundSection.DONATIONS -> Icons.Filled.Favorite
    FundSection.TRANSFERS -> Icons.Filled.SwapHoriz
    FundSection.POOLS -> Icons.Filled.Inbox
    FundSection.OUTBOX -> Icons.Filled.Email
    FundSection.SETTINGS -> Icons.Filled.Settings
}
