package com.yawmiyati.app

import com.yawmiyati.app.ui.utils.LOCATION_PERMISSION
import com.yawmiyati.app.ui.utils.LOCATION_QUALITY
import com.yawmiyati.app.ui.utils.approximateLocationProviders
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

/** Approximate location only: the coarse permission, no GPS, balanced power. */
class LocationTest {
    @Test fun asksForApproximateLocationOnly() {
        assertEquals("android.permission.ACCESS_COARSE_LOCATION", LOCATION_PERMISSION)
    }

    @Test fun neverUsesGps() {
        for (sdk in listOf(26, 30, 31, 34, 36)) {
            assertFalse(sdk.toString(), "gps" in approximateLocationProviders(sdk))
            assertEquals("network", approximateLocationProviders(sdk).first())
        }
        assertEquals(listOf("network"), approximateLocationProviders(30))
        assertEquals(listOf("network", "fused"), approximateLocationProviders(31))
    }

    @Test fun balancedPowerNotHighAccuracy() {
        // LocationRequest.QUALITY_BALANCED_POWER_ACCURACY; QUALITY_HIGH_ACCURACY is 100.
        assertEquals(102, LOCATION_QUALITY)
    }
}
