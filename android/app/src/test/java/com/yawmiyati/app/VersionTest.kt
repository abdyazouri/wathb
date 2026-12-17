package com.yawmiyati.app

import org.junit.Assert.assertEquals
import org.junit.Test

/** This build: 1.2.0, the next versionCode (testers update over 1.2.0 (8)). */
class VersionTest {
    @Test fun `version 1_2_0 build 9`() {
        assertEquals("1.2.0", BuildConfig.VERSION_NAME)
        assertEquals(9, BuildConfig.VERSION_CODE)
    }
}
