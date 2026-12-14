package com.liveaicapture.mvp.ui

import com.liveaicapture.mvp.camera.FrameSignalTracker
import org.junit.Assert.*
import org.junit.Test

class FrameSignalTrackerTest {
    private val view = FloatArray(108) { if (it % 12 < 6) .2f else .7f }
    private val other = FloatArray(108) { if (it % 12 < 6) .7f else .2f }

    @Test fun exposureFlickerDoesNotBecomeMotionOrANewView() {
        val tracker = FrameSignalTracker()
        var signal = tracker.observe(view, 0)
        repeat(40) { i ->
            val offset = if (i % 2 == 0) .12f else -.12f
            signal = tracker.observe(view.map { it + offset }.toFloatArray(), i * 100L + 100)
        }
        assertTrue(signal.stable)
        assertEquals(0L, signal.viewRevision)
    }

    @Test fun smallJitterDoesNotInvalidateGuidance() {
        val tracker = FrameSignalTracker()
        var signal = tracker.observe(view, 0)
        repeat(40) { i ->
            val sample = view.mapIndexed { n, v -> v + if ((n+i) % 2 == 0) .015f else -.015f }.toFloatArray()
            signal = tracker.observe(sample, i * 100L + 100)
        }
        assertTrue(signal.stable)
        assertEquals(0L, signal.viewRevision)
    }

    @Test fun onePassingShakeDoesNotClearHistory() {
        val tracker = FrameSignalTracker()
        tracker.observe(view, 0)
        tracker.observe(other, 100)
        assertEquals(0L, tracker.observe(view, 200).viewRevision)
    }

    @Test fun aPersistentDifferentViewAdvancesExactlyOnce() {
        val tracker = FrameSignalTracker()
        tracker.observe(view, 0)
        assertEquals(0L, tracker.observe(other, 100).viewRevision)
        assertEquals(0L, tracker.observe(other, 400).viewRevision)
        assertEquals(1L, tracker.observe(other, 700).viewRevision)
        assertEquals(1L, tracker.observe(other, 1500).viewRevision)
    }

    @Test fun resetStartsANewCameraSession() {
        val tracker = FrameSignalTracker()
        tracker.observe(view, 0)
        tracker.observe(other, 100)
        tracker.observe(other, 400)
        tracker.observe(other, 700)
        tracker.reset()
        assertEquals(0L, tracker.observe(view, 1000).viewRevision)
    }
}
