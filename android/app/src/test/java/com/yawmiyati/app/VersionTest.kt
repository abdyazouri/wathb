package com.yawmiyati.app

import org.junit.Assert.assertEquals
import org.junit.Test

/** This build: 1.2.0 (11), Jawwal Pay's transfer code; 10 is on Play, 9 was never uploaded. */
class VersionTest {
    @Test fun `version 1_2_0 build 11`() {
        assertEquals("1.2.0", BuildConfig.VERSION_NAME)
        assertEquals(11, BuildConfig.VERSION_CODE)
    }
}
