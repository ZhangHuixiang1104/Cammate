package com.liveaicapture.mvp.ui

import com.liveaicapture.mvp.camera.GuidanceMemory
import org.junit.Assert.*
import org.junit.Test

class GuidanceMemoryTest {
    @Test fun repeatedSentenceDoesNotRepeatSpeechButStillCountsAsAResult() {
        val memory = GuidanceMemory()
        assertTrue(memory.remember("转向光源"))
        assertFalse(memory.remember("转向光源"))
        assertEquals("转向光源", memory.snapshot().previous)
        assertEquals(listOf("转向光源"), memory.snapshot().recent)
    }

    @Test fun aNewViewCannotInheritTheWindowAdvice() {
        val memory = GuidanceMemory()
        memory.remember("往窗户旁边转一点")
        memory.clear()
        assertEquals("", memory.snapshot().previous)
        assertTrue(memory.snapshot().recent.isEmpty())
        assertTrue(memory.remember("往窗户旁边转一点"))
    }

    @Test fun historyIsBoundedAndSnapshotsDoNotChangeLater() {
        val memory = GuidanceMemory()
        memory.remember("one")
        val first = memory.snapshot()
        for (n in 2..8) memory.remember("tip-$n")
        assertEquals(listOf("tip-5","tip-6","tip-7","tip-8"), memory.snapshot().recent)
        assertEquals(listOf("one"), first.recent)
    }
}
