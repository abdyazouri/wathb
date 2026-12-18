package com.yawmiyati.app

import org.junit.Assert.assertEquals
import org.junit.Test

/** This build: 1.2.0 (10), the admin tools like iPhone; 9 was never uploaded. */
class VersionTest {
    @Test fun `version 1_2_0 build 10`() {
        assertEquals("1.2.0", BuildConfig.VERSION_NAME)
        assertEquals(10, BuildConfig.VERSION_CODE)
    }
}
