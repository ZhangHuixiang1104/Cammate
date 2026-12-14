package com.liveaicapture.mvp.camera

/** Stability is a preference with a bounded wait, never an endless barrier. */
class LiveGuidancePolicy {
    companion object {
        const val MIN_AUTO_INTERVAL_MS = 10_000L
        const val ADJUST_RECHECK_MS = 18_000L
        const val HOLD_RECHECK_MS = 35_000L
        const val MAX_SETTLE_WAIT_MS = 4_000L
    }
    private var revision = 0L
    private var stableSince: Long? = null
    private var lastStableAt: Long? = null
    private var eligibleSince: Long? = null
    private var sceneKey = ""
    private var lastAutoAt: Long? = null
    private var guidedRevision = -1L

    @Synchronized fun reset() {
        revision++
        stableSince = null
        lastStableAt = null
        eligibleSince = null
        sceneKey = ""
        lastAutoAt = null
        guidedRevision = -1
    }

    @Synchronized fun observe(now: Long, stable: Boolean, key: String) {
        if (key != sceneKey) {
            revision++
            sceneKey = key
            stableSince = null
            lastStableAt = null
            eligibleSince = null
        }
        if (stable) {
            if (stableSince == null) stableSince = now
            lastStableAt = now
        } else stableSince = null
    }

    @Synchronized fun stamp(): Long = revision
    @Synchronized fun invalidateContext() { revision++; eligibleSince = null }
    @Synchronized fun accepts(stamp: Long, ageMs: Long, maxAgeMs: Long): Boolean =
        stamp == revision && ageMs in 0..maxAgeMs

    @Synchronized fun shouldGuide(
        now: Long, enabled: Boolean, busy: Boolean,
        guidanceState: String = "", needsVisualRecheck: Boolean = true,
    ): Boolean {
        if (!enabled || busy) { eligibleSince = null; return false }
        if(guidedRevision == revision && guidanceState in setOf("ready","hold")) {
            eligibleSince=null
            return false
        }
        val interval = when {
            guidedRevision != revision -> MIN_AUTO_INTERVAL_MS
            guidanceState in setOf("ready", "hold") || !needsVisualRecheck -> HOLD_RECHECK_MS
            else -> ADJUST_RECHECK_MS
        }
        if (lastAutoAt?.let { now - it < interval } == true) {
            eligibleSince = null
            return false
        }
        val waitingSince = eligibleSince ?: now.also { eligibleSince = it }
        val settled = stableSince?.let { now - it >= 350 } == true
        val recentlySettled = lastStableAt?.let { now - it <= 1500 } == true
        if (!settled && !recentlySettled && now - waitingSince < MAX_SETTLE_WAIT_MS) return false
        markRequest(now)
        return true
    }
    @Synchronized fun manual(now: Long) = markRequest(now)

    private fun markRequest(now: Long) {
        lastAutoAt = now
        guidedRevision = revision
        eligibleSince = null
    }
}
