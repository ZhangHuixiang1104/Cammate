package com.liveaicapture.mvp.ui

import com.liveaicapture.mvp.camera.LiveGuidancePolicy
import org.junit.Assert.*
import org.junit.Test

class LiveGuidancePolicyTest {
    @Test fun keepsGuidanceDuringAdjustmentButRejectsLensChangeAndTimeout() {
        val p=LiveGuidancePolicy()
        p.observe(1000,true,"back:portrait")
        val old=p.stamp()
        assertTrue(p.accepts(old,500,2200))
        assertFalse(p.accepts(old,2300,2200))
        p.observe(2000,false,"back:portrait")
        assertTrue(p.accepts(old,500,2200))
        val moved=p.stamp()
        p.observe(3000,true,"front:portrait")
        assertFalse(p.accepts(moved,500,2200))
    }
    @Test fun autoGuidanceWaitsForStabilityAndLimitsRepeatedCloudCalls() {
        val p=LiveGuidancePolicy()
        p.observe(1000,true,"back:auto")
        assertTrue(p.shouldGuide(1500,true,false))
        assertFalse(p.shouldGuide(8000,true,false))
        assertFalse(p.shouldGuide(12000,true,false))
        p.observe(20000,true,"back:auto")
        assertTrue(p.shouldGuide(20000,true,false))
        assertFalse(p.shouldGuide(50000,true,true))
        assertFalse(p.shouldGuide(50000,false,false))
    }

    @Test fun shakyHandCannotStarveContinuousFollowUps() {
        val p = LiveGuidancePolicy()
        val calls = mutableListOf<Long>()
        for (now in 1000L..50000L step 500L) {
            p.observe(now, false, "back:auto")
            if (p.shouldGuide(now, true, false, "adjust")) calls.add(now)
        }
        assertEquals(listOf(5000L, 27000L, 49000L), calls)
    }

    @Test fun readyStopsPickingNewIssuesUntilTheViewChanges() {
        val p = LiveGuidancePolicy()
        p.observe(1000, true, "back:view-1")
        assertTrue(p.shouldGuide(1500, true, false))
        p.observe(12000, true, "back:view-1")
        assertFalse(p.shouldGuide(12000, true, false, "ready"))
        p.observe(37000, true, "back:view-1")
        assertFalse(p.shouldGuide(37000, true, false, "ready"))
        assertFalse(p.shouldGuide(3600000, true, false, "ready"))
        p.observe(48000, true, "back:view-2")
        assertTrue(p.shouldGuide(48500, true, false, "ready"))
    }

    @Test fun aBriefStableWindowSurvivesTheNextSmallFluctuation() {
        val p = LiveGuidancePolicy()
        p.observe(1000, true, "same")
        p.observe(1200, false, "same")
        assertTrue(p.shouldGuide(1300, true, false))
    }

    @Test fun noRecheckFlagSlowsDownInsteadOfPermanentlyStopping() {
        val p = LiveGuidancePolicy()
        p.observe(1000, true, "same")
        p.manual(1500)
        p.observe(20000, true, "same")
        assertFalse(p.shouldGuide(20000, true, false, "adjust", false))
        p.observe(37000, true, "same")
        assertTrue(p.shouldGuide(37000, true, false, "adjust", false))
    }

    @Test fun disabledOrBusyNeverStartsARequest() {
        val p = LiveGuidancePolicy()
        for (now in 1000L..60000L step 1000) {
            p.observe(now, false, "same")
            assertFalse(p.shouldGuide(now, false, false))
            assertFalse(p.shouldGuide(now, true, true))
        }
    }

    @Test fun anEditedShootingGoalCannotAcceptTheOldGoalResponse() {
        val p = LiveGuidancePolicy()
        p.observe(1000, true, "same")
        val request = p.stamp()
        p.invalidateContext()
        assertFalse(p.accepts(request, 100, 18000))
        val current = p.stamp()
        p.observe(1200, true, "same")
        assertEquals(current, p.stamp())
    }
    @Test fun resetInvalidatesPreviousSessionAndManualRequestDelaysAuto() {
        val p=LiveGuidancePolicy()
        p.observe(1000,true,"back:auto")
        val old=p.stamp();p.reset()
        assertFalse(p.accepts(old,1,2200))
        p.observe(2000,true,"back:auto");p.manual(4000)
        assertFalse(p.shouldGuide(9000,true,false))
    }
}
