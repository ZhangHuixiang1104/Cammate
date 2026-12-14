package com.liveaicapture.mvp.ui

import com.liveaicapture.mvp.camera.GuidanceProgress
import org.junit.Assert.*
import org.junit.Test

class GuidanceProgressTest {
    @Test fun backgroundAdviceCannotBeDeclaredCompleteFromSubjectMovement() {
        val p=GuidanceProgress()
        repeat(5) { assertEquals("",p.observe("change_viewpoint",true,.5f,.5f,.5f,.5f)) }
    }
    @Test fun positionRequiresConsistentFramesAndNeverClaimsWholePhotoImproved() {
        val p=GuidanceProgress()
        repeat(2) { assertFalse(p.observe("reframe",true,.5f,.5f,.5f,.5f).contains("接近目标")) }
        assertTrue(p.observe("reframe",true,.5f,.5f,.5f,.5f).contains("确认效果"))
        p.observe("reframe",false,.5f,.5f,.5f,.5f)
        assertFalse(p.observe("reframe",true,.5f,.5f,.5f,.5f).contains("接近目标"))
    }
}
