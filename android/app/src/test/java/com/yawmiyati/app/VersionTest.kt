package com.yawmiyati.app

import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * This build: 1.2.0 (11), Jawwal Pay's transfer code; 10 is on Play, 9 was never uploaded. Its id is ps.wathb.app, for
 * another developer's Play account (com.wathb.app stays on ours); the FileProvider's authority follows it.
 */
class VersionTest {
    @Test fun `version 1_2_0 build 11`() {
        assertEquals("1.2.0", BuildConfig.VERSION_NAME)
        assertEquals(11, BuildConfig.VERSION_CODE)
    }

    @Test fun `application id ps_wathb_app`() {
        assertEquals("ps.wathb.app", BuildConfig.APPLICATION_ID)
    }
}
